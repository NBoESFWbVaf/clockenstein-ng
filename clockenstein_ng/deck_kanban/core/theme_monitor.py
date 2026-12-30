"""Live Linux Mint system theme monitor (Mint-Y Light / Dark detection).

Listens directly to ``org.cinnamon.desktop.interface`` (``gtk-theme``) via
``Gio.Settings`` and falls back to the XDG Desktop Portal ``color-scheme``
D-Bus property so dark/light mode updates instantaneously with zero polling.
"""

from __future__ import annotations

import logging
from typing import Callable

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

LOG = logging.getLogger("deck_kanban.theme")


class SystemThemeMonitor:
    """Detects and broadcasts dark/light theme changes on Linux Mint >= 22.3."""

    CINNAMON_SCHEMA = "org.cinnamon.desktop.interface"
    GNOME_SCHEMA = "org.gnome.desktop.interface"

    def __init__(self) -> None:
        self._settings: Gio.Settings | None = None
        self._portal_proxy: Gio.DBusProxy | None = None
        self._is_dark: bool = False
        self._theme_name: str = "Mint-Y"
        self._listeners: list[Callable[[bool, str], None]] = []

    @property
    def is_dark(self) -> bool:
        return self._is_dark

    @property
    def theme_name(self) -> str:
        return self._theme_name

    def subscribe(self, callback: Callable[[bool, str], None]) -> None:
        self._listeners.append(callback)

    def start(self) -> None:
        """Bind to Cinnamon/GNOME GSettings schemas and XDG portal signals."""
        source = Gio.SettingsSchemaSource.get_default()
        schema_id = None
        if source is not None:
            if source.lookup(self.CINNAMON_SCHEMA, True) is not None:
                schema_id = self.CINNAMON_SCHEMA
            elif source.lookup(self.GNOME_SCHEMA, True) is not None:
                schema_id = self.GNOME_SCHEMA

        if schema_id is not None:
            self._settings = Gio.Settings.new(schema_id)
            self._settings.connect("changed::gtk-theme", self._on_gsettings_changed)
            self._evaluate_from_gsettings()

        self._connect_xdg_portal()

    def _evaluate_from_gsettings(self) -> None:
        if self._settings is None:
            return
        theme = self._settings.get_string("gtk-theme") or "Mint-Y"
        dark = "dark" in theme.lower()
        self._update_state(dark, theme)

    def _on_gsettings_changed(self, *_args) -> None:
        self._evaluate_from_gsettings()

    def _connect_xdg_portal(self) -> None:
        """Monitor org.freedesktop.portal.Settings for Mint 22.x color-scheme."""
        try:
            self._portal_proxy = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SESSION,
                Gio.DBusProxyFlags.NONE,
                None,
                "org.freedesktop.portal.Desktop",
                "/org/freedesktop/portal/desktop",
                "org.freedesktop.portal.Settings",
                None,
            )
            self._portal_proxy.connect("g-signal", self._on_portal_signal)
            result = self._portal_proxy.call_sync(
                "Read",
                GLib.Variant("(ss)", ("org.freedesktop.appearance", "color-scheme")),
                Gio.DBusCallFlags.NONE,
                1000,
                None,
            )
            # XDG color-scheme: 1 = prefer dark, 2 = prefer light, 0 = no preference
            scheme_val = result.unpack()[0]
            if scheme_val == 1:
                self._update_state(True, self._theme_name)
            elif scheme_val == 2:
                self._update_state(False, self._theme_name)
        except GLib.Error as exc:
            LOG.debug("XDG Portal color-scheme unavailable, relying on GSettings: %s", exc.message)

    def _on_portal_signal(
        self,
        _proxy: Gio.DBusProxy,
        _sender: str | None,
        signal_name: str,
        parameters: GLib.Variant,
    ) -> None:
        if signal_name != "SettingChanged":
            return
        namespace, key, value = parameters.unpack()
        if namespace == "org.freedesktop.appearance" and key == "color-scheme":
            self._update_state(value == 1, self._theme_name)

    def _update_state(self, is_dark: bool, theme_name: str) -> None:
        changed = (is_dark != self._is_dark) or (theme_name != self._theme_name)
        self._is_dark = is_dark
        self._theme_name = theme_name
        if changed:
            LOG.info("System theme updated: %s (dark=%s)", theme_name, is_dark)
            for listener in self._listeners:
                listener(is_dark, theme_name)
