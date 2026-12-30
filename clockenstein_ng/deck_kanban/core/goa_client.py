"""GNOME Online Accounts (GOA) integration for Nextcloud authentication.

Uses GObject Introspection (``Goa 1.0``) over GLib/GIO asynchronous calls so
credentials remain strictly inside the system keyring managed by GOA.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlsplit

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

try:
    gi.require_version("Goa", "1.0")
    from gi.repository import Goa
    GOA_AVAILABLE = True
except (ImportError, ValueError):
    Goa = None  # type: ignore[assignment]
    GOA_AVAILABLE = False

LOG = logging.getLogger("deck_kanban.goa")

NEXTCLOUD_PROVIDERS = frozenset({"owncloud", "nextcloud"})


@dataclass(frozen=True, slots=True)
class NextcloudAccount:
    """Resolved Nextcloud endpoint and account metadata from GOA."""

    goa_id: str
    identity: str
    base_url: str
    username: str
    provider_type: str


class GoaNextcloudClient:
    """Async wrapper around ``Goa.Client`` with live account change signals."""

    def __init__(self) -> None:
        self._client: Any = None
        self._cancellable = Gio.Cancellable()
        self._active_object: Any = None
        self._active_account: NextcloudAccount | None = None
        self._listeners: list[Callable[[NextcloudAccount | None], None]] = []

    @property
    def is_available(self) -> bool:
        """Return True if the Goa 1.0 GI typelib is installed."""
        return GOA_AVAILABLE

    @property
    def active_account(self) -> NextcloudAccount | None:
        """Return the currently bound Nextcloud GOA account, if available."""
        return self._active_account

    def subscribe(self, callback: Callable[[NextcloudAccount | None], None]) -> None:
        """Register a callback invoked when GOA Nextcloud accounts change."""
        self._listeners.append(callback)

    def discover_async(
        self,
        callback: Callable[[NextcloudAccount | None, str | None], None],
    ) -> None:
        """Connect to the GOA daemon asynchronously without blocking GTK."""
        if not GOA_AVAILABLE or Goa is None:
            GLib.idle_add(
                callback,
                None,
                "GNOME Online Accounts (gir1.2-goa-1.0) ist nicht installiert.",
            )
            return
        Goa.Client.new(self._cancellable, self._on_client_ready, callback)

    def _on_client_ready(
        self,
        _source: Goa.Client | None,
        result: Gio.AsyncResult,
        callback: Callable[[NextcloudAccount | None, str | None], None],
    ) -> None:
        try:
            self._client = Goa.Client.new_finish(result)
        except GLib.Error as exc:
            LOG.error("Failed to initialize Goa.Client: %s", exc.message)
            callback(None, exc.message)
            return

        # Monitor GOA signals for dynamic account additions or removals.
        self._client.connect("account-added", self._on_accounts_changed)
        self._client.connect("account-removed", self._on_accounts_changed)
        self._client.connect("account-changed", self._on_accounts_changed)

        account = self._select_nextcloud_account()
        if account is None:
            callback(None, "No Nextcloud/ownCloud account configured in GNOME Online Accounts.")
        else:
            callback(account, None)

    def _on_accounts_changed(self, *_args) -> None:
        """Re-evaluate active Nextcloud account when system settings change."""
        account = self._select_nextcloud_account()
        for listener in self._listeners:
            listener(account)

    def _select_nextcloud_account(self) -> NextcloudAccount | None:
        """Scan GOA objects for the first enabled Nextcloud/ownCloud provider."""
        if self._client is None:
            return None

        for goa_obj in self._client.get_accounts():
            acct = goa_obj.get_account()
            if acct is None:
                continue
            provider = (acct.props.provider_type or "").lower()
            if provider not in NEXTCLOUD_PROVIDERS:
                continue
            if acct.props.attention_needed:
                LOG.warning("GOA account %s requires re-authentication.", acct.props.id)
                continue

            base_url = self._extract_base_url(goa_obj, acct)
            if not base_url:
                continue

            username = acct.props.identity or ""
            self._active_object = goa_obj
            self._active_account = NextcloudAccount(
                goa_id=acct.props.id,
                identity=acct.props.presentation_identity or username,
                base_url=base_url.rstrip("/"),
                username=username,
                provider_type=provider,
            )
            return self._active_account

        self._active_object = None
        self._active_account = None
        return None

    @staticmethod
    def _extract_base_url(goa_obj: Goa.Object, acct: Goa.Account) -> str | None:
        """Derive the HTTPS base URL from GOA Files (WebDAV) interface."""
        files_iface = goa_obj.get_files()
        if files_iface is not None and files_iface.props.uri:
            parts = urlsplit(files_iface.props.uri)
            scheme = "https" if parts.scheme in ("davs", "https") else "http"
            host = parts.hostname or ""
            port = f":{parts.port}" if parts.port else ""
            # Strip standard WebDAV suffix (/remote.php/dav/files/...)
            root_path = parts.path.split("/remote.php")[0] if "/remote.php" in parts.path else ""
            if host:
                return f"{scheme}://{host}{port}{root_path}"

        # Fallback: extract host from presentation_identity (user@cloud.example.org)
        identity = acct.props.presentation_identity or ""
        if "@" in identity:
            host = identity.split("@", 1)[1].strip()
            if host:
                return f"https://{host}"
        return None

    def get_password_async(
        self,
        callback: Callable[[str | None, str | None], None],
    ) -> None:
        """Fetch password or app-token directly from GOA PasswordBased interface."""
        if self._active_object is None:
            callback(None, "No active Nextcloud GOA account.")
            return

        pwd_iface = self._active_object.get_password_based()
        if pwd_iface is None:
            callback(None, "GOA account does not expose PasswordBased credentials.")
            return

        pwd_iface.call_get_password(
            "password",
            self._cancellable,
            self._on_password_ready,
            callback,
        )

    @staticmethod
    def _on_password_ready(
        pwd_iface: Goa.PasswordBased,
        result: Gio.AsyncResult,
        callback: Callable[[str | None, str | None], None],
    ) -> None:
        try:
            secret = pwd_iface.call_get_password_finish(result)
            callback(secret, None)
        except GLib.Error as exc:
            LOG.error("Unable to retrieve GOA password: %s", exc.message)
            callback(None, exc.message)

    def cancel(self) -> None:
        """Cancel all pending asynchronous GOA D-Bus requests."""
        self._cancellable.cancel()
