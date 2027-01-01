"""Event-driven synchronization engine coordinating GOA, DeckApiClient, cache, and plugins."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib

from clockenstein_ng.deck_kanban.core.cache import LocalCache
from clockenstein_ng.deck_kanban.core.deck_api import DeckApiClient
from clockenstein_ng.deck_kanban.core.goa_client import GoaNextcloudClient
from clockenstein_ng.deck_kanban.plugins.manager import PluginManager

LOG = logging.getLogger("deck_kanban.sync")


class SyncEngine:
    """Manages delta synchronization with adaptive intervals to minimize idle CPU."""

    FOREGROUND_INTERVAL_S = 90
    BACKGROUND_INTERVAL_S = 300

    def __init__(
        self,
        goa_client: GoaNextcloudClient,
        api_client: DeckApiClient,
        cache: LocalCache,
        plugin_manager: PluginManager,
    ) -> None:
        self.goa = goa_client
        self.api = api_client
        self.cache = cache
        self.plugins = plugin_manager

        self._timer_id: int = 0
        self._is_foreground: bool = True
        self._selected_board_id: int | None = None
        self._boards: list[dict[str, Any]] = []
        self._current_stacks: list[dict[str, Any]] = []
        self._all_board_stacks: dict[int, list[dict[str, Any]]] = self.cache.load_all_stacks()
        self._sync_in_flight: bool = False
        self._ui_listeners: list[Callable[[str, Any], None]] = []

    def subscribe_ui(self, listener: Callable[[str, Any], None]) -> None:
        """Subscribe UI widgets to sync lifecycle events."""
        self._ui_listeners.append(listener)

    def _emit(self, event_name: str, payload: Any = None) -> None:
        for listener in self._ui_listeners:
            listener(event_name, payload)

    def set_active_foreground(self, active: bool) -> None:
        """Relax polling cadence when the Kanban window is hidden to save battery."""
        self._is_foreground = active
        interval = self.FOREGROUND_INTERVAL_S if active else self.BACKGROUND_INTERVAL_S
        self.start_periodic_sync(interval)

    def start_periodic_sync(self, interval_seconds: int = FOREGROUND_INTERVAL_S) -> None:
        """Schedule GLib timeout source without creating Python background threads."""
        if self._timer_id:
            GLib.source_remove(self._timer_id)
        self._timer_id = GLib.timeout_add_seconds(interval_seconds, self._on_timer_tick)

    def _on_timer_tick(self) -> bool:
        self.sync_now()
        return GLib.SOURCE_CONTINUE

    def _apply_board_order(self, boards: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Sort boards according to the user's persisted drag-and-drop board order."""
        order = self.cache.get_board_order()
        if not order:
            return list(boards)
        rank = {bid: idx for idx, bid in enumerate(order)}
        return sorted(
            boards,
            key=lambda b: (rank.get(int(b.get("id", -1)), len(rank) + 100000), int(b.get("id", 0))),
        )

    def _attach_wip_limits(self, stacks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Attach locally persisted per-stack WIP limits and card start dates onto stack payloads."""
        limits = self.cache.get_stack_wip_limits()
        start_dates = self.cache.get_card_start_dates()
        enriched: list[dict[str, Any]] = []
        for stack in stacks:
            copy = dict(stack)
            sid = int(copy.get("id", -1))
            copy["wipLimit"] = limits.get(sid, 0)
            enriched_cards: list[dict[str, Any]] = []
            for card in copy.get("cards") or []:
                card_copy = dict(card)
                cid = int(card_copy.get("id", -1))
                if not card_copy.get("startdate") and cid in start_dates:
                    card_copy["startdate"] = start_dates[cid]
                enriched_cards.append(card_copy)
            copy["cards"] = enriched_cards
            enriched.append(copy)
        return enriched

    def reorder_boards(self, ordered_board_ids: list[int]) -> None:
        """Persist custom manual board ordering and refresh the sidebar immediately."""
        self.cache.save_board_order(ordered_board_ids)
        if self._boards:
            self._boards = self._apply_board_order(self._boards)
            self._emit("boards-loaded", self._boards)

    def select_board(self, board_id: int) -> None:
        """Switch active board immediately and fetch its stacks without reloading boards."""
        self._selected_board_id = int(board_id)
        stacks, _ = self.cache.load_stacks(self._selected_board_id)
        self._current_stacks = self._attach_wip_limits(stacks)
        self._all_board_stacks[self._selected_board_id] = list(self._current_stacks)
        # Always emit immediately so previous board columns are replaced without lag.
        self._emit("stacks-loaded", {"board_id": self._selected_board_id, "stacks": self._current_stacks})
        self.fetch_stacks_for_board(self._selected_board_id, force_refresh=True)

    def search_all_boards(self, query: str) -> list[dict[str, Any]]:
        """Search cards across all non-deleted boards once at least 2 characters are entered.

        Uses multi-token progressive filtering across card title, description, tags, stack title,
        and board title so suggestions narrow cleanly as the query becomes more precise.
        """
        cleaned = query.strip()
        if len(cleaned) < 2:
            return []
        full_needle = cleaned.lower()
        terms = [t for t in full_needle.split() if t]
        if not terms:
            return []

        ranked_results: list[tuple[int, int, dict[str, Any]]] = []
        order_idx = 0

        for board in self._boards:
            if board.get("deletedAt"):
                continue
            board_id = int(board.get("id", -1))
            if board_id <= 0:
                continue
            board_title = str(board.get("title") or "")
            board_lower = board_title.lower()
            board_color = str(board.get("color") or "35A854")

            if board_id == self._selected_board_id and self._current_stacks:
                stacks = self._current_stacks
            else:
                stacks = self._all_board_stacks.get(board_id)
                if stacks is None:
                    cached_stacks, _ = self.cache.load_stacks(board_id)
                    stacks = cached_stacks
                    if cached_stacks:
                        self._all_board_stacks[board_id] = cached_stacks

            ordered_stacks = sorted(stacks or [], key=lambda s: int(s.get("order", 0)))
            for stack in ordered_stacks:
                stack_id = int(stack.get("id", -1))
                stack_title = str(stack.get("title") or "")
                stack_lower = stack_title.lower()
                cards = sorted(
                    [c for c in (stack.get("cards") or []) if not c.get("archived")],
                    key=lambda c: int(c.get("order", 0)),
                )
                for card in cards:
                    card_id = int(card.get("id", -1))
                    card_title = str(card.get("title") or "")
                    card_desc = str(card.get("description") or "")
                    card_labels = card.get("labels") or []
                    label_titles = [
                        str(lbl.get("title") or "")
                        for lbl in card_labels
                        if isinstance(lbl, dict) and str(lbl.get("title") or "").strip()
                    ]
                    title_lower = card_title.lower()
                    desc_lower = card_desc.lower()
                    labels_lower = " ".join(lt.lower() for lt in label_titles)
                    combined = f"{title_lower} {desc_lower} {labels_lower} {stack_lower} {board_lower}"

                    # Every token must match so results shrink monotonically as the user refines the query.
                    if not all(term in combined for term in terms):
                        continue

                    matched_tag = next(
                        (lt for lt in label_titles if any(term in lt.lower() for term in terms)),
                        "",
                    )
                    title_has_all = all(term in title_lower for term in terms)
                    title_has_full = full_needle in title_lower
                    desc_match_term = next((term for term in terms if term in desc_lower), "")
                    desc_idx = desc_lower.find(desc_match_term) if desc_match_term else -1

                    if title_lower.startswith(full_needle):
                        rank = 0
                    elif title_has_full:
                        rank = 1
                    elif title_has_all:
                        rank = 2
                    elif matched_tag:
                        rank = 3
                    elif desc_idx >= 0:
                        rank = 4
                    else:
                        rank = 5

                    snippet = ""
                    matched_in = "title"
                    if not title_has_all and matched_tag:
                        matched_in = "description"
                        snippet = f"#{matched_tag}"
                    elif not title_has_all and desc_idx >= 0 and desc_match_term:
                        matched_in = "description"
                        start = max(0, desc_idx - 18)
                        end = min(len(card_desc), desc_idx + len(desc_match_term) + 24)
                        raw_excerpt = card_desc[start:end].replace("\n", " ").strip()
                        prefix = "…" if start > 0 else ""
                        suffix = "…" if end < len(card_desc) else ""
                        snippet = f"{prefix}{raw_excerpt}{suffix}"

                    ranked_results.append(
                        (
                            rank,
                            order_idx,
                            {
                                "board_id": board_id,
                                "board_title": board_title,
                                "board_color": board_color,
                                "stack_id": stack_id,
                                "stack_title": stack_title,
                                "card_id": card_id,
                                "card_title": card_title,
                                "matched_in": matched_in,
                                "matched_term": cleaned,
                                "snippet": snippet,
                            },
                        )
                    )
                    order_idx += 1

        ranked_results.sort(key=lambda item: (item[0], item[1]))
        return [item[2] for item in ranked_results[:50]]

    def fetch_stacks_for_board(self, board_id: int, force_refresh: bool = False) -> None:
        """Fetch stacks for a specific board independently of full board discovery."""
        account = self.goa.active_account
        if account is None:
            self._emit("sync-status", {"state": "unconfigured"})
            return

        self._emit("sync-status", {"state": "syncing"})

        def _on_secret(password: str | None, error: str | None) -> None:
            if error or not password:
                self._emit("sync-status", {"state": "offline_cache", "error": error})
                return
            stack_lm = None
            if not force_refresh:
                _, stack_lm = self.cache.load_stacks(board_id)
            self.api.fetch_stacks_async(
                account=account,
                password=password,
                board_id=board_id,
                if_modified_since=stack_lm,
                callback=lambda data, status, lm, err: self._on_stacks_fetched(
                    board_id, data, status, lm, err
                ),
            )

        self.goa.get_password_async(_on_secret)

    def sync_now(self, force_refresh: bool = False) -> None:
        """Trigger an asynchronous Nextcloud Deck delta sync."""
        if self._sync_in_flight and not force_refresh:
            return
        account = self.goa.active_account
        if account is None:
            self._emit("sync-status", {"state": "unconfigured"})
            return

        self._sync_in_flight = True
        self._emit("sync-status", {"state": "syncing"})
        self.goa.get_password_async(
            lambda pwd, err: self._on_secret_ready(pwd, err, force_refresh)
        )

    def _on_secret_ready(
        self,
        password: str | None,
        error: str | None,
        force_refresh: bool = False,
    ) -> None:
        account = self.goa.active_account
        if error or not password or account is None:
            self._sync_in_flight = False
            self._emit("sync-status", {"state": "offline_cache", "error": error})
            return

        last_mod = None if force_refresh else self.cache.get_meta("boards_last_modified")
        self.api.fetch_boards_async(
            account=account,
            password=password,
            if_modified_since=last_mod,
            callback=lambda data, status, lm, err: self._on_boards_fetched(
                account, password, data, status, lm, err, force_refresh
            ),
        )

    def _on_boards_fetched(
        self,
        account,
        password: str,
        boards: list[dict[str, Any]] | None,
        status: int,
        last_modified: str | None,
        error: str | None,
        force_refresh: bool = False,
    ) -> None:
        if error:
            self._sync_in_flight = False
            cached = self._apply_board_order(self.cache.load_boards())
            self._boards = cached
            self._emit("boards-loaded", cached)
            self._emit("sync-status", {"state": "offline_cache", "error": error})
            return

        if status == 304:
            boards_list = self.cache.load_boards()
        else:
            boards_list = boards or []
            now_iso = datetime.now(timezone.utc).isoformat()
            self.cache.save_boards(boards_list, now_iso)
            if last_modified:
                self.cache.set_meta("boards_last_modified", last_modified)

        boards_list = self._apply_board_order(boards_list)
        self._boards = boards_list

        board_ids = {int(b["id"]) for b in boards_list if "id" in b}
        for stale_bid in [bid for bid in list(self._all_board_stacks.keys()) if bid not in board_ids]:
            self._all_board_stacks.pop(stale_bid, None)
        if self._selected_board_id not in board_ids:
            self._selected_board_id = int(boards_list[0]["id"]) if boards_list else None

        self._emit("boards-loaded", boards_list)

        target_board_id = self._selected_board_id
        other_board_ids = [
            int(b["id"])
            for b in boards_list
            if "id" in b and not b.get("deletedAt") and int(b["id"]) != target_board_id
        ]
        if target_board_id is not None:
            stack_lm = None
            if not force_refresh:
                _, stack_lm = self.cache.load_stacks(target_board_id)
            self.api.fetch_stacks_async(
                account=account,
                password=password,
                board_id=target_board_id,
                if_modified_since=stack_lm,
                callback=lambda data, st, lm, err: self._on_stacks_fetched(
                    target_board_id, data, st, lm, err
                ),
            )
            if other_board_ids:
                self._prefetch_other_boards_stacks(account, password, other_board_ids)
        else:
            self._sync_in_flight = False
            self._emit("sync-status", {"state": "connected"})

    def _prefetch_other_boards_stacks(
        self,
        account,
        password: str,
        board_ids: list[int],
    ) -> None:
        """Sequentially warm the local search cache for non-active boards using If-Modified-Since."""
        queue = list(board_ids)

        def _next() -> None:
            if not queue:
                return
            bid = queue.pop(0)
            _, cached_lm = self.cache.load_stacks(bid)

            def _after(data, status: int, lm: str | None, err: str | None) -> None:
                if not err:
                    if status == 304:
                        cached_stacks, _ = self.cache.load_stacks(bid)
                        self._all_board_stacks[bid] = cached_stacks
                    elif isinstance(data, list):
                        self.cache.save_stacks(bid, data, lm)
                        self._all_board_stacks[bid] = data
                        self._emit("search-index-updated", {"board_id": bid})
                _next()

            self.api.fetch_stacks_async(
                account=account,
                password=password,
                board_id=bid,
                if_modified_since=cached_lm,
                callback=_after,
            )

        _next()

    def _on_stacks_fetched(
        self,
        board_id: int,
        stacks: list[dict[str, Any]] | None,
        status: int,
        last_modified: str | None,
        error: str | None,
    ) -> None:
        self._sync_in_flight = False

        if error:
            LOG.warning("Failed fetching stacks for board %s: %s", board_id, error)
            self._emit("sync-status", {"state": "offline_cache", "error": error})
            return

        if status == 304:
            resolved_stacks, _ = self.cache.load_stacks(board_id)
        else:
            resolved_stacks = stacks or []
            self.cache.save_stacks(board_id, resolved_stacks, last_modified)

        enriched = self._attach_wip_limits(resolved_stacks)
        self._all_board_stacks[board_id] = list(enriched)

        # Ignore stale responses if the user already switched to another board.
        if self._selected_board_id != board_id:
            self._emit("search-index-updated", {"board_id": board_id})
            return

        self._current_stacks = enriched
        self._emit("stacks-loaded", {"board_id": board_id, "stacks": self._current_stacks})
        self._emit("search-index-updated", {"board_id": board_id})
        self._emit("sync-status", {"state": "connected", "status_code": status})
        self.plugins.dispatch("on_sync_complete", board_id=board_id, stacks=self._current_stacks)

    def _apply_optimistic_move(
        self,
        board_id: int,
        source_stack_id: int,
        card_id: int,
        target_stack_id: int,
        target_order: int,
    ) -> None:
        """Update local stack state immediately so drag-and-drop feels instantaneous."""
        if self._selected_board_id != board_id:
            return
        moved_card: dict[str, Any] | None = None
        for stack in self._current_stacks:
            if int(stack.get("id", -1)) == source_stack_id:
                cards = sorted(list(stack.get("cards") or []), key=lambda c: int(c.get("order", 0)))
                for idx, card in enumerate(cards):
                    if int(card.get("id", -1)) == card_id:
                        moved_card = cards.pop(idx)
                        break
                for idx, card in enumerate(cards):
                    card["order"] = idx
                stack["cards"] = cards
                break

        if moved_card is None:
            return

        moved_card["stackId"] = target_stack_id
        moved_card["order"] = target_order
        for stack in self._current_stacks:
            if int(stack.get("id", -1)) == target_stack_id:
                cards = sorted(list(stack.get("cards") or []), key=lambda c: int(c.get("order", 0)))
                insert_idx = max(0, min(target_order, len(cards)))
                cards.insert(insert_idx, moved_card)
                for idx, card in enumerate(cards):
                    card["order"] = idx
                stack["cards"] = cards
                break

        self._all_board_stacks[board_id] = list(self._current_stacks)
        self.cache.save_stacks(board_id, self._current_stacks, None)
        self._emit("stacks-loaded", {"board_id": board_id, "stacks": self._current_stacks})

    def _find_card_snapshot(self, stack_id: int, card_id: int) -> dict[str, Any] | None:
        """Return a shallow copy of the card prior to optimistic stack relocation."""
        for stack in self._current_stacks:
            if int(stack.get("id", -1)) == stack_id:
                for card in stack.get("cards") or []:
                    if int(card.get("id", -1)) == card_id:
                        return dict(card)
        return None

    @staticmethod
    def _response_confirms_stack(data: Any, card_id: int, target_stack_id: int) -> bool:
        """Verify whether Deck API response confirms card_id now resides in target_stack_id."""
        if isinstance(data, dict):
            if int(data.get("id", -1)) == card_id:
                return int(data.get("stackId", -1)) == target_stack_id
            cards = data.get("cards")
            if isinstance(cards, list):
                return any(
                    int(c.get("id", -1)) == card_id and int(c.get("stackId", -1)) == target_stack_id
                    for c in cards
                    if isinstance(c, dict)
                )
        elif isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    continue
                if "cards" in item and isinstance(item["cards"], list):
                    for c in item["cards"]:
                        if (
                            isinstance(c, dict)
                            and int(c.get("id", -1)) == card_id
                            and int(c.get("stackId", item.get("id", -1))) == target_stack_id
                        ):
                            return True
                elif int(item.get("id", -1)) == card_id:
                    return int(item.get("stackId", -1)) == target_stack_id
        return False

    def get_clarify_card_ids(self) -> set[int]:
        """Return locally persisted card IDs placed in the WIP 'Zu klären' clarification zone."""
        return self.cache.get_clarify_card_ids()

    def move_card(
        self,
        board_id: int,
        source_stack_id: int,
        card_id: int,
        target_stack_id: int,
        target_order: int = 0,
        clarify: bool | None = None,
    ) -> None:
        """Move a card across stacks with Deck #6830 cross-version fallback pipeline.

        Some Nextcloud Deck releases ignore body ``stackId`` when URL ``{stackId}``
        equals ``source_stack_id`` and return HTTP 200 without relocating the card.
        This method verifies relocation and falls back cleanly to:
          1. PUT /boards/{board_id}/stacks/{source_stack_id}/cards/{card_id}/reorder
          2. PUT /boards/{board_id}/stacks/{target_stack_id}/cards/{card_id}/reorder
          3. PUT /boards/{board_id}/stacks/{source_stack_id}/cards/{card_id} (full card update)
        """
        if clarify is not None:
            self.cache.set_card_clarify(card_id, bool(clarify))
        elif source_stack_id != target_stack_id:
            self.cache.set_card_clarify(card_id, False)

        card_snapshot = self._find_card_snapshot(source_stack_id, card_id)
        self._apply_optimistic_move(board_id, source_stack_id, card_id, target_stack_id, target_order)
        self.plugins.dispatch(
            "on_card_moved",
            board_id=board_id,
            card_id=card_id,
            source_stack_id=source_stack_id,
            target_stack_id=target_stack_id,
        )

        account = self.goa.active_account
        if account is None:
            self.cache.enqueue_operation(
                "reorder",
                {
                    "board_id": board_id,
                    "source_stack_id": source_stack_id,
                    "card_id": card_id,
                    "target_stack_id": target_stack_id,
                    "target_order": target_order,
                },
            )
            return

        def _send(password: str | None, error: str | None) -> None:
            if error or not password:
                self._emit("api-error", error or "Missing GOA credentials")
                self.fetch_stacks_for_board(board_id, force_refresh=True)
                return

            def _after_update_fallback(_data, status: int, _lm, err: str | None) -> None:
                if err:
                    LOG.error("Card stack update fallback failed (HTTP %s): %s", status, err)
                    self._emit("api-error", f"Move card failed: {err}")
                self.fetch_stacks_for_board(board_id, force_refresh=True)

            def _try_update_fallback() -> None:
                snap = card_snapshot or {"id": card_id, "title": "", "type": "plain"}
                owner = snap.get("owner")
                if isinstance(owner, dict):
                    owner_id = owner.get("uid") or owner.get("primaryKey") or account.username
                else:
                    owner_id = owner or account.username

                payload: dict[str, Any] = {
                    "title": str(snap.get("title", "")),
                    "description": str(snap.get("description") or ""),
                    "type": snap.get("type") or "plain",
                    "owner": owner_id,
                    "order": int(target_order),
                    "stackId": int(target_stack_id),
                    "duedate": snap.get("duedate"),
                    "archived": bool(snap.get("archived", False)),
                }
                LOG.info(
                    "Falling back to PUT /cards/%s with stackId=%s",
                    card_id,
                    target_stack_id,
                )
                self.api.update_card_async(
                    account=account,
                    password=password,
                    board_id=board_id,
                    stack_id=source_stack_id,
                    card_id=card_id,
                    card_payload=payload,
                    callback=_after_update_fallback,
                )

            def _after_target_url_reorder(data, status: int, _lm, err: str | None) -> None:
                if not err and self._response_confirms_stack(data, card_id, target_stack_id):
                    self.fetch_stacks_for_board(board_id, force_refresh=True)
                    return
                LOG.warning(
                    "Target-stack reorder did not relocate card %s (status=%s, err=%s); using card PUT fallback",
                    card_id,
                    status,
                    err,
                )
                _try_update_fallback()

            def _after_source_url_reorder(data, status: int, _lm, err: str | None) -> None:
                if not err and self._response_confirms_stack(data, card_id, target_stack_id):
                    self.fetch_stacks_for_board(board_id, force_refresh=True)
                    return
                if source_stack_id != target_stack_id:
                    LOG.info(
                        "Source-stack reorder did not move card %s to stack %s (status=%s); retrying via target stack URL",
                        card_id,
                        target_stack_id,
                        status,
                    )
                    self.api.reorder_card_async(
                        account=account,
                        password=password,
                        board_id=board_id,
                        url_stack_id=target_stack_id,
                        card_id=card_id,
                        target_stack_id=target_stack_id,
                        target_order=target_order,
                        callback=_after_target_url_reorder,
                    )
                else:
                    if err:
                        self._emit("api-error", f"Reorder failed: {err}")
                    self.fetch_stacks_for_board(board_id, force_refresh=True)

            self.api.reorder_card_async(
                account=account,
                password=password,
                board_id=board_id,
                url_stack_id=source_stack_id,
                card_id=card_id,
                target_stack_id=target_stack_id,
                target_order=target_order,
                callback=_after_source_url_reorder,
            )

        self.goa.get_password_async(_send)

    def get_board_labels(self, board_id: int) -> list[dict[str, Any]]:
        """Return all Nextcloud Deck labels (tags) defined on the specified board."""
        sources = self._boards or self.cache.load_boards()
        for board in sources:
            if int(board.get("id", -1)) != int(board_id):
                continue
            raw_labels = board.get("labels") or []
            normalized: list[dict[str, Any]] = []
            for lbl in raw_labels:
                if not isinstance(lbl, dict) or "id" not in lbl:
                    continue
                color_hex = str(lbl.get("color") or "317CCC").strip().lstrip("#").upper()
                if len(color_hex) != 6:
                    color_hex = "317CCC"
                normalized.append(
                    {
                        "id": int(lbl["id"]),
                        "title": str(lbl.get("title") or "").strip(),
                        "color": color_hex,
                    }
                )
            return normalized
        return []

    def _store_board_label_locally(self, board_id: int, label_obj: dict[str, Any]) -> None:
        """Persist a newly created Nextcloud Deck board label in memory and SQLite WAL cache."""
        if not isinstance(label_obj, dict) or "id" not in label_obj:
            return
        lid = int(label_obj["id"])
        clean_label = {
            "id": lid,
            "title": str(label_obj.get("title") or "").strip(),
            "color": str(label_obj.get("color") or "317CCC").strip().lstrip("#").upper(),
            "boardId": int(board_id),
        }
        updated = False
        for board in self._boards:
            if int(board.get("id", -1)) == int(board_id):
                labels = list(board.get("labels") or [])
                if not any(isinstance(x, dict) and int(x.get("id", -1)) == lid for x in labels):
                    labels.append(clean_label)
                    board["labels"] = labels
                    updated = True
                break
        if updated:
            now_iso = datetime.now(timezone.utc).isoformat()
            self.cache.save_boards(self._boards, now_iso)
            self._emit("boards-loaded", list(self._boards))

    def _create_labels_sequence(
        self,
        account,
        password: str,
        board_id: int,
        new_labels: list[dict[str, Any]],
        on_done: Callable[[list[int], bool], None],
    ) -> None:
        """Create any newly defined custom tags on Nextcloud Deck via POST /boards/{id}/labels."""
        existing = self.get_board_labels(board_id)
        existing_by_title = {lbl["title"].lower(): int(lbl["id"]) for lbl in existing}
        queue = list(new_labels or [])
        selected_created_ids: list[int] = []
        created_any = False

        def _step() -> None:
            nonlocal created_any
            if not queue:
                on_done(selected_created_ids, created_any)
                return
            spec = queue.pop(0)
            title = str(spec.get("title") or "").strip()
            color = str(spec.get("color") or "317CCC").strip().lstrip("#").upper()
            selected = bool(spec.get("selected", True))
            if not title:
                _step()
                return
            existing_id = existing_by_title.get(title.lower())
            if existing_id is not None:
                if selected and existing_id not in selected_created_ids:
                    selected_created_ids.append(existing_id)
                _step()
                return

            def _after_label(data, status: int, _lm, err: str | None) -> None:
                nonlocal created_any
                if err:
                    LOG.error("Creating Deck label '%s' failed (HTTP %s): %s", title, status, err)
                    self._emit("api-error", f"Tag creation failed: {err}")
                elif isinstance(data, dict) and "id" in data:
                    lid = int(data["id"])
                    created_any = True
                    existing_by_title[title.lower()] = lid
                    self._store_board_label_locally(board_id, data)
                    if selected and lid not in selected_created_ids:
                        selected_created_ids.append(lid)
                _step()

            self.api.create_label_async(
                account=account,
                password=password,
                board_id=board_id,
                title=title,
                color=color,
                callback=_after_label,
            )

        _step()

    def _sync_card_labels_sequence(
        self,
        account,
        password: str,
        board_id: int,
        stack_id: int,
        card_id: int,
        to_assign: list[int],
        to_remove: list[int],
        on_done: Callable[[], None],
    ) -> None:
        """Sequentially apply assignLabel and removeLabel mutations on Nextcloud Deck."""
        ops: list[tuple[str, int]] = [("assign", int(lid)) for lid in to_assign] + [
            ("remove", int(lid)) for lid in to_remove
        ]

        def _next() -> None:
            if not ops:
                on_done()
                return
            action, lid = ops.pop(0)

            def _after(_data, status: int, _lm, err: str | None) -> None:
                if err:
                    LOG.warning(
                        "Card %s %s label %s failed (HTTP %s): %s",
                        card_id,
                        action,
                        lid,
                        status,
                        err,
                    )
                _next()

            if action == "assign":
                self.api.assign_label_async(
                    account=account,
                    password=password,
                    board_id=board_id,
                    stack_id=stack_id,
                    card_id=card_id,
                    label_id=lid,
                    callback=_after,
                )
            else:
                self.api.remove_label_async(
                    account=account,
                    password=password,
                    board_id=board_id,
                    stack_id=stack_id,
                    card_id=card_id,
                    label_id=lid,
                    callback=_after,
                )

        _next()

    def _refresh_board_metadata(self, account, password: str, board_id: int) -> None:
        """Fetch updated board details (including fresh Nextcloud Deck labels) into cache."""

        def _after_board(data, _status: int, _lm, err: str | None) -> None:
            if err or not isinstance(data, dict) or "id" not in data:
                return
            bid = int(data["id"])
            for idx, board in enumerate(self._boards):
                if int(board.get("id", -1)) == bid:
                    self._boards[idx] = data
                    break
            now_iso = datetime.now(timezone.utc).isoformat()
            self.cache.save_boards(self._boards, now_iso)
            self._emit("boards-loaded", list(self._boards))

        self.api.fetch_board_async(
            account=account,
            password=password,
            board_id=board_id,
            callback=_after_board,
        )

    def create_card(
        self,
        board_id: int,
        stack_id: int,
        title: str,
        description: str = "",
        duedate: str | None = None,
        startdate: str | None = None,
        label_ids: list[int] | None = None,
        new_labels: list[dict[str, Any]] | None = None,
    ) -> None:
        """Create a Deck card via POST /cards and sync selected/custom Nextcloud Deck tags."""
        account = self.goa.active_account
        if account is None:
            self.cache.enqueue_operation(
                "create_card",
                {
                    "board_id": board_id,
                    "stack_id": stack_id,
                    "title": title,
                    "description": description,
                    "duedate": duedate,
                    "startdate": startdate,
                    "label_ids": list(label_ids or []),
                    "new_labels": list(new_labels or []),
                },
            )
            return

        def _send(password: str | None, error: str | None) -> None:
            if error or not password:
                return

            def _after_labels_ready(created_label_ids: list[int], created_any: bool) -> None:
                all_label_ids: list[int] = []
                for lid in list(label_ids or []) + created_label_ids:
                    if int(lid) > 0 and int(lid) not in all_label_ids:
                        all_label_ids.append(int(lid))

                def _after_create(data, status: int, _lm, err: str | None) -> None:
                    if err:
                        LOG.error("Card creation failed (status=%s): %s", status, err)
                        self.fetch_stacks_for_board(board_id, force_refresh=True)
                        return
                    new_card_id = int(data["id"]) if isinstance(data, dict) and "id" in data else None
                    if new_card_id is not None and startdate:
                        self.cache.set_card_start_date(new_card_id, startdate)

                    def _finish() -> None:
                        if created_any:
                            self._refresh_board_metadata(account, password, board_id)
                        self.fetch_stacks_for_board(board_id, force_refresh=True)

                    if new_card_id is not None and all_label_ids:
                        self._sync_card_labels_sequence(
                            account=account,
                            password=password,
                            board_id=board_id,
                            stack_id=stack_id,
                            card_id=new_card_id,
                            to_assign=all_label_ids,
                            to_remove=[],
                            on_done=_finish,
                        )
                    else:
                        _finish()

                self.api.create_card_async(
                    account=account,
                    password=password,
                    board_id=board_id,
                    stack_id=stack_id,
                    title=title,
                    description=description,
                    duedate=duedate,
                    callback=_after_create,
                )

            if new_labels:
                self._create_labels_sequence(
                    account=account,
                    password=password,
                    board_id=board_id,
                    new_labels=new_labels,
                    on_done=_after_labels_ready,
                )
            else:
                _after_labels_ready([], False)

        self.goa.get_password_async(_send)

    def update_card(
        self,
        board_id: int,
        stack_id: int,
        card: dict[str, Any],
        title: str,
        description: str,
        duedate: str | None = None,
        startdate: str | None = None,
        update_dates: bool = False,
        label_ids: list[int] | None = None,
        new_labels: list[dict[str, Any]] | None = None,
        update_labels: bool = False,
    ) -> None:
        """Update an existing card via PUT /cards/{card_id}, syncing dates and Nextcloud Deck tags."""
        card_id = int(card["id"])
        if update_dates:
            self.cache.set_card_start_date(card_id, startdate)

        account = self.goa.active_account
        if account is None:
            return

        owner = card.get("owner")
        if isinstance(owner, dict):
            owner_id = owner.get("uid") or owner.get("primaryKey") or account.username
        else:
            owner_id = owner or account.username

        resolved_due = duedate if update_dates else card.get("duedate")
        payload: dict[str, Any] = {
            "title": title,
            "description": description,
            "type": card.get("type") or "plain",
            "owner": owner_id,
            "order": int(card.get("order", 0)),
            "duedate": resolved_due,
            "archived": bool(card.get("archived", False)),
        }

        def _send(password: str | None, error: str | None) -> None:
            if error or not password:
                return

            def _after_update(_data, status: int, _lm, err: str | None) -> None:
                if err:
                    LOG.error("Card update failed (status=%s): %s", status, err)
                    self.fetch_stacks_for_board(board_id, force_refresh=True)
                    return

                if not update_labels:
                    self.fetch_stacks_for_board(board_id, force_refresh=True)
                    return

                def _after_labels_ready(created_label_ids: list[int], created_any: bool) -> None:
                    desired_ids: list[int] = []
                    for lid in list(label_ids or []) + created_label_ids:
                        if int(lid) > 0 and int(lid) not in desired_ids:
                            desired_ids.append(int(lid))

                    existing_ids = {
                        int(lbl["id"])
                        for lbl in (card.get("labels") or [])
                        if isinstance(lbl, dict) and "id" in lbl
                    }
                    to_assign = [lid for lid in desired_ids if lid not in existing_ids]
                    to_remove = [lid for lid in existing_ids if lid not in set(desired_ids)]

                    def _finish() -> None:
                        if created_any:
                            self._refresh_board_metadata(account, password, board_id)
                        self.fetch_stacks_for_board(board_id, force_refresh=True)

                    if to_assign or to_remove:
                        self._sync_card_labels_sequence(
                            account=account,
                            password=password,
                            board_id=board_id,
                            stack_id=stack_id,
                            card_id=card_id,
                            to_assign=to_assign,
                            to_remove=to_remove,
                            on_done=_finish,
                        )
                    else:
                        _finish()

                if new_labels:
                    self._create_labels_sequence(
                        account=account,
                        password=password,
                        board_id=board_id,
                        new_labels=new_labels,
                        on_done=_after_labels_ready,
                    )
                else:
                    _after_labels_ready([], False)

            self.api.update_card_async(
                account=account,
                password=password,
                board_id=board_id,
                stack_id=stack_id,
                card_id=card_id,
                card_payload=payload,
                callback=_after_update,
            )

        self.goa.get_password_async(_send)

    def create_board(self, title: str, color: str) -> None:
        """Create a Deck board via POST /boards or queue offline."""
        account = self.goa.active_account
        if account is None:
            self.cache.enqueue_operation("create_board", {"title": title, "color": color})
            return

        def _after(data, _status: int, _lm, err: str | None) -> None:
            if not err and isinstance(data, dict) and "id" in data:
                self._selected_board_id = int(data["id"])
            self.sync_now(force_refresh=True)

        def _send(password: str | None, error: str | None) -> None:
            if error or not password:
                return
            self.api.create_board_async(
                account=account,
                password=password,
                title=title,
                color=color,
                callback=_after,
            )

        self.goa.get_password_async(_send)

    def update_board(self, board_id: int, title: str, color: str, archived: bool) -> None:
        """Update board metadata or archive state via PUT /boards/{board_id}."""
        account = self.goa.active_account
        if account is None:
            self.cache.enqueue_operation(
                "update_board",
                {"board_id": board_id, "title": title, "color": color, "archived": archived},
            )
            return

        def _send(password: str | None, error: str | None) -> None:
            if error or not password:
                return
            self.api.update_board_async(
                account=account,
                password=password,
                board_id=board_id,
                title=title,
                color=color,
                archived=archived,
                callback=lambda *_: self.sync_now(force_refresh=True),
            )

        self.goa.get_password_async(_send)

    def delete_board(self, board_id: int) -> None:
        """Soft-delete a board; can be reversed via undo_delete_board."""
        account = self.goa.active_account
        if account is None:
            return

        def _send(password: str | None, error: str | None) -> None:
            if error or not password:
                return
            self.api.delete_board_async(
                account=account,
                password=password,
                board_id=board_id,
                callback=lambda *_: self.sync_now(force_refresh=True),
            )

        self.goa.get_password_async(_send)

    def undo_delete_board(self, board_id: int) -> None:
        """Restore a soft-deleted board via POST /boards/{board_id}/undo_delete."""
        account = self.goa.active_account
        if account is None:
            return

        def _after(*_args) -> None:
            self._selected_board_id = board_id
            self.sync_now(force_refresh=True)

        def _send(password: str | None, error: str | None) -> None:
            if error or not password:
                return
            self.api.undo_delete_board_async(
                account=account,
                password=password,
                board_id=board_id,
                callback=_after,
            )

        self.goa.get_password_async(_send)

    def create_stack(
        self,
        board_id: int,
        title: str,
        order: int,
        wip_limit: int = 0,
    ) -> None:
        """Append a stack to a board via POST /boards/{board_id}/stacks and persist its WIP limit."""
        account = self.goa.active_account
        if account is None:
            self.cache.enqueue_operation(
                "create_stack",
                {"board_id": board_id, "title": title, "order": order, "wip_limit": wip_limit},
            )
            return

        def _after_create(data, _status: int, _lm, err: str | None) -> None:
            if not err and isinstance(data, dict) and "id" in data and wip_limit > 0:
                self.cache.set_stack_wip_limit(int(data["id"]), int(wip_limit))
            self.fetch_stacks_for_board(board_id, force_refresh=True)

        def _send(password: str | None, error: str | None) -> None:
            if error or not password:
                return
            self.api.create_stack_async(
                account=account,
                password=password,
                board_id=board_id,
                title=title,
                order=order,
                callback=_after_create,
            )

        self.goa.get_password_async(_send)

    def update_stack(
        self,
        board_id: int,
        stack_id: int,
        title: str,
        order: int,
        wip_limit: int | None = None,
    ) -> None:
        """Update stack title, order, and optional per-stack WIP limit."""
        if wip_limit is not None:
            self.cache.set_stack_wip_limit(stack_id, wip_limit)
            for stack in self._current_stacks:
                if int(stack.get("id", -1)) == stack_id:
                    stack["title"] = title
                    stack["wipLimit"] = max(0, int(wip_limit))
            self._emit("stacks-loaded", {"board_id": board_id, "stacks": self._current_stacks})

        account = self.goa.active_account
        if account is None:
            return

        def _send(password: str | None, error: str | None) -> None:
            if error or not password:
                return
            self.api.update_stack_async(
                account=account,
                password=password,
                board_id=board_id,
                stack_id=stack_id,
                title=title,
                order=order,
                callback=lambda *_: self.fetch_stacks_for_board(board_id, force_refresh=True),
            )

        self.goa.get_password_async(_send)

    def reorder_stacks(self, board_id: int, ordered_stack_ids: list[int]) -> None:
        """Reorder columns optimistically and persist sequential order indices to Deck.

        Persists PUT /boards/{board_id}/stacks/{stack_id} sequentially so parallel
        requests never race on the Nextcloud Deck backend.
        """
        if self._selected_board_id != board_id or not ordered_stack_ids:
            return

        stack_map = {int(s["id"]): dict(s) for s in self._current_stacks if "id" in s}
        reordered: list[dict[str, Any]] = []
        updates: list[tuple[int, str, int]] = []

        for new_order, sid in enumerate(ordered_stack_ids):
            if sid not in stack_map:
                continue
            stack_copy = stack_map.pop(sid)
            old_order = int(stack_copy.get("order", -1))
            stack_copy["order"] = new_order
            reordered.append(stack_copy)
            if old_order != new_order:
                updates.append((sid, str(stack_copy.get("title", "")), new_order))

        # Keep any remaining stacks appended cleanly at the end.
        for remaining in stack_map.values():
            new_order = len(reordered)
            remaining["order"] = new_order
            reordered.append(remaining)
            updates.append((int(remaining["id"]), str(remaining.get("title", "")), new_order))

        self._current_stacks = reordered
        self._all_board_stacks[board_id] = list(self._current_stacks)
        self.cache.save_stacks(board_id, self._current_stacks, None)
        self._emit("stacks-loaded", {"board_id": board_id, "stacks": self._current_stacks})

        account = self.goa.active_account
        if account is None or not updates:
            return

        def _send(password: str | None, error: str | None) -> None:
            if error or not password:
                self._emit("api-error", error or "Missing GOA credentials")
                self.fetch_stacks_for_board(board_id, force_refresh=True)
                return

            def _step(index: int) -> None:
                if index >= len(updates):
                    self.fetch_stacks_for_board(board_id, force_refresh=True)
                    return
                sid, title, new_order = updates[index]

                def _after_put(_data, status: int, _lm, err: str | None) -> None:
                    if err:
                        LOG.error("Failed reordering stack %s (HTTP %s): %s", sid, status, err)
                        self._emit("api-error", f"Reorder stack failed: {err}")
                        self.fetch_stacks_for_board(board_id, force_refresh=True)
                        return
                    _step(index + 1)

                self.api.update_stack_async(
                    account=account,
                    password=password,
                    board_id=board_id,
                    stack_id=sid,
                    title=title,
                    order=new_order,
                    callback=_after_put,
                )

            _step(0)

        self.goa.get_password_async(_send)

    def get_grouped_stack_ids(self, board_id: int) -> list[int]:
        """Return persisted grouped (parked) stack IDs for the given board."""
        return self.cache.get_grouped_stack_ids(board_id)

    def park_stack_in_group(
        self,
        board_id: int,
        stack_id: int,
        insert_slot: int | None = None,
    ) -> None:
        """Move or reorder a column at an exact horizontal slot inside the right Kanban grouping panel."""
        sid = int(stack_id)
        grouped = self.cache.get_grouped_stack_ids(board_id)
        if sid in grouped:
            if insert_slot is None:
                return
            src_idx = grouped.index(sid)
            remaining = [gid for gid in grouped if gid != sid]
            target_idx = int(insert_slot) - (1 if src_idx < int(insert_slot) else 0)
            target_idx = max(0, min(len(remaining), target_idx))
            if target_idx == src_idx:
                return
            remaining.insert(target_idx, sid)
            grouped = remaining
        else:
            if insert_slot is None:
                grouped.append(sid)
            else:
                slot = max(0, min(len(grouped), int(insert_slot)))
                grouped.insert(slot, sid)
        self.cache.set_grouped_stack_ids(board_id, grouped)
        if self._selected_board_id == board_id:
            self._emit("stacks-loaded", {"board_id": board_id, "stacks": self._current_stacks})

    def unpark_stack_from_group(
        self,
        board_id: int,
        stack_id: int,
        insert_slot: int | None = None,
    ) -> None:
        """Restore a parked column back into the main Kanban area, optionally at an exact slot."""
        sid = int(stack_id)
        grouped = self.cache.get_grouped_stack_ids(board_id)
        if sid not in grouped:
            return
        remaining_grouped = [gid for gid in grouped if gid != sid]
        self.cache.set_grouped_stack_ids(board_id, remaining_grouped)

        if self._selected_board_id != board_id:
            return

        if insert_slot is not None:
            ordered_all = sorted(self._current_stacks, key=lambda s: int(s.get("order", 0)))
            grouped_set = set(remaining_grouped)
            main_ids = [
                int(s["id"])
                for s in ordered_all
                if int(s["id"]) != sid and int(s["id"]) not in grouped_set
            ]
            slot = max(0, min(len(main_ids), int(insert_slot)))
            main_ids.insert(slot, sid)
            full_order = main_ids + [gid for gid in remaining_grouped if gid not in main_ids]
            self.reorder_stacks(board_id, full_order)
            return

        self._emit("stacks-loaded", {"board_id": board_id, "stacks": self._current_stacks})

    def fetch_board_stacks_async(
        self,
        board_id: int,
        callback: Callable[[list[dict[str, Any]], str | None], None],
    ) -> None:
        """Fetch stacks for any board (used when choosing a destination stack for cross-board moves)."""
        account = self.goa.active_account
        if account is None:
            cached, _ = self.cache.load_stacks(board_id)
            callback(cached, None)
            return

        def _on_secret(password: str | None, error: str | None) -> None:
            if error or not password:
                cached, _ = self.cache.load_stacks(board_id)
                callback(cached, error)
                return

            def _on_done(data, _status: int, lm: str | None, err: str | None) -> None:
                if err:
                    cached, _ = self.cache.load_stacks(board_id)
                    callback(cached, err)
                    return
                stacks_list = data if isinstance(data, list) else []
                self._all_board_stacks[board_id] = list(stacks_list)
                self.cache.save_stacks(board_id, stacks_list, lm)
                callback(stacks_list, None)

            self.api.fetch_stacks_async(
                account=account,
                password=password,
                board_id=board_id,
                if_modified_since=None,
                callback=_on_done,
            )

        self.goa.get_password_async(_on_secret)

    def move_card_to_board(
        self,
        source_board_id: int,
        source_stack_id: int,
        card_id: int,
        target_board_id: int,
        target_stack_id: int | None = None,
    ) -> None:
        """Safely migrate a card to another Nextcloud Deck board (POST target, then DELETE source).

        Nextcloud Deck REST v1.0/v1.1 scopes /reorder strictly to a single board, so
        cross-board relocation creates the card on the target board first and only
        deletes the source card after HTTP 2xx confirmation to prevent data loss.
        """
        if source_board_id == target_board_id:
            if target_stack_id is not None and target_stack_id != source_stack_id:
                self.move_card(source_board_id, source_stack_id, card_id, target_stack_id, 0)
            return

        card_snapshot = self._find_card_snapshot(source_stack_id, card_id)
        if card_snapshot is None:
            return

        account = self.goa.active_account
        if account is None:
            self._emit("api-error", "Cannot move card across boards while offline.")
            return

        def _send(password: str | None, error: str | None) -> None:
            if error or not password:
                self._emit("api-error", error or "Missing GOA credentials")
                return

            def _create_then_delete(resolved_target_stack_id: int) -> None:
                def _after_delete(_d, status: int, _lm, err: str | None) -> None:
                    if err:
                        LOG.warning(
                            "Created card on board %s, but deleting source card %s failed (HTTP %s): %s",
                            target_board_id,
                            card_id,
                            status,
                            err,
                        )
                        self._emit("api-error", f"Source card cleanup failed: {err}")
                    self.fetch_stacks_for_board(source_board_id, force_refresh=True)
                    # Refresh target board cache silently in background.
                    self.api.fetch_stacks_async(
                        account=account,
                        password=password,
                        board_id=target_board_id,
                        if_modified_since=None,
                        callback=lambda d, _s, lm, e: (
                            self.cache.save_stacks(target_board_id, d, lm)
                            if not e and isinstance(d, list)
                            else None
                        ),
                    )

                def _after_create(created_data, status: int, _lm, err: str | None) -> None:
                    if err:
                        LOG.error(
                            "Cross-board card creation on board %s failed (HTTP %s): %s",
                            target_board_id,
                            status,
                            err,
                        )
                        self._emit("api-error", f"Move to board failed: {err}")
                        self.fetch_stacks_for_board(source_board_id, force_refresh=True)
                        return
                    if (
                        isinstance(created_data, dict)
                        and "id" in created_data
                        and card_snapshot.get("startdate")
                    ):
                        self.cache.set_card_start_date(
                            int(created_data["id"]),
                            str(card_snapshot.get("startdate")),
                        )
                    self.api.delete_card_async(
                        account=account,
                        password=password,
                        board_id=source_board_id,
                        stack_id=source_stack_id,
                        card_id=card_id,
                        callback=_after_delete,
                    )

                self.api.create_card_async(
                    account=account,
                    password=password,
                    board_id=target_board_id,
                    stack_id=resolved_target_stack_id,
                    title=str(card_snapshot.get("title", "")),
                    description=str(card_snapshot.get("description") or ""),
                    duedate=card_snapshot.get("duedate"),
                    callback=_after_create,
                )

            if target_stack_id is not None:
                _create_then_delete(int(target_stack_id))
                return

            # Resolve the first stack of the destination board when dropped directly on a board row.
            def _on_target_stacks(data, status: int, lm: str | None, err: str | None) -> None:
                if err or not isinstance(data, list) or not data:
                    msg = err or "Target board has no stacks"
                    LOG.warning("Cannot drop card onto board %s: %s (HTTP %s)", target_board_id, msg, status)
                    self._emit("api-error", msg)
                    return
                self.cache.save_stacks(target_board_id, data, lm)
                ordered = sorted(data, key=lambda s: int(s.get("order", 0)))
                _create_then_delete(int(ordered[0]["id"]))

            self.api.fetch_stacks_async(
                account=account,
                password=password,
                board_id=target_board_id,
                if_modified_since=None,
                callback=_on_target_stacks,
            )

        self.goa.get_password_async(_send)

    def delete_stack(self, board_id: int, stack_id: int) -> None:
        """Delete a stack via DELETE /boards/{board_id}/stacks/{stack_id}."""
        account = self.goa.active_account
        if account is None:
            return

        def _send(password: str | None, error: str | None) -> None:
            if error or not password:
                return
            self.api.delete_stack_async(
                account=account,
                password=password,
                board_id=board_id,
                stack_id=stack_id,
                callback=lambda *_: self.fetch_stacks_for_board(board_id, force_refresh=True),
            )

        self.goa.get_password_async(_send)

    def stop(self) -> None:
        """Remove active GLib timer sources and abort pending requests."""
        if self._timer_id:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0
        self.api.cancel_all()
