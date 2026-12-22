"""GTK3-Theme-Steuerung mit explizitem GTK3-Vorrang vor Desktop-Portalen."""

from __future__ import annotations

import os
from typing import Any

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, Gtk  # noqa: E402


def _read_gtk3_settings_ini() -> tuple[str | None, bool | None]:
    """Liest ~/.config/gtk-3.0/settings.ini fuer explizite GTK3-Vorgaben."""
    ini_path = os.path.expanduser("~/.config/gtk-3.0/settings.ini")
    if not os.path.isfile(ini_path):
        return None, None

    theme_name: str | None = None
    prefer_dark: bool | None = None
    try:
        with open(ini_path, "r", encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or line.startswith("#") or line.startswith("[") or "=" not in line:
                    continue
                key, val = [part.strip() for part in line.split("=", 1)]
                if key == "gtk-theme-name":
                    theme_name = val
                elif key == "gtk-application-prefer-dark-theme":
                    prefer_dark = val.lower() in ("1", "true", "yes")
    except OSError:
        pass
    return theme_name, prefer_dark


def _read_portal_color_scheme() -> str | None:
    """Liest org.gnome.desktop.interface color-scheme nur als Fallback hinter GTK3."""
    try:
        schema_source = Gio.SettingsSchemaSource.get_default()
        if schema_source and schema_source.lookup("org.gnome.desktop.interface", True):
            gsettings = Gio.Settings.new("org.gnome.desktop.interface")
            if "color-scheme" in gsettings.list_keys():
                return gsettings.get_string("color-scheme")
    except Exception:
        pass
    return None


def apply_preferred_gtk3_theme(mode: str = "system", prefer_gtk3: bool = True) -> dict[str, Any]:
    """
    Wendet das bevorzugte Dark-/Light-Theme auf Gtk.Settings an.
    Bei mode == 'system' und prefer_gtk3 == True hat die GTK3-Konfiguration
    (GTK_THEME -> gtk-3.0/settings.ini -> Gtk.Settings) Vorrang vor XDG-Portalen.
    """
    settings = Gtk.Settings.get_default()
    if settings is None:
        return {"applied": False, "reason": "Kein aktiver GTK3-Display-Kontext"}

    if mode == "dark":
        settings.set_property("gtk-application-prefer-dark-theme", True)
        return {"applied": True, "source": "override", "dark": True}

    if mode == "light":
        settings.set_property("gtk-application-prefer-dark-theme", False)
        return {"applied": True, "source": "override", "dark": False}

    env_gtk_theme = os.environ.get("GTK_THEME", "")
    ini_theme, ini_prefer_dark = _read_gtk3_settings_ini()
    current_gtk_theme = settings.get_property("gtk-theme-name") or ""

    if prefer_gtk3:
        if env_gtk_theme:
            is_dark = "dark" in env_gtk_theme.lower()
            settings.set_property("gtk-application-prefer-dark-theme", is_dark)
            return {"applied": True, "source": "GTK_THEME", "theme": env_gtk_theme, "dark": is_dark}

        if ini_prefer_dark is not None:
            settings.set_property("gtk-application-prefer-dark-theme", ini_prefer_dark)
            return {
                "applied": True,
                "source": "~/.config/gtk-3.0/settings.ini",
                "theme": ini_theme or current_gtk_theme,
                "dark": ini_prefer_dark,
            }

        active_name = ini_theme or current_gtk_theme
        if active_name:
            is_dark = "dark" in active_name.lower()
            settings.set_property("gtk-application-prefer-dark-theme", is_dark)
            return {
                "applied": True,
                "source": "Gtk.Settings(gtk-theme-name)",
                "theme": active_name,
                "dark": is_dark,
            }

    portal_scheme = _read_portal_color_scheme()
    is_dark = portal_scheme == "prefer-dark"
    settings.set_property("gtk-application-prefer-dark-theme", is_dark)
    return {"applied": True, "source": "org.gnome.desktop.interface", "dark": is_dark}
