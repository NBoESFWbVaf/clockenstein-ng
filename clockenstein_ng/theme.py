"""GTK3-Theme-Steuerung mit explizitem GTK3-Vorrang + semantischem GTK3-Styling."""

from __future__ import annotations

import os
from typing import Any

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gdk, Gio, Gtk  # noqa: E402


_CSS_INSTALLED = False

# Nutzt ausschliesslich semantische GTK3-Theme-Farben (@theme_* / @borders),
# damit jedes GTK3-Systemtheme (Mint-Y, Mint-Y-Dark, Adwaita usw.) Vorrang behaelt.
_GTK3_APP_CSS = b"""
.cn-topbar {
    padding: 8px 14px;
    border-bottom: 1px solid @borders;
    background-color: @theme_base_color;
}

.cn-sidebar {
    border-right: 1px solid @borders;
    background-color: @theme_base_color;
}

.cn-sidebar-nav row {
    border-radius: 6px;
    margin: 1px 6px;
    padding: 6px 10px;
}

.cn-brand {
    font-weight: 700;
    font-size: 15px;
}

.cn-section-title {
    font-weight: 700;
    font-size: 17px;
}

.cn-mono {
    font-family: monospace;
}

.cn-timer-big {
    font-family: monospace;
    font-size: 38px;
    font-weight: 700;
}

.cn-clock-big {
    font-family: monospace;
    font-size: 22px;
    font-weight: 700;
}

.cn-panel {
    border: 1px solid @borders;
    border-radius: 8px;
    padding: 14px;
    background-color: @theme_base_color;
}

.cn-month-cell {
    border-right: 1px solid alpha(@borders, 0.7);
    border-bottom: 1px solid alpha(@borders, 0.7);
    padding: 5px;
    background-color: @theme_base_color;
}

.cn-month-cell-muted {
    background-color: alpha(@theme_bg_color, 0.75);
}

.cn-month-cell-today {
    background-color: alpha(#1E8E5A, 0.10);
}

.cn-month-header {
    border-bottom: 1px solid @borders;
    border-right: 1px solid alpha(@borders, 0.7);
    padding: 6px 8px;
    font-weight: 600;
    background-color: @theme_bg_color;
}

.cn-kw-cell {
    border-right: 1px solid @borders;
    border-bottom: 1px solid alpha(@borders, 0.7);
    padding: 6px 4px;
    font-family: monospace;
    font-size: 11px;
    background-color: @theme_bg_color;
}

.cn-event-chip {
    border-radius: 4px;
    padding: 2px 6px;
    margin: 1px 0;
    border: 1px solid alpha(@borders, 0.8);
    min-height: 0;
}

.cn-allday-strip {
    border-bottom: 1px solid @borders;
    background-color: alpha(@theme_bg_color, 0.65);
}

.cn-allday-label {
    border-right: 1px solid @borders;
    padding: 2px;
}

.cn-allday-col {
    border-right: 1px solid alpha(@borders, 0.55);
    padding: 3px 3px;
}

.cn-kw-header {
    border-right: 1px solid @borders;
    padding: 4px 2px;
    font-weight: 600;
    font-size: 11px;
    background-color: @theme_bg_color;
}

.cn-day-header-cell {
    border-right: 1px solid @borders;
}

.cn-day-header-btn {
    border: none;
    border-radius: 0;
    padding: 6px 4px 6px 8px;
    min-width: 0;
}

.cn-weather-cal-btn {
    border: none;
    border-radius: 5px;
    padding: 2px 4px;
    min-width: 0;
    min-height: 0;
}

.cn-day-header-today {
    color: #1E8E5A;
    font-weight: 700;
}

.cn-primary-btn {
    background-image: none;
    background-color: #1E8E5A;
    color: #ffffff;
    border-color: #177348;
    font-weight: 600;
}

.cn-primary-btn:hover {
    background-color: #18754A;
}

.cn-warn-banner {
    border: 1px solid #D97706;
    border-radius: 6px;
    padding: 8px 10px;
    background-color: alpha(#D97706, 0.14);
}

.cn-day-toggle-active {
    background-image: none;
    background-color: #1E8E5A;
    color: #ffffff;
    border-color: #177348;
}

.cn-year-card {
    padding: 8px 9px;
}

.cn-year-month-current {
    border-color: #1E8E5A;
}

.cn-year-day-btn {
    min-width: 16px;
    min-height: 18px;
    padding: 1px 0px;
    border-radius: 4px;
    font-family: monospace;
    font-size: 11px;
}

.cn-year-kw {
    font-family: monospace;
    font-size: 10px;
    padding-right: 4px;
    border-right: 1px solid alpha(@borders, 0.7);
}

.cn-year-day-today {
    background-image: none;
    background-color: #1E8E5A;
    color: #ffffff;
    font-weight: 700;
}

.cn-year-day-selected {
    background-image: none;
    background-color: alpha(#1E8E5A, 0.22);
    border: 1px solid #1E8E5A;
    font-weight: 700;
}

.cn-offhours-bar {
    border-top: 1px solid alpha(@borders, 0.7);
    border-bottom: 1px solid alpha(@borders, 0.7);
    border-radius: 0;
    padding: 4px 12px;
    background-color: alpha(@theme_bg_color, 0.85);
    font-size: 11px;
}

.cn-agenda-today {
    border: 1px solid #1E8E5A;
    border-left: 4px solid #1E8E5A;
    border-radius: 8px;
    padding: 10px 12px;
    background-color: alpha(#1E8E5A, 0.10);
}

.cn-today-badge {
    background-color: #1E8E5A;
    color: #ffffff;
    border-radius: 4px;
    padding: 1px 7px;
    font-size: 11px;
    font-weight: 700;
}

.cn-drop-target {
    background-color: alpha(#1E8E5A, 0.18);
    box-shadow: inset 0 0 0 2px #1E8E5A;
}

.cn-dialog-header {
    background-color: alpha(@theme_bg_color, 0.72);
    border-bottom: 1px solid @borders;
    padding: 12px 18px;
}

.cn-dialog-footer {
    background-color: alpha(@theme_bg_color, 0.72);
    border-top: 1px solid @borders;
    padding: 10px 18px;
}

.cn-dialog-section {
    font-weight: 700;
    font-size: 12px;
}

.cn-title-entry {
    font-size: 15px;
    font-weight: 600;
    padding: 8px 12px;
    border-radius: 8px;
}

.cn-textview-frame {
    border: 1px solid @borders;
    border-radius: 8px;
    background-color: @theme_base_color;
}

.cn-success-banner {
    border: 1px solid #1E8E5A;
    border-radius: 6px;
    padding: 8px 10px;
    background-color: alpha(#1E8E5A, 0.12);
}

.cn-settings-rail {
    border-right: 1px solid @borders;
    background-color: @theme_base_color;
}

.cn-settings-rail-header {
    padding: 14px 16px 10px 16px;
    border-bottom: 1px solid alpha(@borders, 0.7);
}

.cn-topbar-btn-active {
    border-color: #1E8E5A;
    background-image: none;
    background-color: alpha(#1E8E5A, 0.14);
    color: #1E8E5A;
    font-weight: 600;
}

.cn-weekend-rail {
    border: none;
    border-radius: 0;
    padding: 10px 4px;
    background-image: none;
    background-color: alpha(@theme_bg_color, 0.85);
}

.cn-weekend-rail:hover {
    background-color: alpha(@theme_fg_color, 0.06);
}

.cn-weekend-rail-active {
    background-color: alpha(#1E8E5A, 0.12);
}

.cn-weekend-count {
    background-color: alpha(#1E8E5A, 0.18);
    color: #1E8E5A;
    border-radius: 4px;
    padding: 2px 5px;
    font-family: monospace;
    font-size: 11px;
    font-weight: 700;
}

.cn-weekend-collapse-btn {
    min-width: 24px;
    min-height: 24px;
    padding: 2px;
    margin: 4px 4px 0 0;
    border-radius: 4px;
}

.cn-weather-bar {
    padding: 8px 12px;
}

.cn-weather-loc-chip {
    border: 1px solid @borders;
    border-radius: 6px;
    background-color: alpha(@theme_bg_color, 0.75);
    padding: 1px 2px;
}

.cn-weather-loc-chip-active {
    border: 1px solid #1E8E5A;
    border-radius: 6px;
    background-color: alpha(#1E8E5A, 0.14);
    padding: 1px 2px;
}

.cn-weather-chip-btn {
    border: none;
    background: transparent;
    padding: 3px 6px;
    min-height: 0;
    min-width: 0;
}

.cn-weather-subcard {
    border: 1px solid alpha(@borders, 0.85);
    border-radius: 6px;
    background-color: alpha(@theme_bg_color, 0.65);
    padding: 5px 4px;
}

.cn-weather-hour-card {
    border: 1px solid alpha(@borders, 0.85);
    border-radius: 8px;
    background-color: alpha(@theme_bg_color, 0.55);
    padding: 8px 6px;
}

.cn-weather-hour-card-now {
    border: 1px solid alpha(#1E8E5A, 0.7);
    border-radius: 8px;
    background-color: alpha(#1E8E5A, 0.12);
    padding: 8px 6px;
}

.cn-weather-day-row {
    border: none;
    border-radius: 6px;
    padding: 6px 8px;
}

.cn-weather-day-row-selected {
    background-image: none;
    background-color: alpha(#1E8E5A, 0.14);
    border-radius: 6px;
}

.cn-weather-pollen-row {
    border-bottom: 1px solid alpha(@borders, 0.45);
    padding-bottom: 2px;
}

.cn-weather-drag-card {
    background-color: transparent;
}

.cn-weather-card-dragging {
    opacity: 0.52;
}

.cn-weather-drag-handle {
    opacity: 0.52;
    padding: 2px 5px;
    border-radius: 4px;
    font-weight: 700;
}

.cn-weather-drag-handle:hover {
    opacity: 1.0;
    background-color: alpha(@theme_fg_color, 0.08);
}

.cn-weather-drop-placeholder {
    border-radius: 8px;
    border: 2px dashed #1E8E5A;
    background-color: alpha(#1E8E5A, 0.14);
}

.cn-weather-radar-frame {
    border-radius: 6px;
    border: 1px solid alpha(@borders, 0.75);
}

.cn-weather-radar-btn {
    padding: 2px 7px;
    min-height: 24px;
    min-width: 26px;
}

.cn-leap-year-banner {
    background-color: mix(@theme_base_color, #1E8E5A, 0.14);
    border-bottom: 1px solid alpha(#1E8E5A, 0.40);
    padding: 6px 14px;
}

.cn-leap-year-jump-btn {
    padding: 2px 8px;
    min-height: 22px;
    border-radius: 4px;
    font-size: 92%;
}

.cn-special-marker {
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 90%;
}

.cn-year-day-special {
    background-color: alpha(#6366F1, 0.16);
    border: 1px solid alpha(#6366F1, 0.45);
    font-weight: 600;
}

.cn-year-month-markers {
    border-top: 1px solid alpha(@borders, 0.65);
    padding-top: 4px;
    margin-top: 2px;
}

.cn-year-month-marker-btn {
    padding: 1px 4px;
    min-height: 18px;
    border-radius: 4px;
    font-size: 86%;
}

.cn-agenda-special-row {
    border-radius: 6px;
    padding: 6px 10px;
}

.cn-weekend-special-badge {
    background-color: alpha(#6366F1, 0.22);
    color: #4F46E5;
    border-radius: 4px;
    padding: 1px 4px;
    font-size: 85%;
    font-weight: 600;
}

.cn-cn-status-bar {
    border: 1px solid @borders;
    border-radius: 6px;
    padding: 6px 10px;
    background-color: alpha(#1E8E5A, 0.10);
}

.cn-cn-listbox {
    background-color: transparent;
}

.cn-cn-listbox row {
    border-radius: 6px;
    margin: 2px 0;
    border-left: 3px solid transparent;
    transition: background-color 120ms ease;
}

.cn-cn-listbox row:hover {
    background-color: alpha(@theme_fg_color, 0.05);
}

.cn-cn-listbox row:selected,
.cn-cn-listbox row:selected:hover {
    background-image: none;
    background-color: alpha(#1E8E5A, 0.22);
    color: @theme_fg_color;
    border-left: 3px solid #1E8E5A;
}

.cn-cn-listbox row:selected .dim-label {
    color: alpha(@theme_fg_color, 0.78);
}

.cn-cn-alpha-header {
    font-weight: 700;
    font-size: 11px;
    padding: 6px 8px 2px 8px;
    color: alpha(@theme_fg_color, 0.58);
}

.cn-cn-avatar-sm {
    border-radius: 999px;
    background-color: alpha(#1E8E5A, 0.18);
    color: #2AB573;
    font-weight: 700;
    font-size: 12px;
}

.cn-cn-avatar-lg {
    border-radius: 999px;
    background-color: alpha(#1E8E5A, 0.18);
    color: #2AB573;
    font-weight: 700;
    font-size: 18px;
}

.cn-cn-item-title {
    font-weight: 600;
}

.cn-cn-pin-icon {
    color: #1E8E5A;
}

.cn-cn-star {
    color: #F59E0B;
    font-size: 13px;
}

.cn-cn-field-row {
    border-bottom: 1px solid alpha(@borders, 0.45);
    padding: 6px 6px;
}

.cn-cn-field-row:hover {
    background-color: alpha(@theme_fg_color, 0.03);
    border-radius: 4px;
}

.cn-cn-link-text {
    color: #2AB573;
}

.cn-cn-note-title-entry {
    font-weight: 700;
    font-size: 15px;
}

.cn-cn-note-footer {
    padding-top: 6px;
    font-size: 11px;
}

.cn-cn-md-code {
    font-family: monospace;
    padding: 8px 10px;
    border-radius: 6px;
    border: 1px solid @borders;
    background-color: alpha(@theme_bg_color, 0.85);
}

.cn-cn-md-quote {
    padding: 6px 10px;
    border-left: 3px solid #1E8E5A;
    border-radius: 0 4px 4px 0;
    background-color: alpha(@theme_fg_color, 0.05);
}
"""


def install_app_css() -> None:
    """Laedt das dezente semantische GTK3-Stylesheet genau einmal pro Prozess."""
    global _CSS_INSTALLED
    if _CSS_INSTALLED:
        return
    screen = Gdk.Screen.get_default()
    if screen is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(_GTK3_APP_CSS)
    Gtk.StyleContext.add_provider_for_screen(
        screen,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _CSS_INSTALLED = True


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
    GTK3-Konfiguration (GTK_THEME -> gtk-3.0/settings.ini -> Gtk.Settings) hat Vorrang.
    """
    install_app_css()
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


def hex_to_rgba_tuple(hex_color: str) -> tuple[float, float, float]:
    """Wandelt #RRGGBB in (r, g, b) im Bereich 0..1 fuer Cairo um."""
    clean = (hex_color or "#1E8E5A").strip().lstrip("#")
    if len(clean) != 6:
        return (0.118, 0.557, 0.353)
    try:
        r = int(clean[0:2], 16) / 255.0
        g = int(clean[2:4], 16) / 255.0
        b = int(clean[4:6], 16) / 255.0
        return (r, g, b)
    except ValueError:
        return (0.118, 0.557, 0.353)
