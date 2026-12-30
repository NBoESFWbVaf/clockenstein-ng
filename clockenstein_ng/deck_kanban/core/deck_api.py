"""Non-blocking Nextcloud Deck REST API client built on GLib/GIO and Libsoup 3.0.

All network I/O runs asynchronously inside the default ``GLib.MainContext`` using
``Gio.AsyncResult`` callbacks, eliminating Python thread overhead and keeping
the GTK3 interface responsive at 60 FPS.
"""

from __future__ import annotations

import base64
import json
import logging
from typing import Any, Callable

import gi
from urllib.parse import urlsplit

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib

try:
    gi.require_version("Soup", "3.0")
    from gi.repository import Soup
    SOUP_AVAILABLE = True
except (ImportError, ValueError):
    Soup = None  # type: ignore[assignment]
    SOUP_AVAILABLE = False

from clockenstein_ng.deck_kanban import APP_VERSION
from clockenstein_ng.deck_kanban.core.goa_client import NextcloudAccount

LOG = logging.getLogger("deck_kanban.api")

JsonCallback = Callable[[Any | None, int, str | None, str | None], None]


class DeckApiClient:
    """Async HTTP/2 REST client for Nextcloud Deck (/index.php/apps/deck/api/v1.0)."""

    API_PREFIX = "/index.php/apps/deck/api/v1.0"

    def __init__(self, timeout_seconds: int = 15) -> None:
        self._session: Any = None
        if SOUP_AVAILABLE and Soup is not None:
            self._session = Soup.Session()
            self._session.set_timeout(timeout_seconds)
            self._session.set_user_agent(f"ClockensteinDeckKanban/{APP_VERSION} (Linux; GLib/GIO)")
        self._cancellable = Gio.Cancellable()

    @property
    def is_available(self) -> bool:
        """Return True if the Libsoup 3.0 GI typelib is installed."""
        return SOUP_AVAILABLE and self._session is not None

    def _build_message(
        self,
        method: str,
        account: NextcloudAccount,
        password: str,
        endpoint: str,
        payload: dict[str, Any] | None = None,
        if_modified_since: str | None = None,
    ) -> Any:
        """Construct an authenticated OCS-compliant Soup.Message."""
        if not SOUP_AVAILABLE or Soup is None:
            return None
        url = f"{account.base_url}{self.API_PREFIX}{endpoint}"
        parsed = urlsplit(url)
        if parsed.scheme not in ("https", "http") or not parsed.hostname:
            raise ValueError(f"Unsupported Nextcloud URL scheme: {parsed.scheme!r}")
        msg = Soup.Message.new(method, url)
        headers = msg.get_request_headers()

        # Required by Nextcloud OCS/Deck endpoints to avoid CSRF rejection.
        headers.append("OCS-APIRequest", "true")
        headers.append("Accept", "application/json")

        token = base64.b64encode(f"{account.username}:{password}".encode("utf-8")).decode("ascii")
        headers.append("Authorization", f"Basic {token}")

        if if_modified_since:
            headers.append("If-Modified-Since", if_modified_since)

        if payload is not None:
            raw_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            msg.set_request_body_from_bytes("application/json", GLib.Bytes.new(raw_bytes))

        return msg

    def _send_json_async(
        self,
        msg: Any,
        callback: JsonCallback,
    ) -> None:
        """Execute a Soup.Message asynchronously via GIO and parse JSON responses."""
        if self._session is None or msg is None:
            GLib.idle_add(
                callback,
                None,
                0,
                None,
                "Libsoup 3.0 (gir1.2-soup-3.0) ist nicht installiert.",
            )
            return
        self._session.send_and_read_async(
            msg,
            GLib.PRIORITY_DEFAULT,
            self._cancellable,
            self._on_response_bytes,
            (msg, callback),
        )

    @staticmethod
    def _on_response_bytes(
        session: Soup.Session,
        result: Gio.AsyncResult,
        user_data: tuple[Soup.Message, JsonCallback],
    ) -> None:
        msg, callback = user_data
        try:
            glib_bytes = session.send_and_read_finish(result)
        except GLib.Error as exc:
            LOG.warning("GIO network error: %s", exc.message)
            callback(None, 0, None, exc.message)
            return

        status = msg.get_status()
        resp_headers = msg.get_response_headers()
        last_modified = resp_headers.get_one("Last-Modified")

        # HTTP 304 Not Modified allows skipping JSON decoding completely.
        if status == Soup.Status.NOT_MODIFIED:
            callback(None, int(status), last_modified, None)
            return

        if status < 200 or status >= 300:
            callback(None, int(status), last_modified, f"HTTP {status}: {msg.get_reason_phrase()}")
            return

        raw = glib_bytes.get_data() if glib_bytes is not None else b""
        if not raw:
            callback(None, int(status), last_modified, None)
            return

        try:
            decoded = json.loads(raw.decode("utf-8"))
            callback(decoded, int(status), last_modified, None)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            callback(None, int(status), last_modified, f"Invalid JSON payload: {exc}")

    def fetch_boards_async(
        self,
        account: NextcloudAccount,
        password: str,
        callback: JsonCallback,
        if_modified_since: str | None = None,
    ) -> None:
        """GET /boards?details=true with optional If-Modified-Since delta check."""
        msg = self._build_message(
            "GET",
            account,
            password,
            "/boards?details=true",
            if_modified_since=if_modified_since,
        )
        self._send_json_async(msg, callback)

    def fetch_stacks_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        callback: JsonCallback,
        if_modified_since: str | None = None,
    ) -> None:
        """GET /boards/{board_id}/stacks including nested Deck cards."""
        msg = self._build_message(
            "GET",
            account,
            password,
            f"/boards/{board_id}/stacks",
            if_modified_since=if_modified_since,
        )
        self._send_json_async(msg, callback)

    def create_card_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        stack_id: int,
        title: str,
        description: str,
        duedate: str | None,
        callback: JsonCallback,
    ) -> None:
        """POST /boards/{board_id}/stacks/{stack_id}/cards to create a Deck card."""
        payload: dict[str, Any] = {
            "title": title,
            "type": "plain",
            "order": 999,
            "description": description,
        }
        if duedate:
            payload["duedate"] = duedate

        msg = self._build_message(
            "POST",
            account,
            password,
            f"/boards/{board_id}/stacks/{stack_id}/cards",
            payload=payload,
        )
        self._send_json_async(msg, callback)

    def update_card_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        stack_id: int,
        card_id: int,
        card_payload: dict[str, Any],
        callback: JsonCallback,
    ) -> None:
        """PUT /boards/{board_id}/stacks/{stack_id}/cards/{card_id} to update a card."""
        msg = self._build_message(
            "PUT",
            account,
            password,
            f"/boards/{board_id}/stacks/{stack_id}/cards/{card_id}",
            payload=card_payload,
        )
        self._send_json_async(msg, callback)

    def delete_card_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        stack_id: int,
        card_id: int,
        callback: JsonCallback,
    ) -> None:
        """DELETE /boards/{board_id}/stacks/{stack_id}/cards/{card_id} to remove a card."""
        msg = self._build_message(
            "DELETE",
            account,
            password,
            f"/boards/{board_id}/stacks/{stack_id}/cards/{card_id}",
        )
        self._send_json_async(msg, callback)

    def reorder_card_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        url_stack_id: int,
        card_id: int,
        target_stack_id: int,
        target_order: int,
        callback: JsonCallback,
    ) -> None:
        """PUT /boards/{board_id}/stacks/{url_stack_id}/cards/{card_id}/reorder."""
        msg = self._build_message(
            "PUT",
            account,
            password,
            f"/boards/{board_id}/stacks/{url_stack_id}/cards/{card_id}/reorder",
            payload={"order": int(target_order), "stackId": int(target_stack_id)},
        )
        self._send_json_async(msg, callback)

    def create_board_async(
        self,
        account: NextcloudAccount,
        password: str,
        title: str,
        color: str,
        callback: JsonCallback,
    ) -> None:
        """POST /boards to create a new Nextcloud Deck board (color without leading #)."""
        msg = self._build_message(
            "POST",
            account,
            password,
            "/boards",
            payload={"title": title, "color": color.lstrip("#")},
        )
        self._send_json_async(msg, callback)

    def update_board_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        title: str,
        color: str,
        archived: bool,
        callback: JsonCallback,
    ) -> None:
        """PUT /boards/{board_id} to rename, recolor, or archive/unarchive a board."""
        msg = self._build_message(
            "PUT",
            account,
            password,
            f"/boards/{board_id}",
            payload={"title": title, "color": color.lstrip("#"), "archived": archived},
        )
        self._send_json_async(msg, callback)

    def delete_board_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        callback: JsonCallback,
    ) -> None:
        """DELETE /boards/{board_id} to soft-delete a board."""
        msg = self._build_message("DELETE", account, password, f"/boards/{board_id}")
        self._send_json_async(msg, callback)

    def undo_delete_board_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        callback: JsonCallback,
    ) -> None:
        """POST /boards/{board_id}/undo_delete to restore a recently deleted board."""
        msg = self._build_message("POST", account, password, f"/boards/{board_id}/undo_delete")
        self._send_json_async(msg, callback)

    def create_stack_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        title: str,
        order: int,
        callback: JsonCallback,
    ) -> None:
        """POST /boards/{board_id}/stacks to append a new Kanban column."""
        msg = self._build_message(
            "POST",
            account,
            password,
            f"/boards/{board_id}/stacks",
            payload={"title": title, "order": order},
        )
        self._send_json_async(msg, callback)

    def update_stack_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        stack_id: int,
        title: str,
        order: int,
        callback: JsonCallback,
    ) -> None:
        """PUT /boards/{board_id}/stacks/{stack_id} to rename or reorder a column."""
        msg = self._build_message(
            "PUT",
            account,
            password,
            f"/boards/{board_id}/stacks/{stack_id}",
            payload={"title": title, "order": order},
        )
        self._send_json_async(msg, callback)

    def delete_stack_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        stack_id: int,
        callback: JsonCallback,
    ) -> None:
        """DELETE /boards/{board_id}/stacks/{stack_id} to remove a column."""
        msg = self._build_message(
            "DELETE",
            account,
            password,
            f"/boards/{board_id}/stacks/{stack_id}",
        )
        self._send_json_async(msg, callback)

    def fetch_board_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        callback: JsonCallback,
    ) -> None:
        """GET /boards/{board_id} to retrieve board details including Nextcloud Deck labels."""
        msg = self._build_message("GET", account, password, f"/boards/{board_id}")
        self._send_json_async(msg, callback)

    def create_label_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        title: str,
        color: str,
        callback: JsonCallback,
    ) -> None:
        """POST /boards/{board_id}/labels to create a synchronized Nextcloud Deck board tag."""
        msg = self._build_message(
            "POST",
            account,
            password,
            f"/boards/{board_id}/labels",
            payload={"title": title, "color": color.lstrip("#").upper()},
        )
        self._send_json_async(msg, callback)

    def update_label_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        label_id: int,
        title: str,
        color: str,
        callback: JsonCallback,
    ) -> None:
        """PUT /boards/{board_id}/labels/{label_id} to rename or recolor a board tag."""
        msg = self._build_message(
            "PUT",
            account,
            password,
            f"/boards/{board_id}/labels/{label_id}",
            payload={"title": title, "color": color.lstrip("#").upper()},
        )
        self._send_json_async(msg, callback)

    def delete_label_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        label_id: int,
        callback: JsonCallback,
    ) -> None:
        """DELETE /boards/{board_id}/labels/{label_id} to delete a board tag."""
        msg = self._build_message(
            "DELETE",
            account,
            password,
            f"/boards/{board_id}/labels/{label_id}",
        )
        self._send_json_async(msg, callback)

    def assign_label_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        stack_id: int,
        card_id: int,
        label_id: int,
        callback: JsonCallback,
    ) -> None:
        """PUT /boards/{board_id}/stacks/{stack_id}/cards/{card_id}/assignLabel."""
        msg = self._build_message(
            "PUT",
            account,
            password,
            f"/boards/{board_id}/stacks/{stack_id}/cards/{card_id}/assignLabel",
            payload={"labelId": int(label_id)},
        )
        self._send_json_async(msg, callback)

    def remove_label_async(
        self,
        account: NextcloudAccount,
        password: str,
        board_id: int,
        stack_id: int,
        card_id: int,
        label_id: int,
        callback: JsonCallback,
    ) -> None:
        """PUT /boards/{board_id}/stacks/{stack_id}/cards/{card_id}/removeLabel."""
        msg = self._build_message(
            "PUT",
            account,
            password,
            f"/boards/{board_id}/stacks/{stack_id}/cards/{card_id}/removeLabel",
            payload={"labelId": int(label_id)},
        )
        self._send_json_async(msg, callback)

    def cancel_all(self) -> None:
        """Abort all in-flight Soup/GIO transfers."""
        self._cancellable.cancel()
        self._cancellable = Gio.Cancellable()
