"""Primary GTK3 main window for Linux Mint >= 22.3 (Cinnamon Mint-Y native)."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Callable

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GLib", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango

from clockenstein_ng.deck_kanban import APP_VERSION
from clockenstein_ng.deck_kanban.core.i18n import Translator
from clockenstein_ng.deck_kanban.core.sync_engine import SyncEngine
from clockenstein_ng.deck_kanban.core.theme_monitor import SystemThemeMonitor
from clockenstein_ng.deck_kanban.plugins.manager import PluginManager
from clockenstein_ng.deck_kanban.ui.base import BaseMainWindow
from clockenstein_ng.deck_kanban.ui.gtk3.board_view import DRAG_TARGET_CARD, KanbanBoardViewGtk3

LOG = logging.getLogger("deck_kanban.gtk3")

BOARD_COLOR_PALETTE: tuple[str, ...] = (
    "#0082C9",
    "#1E8E5A",
    "#2563EB",
    "#0D9488",
    "#D97706",
    "#DC2626",
    "#7C3AED",
    "#DB2777",
    "#0891B2",
    "#475569",
)


def normalize_board_hex(raw: str | None, fallback: str = "#1E8E5A") -> str:
    """Normalize a Nextcloud Deck hex color string into canonical #RRGGBB uppercase format."""
    cleaned = str(raw or "").strip().lstrip("#")
    if len(cleaned) == 3 and all(ch in "0123456789abcdefABCDEF" for ch in cleaned):
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in cleaned):
        return f"#{cleaned.upper()}"
    return fallback


def contrast_fg_for_hex(hex_color: str) -> str:
    """Return dark or white text hex achieving strong contrast against the given background hex."""
    norm = normalize_board_hex(hex_color).lstrip("#")
    r = int(norm[0:2], 16) / 255.0
    g = int(norm[2:4], 16) / 255.0
    b = int(norm[4:6], 16) / 255.0

    def _linear(ch: float) -> float:
        return ch / 12.92 if ch <= 0.03928 else ((ch + 0.055) / 1.055) ** 2.4

    lum = 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)
    return "#111827" if lum > 0.40 else "#FFFFFF"


MINT_CSS = b"""
.deck-sidebar {
    background-color: @theme_base_color;
    border-right: 1px solid alpha(@borders, 0.85);
}
.deck-sidebar-title {
    font-weight: 700;
}
.deck-boards-list,
.deck-boards-list row,
.deck-boards-list row:focus,
.deck-boards-list row:hover,
.deck-boards-list row:selected,
.deck-boards-list row:selected:focus {
    background-color: transparent;
    background-image: none;
    border: none;
    padding: 0px;
    outline: none;
    outline-width: 0px;
    outline-style: none;
    box-shadow: none;
}
.deck-board-row {
    padding: 8px 10px;
    border-radius: 5px;
    border: 1px solid alpha(@borders, 0.9);
}
.deck-board-drop {
    border: 1px dashed @theme_selected_bg_color;
    border-radius: 5px;
}
.deck-board-dragging {
    opacity: 0.52;
}
.deck-board-drop-gap {
    border-radius: 5px;
    border: 2px dashed @theme_selected_bg_color;
    background-color: alpha(@theme_selected_bg_color, 0.14);
}
.deck-search-popover {
    padding: 6px;
}
.deck-search-count {
    font-size: 11px;
    font-weight: 600;
    opacity: 0.72;
    padding: 3px 10px 6px 10px;
    border-bottom: 1px solid alpha(@theme_fg_color, 0.12);
    margin-bottom: 4px;
}
.deck-search-results {
    background-color: transparent;
}
button.deck-search-result-btn {
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
    outline: none;
    border-radius: 4px;
    padding: 6px 10px;
    min-height: 0px;
}
button.deck-search-result-btn:hover {
    background-color: alpha(@theme_selected_bg_color, 0.16);
}
button.deck-search-result-btn.deck-search-result-active {
    background-color: alpha(@theme_selected_bg_color, 0.22);
}
.deck-search-empty {
    opacity: 0.68;
    font-style: italic;
    padding: 8px 10px;
}
.deck-color-swatch {
    min-width: 26px;
    min-height: 26px;
    padding: 0px;
    border-radius: 4px;
    border: 2px solid transparent;
    outline: none;
}
.deck-color-swatch-active {
    border: 2px solid @theme_fg_color;
}
.deck-board-preview {
    padding: 8px 10px;
    border-radius: 5px;
    font-weight: 600;
}
.deck-version-label {
    opacity: 0.68;
    font-size: 11px;
    font-weight: 600;
}
.deck-sync-status-label {
    opacity: 0.66;
    font-size: 10.5px;
}
.deck-column-menu-popover {
    padding: 4px;
}
.deck-column-menu-item {
    padding: 5px 10px;
    border-radius: 4px;
    outline: none;
}
.deck-column-menu-destructive {
    color: #dc2626;
}
.deck-vdots {
    padding: 2px 6px;
}
.deck-vdot {
    min-width: 3px;
    min-height: 3px;
    border-radius: 99px;
    background-color: @theme_fg_color;
}
.deck-group-sidebar {
    background-color: @theme_base_color;
    border-left: 1px solid alpha(@borders, 0.85);
}
.deck-group-drop {
    background-color: alpha(@theme_selected_bg_color, 0.12);
    border-left: 2px dashed @theme_selected_bg_color;
}
.deck-group-empty {
    padding: 20px 12px;
    margin: 8px;
    border-radius: 6px;
    border: 2px dashed alpha(@borders, 0.9);
    opacity: 0.72;
    font-size: 11.5px;
}
.deck-main-empty-drop {
    padding: 36px 24px;
    border-radius: 8px;
    border: 2px dashed alpha(@borders, 0.9);
    opacity: 0.75;
}
.deck-parked-stack {
    border-radius: 5px;
    border: 1px solid alpha(@borders, 0.82);
    background-color: alpha(@theme_fg_color, 0.04);
    margin-bottom: 6px;
}
.deck-parked-stack-header {
    background-color: shade(@theme_bg_color, 0.88);
    color: @theme_fg_color;
    border-radius: 4px 4px 0 0;
    padding: 6px 8px;
}
.deck-parked-stack-body {
    padding: 6px;
    border-top: 1px solid alpha(@borders, 0.65);
}
.deck-group-toggle-count {
    font-size: 11px;
    font-weight: 700;
}
.deck-column {
    border-radius: 6px;
    padding: 0px;
    background-color: alpha(@theme_fg_color, 0.04);
    border: 1px solid alpha(@borders, 0.72);
}
.deck-column-header {
    background-color: shade(@theme_bg_color, 0.88);
    color: @theme_fg_color;
    border-bottom: 1px solid alpha(@borders, 0.78);
    border-radius: 5px 5px 0 0;
    padding: 8px 10px 6px 10px;
}
.deck-column-title {
    font-weight: 700;
}
.deck-column-count {
    opacity: 0.78;
    font-size: 11px;
}
.deck-column-body {
    padding: 8px;
    background-color: transparent;
}
/* Keep ScrolledWindow, Viewport, ListBox, and rows transparent so column padding
   and the card layer share one unified column background color. */
.deck-column-scroll,
.deck-column-scroll viewport,
.deck-card-list,
.deck-card-list row,
.deck-card-list row:hover,
.deck-card-list row:active,
.deck-card-list row:selected,
.deck-card-list row:focus {
    background-color: transparent;
    background-image: none;
    border: none;
    padding: 0px;
    margin: 0px;
    outline: none;
    outline-width: 0px;
    outline-style: none;
    box-shadow: none;
}
.deck-column-drop {
    border-color: @theme_selected_bg_color;
    background-color: alpha(@theme_selected_bg_color, 0.10);
}
.deck-column-dragging {
    opacity: 0.52;
}
.deck-stack-drop-gap {
    border-radius: 6px;
    border: 2px dashed @theme_selected_bg_color;
    background-color: alpha(@theme_selected_bg_color, 0.14);
}
.deck-clarify-zone {
    margin-top: 6px;
    padding: 8px;
    border-radius: 6px;
    border: 1px dashed alpha(#d97706, 0.58);
    background-color: alpha(#d97706, 0.06);
}
.deck-clarify-zone-active {
    border: 1px solid alpha(#d97706, 0.78);
    background-color: alpha(#d97706, 0.13);
}
.deck-clarify-zone-drop {
    border: 1px solid #d97706;
    background-color: alpha(#d97706, 0.20);
}
.deck-clarify-header {
    padding-bottom: 5px;
    margin-bottom: 4px;
    border-bottom: 1px solid alpha(#d97706, 0.35);
}
.deck-clarify-title {
    font-weight: 700;
    font-size: 12px;
    color: #b45309;
}
.deck-clarify-count {
    font-size: 11px;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 4px;
    background-color: alpha(#d97706, 0.22);
    color: #92400e;
}
.deck-clarify-hint {
    font-size: 11px;
    font-style: italic;
    opacity: 0.75;
    padding: 6px 4px;
}
.deck-card-drop-gap-clarify {
    border-radius: 6px;
    border: 2px dashed #d97706;
    background-color: alpha(#d97706, 0.18);
}
.deck-card {
    border-radius: 6px;
    padding: 0px;
    margin-bottom: 6px;
    border: 1px solid alpha(@borders, 0.85);
    background-color: @theme_base_color;
    outline: none;
    outline-width: 0px;
    box-shadow: none;
}
.deck-card:hover {
    border: 1px solid @theme_selected_bg_color;
}
.deck-card-active {
    border: 1px solid @theme_selected_bg_color;
    outline: none;
    outline-width: 0px;
    box-shadow: none;
}
.deck-card-header {
    background-color: shade(@theme_bg_color, 0.88);
    color: @theme_fg_color;
    border-radius: 5px;
    padding: 6px 5px;
}
.deck-card-header-top {
    border-radius: 5px 5px 0 0;
}
.deck-card-header-expanded {
    border-radius: 5px 5px 0 0;
    border-bottom: 1px solid alpha(@borders, 0.65);
}
.deck-card-header button,
.deck-card-header button:focus {
    min-height: 22px;
    min-width: 22px;
    padding: 2px;
    outline: none;
    outline-width: 0px;
}
.deck-card-title {
    font-weight: 600;
}
.deck-card-tags-bar {
    padding: 6px 8px 6px 8px;
    background-color: transparent;
    border-top: 1px solid alpha(@borders, 0.45);
}
.deck-card-tags-flow,
.deck-card-tags-flow flowboxchild {
    padding: 0px;
    margin: 0px;
    background-color: transparent;
    border: none;
    outline: none;
}
.deck-card-tag {
    font-size: 10px;
    font-weight: 700;
    padding: 2px 6px;
    border-radius: 2px;
}
.deck-card-schedule-bar {
    padding: 7px 8px;
    background-color: transparent;
    border-top: 1px solid alpha(@borders, 0.45);
}
.deck-card-schedule-below-tags {
    padding: 2px 8px 8px 8px;
    background-color: transparent;
    border-top: none;
}
.deck-card-schedule {
    opacity: 0.84;
    font-size: 11px;
}
.deck-tag-toggle {
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
    border-radius: 3px;
    border: 1px solid alpha(@borders, 0.9);
    background-image: none;
    outline: none;
}
.deck-tag-swatch-btn {
    min-width: 20px;
    min-height: 20px;
    padding: 0px;
    border-radius: 3px;
    background-image: none;
    outline: none;
}
.deck-tag-swatch-btn-active {
    border: 2px solid @theme_fg_color;
}
.deck-card-body {
    padding: 11px 10px;
    background-color: transparent;
    border-top: 1px solid alpha(@borders, 0.45);
}
.deck-card-muted {
    opacity: 0.62;
    font-style: italic;
}
.deck-markdown-editor {
    font-family: monospace;
    font-size: 12px;
}
.deck-syntax-hint {
    opacity: 0.68;
    font-size: 10.5px;
}
.deck-webview-frame {
    border: 1px solid alpha(@borders, 0.9);
    border-radius: 4px;
}
.deck-card-dragging {
    opacity: 0.52;
}
.deck-card-drop-gap {
    border-radius: 6px;
    margin-bottom: 6px;
    border: 2px dashed @theme_selected_bg_color;
    background-color: alpha(@theme_selected_bg_color, 0.14);
}
.deck-wip-warning {
    color: #d97706;
    font-weight: 600;
}
/* Pure GTK3 segment numbering overlay (zero Cairo dependency). */
.deck-segment-outlined {
    outline: 2px dashed #d97706;
    outline-offset: -2px;
}
.deck-segment-badge,
.deck-segment-header-badge {
    background-color: #d97706;
    color: #ffffff;
    font-weight: 700;
    font-size: 11px;
    padding: 2px 6px;
    border-radius: 2px;
}
.deck-segment-hud {
    background-color: rgba(24, 26, 30, 0.94);
    color: #ffffff;
    border: 1px solid #d97706;
    border-radius: 4px;
    font-weight: 700;
    font-size: 12px;
    padding: 6px 14px;
}
/* Modern 2026 Date & Time picker styling inside CardEditorDialogGtk3. */
.deck-datetime-label {
    font-size: 11px;
    font-weight: 700;
    opacity: 0.72;
}
.deck-datetime-trigger {
    padding: 6px 10px;
    border-radius: 6px;
    border: 1px solid alpha(@borders, 0.9);
    background-color: @theme_base_color;
    outline: none;
}
.deck-datetime-trigger:hover {
    border-color: @theme_selected_bg_color;
}
.deck-datetime-trigger-muted {
    opacity: 0.65;
}
.deck-datetime-clear {
    padding: 4px 6px;
    border-radius: 6px;
    min-width: 26px;
    outline: none;
}
.deck-datetime-popover {
    padding: 12px;
}
.deck-datetime-preset {
    padding: 4px 8px;
    font-size: 11px;
    font-weight: 600;
    border-radius: 5px;
    outline: none;
}
.deck-datetime-time-chip {
    padding: 3px 6px;
    font-size: 11px;
    border-radius: 4px;
    outline: none;
}
.deck-datetime-time-chip-active {
    background-color: @theme_selected_bg_color;
    color: @theme_selected_fg_color;
    border-color: @theme_selected_bg_color;
}
.deck-datetime-time-entry {
    font-weight: 700;
    font-family: monospace;
    border-radius: 5px;
}
"""


class DeckMainWindowGtk3(BaseMainWindow):
    """High-performance GTK3 Kanban window with collapsible 'My Boards' sidebar."""

    def __init__(
        self,
        app,
        sync_engine: SyncEngine,
        theme_monitor: SystemThemeMonitor,
        plugin_manager: PluginManager,
        translator: Translator,
    ) -> None:
        self._app = app
        self._sync = sync_engine
        self._theme = theme_monitor
        self._plugins = plugin_manager
        self._tr = translator
        self._boards: list[dict[str, Any]] = []
        self._active_board_id: int | None = None
        self._last_deleted_board_id: int | None = None
        self._populating_boards: bool = False
        self._dragging_board: bool = False
        self._dragging_board_id: int | None = None
        self._dragging_board_box: Gtk.Box | None = None
        self._ordered_board_ids: list[int] = []
        self._board_gap_rows: list[Gtk.ListBoxRow] = []
        self._active_board_drop_slot: int | None = None
        self._board_gap_clear_timer_id: int | None = None
        self._segment_overlay_active: bool = False
        self._last_overlay_toggle_ts: float = 0.0
        self._last_overlay_size: tuple[int, int] = (0, 0)
        self._segment_refresh_source_id: int | None = None
        self._board_row_widgets: list[Gtk.Widget] = []
        self._board_row_boxes: dict[int, Gtk.Box] = {}
        self._outlined_segment_widgets: list[Gtk.Widget] = []
        self._pending_focus_card: tuple[int, int] | None = None
        self._search_results: list[dict[str, Any]] = []
        self._search_result_buttons: list[Gtk.Button] = []
        self._active_search_index: int = 0
        self._search_close_timer_id: int | None = None
        self._n_keycodes: set[int] = self._resolve_n_keycodes()

        self._window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self._window.set_title(f"Deck Kanban v{APP_VERSION}")
        self._window.set_default_size(1200, 720)
        self._window.set_icon_name("view-grid-symbolic")
        # Hide instead of destroying on close for instant Cinnamon panel re-open.
        self._window.connect("delete-event", self._on_delete_event)
        self._window.connect("key-press-event", self._on_window_key_press)
        self._window.connect("size-allocate", self._on_window_size_allocate)

        # Register top-level GTK accelerator so Ctrl+Alt+Shift+N fires regardless of child focus.
        self._accel_group = Gtk.AccelGroup()
        self._window.add_accel_group(self._accel_group)
        for accel_str in ("<Control><Alt><Shift>n", "<Control><Alt><Shift>N"):
            keyval, mods = Gtk.accelerator_parse(accel_str)
            if keyval:
                self._accel_group.connect(
                    keyval,
                    mods,
                    Gtk.AccelFlags.VISIBLE,
                    self._on_segment_accel_activated,
                )

        self._install_css()
        self._build_ui()

        self._theme.subscribe(self.apply_system_theme)
        self.apply_system_theme(self._theme.is_dark, self._theme.theme_name)
        self._sync.subscribe_ui(self._on_sync_event)

    @staticmethod
    def _resolve_n_keycodes() -> set[int]:
        """Resolve physical hardware keycodes for the 'N' key on the active keyboard layout."""
        codes: set[int] = set()
        try:
            keymap = Gdk.Keymap.get_default()
            if keymap is not None:
                ok, entries = keymap.get_entries_for_keyval(Gdk.KEY_n)
                if ok and entries:
                    for entry in entries:
                        codes.add(int(entry.keycode))
        except Exception:
            pass
        return codes

    def _install_css(self) -> None:
        """Apply minimal theme-inheriting CSS and prepare dynamic window-frame/board color providers."""
        provider = Gtk.CssProvider()
        provider.load_from_data(MINT_CSS)
        self._frame_css_provider = Gtk.CssProvider()
        self._boards_css_provider = Gtk.CssProvider()
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen,
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
            Gtk.StyleContext.add_provider_for_screen(
                screen,
                self._frame_css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1,
            )
            Gtk.StyleContext.add_provider_for_screen(
                screen,
                self._boards_css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2,
            )

    @staticmethod
    def _pick_icon_name(*candidates: str) -> str:
        """Return the first symbolic icon name available in the active Mint/GTK icon theme."""
        theme = Gtk.IconTheme.get_default()
        if theme is not None:
            for name in candidates:
                if theme.has_icon(name):
                    return name
        return candidates[-1]

    def _sync_frame_color(self) -> bool:
        """Mirror the active GTK3 HeaderBar window-frame color onto column and card headers."""
        if not hasattr(self, "_header"):
            return GLib.SOURCE_REMOVE
        ctx = self._header.get_style_context()
        bg = ctx.get_background_color(Gtk.StateFlags.NORMAL)
        fg = ctx.get_color(Gtk.StateFlags.NORMAL)
        if bg.alpha > 0.05:
            bg_css = (
                f"rgba({int(bg.red * 255)}, {int(bg.green * 255)}, "
                f"{int(bg.blue * 255)}, {bg.alpha:.2f})"
            )
            fg_css = (
                f"rgba({int(fg.red * 255)}, {int(fg.green * 255)}, "
                f"{int(fg.blue * 255)}, {fg.alpha:.2f})"
            )
            css = f"""
            .deck-column-header, .deck-card-header {{
                background-color: {bg_css};
                color: {fg_css};
            }}
            .deck-column-header button, .deck-card-header button {{
                color: {fg_css};
            }}
            .deck-column-header .deck-vdot {{
                background-color: {fg_css};
            }}
            """.encode("utf-8")
            self._frame_css_provider.load_from_data(css)
        return GLib.SOURCE_REMOVE

    def _build_ui(self) -> None:
        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.connect("style-updated", lambda *_: GLib.idle_add(self._sync_frame_color))
        self._header = header
        self._header._deck_segment_id = 1  # type: ignore[attr-defined]
        self._window.set_titlebar(header)

        # Collapsible left Boards sidebar toggle button in HeaderBar.
        self._sidebar_toggle = Gtk.ToggleButton()
        self._sidebar_toggle.set_active(True)
        self._sidebar_toggle_icon = Gtk.Image.new_from_icon_name(
            self._pick_icon_name("pan-start-symbolic", "sidebar-show-symbolic", "view-list-symbolic"),
            Gtk.IconSize.BUTTON,
        )
        self._sidebar_toggle.set_image(self._sidebar_toggle_icon)
        self._sidebar_toggle.set_tooltip_text(self._tr._("Collapse Boards Sidebar"))
        self._sidebar_toggle.connect("toggled", self._on_sidebar_toggled)
        header.pack_start(self._sidebar_toggle)

        # Inline segment #1 badge shown inside HeaderBar only while Ctrl+Alt+Shift+N overlay is active.
        self._header_segment_badge = Gtk.Label(label="#1")
        self._header_segment_badge.get_style_context().add_class("deck-segment-header-badge")
        self._header_segment_badge.set_no_show_all(True)
        self._header_segment_badge.set_visible(False)
        header.pack_start(self._header_segment_badge)

        # Global cross-board card search bar centered directly in the HeaderBar title slot.
        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_size_request(360, -1)
        self._search_entry.set_width_chars(40)
        self._search_entry.set_placeholder_text(self._tr._("Search cards across all boards..."))
        self._search_entry.connect("changed", self._on_search_changed)
        self._search_entry.connect("key-press-event", self._on_search_key_press)
        self._search_entry.connect("activate", self._on_search_activate)
        self._search_entry.connect("stop-search", self._on_search_stop)
        self._search_entry.connect("focus-in-event", self._on_search_focus_in)
        self._search_entry.connect("focus-out-event", self._on_search_focus_out)
        header.set_custom_title(self._search_entry)

        # Non-modal cross-board suggestion list popover attached directly below the search bar.
        # Non-focusable inner widgets guarantee typing 2, 3, 4+ characters never loses entry focus.
        self._search_popover = Gtk.Popover.new(self._search_entry)
        self._search_popover.set_modal(False)
        self._search_popover.set_constrain_to(Gtk.PopoverConstraint.WINDOW)
        self._search_popover.set_position(Gtk.PositionType.BOTTOM)
        self._search_popover.set_size_request(520, -1)
        self._search_popover.get_style_context().add_class("deck-search-popover")

        self._search_popover_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._search_popover_box.set_can_focus(False)

        self._search_count_label = Gtk.Label(label="")
        self._search_count_label.set_xalign(0.0)
        self._search_count_label.get_style_context().add_class("deck-search-count")
        self._search_popover_box.pack_start(self._search_count_label, False, False, 0)

        self._search_scroll = Gtk.ScrolledWindow()
        self._search_scroll.set_can_focus(False)
        self._search_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._search_scroll.set_shadow_type(Gtk.ShadowType.NONE)
        self._search_scroll.set_propagate_natural_height(True)
        self._search_scroll.set_max_content_height(320)

        self._search_results_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self._search_results_box.set_can_focus(False)
        self._search_results_box.get_style_context().add_class("deck-search-results")
        self._search_scroll.add(self._search_results_box)
        self._search_popover_box.pack_start(self._search_scroll, True, True, 0)
        self._search_popover.add(self._search_popover_box)

        # Collapsible right Kanban Column Group toggle button (collapsed by default; auto-opens on stack drag-over).
        self._group_toggle = Gtk.ToggleButton()
        self._group_toggle.set_active(False)
        group_toggle_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._group_toggle_count_label = Gtk.Label(label="")
        self._group_toggle_count_label.get_style_context().add_class("deck-group-toggle-count")
        self._group_toggle_count_label.set_no_show_all(True)
        self._group_toggle_count_label.set_visible(False)
        self._group_toggle_icon = Gtk.Image.new_from_icon_name(
            self._pick_icon_name("pan-start-symbolic", "view-column-symbolic", "view-list-symbolic"),
            Gtk.IconSize.BUTTON,
        )
        group_toggle_box.pack_start(self._group_toggle_count_label, False, False, 0)
        group_toggle_box.pack_start(self._group_toggle_icon, False, False, 0)
        self._group_toggle.add(group_toggle_box)
        self._group_toggle.set_tooltip_text(self._tr._("Expand Column Group"))
        self._syncing_group_toggle = False
        self._group_toggle.connect("toggled", self._on_group_sidebar_toggled)
        self._group_toggle.drag_dest_set(
            Gtk.DestDefaults.ALL,
            [DRAG_TARGET_CARD],
            Gdk.DragAction.MOVE,
        )
        self._group_toggle.connect("drag-motion", self._on_group_toggle_drag_motion)
        self._group_toggle.connect("drag-data-received", self._on_group_toggle_dropped)
        header.pack_end(self._group_toggle)

        sync_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        sync_btn.set_tooltip_text(self._tr._("Sync with Nextcloud Deck"))
        sync_btn.connect("clicked", lambda *_: self._sync.sync_now(force_refresh=True))
        header.pack_end(sync_btn)

        # Allow plugins to attach lightweight toolbar actions.
        self._plugins.dispatch("on_toolbar_build", header=header)

        root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # Undo-delete InfoBar shown after soft-deleting a Nextcloud Deck board.
        self._undo_bar = Gtk.InfoBar()
        self._undo_bar.set_message_type(Gtk.MessageType.INFO)
        self._undo_bar.set_show_close_button(True)
        self._undo_label = Gtk.Label(label="")
        self._undo_bar.get_content_area().pack_start(self._undo_label, False, False, 0)
        self._undo_bar.add_button(self._tr._("Undo"), Gtk.ResponseType.APPLY)
        self._undo_bar.connect("response", self._on_undo_bar_response)
        self._undo_bar.set_no_show_all(True)
        root_box.pack_start(self._undo_bar, False, False, 0)

        # Warning InfoBar for surfacing Nextcloud Deck API errors clearly.
        self._error_bar = Gtk.InfoBar()
        self._error_bar.set_message_type(Gtk.MessageType.WARNING)
        self._error_bar.set_show_close_button(True)
        self._error_label = Gtk.Label(label="")
        self._error_bar.get_content_area().pack_start(self._error_label, False, False, 0)
        self._error_bar.connect("response", lambda bar, _res: bar.set_visible(False))
        self._error_bar.set_no_show_all(True)
        root_box.pack_start(self._error_bar, False, False, 0)

        # Main horizontal workspace: collapsible "My Boards" sidebar + Kanban view.
        content_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)

        self._sidebar_revealer = Gtk.Revealer()
        self._sidebar_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_RIGHT)
        self._sidebar_revealer.set_transition_duration(180)
        sidebar_widget = self._build_boards_sidebar()
        sidebar_widget.show_all()
        self._sidebar_revealer.add(sidebar_widget)
        self._sidebar_revealer.set_reveal_child(True)
        self._sidebar_revealer.set_visible(True)
        # Guard with no_show_all so present_window().show_all() preserves collapsed state.
        self._sidebar_revealer.set_no_show_all(True)
        self._sidebar_revealer.connect("notify::child-revealed", self._on_sidebar_revealed_changed)
        content_box.pack_start(self._sidebar_revealer, False, False, 0)

        self._board_view = KanbanBoardViewGtk3(
            parent_window=self._window,
            sync_engine=self._sync,
            plugin_manager=self._plugins,
            translator=self._tr,
            on_layout_changed=self._schedule_segment_overlay_refresh,
            on_group_state_changed=self._on_board_group_state_changed,
        )
        content_box.pack_start(self._board_view, True, True, 0)

        root_box.pack_start(content_box, True, True, 0)

        # Wrap content in Gtk.Overlay with a pure-GTK3 Gtk.Fixed layer so Ctrl+Alt+Shift+N
        # displays click-through segment number badges without any Cairo dependency.
        self._window_overlay = Gtk.Overlay()
        self._window_overlay.add(root_box)

        self._segment_layer = Gtk.Fixed()
        self._segment_layer.set_halign(Gtk.Align.FILL)
        self._segment_layer.set_valign(Gtk.Align.FILL)
        self._segment_layer.set_hexpand(True)
        self._segment_layer.set_vexpand(True)
        self._segment_layer.set_no_show_all(True)
        self._segment_layer.set_visible(False)
        self._window_overlay.add_overlay(self._segment_layer)
        self._window_overlay.set_overlay_pass_through(self._segment_layer, True)

        self._window.add(self._window_overlay)
        self._window.show_all()

    def _build_boards_sidebar(self) -> Gtk.Box:
        """Build the collapsible left sidebar titled 'My Boards' ('Meine Boards')."""
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sidebar.set_size_request(240, -1)
        sidebar.get_style_context().add_class("deck-sidebar")

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        top_row.set_margin_start(12)
        top_row.set_margin_end(8)
        top_row.set_margin_top(12)
        self._sidebar_header = top_row

        title_lbl = Gtk.Label(label=self._tr._("My Boards"))
        title_lbl.set_xalign(0.0)
        title_lbl.get_style_context().add_class("deck-sidebar-title")
        top_row.pack_start(title_lbl, True, True, 0)

        edit_board_btn = Gtk.Button.new_from_icon_name("emblem-system-symbolic", Gtk.IconSize.MENU)
        edit_board_btn.set_relief(Gtk.ReliefStyle.NONE)
        edit_board_btn.set_tooltip_text(self._tr._("Edit Board"))
        edit_board_btn.connect("clicked", self._on_edit_board_clicked)
        top_row.pack_end(edit_board_btn, False, False, 0)

        new_board_btn = Gtk.Button.new_from_icon_name("list-add-symbolic", Gtk.IconSize.MENU)
        new_board_btn.set_relief(Gtk.ReliefStyle.NONE)
        new_board_btn.set_tooltip_text(self._tr._("New Board"))
        new_board_btn.connect("clicked", self._on_new_board_clicked)
        top_row.pack_end(new_board_btn, False, False, 0)

        sidebar.pack_start(top_row, False, False, 0)
        sidebar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_shadow_type(Gtk.ShadowType.NONE)
        scroll.set_vexpand(True)
        self._boards_scroll = scroll

        self._boards_listbox = Gtk.ListBox()
        self._boards_listbox.get_style_context().add_class("deck-boards-list")
        self._boards_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._boards_listbox.set_margin_start(0)
        self._boards_listbox.set_margin_end(0)
        self._boards_listbox.connect("row-selected", self._on_board_row_selected)
        scroll.add(self._boards_listbox)
        sidebar.pack_start(scroll, True, True, 0)

        # Bottom action footer: "+ Add Stack", app name/version, and GOA connection status.
        bottom_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        bottom_box.set_margin_start(10)
        bottom_box.set_margin_end(10)
        bottom_box.set_margin_bottom(10)
        bottom_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)
        self._sidebar_footer = bottom_box

        self._add_stack_btn = Gtk.Button.new_with_label(f"+ {self._tr._('Add Stack')}")
        self._add_stack_btn.get_style_context().add_class("suggested-action")
        self._add_stack_btn.connect("clicked", self._on_add_stack_clicked)
        bottom_box.pack_start(self._add_stack_btn, False, False, 0)

        meta_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        version_lbl = Gtk.Label(label=f"Deck Kanban v{APP_VERSION}")
        version_lbl.set_xalign(0.0)
        version_lbl.get_style_context().add_class("deck-version-label")
        meta_box.pack_start(version_lbl, False, False, 0)

        self._sync_status_label = Gtk.Label(label=self._tr._("Connected via GNOME Online Accounts"))
        self._sync_status_label.set_xalign(0.0)
        self._sync_status_label.set_line_wrap(True)
        self._sync_status_label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self._sync_status_label.set_max_width_chars(28)
        self._sync_status_label.get_style_context().add_class("deck-sync-status-label")
        meta_box.pack_start(self._sync_status_label, False, False, 0)
        bottom_box.pack_start(meta_box, False, False, 0)

        sidebar.pack_end(bottom_box, False, False, 0)
        return sidebar

    def _on_sidebar_toggled(self, button: Gtk.ToggleButton) -> None:
        expanded = button.get_active()
        if expanded:
            self._sidebar_revealer.set_visible(True)
            self._sidebar_revealer.set_reveal_child(True)
            icon_name = self._pick_icon_name("pan-start-symbolic", "sidebar-show-symbolic", "view-list-symbolic")
            self._sidebar_toggle.set_tooltip_text(self._tr._("Collapse Boards Sidebar"))
        else:
            self._sidebar_revealer.set_reveal_child(False)
            icon_name = self._pick_icon_name("pan-end-symbolic", "sidebar-show-symbolic", "view-list-symbolic")
            self._sidebar_toggle.set_tooltip_text(self._tr._("Expand Boards Sidebar"))
        self._sidebar_toggle_icon.set_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
        GLib.timeout_add(220, self._rebuild_segment_overlay_idle)

    def _on_sidebar_revealed_changed(self, revealer: Gtk.Revealer, _pspec) -> None:
        if not revealer.get_reveal_child() and not revealer.get_child_revealed():
            revealer.set_visible(False)

    def _on_group_sidebar_toggled(self, button: Gtk.ToggleButton) -> None:
        if self._syncing_group_toggle:
            return
        expanded = button.get_active()
        self._board_view.set_group_sidebar_open(expanded)
        self._update_group_toggle_appearance(expanded)
        GLib.timeout_add(220, self._rebuild_segment_overlay_idle)

    def _update_group_toggle_appearance(self, expanded: bool) -> None:
        if expanded:
            icon_name = self._pick_icon_name("pan-end-symbolic", "view-column-symbolic", "view-list-symbolic")
            self._group_toggle.set_tooltip_text(self._tr._("Collapse Column Group"))
        else:
            icon_name = self._pick_icon_name("pan-start-symbolic", "view-column-symbolic", "view-list-symbolic")
            self._group_toggle.set_tooltip_text(self._tr._("Expand Column Group"))
        self._group_toggle_icon.set_from_icon_name(icon_name, Gtk.IconSize.BUTTON)

    def _on_group_toggle_drag_motion(self, _widget, ctx: Gdk.DragContext, _x: int, _y: int, time: int) -> bool:
        if self._board_view.is_dragging_stack():
            if not self._group_toggle.get_active():
                self._group_toggle.set_active(True)
            Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time)
            return True
        Gdk.drag_status(ctx, Gdk.DragAction.DEFAULT, time)
        return False

    def _on_group_toggle_dropped(
        self,
        _widget,
        _ctx,
        _x: int,
        _y: int,
        selection: Gtk.SelectionData,
        _info: int,
        _time: int,
    ) -> None:
        if self._active_board_id is None:
            return
        text = selection.get_text()
        if not text:
            return
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            return
        if data.get("type") != "stack":
            return
        try:
            source_stack_id = int(data["stack_id"])
        except (ValueError, KeyError, TypeError):
            return
        self._sync.park_stack_in_group(self._active_board_id, source_stack_id)

    def _on_board_group_state_changed(self, is_open: bool, parked_count: int) -> None:
        if parked_count > 0:
            self._group_toggle_count_label.set_text(str(parked_count))
            self._group_toggle_count_label.set_visible(True)
        else:
            self._group_toggle_count_label.set_visible(False)
        if self._group_toggle.get_active() != is_open:
            self._syncing_group_toggle = True
            try:
                self._group_toggle.set_active(is_open)
            finally:
                self._syncing_group_toggle = False
        self._update_group_toggle_appearance(is_open)

    def _on_segment_accel_activated(
        self,
        _accel_group: Gtk.AccelGroup,
        _acceleratable: Gtk.Widget,
        _keyval: int,
        _modifier: Gdk.ModifierType,
    ) -> bool:
        self._toggle_segment_overlay()
        return True

    def _on_window_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        """Fallback handler for Ctrl+Alt+Shift+N across German/English layouts & AltGr (Escape hides)."""
        state = event.state
        has_ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        has_shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        has_alt = bool(state & (Gdk.ModifierType.MOD1_MASK | Gdk.ModifierType.MOD5_MASK))
        is_n_key = (
            event.keyval in (Gdk.KEY_n, Gdk.KEY_N)
            or int(event.hardware_keycode) in self._n_keycodes
        )
        if has_ctrl and has_shift and has_alt and is_n_key:
            self._toggle_segment_overlay()
            return True
        if self._segment_overlay_active and event.keyval == Gdk.KEY_Escape:
            self._toggle_segment_overlay(False)
            return True
        return False

    def _toggle_segment_overlay(self, force_state: bool | None = None) -> None:
        now = time.monotonic()
        if force_state is None and (now - self._last_overlay_toggle_ts) < 0.08:
            return
        self._last_overlay_toggle_ts = now

        next_state = (not self._segment_overlay_active) if force_state is None else force_state
        self._segment_overlay_active = next_state
        self._header_segment_badge.set_visible(next_state)

        if next_state:
            self._header.get_style_context().add_class("deck-segment-outlined")
            self._segment_layer.set_visible(True)
            self._schedule_segment_overlay_refresh()
        else:
            self._clear_segment_overlay_widgets()
            self._header.get_style_context().remove_class("deck-segment-outlined")
            self._segment_layer.set_visible(False)

    def _clear_segment_overlay_widgets(self) -> None:
        for widget in self._outlined_segment_widgets:
            try:
                widget.get_style_context().remove_class("deck-segment-outlined")
            except Exception:
                pass
        self._outlined_segment_widgets.clear()
        for child in self._segment_layer.get_children():
            self._segment_layer.remove(child)
            child.destroy()

    def _on_window_size_allocate(self, _widget: Gtk.Widget, allocation: Gdk.Rectangle) -> None:
        size = (int(allocation.width), int(allocation.height))
        if size != self._last_overlay_size:
            self._last_overlay_size = size
            self._schedule_segment_overlay_refresh()

    def _schedule_segment_overlay_refresh(self) -> None:
        if not self._segment_overlay_active:
            return
        if self._segment_refresh_source_id is None:
            self._segment_refresh_source_id = GLib.idle_add(self._rebuild_segment_overlay_idle)

    def _rebuild_segment_overlay_idle(self) -> bool:
        self._segment_refresh_source_id = None
        if self._segment_overlay_active:
            self._rebuild_segment_overlay()
        return GLib.SOURCE_REMOVE

    def _assign_segment_ids(self) -> list[tuple[int, Gtk.Widget, str]]:
        """Assign deterministic internal sequential segment numbers to every UI segment."""
        self._header._deck_segment_id = 1  # type: ignore[attr-defined]
        segments: list[tuple[int, Gtk.Widget, str]] = []
        fixed: list[tuple[int, Gtk.Widget, str]] = [
            (2, self._sidebar_header, "tl"),
            (3, self._boards_scroll, "tr"),
            (4, self._sidebar_footer, "tr"),
            (5, self._board_view, "br"),
        ]
        for seg_id, widget, anchor in fixed:
            widget._deck_segment_id = seg_id  # type: ignore[attr-defined]
            segments.append((seg_id, widget, anchor))

        next_id = 6
        for row_widget in self._board_row_widgets:
            row_widget._deck_segment_id = next_id  # type: ignore[attr-defined]
            segments.append((next_id, row_widget, "rc"))
            next_id += 1

        for _kind, widget, anchor in self._board_view.get_segment_widgets():
            widget._deck_segment_id = next_id  # type: ignore[attr-defined]
            segments.append((next_id, widget, anchor))
            next_id += 1

        return segments

    def _rebuild_segment_overlay(self) -> None:
        """Render pure-GTK3 segment outlines and #N badges inside the click-through Gtk.Fixed layer."""
        self._clear_segment_overlay_widgets()
        if not self._segment_overlay_active:
            return

        segments = self._assign_segment_ids()
        overlay_alloc = self._window_overlay.get_allocation()
        max_w = max(1, overlay_alloc.width)
        max_h = max(1, overlay_alloc.height)
        visible_count = 1  # HeaderBar (#1)

        for seg_id, widget, anchor in segments:
            if not widget.get_visible() or not widget.get_mapped():
                continue
            coords = widget.translate_coordinates(self._window_overlay, 0, 0)
            if coords is None:
                continue
            x, y = coords
            alloc = widget.get_allocation()
            w, h = alloc.width, alloc.height
            if w <= 6 or h <= 6:
                continue

            widget.get_style_context().add_class("deck-segment-outlined")
            self._outlined_segment_widgets.append(widget)
            visible_count += 1

            badge = Gtk.Label(label=f"#{seg_id}")
            badge.get_style_context().add_class("deck-segment-badge")
            badge.show()
            est_w = 24 + len(str(seg_id)) * 7
            est_h = 20

            if anchor == "tr":
                bx = x + w - est_w - 3
                by = y + 3
            elif anchor == "br":
                bx = x + w - est_w - 3
                by = y + h - est_h - 3
            elif anchor == "rc":
                bx = x + w - est_w - 6
                by = y + (h - est_h) // 2
            else:
                bx = x + 3
                by = y + 3

            bx = max(2, min(int(bx), max_w - est_w - 2))
            by = max(2, min(int(by), max_h - est_h - 2))
            self._segment_layer.put(badge, bx, by)

        hud_text = (
            f"{self._tr._('Segment Overlay (Ctrl+Alt+Shift+N)')}  ·  "
            f"{visible_count} {self._tr._('segments')}"
        )
        hud = Gtk.Label(label=hud_text)
        hud.get_style_context().add_class("deck-segment-hud")
        hud.show()
        hud_w = min(max_w - 20, max(260, len(hud_text) * 8 + 28))
        hud_x = max(10, (max_w - hud_w) // 2)
        hud_y = max(10, max_h - 44)
        self._segment_layer.put(hud, int(hud_x), int(hud_y))
        self._segment_layer.show()

    def _on_add_stack_clicked(self, *_args) -> None:
        if self._active_board_id is not None:
            self._board_view.open_create_stack_dialog()

    def apply_system_theme(self, is_dark: bool, theme_name: str) -> None:
        """Sync GTK3 dark preference directly with Linux Mint system settings."""
        gtk_settings = Gtk.Settings.get_default()
        if gtk_settings is not None:
            gtk_settings.set_property("gtk-application-prefer-dark-theme", is_dark)
        GLib.idle_add(self._sync_frame_color)
        LOG.debug("Applied GTK3 system theme: %s (dark=%s)", theme_name, is_dark)

    def _on_sync_event(self, event_name: str, payload: Any) -> None:
        if event_name == "boards-loaded":
            self._populate_boards(payload)
        elif event_name == "stacks-loaded":
            self._active_board_id = int(payload["board_id"])
            self._update_header_title()
            self._update_active_board_button_styles()
            self._board_view.render_stacks(self._active_board_id, payload["stacks"])
            if self._pending_focus_card is not None:
                target_board_id, target_card_id = self._pending_focus_card
                if target_board_id == self._active_board_id:
                    if self._board_view.focus_and_expand_card(target_card_id):
                        self._pending_focus_card = None
        elif event_name == "search-index-updated":
            if len(self._search_entry.get_text().strip()) >= 2 and self._search_popover.get_visible():
                self._refresh_search_results()
        elif event_name == "api-error":
            self._error_label.set_text(str(payload))
            self._error_bar.set_visible(True)
        elif event_name == "sync-status":
            state = payload.get("state", "")
            subtitle_map = {
                "connected": self._tr._("Connected via GNOME Online Accounts"),
                "syncing": self._tr._("Synchronizing..."),
                "offline_cache": self._tr._("Offline Cache (SQLite WAL)"),
                "unconfigured": self._tr._("No Nextcloud account in Online Accounts"),
            }
            self._sync_status_label.set_text(subtitle_map.get(state, ""))

    def _update_header_title(self) -> None:
        board = next((b for b in self._boards if int(b["id"]) == self._active_board_id), None)
        if board is not None:
            self._window.set_title(f"{board.get('title', 'Deck Kanban')} — Deck Kanban")
        else:
            self._window.set_title(f"Deck Kanban v{APP_VERSION}")

    def _update_active_board_button_styles(self) -> None:
        """Keep the active selection border synchronized with the active colored board button."""
        for bid, box in self._board_row_boxes.items():
            ctx = box.get_style_context()
            if bid == self._active_board_id:
                ctx.add_class("deck-board-row-active")
            else:
                ctx.remove_class("deck-board-row-active")

    def _cancel_board_gap_clear_timer(self) -> None:
        if self._board_gap_clear_timer_id is not None:
            GLib.source_remove(self._board_gap_clear_timer_id)
            self._board_gap_clear_timer_id = None

    def _schedule_board_gap_clear(self) -> None:
        self._cancel_board_gap_clear_timer()
        self._board_gap_clear_timer_id = GLib.timeout_add(180, self._clear_board_drop_gap_idle)

    def _clear_board_drop_gap_idle(self) -> bool:
        self._board_gap_clear_timer_id = None
        self._set_active_board_drop_slot(None)
        return GLib.SOURCE_REMOVE

    def _set_active_board_drop_slot(self, slot_idx: int | None) -> None:
        if slot_idx is not None and self._dragging_board_id in self._ordered_board_ids:
            src_idx = self._ordered_board_ids.index(self._dragging_board_id)
            if slot_idx == src_idx or slot_idx == src_idx + 1:
                slot_idx = None
        if slot_idx == self._active_board_drop_slot:
            return
        self._active_board_drop_slot = slot_idx
        for idx, gap_row in enumerate(self._board_gap_rows):
            gap_row.set_visible(slot_idx is not None and idx == slot_idx)

    def _build_board_drop_gap_row(self, slot_idx: int) -> Gtk.ListBoxRow:
        gap_row = Gtk.ListBoxRow()
        gap_row.set_activatable(False)
        gap_row.set_selectable(False)
        gap_row.set_can_focus(False)
        gap_row.set_margin_start(5)
        gap_row.set_margin_end(5)
        gap_row.set_margin_top(2)
        gap_row.set_margin_bottom(2)

        gap_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        gap_box.set_size_request(-1, 22)
        gap_box.get_style_context().add_class("deck-board-drop-gap")
        gap_row.add(gap_box)
        gap_row.show_all()
        gap_row.set_no_show_all(True)
        gap_row.set_visible(False)

        gap_row.drag_dest_set(
            Gtk.DestDefaults.ALL,
            [DRAG_TARGET_CARD],
            Gdk.DragAction.MOVE,
        )
        gap_row.connect("drag-motion", self._on_board_gap_drag_motion, slot_idx)
        gap_row.connect("drag-leave", self._on_board_gap_drag_leave)
        gap_row.connect("drag-data-received", self._on_board_gap_dropped, slot_idx)
        return gap_row

    def _finish_board_drag(self) -> None:
        self._cancel_board_gap_clear_timer()
        if self._dragging_board_box is not None:
            try:
                self._dragging_board_box.get_style_context().remove_class("deck-board-dragging")
            except Exception:
                pass
        self._dragging_board_box = None
        self._dragging_board = False
        self._dragging_board_id = None
        self._set_active_board_drop_slot(None)

    def _commit_board_reorder_at_slot(self, source_board_id: int, insert_slot: int) -> None:
        visible_ids = [int(b["id"]) for b in self._boards if not b.get("deletedAt")]
        if source_board_id not in visible_ids:
            return
        src_idx = visible_ids.index(source_board_id)
        remaining = [bid for bid in visible_ids if bid != source_board_id]
        target_idx = insert_slot - (1 if src_idx < insert_slot else 0)
        target_idx = max(0, min(len(remaining), target_idx))
        if target_idx == src_idx:
            return
        remaining.insert(target_idx, source_board_id)
        self._sync.reorder_boards(remaining)

    def _populate_boards(self, boards: list[dict[str, Any]]) -> None:
        """Rebuild the left 'My Boards' ListBox with full board-colored buttons, 5px margins, and Row-Gaps."""
        self._boards = boards
        self._populating_boards = True
        try:
            self._finish_board_drag()
            self._board_row_widgets.clear()
            self._board_row_boxes.clear()
            self._board_gap_rows.clear()
            self._ordered_board_ids.clear()
            for child in self._boards_listbox.get_children():
                self._boards_listbox.remove(child)
                child.destroy()

            visible_boards = [b for b in boards if not b.get("deletedAt")]
            self._board_view.set_boards(visible_boards)
            self._ordered_board_ids = [int(b["id"]) for b in visible_boards]
            selected_row: Gtk.ListBoxRow | None = None
            board_css_rules: list[str] = []

            if visible_boards:
                first_gap = self._build_board_drop_gap_row(0)
                self._board_gap_rows.append(first_gap)
                self._boards_listbox.add(first_gap)

            for board_idx, board in enumerate(visible_boards):
                board_id = int(board["id"])
                bg_hex = normalize_board_hex(board.get("color"))
                fg_hex = contrast_fg_for_hex(bg_hex)
                border_idle = "rgba(0, 0, 0, 0.28)" if fg_hex == "#FFFFFF" else "rgba(0, 0, 0, 0.22)"
                board_css_rules.append(
                    f"""
                    .deck-board-bg-{board_id} {{
                        background-color: {bg_hex};
                        background-image: none;
                        color: {fg_hex};
                        border: 1px solid {border_idle};
                    }}
                    .deck-board-bg-{board_id} label,
                    .deck-board-bg-{board_id} image {{
                        color: {fg_hex};
                    }}
                    .deck-board-bg-{board_id}.deck-board-row-active {{
                        border: 1px solid {fg_hex};
                        box-shadow: none;
                    }}
                    .deck-board-bg-{board_id}.deck-board-row-active label {{
                        font-weight: 700;
                    }}
                    """
                )

                row = Gtk.ListBoxRow()
                row.board_id = board_id  # type: ignore[attr-defined]
                row.set_margin_start(5)
                row.set_margin_end(5)
                row.set_margin_top(3)
                row.set_margin_bottom(3)

                drag_box = Gtk.EventBox()
                drag_box.set_visible_window(False)
                drag_box.set_above_child(True)
                drag_box.add_events(
                    Gdk.EventMask.BUTTON_PRESS_MASK
                    | Gdk.EventMask.BUTTON_RELEASE_MASK
                    | Gdk.EventMask.POINTER_MOTION_MASK
                )
                drag_box.set_tooltip_text(self._tr._("Drag to reorder boards"))

                row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                row_ctx = row_box.get_style_context()
                row_ctx.add_class("deck-board-row")
                row_ctx.add_class(f"deck-board-bg-{board_id}")

                board_icon_name = self._pick_icon_name(
                    "view-grid-symbolic",
                    "view-paged-symbolic",
                    "folder-symbolic",
                )
                board_icon = Gtk.Image.new_from_icon_name(board_icon_name, Gtk.IconSize.MENU)
                board_icon.set_opacity(0.88)
                row_box.pack_start(board_icon, False, False, 0)

                suffix = f" ({self._tr._('Archived')})" if board.get("archived") else ""
                name_lbl = Gtk.Label(label=f"{board.get('title', '')}{suffix}")
                name_lbl.set_xalign(0.0)
                name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                row_box.pack_start(name_lbl, True, True, 0)

                drag_box.add(row_box)
                row.add(drag_box)

                # Enable Drag-and-Drop board reordering with live Row-Gaps while keeping single-click intact.
                drag_box.drag_source_set(
                    Gdk.ModifierType.BUTTON1_MASK,
                    [DRAG_TARGET_CARD],
                    Gdk.DragAction.MOVE,
                )
                drag_box.connect("drag-begin", self._on_board_drag_begin, board_id, row_box)
                drag_box.connect("drag-end", self._on_board_drag_end)
                drag_box.connect("drag-failed", self._on_board_drag_failed)
                drag_box.connect("drag-data-get", self._on_board_drag_get, board_id)
                drag_box.connect("button-release-event", self._on_board_button_release, row)

                # Accept dragged boards (Row-Gap manual sorting) and dragged cards (cross-board move).
                for drop_target in (row, drag_box):
                    drop_target.drag_dest_set(
                        Gtk.DestDefaults.ALL,
                        [DRAG_TARGET_CARD],
                        Gdk.DragAction.MOVE,
                    )
                    drop_target.connect("drag-motion", self._on_board_drag_motion, row_box, board_idx)
                    drop_target.connect("drag-leave", self._on_board_drag_leave, row_box)
                    drop_target.connect(
                        "drag-data-received",
                        self._on_board_drop_received,
                        board_id,
                        board_idx,
                        row_box,
                    )

                self._boards_listbox.add(row)
                self._board_row_widgets.append(row)
                self._board_row_boxes[board_id] = row_box

                after_gap = self._build_board_drop_gap_row(board_idx + 1)
                self._board_gap_rows.append(after_gap)
                self._boards_listbox.add(after_gap)

                if self._active_board_id == board_id:
                    selected_row = row

            self._boards_css_provider.load_from_data("\n".join(board_css_rules).encode("utf-8"))
            self._boards_listbox.show_all()

            if selected_row is None and self._board_row_widgets:
                first_row = self._board_row_widgets[0]
                if isinstance(first_row, Gtk.ListBoxRow):
                    selected_row = first_row
                    self._active_board_id = int(selected_row.board_id)  # type: ignore[attr-defined]

            if selected_row is not None:
                self._boards_listbox.select_row(selected_row)
            self._update_active_board_button_styles()
            self._update_header_title()
            self._schedule_segment_overlay_refresh()
        finally:
            self._populating_boards = False

    def _on_board_drag_begin(
        self,
        _widget,
        context: Gdk.DragContext,
        board_id: int,
        row_box: Gtk.Box,
    ) -> None:
        self._dragging_board = True
        self._dragging_board_id = board_id
        self._dragging_board_box = row_box
        row_box.get_style_context().add_class("deck-board-dragging")
        Gtk.drag_set_icon_name(context, "view-list-symbolic", 0, 0)

    def _on_board_drag_end(self, _widget, _context: Gdk.DragContext) -> None:
        self._finish_board_drag()

    def _on_board_drag_failed(self, _widget, _context: Gdk.DragContext, _result) -> bool:
        self._finish_board_drag()
        return False

    @staticmethod
    def _on_board_drag_get(
        _widget,
        _ctx,
        selection: Gtk.SelectionData,
        _info: int,
        _time: int,
        board_id: int,
    ) -> None:
        payload = json.dumps({"type": "board", "board_id": board_id})
        selection.set_text(payload, -1)

    def _on_board_button_release(
        self,
        _widget,
        event: Gdk.EventButton,
        row: Gtk.ListBoxRow,
    ) -> bool:
        if event.button == 1 and not self._dragging_board:
            self._boards_listbox.select_row(row)
        return False

    def _on_board_gap_drag_motion(
        self,
        _widget,
        ctx: Gdk.DragContext,
        _x: int,
        _y: int,
        time: int,
        slot_idx: int,
    ) -> bool:
        Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time)
        if self._dragging_board_id is not None:
            self._cancel_board_gap_clear_timer()
            self._set_active_board_drop_slot(slot_idx)
        return True

    def _on_board_gap_drag_leave(self, _widget, _ctx, _time: int) -> None:
        if self._dragging_board_id is not None:
            self._schedule_board_gap_clear()

    def _on_board_gap_dropped(
        self,
        _widget,
        _ctx,
        _x: int,
        _y: int,
        selection: Gtk.SelectionData,
        _info: int,
        _time: int,
        slot_idx: int,
    ) -> None:
        self._finish_board_drag()
        text = selection.get_text()
        if not text:
            return
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            return
        if data.get("type") != "board":
            return
        try:
            source_board_id = int(data["board_id"])
        except (ValueError, KeyError, TypeError):
            return
        self._commit_board_reorder_at_slot(source_board_id, slot_idx)

    def _on_board_drag_motion(
        self,
        widget: Gtk.Widget,
        ctx: Gdk.DragContext,
        _x: int,
        y: int,
        time: int,
        row_box: Gtk.Box,
        board_idx: int,
    ) -> bool:
        Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time)
        if self._dragging_board_id is not None:
            self._cancel_board_gap_clear_timer()
            coords = widget.translate_coordinates(row_box, 0, y)
            box_y = coords[1] if coords is not None else y
            box_h = max(1, row_box.get_allocated_height())
            slot_idx = board_idx if box_y < (box_h / 2.0) else board_idx + 1
            self._set_active_board_drop_slot(slot_idx)
            row_box.get_style_context().remove_class("deck-board-drop")
        else:
            row_box.get_style_context().add_class("deck-board-drop")
        return True

    def _on_board_drag_leave(self, _widget, _ctx, _time: int, row_box: Gtk.Box) -> None:
        row_box.get_style_context().remove_class("deck-board-drop")
        if self._dragging_board_id is not None:
            self._schedule_board_gap_clear()

    def _on_board_drop_received(
        self,
        widget: Gtk.Widget,
        _ctx,
        _x: int,
        y: int,
        selection: Gtk.SelectionData,
        _info: int,
        _time: int,
        target_board_id: int,
        board_idx: int,
        row_box: Gtk.Box,
    ) -> None:
        row_box.get_style_context().remove_class("deck-board-drop")
        text = selection.get_text()
        if not text:
            self._finish_board_drag()
            return
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            self._finish_board_drag()
            return

        drag_type = data.get("type", "card")
        if drag_type == "board":
            coords = widget.translate_coordinates(row_box, 0, y)
            box_y = coords[1] if coords is not None else y
            box_h = max(1, row_box.get_allocated_height())
            fallback_slot = board_idx if box_y < (box_h / 2.0) else board_idx + 1
            chosen_slot = (
                self._active_board_drop_slot
                if self._active_board_drop_slot is not None
                else fallback_slot
            )
            self._finish_board_drag()
            try:
                source_board_id = int(data["board_id"])
            except (ValueError, KeyError, TypeError):
                return
            self._commit_board_reorder_at_slot(source_board_id, chosen_slot)
            return

        if drag_type != "card":
            return

        try:
            source_board_id = int(data.get("board_id", self._active_board_id or -1))
            source_stack_id = int(data["stack_id"])
            card_id = int(data["card_id"])
        except (ValueError, KeyError, TypeError):
            return

        if source_board_id > 0 and source_board_id != target_board_id:
            self._sync.move_card_to_board(
                source_board_id=source_board_id,
                source_stack_id=source_stack_id,
                card_id=card_id,
                target_board_id=target_board_id,
            )

    def _on_board_row_selected(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._populating_boards or row is None:
            return
        board_id = int(getattr(row, "board_id", -1))
        if board_id > 0 and board_id != self._active_board_id:
            self._active_board_id = board_id
            self._update_active_board_button_styles()
            self._update_header_title()
            self._sync.select_board(board_id)

    @staticmethod
    def _highlight_pango_term(text: str, query: str) -> str:
        """Safely escape text for Pango markup and bold case-insensitive occurrences of all query terms."""
        terms = sorted({t for t in query.strip().split() if t}, key=len, reverse=True)
        if not terms:
            return GLib.markup_escape_text(text)
        pattern = re.compile("|".join(re.escape(t) for t in terms), re.IGNORECASE)
        parts: list[str] = []
        last_end = 0
        for match in pattern.finditer(text):
            if match.start() > last_end:
                parts.append(GLib.markup_escape_text(text[last_end:match.start()]))
            parts.append(f"<u><b>{GLib.markup_escape_text(match.group(0))}</b></u>")
            last_end = match.end()
        if last_end < len(text):
            parts.append(GLib.markup_escape_text(text[last_end:]))
        return "".join(parts)

    def _cancel_search_close_timer(self) -> None:
        if self._search_close_timer_id is not None:
            GLib.source_remove(self._search_close_timer_id)
            self._search_close_timer_id = None

    def _update_active_search_highlight(self) -> None:
        for idx, btn in enumerate(self._search_result_buttons):
            ctx = btn.get_style_context()
            if idx == self._active_search_index:
                ctx.add_class("deck-search-result-active")
            else:
                ctx.remove_class("deck-search-result-active")

    def _refresh_search_results(self) -> None:
        query = self._search_entry.get_text().strip()
        for child in self._search_results_box.get_children():
            self._search_results_box.remove(child)
            child.destroy()
        self._search_result_buttons = []
        self._active_search_index = 0

        # Show suggestion list only once at least 2 characters have been entered.
        if len(query) < 2:
            self._search_results = []
            self._search_popover.popdown()
            return

        hits = self._sync.search_all_boards(query)
        self._search_results = hits

        if not hits:
            self._search_count_label.set_visible(False)
            empty_lbl = Gtk.Label(label=self._tr._("No matching cards found"))
            empty_lbl.set_xalign(0.0)
            empty_lbl.get_style_context().add_class("deck-search-empty")
            self._search_results_box.pack_start(empty_lbl, False, False, 0)
        else:
            count_fmt = self._tr._("%d suggestion") if len(hits) == 1 else self._tr._("%d suggestions")
            self._search_count_label.set_text(count_fmt % len(hits))
            self._search_count_label.set_visible(True)
            for idx, hit in enumerate(hits):
                board_id = int(hit["board_id"])
                card_id = int(hit["card_id"])
                term = str(hit["matched_term"])
                board_markup = self._highlight_pango_term(str(hit["board_title"]), term)
                stack_markup = self._highlight_pango_term(str(hit["stack_title"]), term)
                title_markup = self._highlight_pango_term(str(hit["card_title"]), term)
                if hit.get("matched_in") == "description" and hit.get("snippet"):
                    snippet_markup = self._highlight_pango_term(str(hit["snippet"]), term)
                    label_markup = (
                        f'<span weight="bold">{board_markup}</span> - {stack_markup} - {title_markup} ({snippet_markup})'
                    )
                else:
                    label_markup = f'<span weight="bold">{board_markup}</span> - {stack_markup} - {title_markup}'

                lbl = Gtk.Label()
                lbl.set_markup(label_markup)
                lbl.set_xalign(0.0)
                lbl.set_hexpand(True)
                lbl.set_ellipsize(Pango.EllipsizeMode.END)

                btn = Gtk.Button()
                btn.set_relief(Gtk.ReliefStyle.NONE)
                btn.set_can_focus(False)
                btn.get_style_context().add_class("deck-search-result-btn")
                if idx == 0:
                    btn.get_style_context().add_class("deck-search-result-active")
                btn.add(lbl)
                btn.connect(
                    "clicked",
                    lambda _b, bid=board_id, cid=card_id: self._jump_to_search_hit(bid, cid),
                )
                self._search_results_box.pack_start(btn, False, False, 0)
                self._search_result_buttons.append(btn)

        # Explicitly show the popover container and scrolled window (they sit outside window.show_all).
        self._search_popover_box.show_all()
        if not hits:
            self._search_count_label.set_visible(False)
        if not self._search_popover.get_visible():
            self._search_popover.popup()
        self._search_entry.grab_focus_without_selecting()

    def _on_search_changed(self, _entry: Gtk.SearchEntry) -> None:
        self._cancel_search_close_timer()
        self._refresh_search_results()

    def _on_search_focus_in(self, _entry: Gtk.SearchEntry, _event) -> bool:
        self._cancel_search_close_timer()
        if len(self._search_entry.get_text().strip()) >= 2:
            self._refresh_search_results()
        return False

    def _on_search_focus_out(self, _entry: Gtk.SearchEntry, _event) -> bool:
        self._cancel_search_close_timer()
        # Delay dismissal slightly so clicking a suggestion button inside the popover fires first.
        self._search_close_timer_id = GLib.timeout_add(160, self._close_search_if_unfocused)
        return False

    def _close_search_if_unfocused(self) -> bool:
        self._search_close_timer_id = None
        if not self._search_entry.has_focus():
            self._search_popover.popdown()
        return GLib.SOURCE_REMOVE

    def _on_search_key_press(self, _entry: Gtk.SearchEntry, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self._search_popover.popdown()
            return True
        if not self._search_results or not self._search_popover.get_visible():
            return False
        if event.keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
            self._active_search_index = (self._active_search_index + 1) % len(self._search_results)
            self._update_active_search_highlight()
            return True
        if event.keyval in (Gdk.KEY_Up, Gdk.KEY_KP_Up):
            self._active_search_index = (self._active_search_index - 1) % len(self._search_results)
            self._update_active_search_highlight()
            return True
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            idx = min(self._active_search_index, len(self._search_results) - 1)
            chosen = self._search_results[idx]
            self._jump_to_search_hit(int(chosen["board_id"]), int(chosen["card_id"]))
            return True
        return False

    def _on_search_stop(self, _entry: Gtk.SearchEntry) -> None:
        self._cancel_search_close_timer()
        self._search_popover.popdown()

    def _on_search_activate(self, _entry: Gtk.SearchEntry) -> None:
        if self._search_results:
            idx = min(self._active_search_index, len(self._search_results) - 1)
            chosen = self._search_results[idx]
            self._jump_to_search_hit(int(chosen["board_id"]), int(chosen["card_id"]))

    def _jump_to_search_hit(self, board_id: int, card_id: int) -> None:
        """Navigate directly to the target board and expand/scroll to the searched card."""
        self._cancel_search_close_timer()
        self._search_popover.popdown()
        self._search_entry.set_text("")
        self._search_results = []
        self._search_result_buttons = []
        self._active_search_index = 0
        self._pending_focus_card = (board_id, card_id)

        if board_id == self._active_board_id:
            if self._board_view.focus_and_expand_card(card_id):
                self._pending_focus_card = None
            return

        self._active_board_id = board_id
        self._populating_boards = True
        try:
            for row in self._boards_listbox.get_children():
                if int(getattr(row, "board_id", -1)) == board_id:
                    self._boards_listbox.select_row(row)
                    break
        finally:
            self._populating_boards = False

        self._update_active_board_button_styles()
        self._update_header_title()
        self._sync.select_board(board_id)

    def _build_board_color_section(
        self,
        initial_hex: str,
        title_entry: Gtk.Entry,
    ) -> tuple[Gtk.Box, Callable[[], str]]:
        """Build a reusable Nextcloud Deck board color picker with presets, custom chooser, and preview."""
        selected = {"hex": normalize_board_hex(initial_hex)}

        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        color_lbl = Gtk.Label(label=self._tr._("Board Color"))
        color_lbl.set_xalign(0.0)
        container.pack_start(color_lbl, False, False, 0)

        # Live preview mirroring how the colored board button appears in the sidebar.
        preview_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        preview_box.get_style_context().add_class("deck-board-preview")
        preview_icon = Gtk.Image.new_from_icon_name(
            self._pick_icon_name("view-grid-symbolic", "folder-symbolic"),
            Gtk.IconSize.MENU,
        )
        preview_lbl = Gtk.Label(label=title_entry.get_text().strip() or self._tr._("Board title"))
        preview_lbl.set_xalign(0.0)
        preview_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        preview_box.pack_start(preview_icon, False, False, 0)
        preview_box.pack_start(preview_lbl, True, True, 0)
        container.pack_start(preview_box, False, False, 0)

        preview_providers = [Gtk.CssProvider(), Gtk.CssProvider(), Gtk.CssProvider()]
        for w, prov in zip((preview_box, preview_icon, preview_lbl), preview_providers):
            w.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_USER)

        swatch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        swatch_buttons: list[tuple[str, Gtk.Button]] = []

        custom_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        custom_lbl = Gtk.Label(label=self._tr._("Custom Color"))
        custom_lbl.set_xalign(0.0)
        custom_row.pack_start(custom_lbl, False, False, 0)

        color_button = Gtk.ColorButton()
        color_button.set_use_alpha(False)
        custom_row.pack_start(color_button, False, False, 0)

        hex_lbl = Gtk.Label(label=selected["hex"])
        hex_lbl.set_xalign(0.0)
        custom_row.pack_start(hex_lbl, True, True, 0)

        syncing_color = {"busy": False}

        def _apply_preview() -> None:
            bg = selected["hex"]
            fg = contrast_fg_for_hex(bg)
            preview_providers[0].load_from_data(
                f"* {{ background-color: {bg}; background-image: none; color: {fg}; border-radius: 5px; padding: 8px 10px; }}".encode("utf-8")
            )
            fg_css = f"* {{ color: {fg}; }}".encode("utf-8")
            preview_providers[1].load_from_data(fg_css)
            preview_providers[2].load_from_data(fg_css)
            preview_lbl.set_text(title_entry.get_text().strip() or self._tr._("Board title"))
            hex_lbl.set_text(bg)
            for sw_hex, btn in swatch_buttons:
                ctx = btn.get_style_context()
                if sw_hex.upper() == bg.upper():
                    ctx.add_class("deck-color-swatch-active")
                    btn.set_label("✓")
                else:
                    ctx.remove_class("deck-color-swatch-active")
                    btn.set_label("")

        def _set_color(new_hex: str, sync_chooser: bool = True) -> None:
            selected["hex"] = normalize_board_hex(new_hex)
            if sync_chooser:
                syncing_color["busy"] = True
                try:
                    rgba = Gdk.RGBA()
                    if rgba.parse(selected["hex"]):
                        color_button.set_rgba(rgba)
                finally:
                    syncing_color["busy"] = False
            _apply_preview()

        for palette_hex in BOARD_COLOR_PALETTE:
            btn = Gtk.Button(label="")
            btn.get_style_context().add_class("deck-color-swatch")
            btn.set_tooltip_text(palette_hex)
            fg = contrast_fg_for_hex(palette_hex)
            prov = Gtk.CssProvider()
            prov.load_from_data(
                f"button {{ background-color: {palette_hex}; background-image: none; color: {fg}; font-weight: 700; }}".encode("utf-8")
            )
            btn.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_USER)
            btn.connect("clicked", lambda _b, h=palette_hex: _set_color(h, sync_chooser=True))
            swatch_buttons.append((palette_hex, btn))
            swatch_row.pack_start(btn, False, False, 0)

        def _on_custom_color_set(cb: Gtk.ColorButton) -> None:
            if syncing_color["busy"]:
                return
            rgba = cb.get_rgba()
            r = max(0, min(255, round(rgba.red * 255)))
            g = max(0, min(255, round(rgba.green * 255)))
            b = max(0, min(255, round(rgba.blue * 255)))
            _set_color(f"#{r:02X}{g:02X}{b:02X}", sync_chooser=False)

        color_button.connect("color-set", _on_custom_color_set)
        title_entry.connect("changed", lambda *_: _apply_preview())

        container.pack_start(swatch_row, False, False, 0)
        container.pack_start(custom_row, False, False, 0)
        _set_color(selected["hex"], sync_chooser=True)

        return container, lambda: selected["hex"]

    def _on_new_board_clicked(self, *_args) -> None:
        dialog = Gtk.Dialog(
            title=self._tr._("New Board"),
            transient_for=self._window,
            flags=Gtk.DialogFlags.MODAL,
        )
        dialog.set_default_size(400, -1)
        dialog.add_button(self._tr._("Cancel"), Gtk.ResponseType.CANCEL)
        save_btn = dialog.add_button(self._tr._("Save"), Gtk.ResponseType.OK)
        save_btn.get_style_context().add_class("suggested-action")

        area = dialog.get_content_area()
        area.set_spacing(10)
        area.set_margin_start(14)
        area.set_margin_end(14)
        area.set_margin_top(12)
        area.set_margin_bottom(12)

        entry = Gtk.Entry()
        entry.set_placeholder_text(self._tr._("Board title"))
        entry.set_activates_default(True)
        area.pack_start(entry, False, False, 0)

        color_section, get_selected_color = self._build_board_color_section("#1E8E5A", entry)
        area.pack_start(color_section, False, False, 0)

        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()

        if dialog.run() == Gtk.ResponseType.OK:
            title = entry.get_text().strip()
            if title:
                self._sync.create_board(title=title, color=get_selected_color())
        dialog.destroy()

    def _on_edit_board_clicked(self, *_args) -> None:
        board = next((b for b in self._boards if int(b["id"]) == self._active_board_id), None)
        if board is None:
            return

        dialog = Gtk.Dialog(
            title=self._tr._("Edit Board"),
            transient_for=self._window,
            flags=Gtk.DialogFlags.MODAL,
        )
        dialog.set_default_size(400, -1)
        dialog.add_button(self._tr._("Delete Board"), Gtk.ResponseType.REJECT)
        dialog.add_button(self._tr._("Cancel"), Gtk.ResponseType.CANCEL)
        save_btn = dialog.add_button(self._tr._("Save"), Gtk.ResponseType.OK)
        save_btn.get_style_context().add_class("suggested-action")

        area = dialog.get_content_area()
        area.set_spacing(10)
        area.set_margin_start(14)
        area.set_margin_end(14)
        area.set_margin_top(12)
        area.set_margin_bottom(12)

        entry = Gtk.Entry()
        entry.set_text(str(board.get("title", "")))
        entry.set_activates_default(True)
        area.pack_start(entry, False, False, 0)

        color_section, get_selected_color = self._build_board_color_section(
            str(board.get("color") or "#1E8E5A"),
            entry,
        )
        area.pack_start(color_section, False, False, 0)

        archive_check = Gtk.CheckButton.new_with_label(self._tr._("Archived"))
        archive_check.set_active(bool(board.get("archived", False)))
        area.pack_start(archive_check, False, False, 0)

        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()

        response = dialog.run()
        board_id = int(board["id"])
        if response == Gtk.ResponseType.OK:
            new_title = entry.get_text().strip() or str(board.get("title", ""))
            self._sync.update_board(
                board_id=board_id,
                title=new_title,
                color=get_selected_color(),
                archived=archive_check.get_active(),
            )
        elif response == Gtk.ResponseType.REJECT:
            self._last_deleted_board_id = board_id
            self._undo_label.set_text(f"{self._tr._('Board deleted')}: {board.get('title', '')}")
            self._undo_bar.set_visible(True)
            self._sync.delete_board(board_id=board_id)
        dialog.destroy()

    def _on_undo_bar_response(self, _bar: Gtk.InfoBar, response_id: int) -> None:
        if response_id == Gtk.ResponseType.APPLY and self._last_deleted_board_id is not None:
            self._sync.undo_delete_board(self._last_deleted_board_id)
        self._last_deleted_board_id = None
        self._undo_bar.set_visible(False)

    def _on_delete_event(self, *_args) -> bool:
        self.hide_window()
        self._sync.set_active_foreground(False)
        return True

    def _clear_keep_above(self) -> bool:
        self._window.set_keep_above(False)
        return GLib.SOURCE_REMOVE

    def present_window(self, timestamp: int = 0) -> None:
        """Raise and focus the GTK3 window reliably in the foreground on Cinnamon/Muffin."""
        self._window.deiconify()
        self._window.show_all()

        gdk_win = self._window.get_window()
        ts = int(timestamp) if timestamp else 0
        if ts == 0 and gdk_win is not None:
            try:
                gi.require_version("GdkX11", "3.0")
                from gi.repository import GdkX11

                if isinstance(gdk_win, GdkX11.X11Window):
                    ts = int(GdkX11.x11_get_server_time(gdk_win))
            except Exception:
                ts = Gdk.CURRENT_TIME

        # Brief keep-above pulse guarantees raising over active apps under Muffin FSP.
        self._window.set_keep_above(True)
        if gdk_win is not None:
            gdk_win.raise_()
            gdk_win.focus(ts)
        self._window.present_with_time(ts)
        GLib.timeout_add(150, self._clear_keep_above)

    def hide_window(self) -> None:
        self._window.hide()

    def is_visible_window(self) -> bool:
        return bool(self._window.get_visible())

    def is_active_window(self) -> bool:
        return bool(self._window.is_active())
