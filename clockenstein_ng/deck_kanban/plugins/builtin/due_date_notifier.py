"""Built-in plugin dispatching native desktop alerts via Gio.Notification."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib

from clockenstein_ng.deck_kanban.plugins.base import DeckPlugin, PluginMetadata


class DueDateNotifierPlugin(DeckPlugin):
    """Notifies the user when synced Deck cards are due within 24 hours."""

    metadata = PluginMetadata(
        plugin_id="due_date_notifier",
        name="Due Date Notifier",
        version="1.0.1",
        author="Deck Kanban Core",
        hooks=("on_sync_complete",),
    )

    def __init__(self, app: Any, window_hours: int = 24) -> None:
        super().__init__(app)
        self._window = timedelta(hours=window_hours)
        self._notified_card_ids: set[int] = set()

    def on_sync_complete(self, board_id: int, stacks: list[dict[str, Any]]) -> None:
        now = datetime.now(timezone.utc)
        for stack in stacks:
            for card in stack.get("cards", []):
                if card.get("archived") or card.get("done"):
                    continue
                due_raw = card.get("duedate")
                card_id = int(card.get("id", 0))
                if not due_raw or card_id in self._notified_card_ids:
                    continue
                due_dt = self._parse_iso(str(due_raw))
                if due_dt is None:
                    continue
                if due_dt <= now + self._window:
                    self._dispatch_notification(card_id, str(card.get("title", "")), str(due_raw))
                    self._notified_card_ids.add(card_id)

    def _dispatch_notification(self, card_id: int, title: str, due_text: str) -> None:
        notif = Gio.Notification.new("Nextcloud Deck")
        notif.set_body(f"{title} ({due_text})")
        notif.set_priority(Gio.NotificationPriority.NORMAL)
        notif_id = f"deck-due-{card_id}"

        target = self.app if hasattr(self.app, "send_notification") else Gio.Application.get_default()
        if target is None:
            return

        def _send() -> bool:
            try:
                target.send_notification(notif_id, notif)
            except Exception:  # noqa: BLE001
                pass
            return False

        GLib.idle_add(_send)

    @staticmethod
    def _parse_iso(value: str) -> datetime | None:
        try:
            normalized = value.replace("Z", "+00:00")
            parsed = datetime.fromisoformat(normalized)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def create_plugin(app: Any) -> DeckPlugin:
    return DueDateNotifierPlugin(app)
