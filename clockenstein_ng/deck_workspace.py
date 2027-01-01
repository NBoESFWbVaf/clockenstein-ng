"""Embedded GTK3 Deck Kanban workspace page for clockenstein-ng.

Integrates the full Nextcloud Deck Kanban engine (GOA authentication, async
Libsoup 3.0 REST API, SQLite WAL offline cache, WIP 'Zu klären' split,
collapsible right column grouping panel, cross-board live search, Nextcloud
Markdown editor, and plugin engine) directly inside ClockensteinWindow.
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

from clockenstein_ng.deck_kanban import APP_VERSION as DECK_VERSION
from clockenstein_ng.deck_kanban.core.cache import LocalCache
from clockenstein_ng.deck_kanban.core.deck_api import DeckApiClient
from clockenstein_ng.deck_kanban.core.goa_client import GoaNextcloudClient, NextcloudAccount
from clockenstein_ng.deck_kanban.core.i18n import setup_i18n
from clockenstein_ng.deck_kanban.core.sync_engine import SyncEngine
from clockenstein_ng.deck_kanban.plugins.manager import PluginManager
from clockenstein_ng.deck_kanban.ui.gtk3.board_view import DRAG_TARGET_CARD, KanbanBoardViewGtk3
from clockenstein_ng.deck_kanban.ui.gtk3.window import (
    BOARD_COLOR_PALETTE,
    MINT_CSS,
    contrast_fg_for_hex,
    normalize_board_hex,
)

LOG = logging.getLogger("clockenstein_ng.deck")

CLOCKENSTEIN_DECK_CSS = b"""
/* Harmonisiert das integrierte Deck Kanban farblich mit clockenstein-ng/theme.py
   (@theme_base_color, @theme_bg_color, @borders und Emerald-Akzent #1E8E5A). */
.deck-embedded-toolbar {
    padding: 8px 14px;
    border-bottom: 1px solid @borders;
    background-color: @theme_base_color;
}
.deck-sidebar {
    background-color: @theme_base_color;
    border-right: 1px solid @borders;
}
.deck-sidebar-embedded {
    background-color: transparent;
    border-right: none;
}
.deck-group-sidebar {
    background-color: @theme_base_color;
    border-left: 1px solid @borders;
}
.deck-column {
    border-radius: 8px;
    background-color: @theme_base_color;
    border: 1px solid @borders;
}
.deck-column-header {
    background-color: @theme_bg_color;
    color: @theme_fg_color;
    border-bottom: 1px solid @borders;
    border-radius: 7px 7px 0 0;
}
.deck-column-drop {
    border-color: #1E8E5A;
    background-color: alpha(#1E8E5A, 0.12);
}
.deck-card {
    border-radius: 8px;
    border: 1px solid @borders;
    background-color: @theme_base_color;
}
.deck-card:hover,
.deck-card-active {
    border: 1px solid #1E8E5A;
}
.deck-card-header {
    background-color: alpha(@theme_bg_color, 0.72);
    color: @theme_fg_color;
    border-radius: 7px;
}
.deck-card-header-top,
.deck-card-header-expanded {
    border-radius: 7px 7px 0 0;
}
.deck-card-drop-gap,
.deck-stack-drop-gap,
.deck-board-drop-gap {
    border-radius: 6px;
    border: 2px dashed #1E8E5A;
    background-color: alpha(#1E8E5A, 0.14);
}
.deck-board-drop {
    border: 1px dashed #1E8E5A;
    border-radius: 6px;
}
.deck-group-drop {
    background-color: alpha(#1E8E5A, 0.12);
    border-left: 2px dashed #1E8E5A;
}
.deck-group-toggle-count {
    color: #1E8E5A;
}
button.deck-search-result-btn:hover {
    background-color: alpha(#1E8E5A, 0.14);
}
button.deck-search-result-btn.deck-search-result-active {
    background-color: alpha(#1E8E5A, 0.20);
}
.deck-datetime-trigger:hover {
    border-color: #1E8E5A;
}
.deck-card-edit-btn {
    opacity: 0.52;
    padding: 2px 4px;
    min-width: 22px;
    min-height: 22px;
    border-radius: 5px;
}
.deck-card-edit-btn:hover {
    opacity: 1.0;
    background-color: alpha(@theme_fg_color, 0.08);
}
.deck-card-due-overdue {
    border-radius: 5px;
    padding: 2px 6px;
    background-color: alpha(#EF4444, 0.16);
    border: 1px solid alpha(#EF4444, 0.45);
}
.deck-card-due-soon {
    border-radius: 5px;
    padding: 2px 6px;
    background-color: alpha(#F59E0B, 0.15);
    border: 1px solid alpha(#F59E0B, 0.42);
}
"""


class DeckKanbanPage(Gtk.Box):
    """Native GTK3 Deck Kanban workspace embedded in ClockensteinWindow's Gtk.Stack."""

    _css_installed: bool = False
    _shared_css_providers: list[tuple[Gdk.Screen, Gtk.CssProvider]] = []
    _active_instances: int = 0

    def __init__(
        self,
        parent_window: Gtk.Window,
        on_card_count_changed: Callable[[], None] | None = None,
        external_sidebar: bool = False,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._parent_window = parent_window
        self._on_card_count_changed = on_card_count_changed
        self._external_sidebar = external_sidebar
        self._tr = setup_i18n("de")

        cache_dir = Path.home() / ".cache" / "clockenstein-ng"
        cache_dir.mkdir(parents=True, exist_ok=True)
        plugin_dir = Path.home() / ".local" / "share" / "clockenstein-ng" / "deck-plugins"
        plugin_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            if not plugin_dir.is_symlink():
                dir_stat = plugin_dir.lstat()
                if not hasattr(os, "getuid") or dir_stat.st_uid == os.getuid():
                    os.chmod(plugin_dir, 0o700)
        except OSError:
            pass

        self._cache = LocalCache(cache_dir / "deck_cache.sqlite3")
        self._goa = GoaNextcloudClient()
        self._api = DeckApiClient()
        self._plugins = PluginManager(user_plugin_dir=plugin_dir, app=self)
        self._sync = SyncEngine(
            goa_client=self._goa,
            api_client=self._api,
            cache=self._cache,
            plugin_manager=self._plugins,
        )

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
        self._board_row_widgets: list[Gtk.Widget] = []
        self._board_row_boxes: dict[int, Gtk.Box] = {}
        self._pending_focus_card: tuple[int, int] | None = None
        self._search_results: list[dict[str, Any]] = []
        self._search_result_buttons: list[Gtk.Button] = []
        self._active_search_index: int = 0
        self._search_close_timer_id: int | None = None
        self._syncing_group_toggle: bool = False
        self._started: bool = False
        self._alive: bool = True
        self._shutdown_done: bool = False
        self._boards_css_screen: Gdk.Screen | None = None

        self._boards_css_provider = Gtk.CssProvider()
        DeckKanbanPage._active_instances += 1
        self._install_css()
        self._build_ui()
        self.connect("destroy", lambda *_: self.shutdown())

        self._sync.subscribe_ui(self._on_sync_event)
        self._goa.subscribe(self._on_goa_account_changed)
        self.start()

    def _get_host_application(self) -> Gio.Application | None:
        app = self._parent_window.get_application() if self._parent_window is not None else None
        if app is not None:
            return app
        return Gio.Application.get_default()

    def send_notification(self, notification_id: str | None, notification: Gio.Notification) -> None:
        """Leitet Plugin-Benachrichtigungen thread-sicher an die GTK-Hauptanwendung weiter."""
        def _dispatch() -> bool:
            if not self._alive:
                return False
            app = self._get_host_application()
            if app is not None:
                try:
                    app.send_notification(notification_id, notification)
                except Exception as exc:  # noqa: BLE001
                    LOG.debug("send_notification skipped: %s", exc)
            return False

        GLib.idle_add(_dispatch)

    def withdraw_notification(self, notification_id: str) -> None:
        """Zieht eine zuvor gesendete Plugin-Benachrichtigung thread-sicher zurueck."""
        def _withdraw() -> bool:
            if not self._alive:
                return False
            app = self._get_host_application()
            if app is not None:
                try:
                    app.withdraw_notification(notification_id)
                except Exception as exc:  # noqa: BLE001
                    LOG.debug("withdraw_notification skipped: %s", exc)
            return False

        GLib.idle_add(_withdraw)

    def _install_css(self) -> None:
        screen = Gdk.Screen.get_default()
        if screen is None:
            return
        if not DeckKanbanPage._css_installed:
            base_provider = Gtk.CssProvider()
            base_provider.load_from_data(MINT_CSS)
            Gtk.StyleContext.add_provider_for_screen(
                screen,
                base_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
            harmonized_provider = Gtk.CssProvider()
            harmonized_provider.load_from_data(CLOCKENSTEIN_DECK_CSS)
            Gtk.StyleContext.add_provider_for_screen(
                screen,
                harmonized_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1,
            )
            DeckKanbanPage._shared_css_providers = [
                (screen, base_provider),
                (screen, harmonized_provider),
            ]
            DeckKanbanPage._css_installed = True
        Gtk.StyleContext.add_provider_for_screen(
            screen,
            self._boards_css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2,
        )
        self._boards_css_screen = screen

    def _uninstall_css(self) -> None:
        if self._boards_css_screen is not None:
            try:
                Gtk.StyleContext.remove_provider_for_screen(
                    self._boards_css_screen,
                    self._boards_css_provider,
                )
            except Exception:
                pass
            self._boards_css_screen = None
        DeckKanbanPage._active_instances = max(0, DeckKanbanPage._active_instances - 1)
        if DeckKanbanPage._active_instances == 0 and DeckKanbanPage._css_installed:
            for screen, provider in DeckKanbanPage._shared_css_providers:
                try:
                    Gtk.StyleContext.remove_provider_for_screen(screen, provider)
                except Exception:
                    pass
            DeckKanbanPage._shared_css_providers = []
            DeckKanbanPage._css_installed = False

    @staticmethod
    def _pick_icon_name(*candidates: str) -> str:
        theme = Gtk.IconTheme.get_default()
        if theme is not None:
            for name in candidates:
                if theme.has_icon(name):
                    return name
        return candidates[-1]

    def _build_ui(self) -> None:
        # Embedded top Deck toolbar (Boards toggle, centered live search, Sync, Column Group toggle)
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        toolbar.get_style_context().add_class("deck-embedded-toolbar")
        self._toolbar = toolbar

        self._sidebar_toggle: Gtk.ToggleButton | None = None
        self._sidebar_toggle_icon: Gtk.Image | None = None
        if not self._external_sidebar:
            self._sidebar_toggle = Gtk.ToggleButton()
            self._sidebar_toggle.set_active(True)
            self._sidebar_toggle_icon = Gtk.Image.new_from_icon_name(
                self._pick_icon_name("pan-start-symbolic", "sidebar-show-symbolic", "view-list-symbolic"),
                Gtk.IconSize.BUTTON,
            )
            self._sidebar_toggle.set_image(self._sidebar_toggle_icon)
            self._sidebar_toggle.set_tooltip_text(self._tr._("Collapse Boards Sidebar"))
            self._sidebar_toggle.connect("toggled", self._on_sidebar_toggled)
            toolbar.pack_start(self._sidebar_toggle, False, False, 0)

        self._active_board_label = Gtk.Label(label="Deck Kanban")
        self._active_board_label.set_xalign(0.0)
        self._active_board_label.set_ellipsize(Pango.EllipsizeMode.END)
        self._active_board_label.get_style_context().add_class("deck-sidebar-title")
        toolbar.pack_start(self._active_board_label, False, False, 4)

        # Cross-board search entry centered in the Deck toolbar
        search_wrapper = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        search_wrapper.set_halign(Gtk.Align.CENTER)
        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_size_request(340, -1)
        self._search_entry.set_width_chars(36)
        self._search_entry.set_placeholder_text(self._tr._("Search cards across all boards..."))
        self._search_entry.connect("changed", self._on_search_changed)
        self._search_entry.connect("key-press-event", self._on_search_key_press)
        self._search_entry.connect("activate", self._on_search_activate)
        self._search_entry.connect("stop-search", self._on_search_stop)
        self._search_entry.connect("focus-in-event", self._on_search_focus_in)
        self._search_entry.connect("focus-out-event", self._on_search_focus_out)
        search_wrapper.pack_start(self._search_entry, False, False, 0)
        toolbar.pack_start(search_wrapper, True, True, 0)

        self._search_popover = Gtk.Popover.new(self._search_entry)
        self._search_popover.set_modal(False)
        self._search_popover.set_constrain_to(Gtk.PopoverConstraint.WINDOW)
        self._search_popover.set_position(Gtk.PositionType.BOTTOM)
        self._search_popover.set_size_request(480, -1)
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

        # Collapsible right Column Group toggle button (collapsed by default)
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
        self._group_toggle.connect("toggled", self._on_group_sidebar_toggled)
        self._group_toggle.drag_dest_set(
            Gtk.DestDefaults.ALL,
            [DRAG_TARGET_CARD],
            Gdk.DragAction.MOVE,
        )
        self._group_toggle.connect("drag-motion", self._on_group_toggle_drag_motion)
        self._group_toggle.connect("drag-data-received", self._on_group_toggle_dropped)
        toolbar.pack_end(self._group_toggle, False, False, 0)

        sync_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        sync_btn.set_tooltip_text(self._tr._("Sync with Nextcloud Deck"))
        sync_btn.connect("clicked", lambda *_: self.refresh())
        toolbar.pack_end(sync_btn, False, False, 0)

        self.pack_start(toolbar, False, False, 0)

        # Undo-delete InfoBar
        self._undo_bar = Gtk.InfoBar()
        self._undo_bar.set_message_type(Gtk.MessageType.INFO)
        self._undo_bar.set_show_close_button(True)
        self._undo_label = Gtk.Label(label="")
        self._undo_bar.get_content_area().pack_start(self._undo_label, False, False, 0)
        self._undo_bar.add_button(self._tr._("Undo"), Gtk.ResponseType.APPLY)
        self._undo_bar.connect("response", self._on_undo_bar_response)
        self._undo_bar.set_no_show_all(True)
        self.pack_start(self._undo_bar, False, False, 0)

        # Error / optional-dependency InfoBar
        self._error_bar = Gtk.InfoBar()
        self._error_bar.set_message_type(Gtk.MessageType.WARNING)
        self._error_bar.set_show_close_button(True)
        self._error_label = Gtk.Label(label="")
        self._error_label.set_line_wrap(True)
        self._error_bar.get_content_area().pack_start(self._error_label, False, False, 0)
        self._error_bar.connect("response", lambda bar, _res: bar.set_visible(False))
        self._error_bar.set_no_show_all(True)
        self.pack_start(self._error_bar, False, False, 0)

        # Main workspace: optional internal 'Meine Boards' sidebar + KanbanBoardViewGtk3
        content_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)

        self._boards_sidebar_widget = self._build_boards_sidebar(embedded=self._external_sidebar)
        self._sidebar_revealer: Gtk.Revealer | None = None
        if not self._external_sidebar:
            self._sidebar_revealer = Gtk.Revealer()
            self._sidebar_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_RIGHT)
            self._sidebar_revealer.set_transition_duration(180)
            self._boards_sidebar_widget.show_all()
            self._sidebar_revealer.add(self._boards_sidebar_widget)
            self._sidebar_revealer.set_reveal_child(True)
            self._sidebar_revealer.set_visible(True)
            self._sidebar_revealer.set_no_show_all(True)
            self._sidebar_revealer.connect("notify::child-revealed", self._on_sidebar_revealed_changed)
            content_box.pack_start(self._sidebar_revealer, False, False, 0)

        self._board_view = KanbanBoardViewGtk3(
            parent_window=self._parent_window,
            sync_engine=self._sync,
            plugin_manager=self._plugins,
            translator=self._tr,
            on_group_state_changed=self._on_board_group_state_changed,
        )
        content_box.pack_start(self._board_view, True, True, 0)
        self.pack_start(content_box, True, True, 0)

    def get_boards_sidebar_widget(self) -> Gtk.Box:
        """Return the Boards sidebar widget for docking into ClockensteinWindow's main sidebar."""
        return self._boards_sidebar_widget

    def _build_boards_sidebar(self, embedded: bool = False) -> Gtk.Box:
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        if not embedded:
            sidebar.set_size_request(236, -1)
        sidebar.get_style_context().add_class("deck-sidebar")
        if embedded:
            sidebar.get_style_context().add_class("deck-sidebar-embedded")

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        top_row.set_margin_start(12)
        top_row.set_margin_end(8)
        top_row.set_margin_top(10)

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

        self._boards_listbox = Gtk.ListBox()
        self._boards_listbox.get_style_context().add_class("deck-boards-list")
        self._boards_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._boards_listbox.connect("row-selected", self._on_board_row_selected)
        scroll.add(self._boards_listbox)
        sidebar.pack_start(scroll, True, True, 0)

        bottom_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        bottom_box.set_margin_start(10)
        bottom_box.set_margin_end(10)
        bottom_box.set_margin_bottom(10)
        bottom_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        self._add_stack_btn = Gtk.Button.new_with_label(f"+ {self._tr._('Add Stack')}")
        self._add_stack_btn.get_style_context().add_class("suggested-action")
        self._add_stack_btn.get_style_context().add_class("cn-primary-btn")
        self._add_stack_btn.connect("clicked", self._on_add_stack_clicked)
        bottom_box.pack_start(self._add_stack_btn, False, False, 0)

        meta_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self._sync_status_label = Gtk.Label(label=self._tr._("Offline Cache (SQLite WAL)"))
        self._sync_status_label.set_xalign(0.0)
        self._sync_status_label.set_line_wrap(True)
        self._sync_status_label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self._sync_status_label.set_max_width_chars(28)
        self._sync_status_label.get_style_context().add_class("deck-sync-status-label")
        meta_box.pack_start(self._sync_status_label, False, False, 0)
        bottom_box.pack_start(meta_box, False, False, 0)

        sidebar.pack_end(bottom_box, False, False, 0)
        return sidebar

    # ------------------------------------------------------------------
    # Lifecycle & Public API for ClockensteinWindow
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Load cached boards, activate plugins, and start async GOA discovery."""
        if self._started:
            return
        self._started = True
        self._plugins.load_all()

        # Instant startup from local SQLite WAL cache
        cached_boards = self._sync._apply_board_order(self._cache.load_boards())
        if cached_boards:
            self._sync._boards = cached_boards
            self._populate_boards(cached_boards)
            if self._active_board_id is not None:
                stacks, _ = self._cache.load_stacks(self._active_board_id)
                enriched = self._sync._attach_wip_limits(stacks)
                self._sync._selected_board_id = self._active_board_id
                self._sync._current_stacks = enriched
                self._board_view.render_stacks(self._active_board_id, enriched)
            self._notify_card_count_changed()

        missing_pkgs: list[str] = []
        if not self._goa.is_available:
            missing_pkgs.append("gir1.2-goa-1.0")
        if not self._api.is_available:
            missing_pkgs.append("gir1.2-soup-3.0")
        if missing_pkgs:
            self._error_label.set_text(
                "Für Nextcloud-Deck-Synchronisation optionale Pakete installieren: "
                f"sudo apt install {' '.join(missing_pkgs)}"
            )
            self._error_bar.set_visible(True)
            self._sync_status_label.set_text(self._tr._("Offline Cache (SQLite WAL)"))
            return

        self._goa.discover_async(self._on_goa_discovered)
        self._sync.start_periodic_sync(SyncEngine.BACKGROUND_INTERVAL_S)

    def _on_goa_discovered(self, account: NextcloudAccount | None, error: str | None) -> None:
        if account is not None:
            self._sync_status_label.set_text(
                f"{self._tr._('Connected via GNOME Online Accounts')} ({account.identity})"
            )
            self._sync.sync_now(force_refresh=True)
        else:
            self._sync_status_label.set_text(
                self._tr._("No Nextcloud account in Online Accounts")
            )
            if error:
                LOG.info("Deck Kanban GOA discovery: %s", error)

    def _on_goa_account_changed(self, account: NextcloudAccount | None) -> None:
        if account is not None:
            self._sync_status_label.set_text(
                f"{self._tr._('Connected via GNOME Online Accounts')} ({account.identity})"
            )
            self._sync.sync_now(force_refresh=True)
        else:
            self._sync_status_label.set_text(
                self._tr._("No Nextcloud account in Online Accounts")
            )

    def refresh(self) -> None:
        """Manually trigger a Nextcloud Deck sync or refresh cached boards."""
        if self._goa.active_account is not None and self._api.is_available:
            self._sync.sync_now(force_refresh=True)
        elif self._goa.is_available and self._api.is_available:
            self._goa.discover_async(self._on_goa_discovered)

    def set_active_foreground(self, active: bool) -> None:
        """Adjust background polling interval when Deck Kanban page is shown or hidden."""
        self._sync.set_active_foreground(active)

    def get_open_card_count(self) -> int:
        """Return total number of non-archived cards across all active cached boards."""
        total = 0
        boards = self._boards or self._cache.load_boards()
        active_board_ids = {
            int(b["id"])
            for b in boards
            if "id" in b and not b.get("deletedAt") and not b.get("archived")
        }
        all_stacks = self._sync._all_board_stacks or self._cache.load_all_stacks()
        for bid, stacks in all_stacks.items():
            if active_board_ids and int(bid) not in active_board_ids:
                continue
            for stack in stacks or []:
                for card in stack.get("cards") or []:
                    if not card.get("archived"):
                        total += 1
        return total

    def shutdown(self) -> None:
        """Cleanly stop timers, unregister CSS providers, cancel requests, unload plugins, and close cache."""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._alive = False
        self._cancel_board_gap_clear_timer()
        self._cancel_search_close_timer()
        if hasattr(self, "_board_view") and self._board_view is not None:
            try:
                self._board_view.cleanup()
            except Exception:
                pass
        self._uninstall_css()
        try:
            self._sync.stop()
        except Exception:
            pass
        try:
            self._goa.cancel()
        except Exception:
            pass
        try:
            self._plugins.unload_all()
        except Exception:
            pass
        try:
            self._cache.close()
        except Exception:
            pass

    def _notify_card_count_changed(self) -> None:
        if callable(self._on_card_count_changed):
            self._on_card_count_changed()

    # ------------------------------------------------------------------
    # Sidebar, Group Column, and Sync Events
    # ------------------------------------------------------------------

    def _on_sidebar_toggled(self, button: Gtk.ToggleButton) -> None:
        if self._sidebar_revealer is None or self._sidebar_toggle is None or self._sidebar_toggle_icon is None:
            return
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

    def _on_sidebar_revealed_changed(self, revealer: Gtk.Revealer, _pspec) -> None:
        if not revealer.get_reveal_child() and not revealer.get_child_revealed():
            revealer.set_visible(False)

    def _on_group_sidebar_toggled(self, button: Gtk.ToggleButton) -> None:
        if self._syncing_group_toggle:
            return
        expanded = button.get_active()
        self._board_view.set_group_sidebar_open(expanded)
        self._update_group_toggle_appearance(expanded)

    def _update_group_toggle_appearance(self, expanded: bool) -> None:
        if expanded:
            icon_name = self._pick_icon_name("pan-end-symbolic", "view-column-symbolic", "view-list-symbolic")
            self._group_toggle.set_tooltip_text(self._tr._("Collapse Column Group"))
        else:
            icon_name = self._pick_icon_name("pan-start-symbolic", "view-column-symbolic", "view-list-symbolic")
            self._group_toggle.set_tooltip_text(self._tr._("Expand Column Group"))
        self._group_toggle_icon.set_from_icon_name(icon_name, Gtk.IconSize.BUTTON)

    def _on_group_toggle_drag_motion(self, _widget, ctx: Gdk.DragContext, _x: int, _y: int, time_ms: int) -> bool:
        if self._board_view.is_dragging_stack():
            if not self._group_toggle.get_active():
                self._group_toggle.set_active(True)
            Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time_ms)
            return True
        Gdk.drag_status(ctx, Gdk.DragAction.DEFAULT, time_ms)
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

    def _on_add_stack_clicked(self, *_args) -> None:
        if self._active_board_id is not None:
            self._board_view.open_create_stack_dialog()

    def _on_sync_event(self, event_name: str, payload: Any) -> None:
        if not self._alive:
            return
        if event_name == "boards-loaded":
            self._populate_boards(payload)
            self._notify_card_count_changed()
        elif event_name == "stacks-loaded":
            self._active_board_id = int(payload["board_id"])
            self._update_active_board_title()
            self._update_active_board_button_styles()
            self._board_view.render_stacks(self._active_board_id, payload["stacks"])
            if self._pending_focus_card is not None:
                target_board_id, target_card_id = self._pending_focus_card
                if target_board_id == self._active_board_id:
                    if self._board_view.focus_and_expand_card(target_card_id):
                        self._pending_focus_card = None
            self._notify_card_count_changed()
        elif event_name == "search-index-updated":
            if len(self._search_entry.get_text().strip()) >= 2 and self._search_popover.get_visible():
                self._refresh_search_results()
            self._notify_card_count_changed()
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

    def _update_active_board_title(self) -> None:
        board = next((b for b in self._boards if int(b["id"]) == self._active_board_id), None)
        if board is not None:
            self._active_board_label.set_text(str(board.get("title") or "Deck Kanban"))
        else:
            self._active_board_label.set_text("Deck Kanban")

    def _update_active_board_button_styles(self) -> None:
        for bid, box in self._board_row_boxes.items():
            ctx = box.get_style_context()
            if bid == self._active_board_id:
                ctx.add_class("deck-board-row-active")
            else:
                ctx.remove_class("deck-board-row-active")

    # ------------------------------------------------------------------
    # Board List & Drag-and-Drop Reordering
    # ------------------------------------------------------------------

    def _cancel_board_gap_clear_timer(self) -> None:
        if self._board_gap_clear_timer_id is not None:
            try:
                GLib.source_remove(self._board_gap_clear_timer_id)
            except Exception:
                pass
            self._board_gap_clear_timer_id = None

    def _schedule_board_gap_clear(self) -> None:
        self._cancel_board_gap_clear_timer()
        if not self._alive:
            return
        self._board_gap_clear_timer_id = GLib.timeout_add(180, self._clear_board_drop_gap_idle)

    def _clear_board_drop_gap_idle(self) -> bool:
        self._board_gap_clear_timer_id = None
        if self._alive:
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

        gap_row.drag_dest_set(Gtk.DestDefaults.ALL, [DRAG_TARGET_CARD], Gdk.DragAction.MOVE)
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
            self._update_active_board_title()
        finally:
            self._populating_boards = False

    def _on_board_drag_begin(self, _widget, context: Gdk.DragContext, board_id: int, row_box: Gtk.Box) -> None:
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
        selection.set_text(json.dumps({"type": "board", "board_id": board_id}), -1)

    def _on_board_button_release(self, _widget, event: Gdk.EventButton, row: Gtk.ListBoxRow) -> bool:
        if event.button == 1 and not self._dragging_board:
            self._boards_listbox.select_row(row)
        return False

    def _on_board_gap_drag_motion(self, _widget, ctx: Gdk.DragContext, _x: int, _y: int, time_ms: int, slot_idx: int) -> bool:
        Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time_ms)
        if self._dragging_board_id is not None:
            self._cancel_board_gap_clear_timer()
            self._set_active_board_drop_slot(slot_idx)
        return True

    def _on_board_gap_drag_leave(self, _widget, _ctx, _time: int) -> None:
        if self._dragging_board_id is not None:
            self._schedule_board_gap_clear()

    def _on_board_gap_dropped(
        self, _widget, _ctx, _x: int, _y: int, selection: Gtk.SelectionData, _info: int, _time: int, slot_idx: int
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
        time_ms: int,
        row_box: Gtk.Box,
        board_idx: int,
    ) -> bool:
        Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time_ms)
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
            self._update_active_board_title()
            self._sync.select_board(board_id)

    # ------------------------------------------------------------------
    # Cross-Board Live Search
    # ------------------------------------------------------------------

    @staticmethod
    def _highlight_pango_term(text: str, query: str) -> str:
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
            try:
                GLib.source_remove(self._search_close_timer_id)
            except Exception:
                pass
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
        if self._alive:
            self._search_close_timer_id = GLib.timeout_add(160, self._close_search_if_unfocused)
        return False

    def _close_search_if_unfocused(self) -> bool:
        self._search_close_timer_id = None
        if self._alive and not self._search_entry.has_focus():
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
        self._update_active_board_title()
        self._sync.select_board(board_id)

    # ------------------------------------------------------------------
    # Board Create / Edit Dialogs
    # ------------------------------------------------------------------

    def _build_board_color_section(
        self,
        initial_hex: str,
        title_entry: Gtk.Entry,
    ) -> tuple[Gtk.Box, Callable[[], str]]:
        selected = {"hex": normalize_board_hex(initial_hex)}
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        color_lbl = Gtk.Label(label=self._tr._("Board Color"))
        color_lbl.set_xalign(0.0)
        container.pack_start(color_lbl, False, False, 0)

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
            transient_for=self._parent_window,
            flags=Gtk.DialogFlags.MODAL,
        )
        dialog.set_default_size(400, -1)
        dialog.add_button(self._tr._("Cancel"), Gtk.ResponseType.CANCEL)
        save_btn = dialog.add_button(self._tr._("Save"), Gtk.ResponseType.OK)
        save_btn.get_style_context().add_class("suggested-action")
        save_btn.get_style_context().add_class("cn-primary-btn")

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
            transient_for=self._parent_window,
            flags=Gtk.DialogFlags.MODAL,
        )
        dialog.set_default_size(400, -1)
        dialog.add_button(self._tr._("Delete Board"), Gtk.ResponseType.REJECT)
        dialog.add_button(self._tr._("Cancel"), Gtk.ResponseType.CANCEL)
        save_btn = dialog.add_button(self._tr._("Save"), Gtk.ResponseType.OK)
        save_btn.get_style_context().add_class("suggested-action")
        save_btn.get_style_context().add_class("cn-primary-btn")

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
