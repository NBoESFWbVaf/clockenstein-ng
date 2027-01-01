"""Horizontal GTK3 Kanban board view with card/stack Drag-and-Drop and cross-board moves."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GLib", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango

from clockenstein_ng.deck_kanban.core.i18n import Translator
from clockenstein_ng.deck_kanban.core.sync_engine import SyncEngine
from clockenstein_ng.deck_kanban.plugins.manager import PluginManager
from clockenstein_ng.deck_kanban.ui.gtk3.card_dialog import CardEditorDialogGtk3

# Using text/plain with SAME_APP is rock-solid across PyGObject GTK 3.24 builds.
DRAG_TARGET_CARD = Gtk.TargetEntry.new("text/plain", Gtk.TargetFlags.SAME_APP, 0)
MAX_COLUMN_WIDTH = 600
COLUMN_SPACING = 10
STACK_DROP_GAP_WIDTH = 56
CARD_DROP_GAP_HEIGHT = 28
GROUP_COLUMN_MIN_WIDTH = 280
GROUP_EMPTY_MAX_WIDTH = 400


class CenteredMaxWidthBin(Gtk.Bin):
    """GTK3 container that centers its child and caps width to max_width without inflating min size."""

    __gtype_name__ = "DeckCenteredMaxWidthBin"

    def __init__(self, max_width: int = MAX_COLUMN_WIDTH) -> None:
        super().__init__()
        self._max_width = max_width
        self.set_hexpand(True)
        self.set_vexpand(True)

    def set_max_width(self, max_width: int) -> None:
        if self._max_width != max_width:
            self._max_width = max_width
            self.queue_resize()

    def do_get_request_mode(self) -> Gtk.SizeRequestMode:
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self) -> tuple[int, int]:
        child = self.get_child()
        if child is None or not child.get_visible():
            return 0, 0
        min_w, nat_w = child.get_preferred_width()
        if self._max_width > 0:
            capped_nat = min(nat_w, self._max_width)
            return min_w, max(min_w, capped_nat)
        return min_w, max(min_w, nat_w)

    def do_get_preferred_height(self) -> tuple[int, int]:
        child = self.get_child()
        if child is None or not child.get_visible():
            return 0, 0
        return child.get_preferred_height()

    def do_get_preferred_height_for_width(self, width: int) -> tuple[int, int]:
        child = self.get_child()
        if child is None or not child.get_visible():
            return 0, 0
        eff_w = min(width, self._max_width) if self._max_width > 0 else width
        return child.get_preferred_height_for_width(max(1, eff_w))

    def do_size_allocate(self, allocation: Gdk.Rectangle) -> None:
        self.set_allocation(allocation)
        child = self.get_child()
        if child is None or not child.get_visible():
            return
        min_w, _ = child.get_preferred_width()
        target_w = allocation.width
        if self._max_width > 0 and allocation.width > self._max_width:
            target_w = max(min_w, self._max_width)
        child_alloc = Gdk.Rectangle()
        child_alloc.width = min(allocation.width, target_w)
        child_alloc.x = allocation.x + max(0, (allocation.width - child_alloc.width) // 2)
        child_alloc.y = allocation.y
        child_alloc.height = allocation.height
        child.size_allocate(child_alloc)


class KanbanBoardViewGtk3(Gtk.Box):
    """Centered equal-column (max 600px) Kanban container with inter-column drag-drop gaps
    and an integrated collapsible right-hand column grouping sidebar."""

    def __init__(
        self,
        parent_window: Gtk.Window,
        sync_engine: SyncEngine,
        plugin_manager: PluginManager,
        translator: Translator,
        on_layout_changed: Callable[[], None] | None = None,
        on_group_state_changed: Callable[[bool, int], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self._parent_window = parent_window
        self._sync = sync_engine
        self._plugins = plugin_manager
        self._tr = translator
        self._on_layout_changed = on_layout_changed
        self._on_group_state_changed = on_group_state_changed
        self._board_id: int | None = None
        self._boards: list[dict[str, Any]] = []
        self._stacks_data: list[dict[str, Any]] = []
        self._ordered_stack_ids: list[int] = []
        self._grouped_stack_ids: list[int] = []
        self._card_stack_map: dict[int, int] = {}
        self._group_sidebar_open: bool = False
        self._filter_query: str = ""
        self._expanded_card_id: int | None = None
        self._card_widgets: dict[int, tuple[Gtk.Box, Gtk.Box, Gtk.Image, Gtk.Box, bool]] = {}
        self._card_context_menu: Gtk.Menu | None = None
        self._card_scroll_targets: dict[int, tuple[Gtk.ScrolledWindow, Gtk.Widget, Gtk.ListBoxRow]] = {}
        self._segment_entries: list[tuple[str, Gtk.Widget, str]] = []
        self._dragging_card: bool = False
        self._dragging_card_info: tuple[int, int] | None = None
        self._dragging_card_box: Gtk.Box | None = None
        self._card_gap_rows: dict[tuple[int, str], list[Gtk.ListBoxRow]] = {}
        self._stack_card_ids: dict[int, list[int]] = {}
        self._stack_section_card_ids: dict[tuple[int, str], list[int]] = {}
        self._stack_active_counts: dict[int, int] = {}
        self._stack_wip_limits: dict[int, int] = {}
        self._clarify_boxes: dict[int, Gtk.Box] = {}
        self._active_card_drop_target: tuple[int, str, int] | None = None
        self._card_gap_clear_timer_id: int | None = None
        self._dragging_stack_id: int | None = None
        self._dragging_column_widget: Gtk.Box | None = None
        self._active_stack_drop_target: tuple[str, int] | None = None
        self._stack_gap_widgets_by_zone: dict[str, list[Gtk.Box]] = {"main": [], "group": []}
        self._stack_gap_clear_timer_id: int | None = None
        self._alive: bool = True
        self._press_state: tuple[int, float, float] | None = None
        self._tag_css_provider = Gtk.CssProvider()
        self._tag_css_screen: Gdk.Screen | None = None
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen,
                self._tag_css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 3,
            )
            self._tag_css_screen = screen
        self.connect("destroy", self._on_destroy)

        self.set_hexpand(True)
        self.set_vexpand(True)

        # Left/Center: Main centered Kanban viewport with max-600px columns.
        self._main_area = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self._main_area.set_hexpand(True)
        self._main_area.set_vexpand(True)
        self._main_area.set_margin_start(12)
        self._main_area.set_margin_end(12)
        self._main_area.set_margin_top(12)
        self._main_area.set_margin_bottom(12)

        self._center_bin = CenteredMaxWidthBin(max_width=MAX_COLUMN_WIDTH)
        self._columns_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=COLUMN_SPACING)
        self._columns_box.set_hexpand(True)
        self._columns_box.set_vexpand(True)
        self._column_size_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self._center_bin.add(self._columns_box)
        self._main_area.pack_start(self._center_bin, True, True, 0)
        self.pack_start(self._main_area, True, True, 0)

        # Right: Collapsible Kanban Column Group sidebar docked flush to the right edge (collapsed by default).
        self._group_revealer = Gtk.Revealer()
        self._group_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_LEFT)
        self._group_revealer.set_transition_duration(180)
        self._group_revealer.set_hexpand(False)
        self._group_revealer.set_hexpand_set(True)
        self._group_revealer.set_halign(Gtk.Align.END)
        self._group_revealer.set_vexpand(True)
        self._group_sidebar = self._build_group_sidebar()
        self._group_sidebar.show_all()
        self._group_revealer.add(self._group_sidebar)
        self._group_revealer.set_reveal_child(False)
        self._group_revealer.set_visible(False)
        self._group_revealer.set_no_show_all(True)
        self._group_revealer.connect("notify::child-revealed", self._on_group_revealed_changed)
        self.pack_end(self._group_revealer, False, False, 0)

    def cleanup(self) -> None:
        """Stop drag-drop timers and unregister screen-level tag CSS provider."""
        self._alive = False
        self._cancel_gap_clear_timer()
        self._cancel_card_gap_clear_timer()
        if self._tag_css_screen is not None:
            try:
                Gtk.StyleContext.remove_provider_for_screen(
                    self._tag_css_screen,
                    self._tag_css_provider,
                )
            except Exception:
                pass
            self._tag_css_screen = None

    def _on_destroy(self, *_args: Any) -> None:
        self.cleanup()

    def is_dragging_stack(self) -> bool:
        """Expose stack drag state so the HeaderBar group toggle can auto-open on drag-over."""
        return self._dragging_stack_id is not None

    def _build_group_sidebar(self) -> Gtk.Box:
        """Build the right-docked collapsible Kanban column grouping panel without header or counter."""
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        panel.set_hexpand(False)
        panel.set_hexpand_set(True)
        panel.set_halign(Gtk.Align.END)
        panel.set_vexpand(True)
        panel.get_style_context().add_class("deck-group-sidebar")

        # Horizontal scroll container so parked columns sit side-by-side; capped at 400px when empty.
        self._group_scroll = Gtk.ScrolledWindow()
        empty_h_policy = getattr(Gtk.PolicyType, "EXTERNAL", Gtk.PolicyType.AUTOMATIC)
        self._group_scroll.set_policy(empty_h_policy, Gtk.PolicyType.NEVER)
        self._group_scroll.set_shadow_type(Gtk.ShadowType.NONE)
        self._group_scroll.set_propagate_natural_width(True)
        self._group_scroll.set_min_content_width(240)
        self._group_scroll.set_max_content_width(GROUP_EMPTY_MAX_WIDTH)
        self._group_scroll.set_hexpand(False)
        self._group_scroll.set_hexpand_set(True)
        self._group_scroll.set_vexpand(True)

        self._group_columns_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=COLUMN_SPACING)
        self._group_columns_box.set_margin_start(10)
        self._group_columns_box.set_margin_end(10)
        self._group_columns_box.set_margin_top(12)
        self._group_columns_box.set_margin_bottom(12)
        self._group_columns_box.set_vexpand(True)
        self._group_scroll.add(self._group_columns_box)
        panel.pack_start(self._group_scroll, True, True, 0)

        for target in (panel, self._group_scroll, self._group_columns_box):
            target.drag_dest_set(
                Gtk.DestDefaults.ALL,
                [DRAG_TARGET_CARD],
                Gdk.DragAction.MOVE,
            )
            target.connect("drag-motion", self._on_group_drag_motion)
            target.connect("drag-leave", self._on_group_drag_leave)
            target.connect("drag-data-received", self._on_group_dropped)

        return panel

    def set_group_sidebar_open(self, expanded: bool) -> None:
        """Expand or collapse the right-hand Kanban column grouping panel."""
        self._group_sidebar_open = bool(expanded)
        if self._group_sidebar_open:
            self._group_revealer.set_visible(True)
            self._group_revealer.set_reveal_child(True)
        else:
            self._group_revealer.set_reveal_child(False)
        self._notify_group_state_changed()

    def is_group_sidebar_open(self) -> bool:
        return self._group_sidebar_open

    def _on_group_revealed_changed(self, revealer: Gtk.Revealer, _pspec) -> None:
        if not revealer.get_reveal_child() and not revealer.get_child_revealed():
            revealer.set_visible(False)

    def _notify_group_state_changed(self) -> None:
        if self._on_group_state_changed is not None:
            self._on_group_state_changed(self._group_sidebar_open, len(self._grouped_stack_ids))

    def _on_group_drag_motion(self, _widget, ctx: Gdk.DragContext, _x: int, _y: int, time: int) -> bool:
        if self._dragging_stack_id is not None:
            self._cancel_gap_clear_timer()
            self._group_sidebar.get_style_context().add_class("deck-group-drop")
            if not self._grouped_stack_ids:
                self._set_active_stack_drop_target(None)
            else:
                self._set_active_stack_drop_target(("group", len(self._grouped_stack_ids)))
            Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time)
            return True
        Gdk.drag_status(ctx, Gdk.DragAction.DEFAULT, time)
        return False

    def _on_group_drag_leave(self, _widget, _ctx, _time: int) -> None:
        self._group_sidebar.get_style_context().remove_class("deck-group-drop")
        if self._dragging_stack_id is not None:
            self._schedule_gap_clear()

    def _on_group_dropped(
        self,
        _widget,
        _ctx,
        _x: int,
        _y: int,
        selection: Gtk.SelectionData,
        _info: int,
        _time: int,
    ) -> None:
        self._group_sidebar.get_style_context().remove_class("deck-group-drop")
        chosen_slot = (
            self._active_stack_drop_target[1]
            if self._active_stack_drop_target is not None
            and self._active_stack_drop_target[0] == "group"
            else None
        )
        self._finish_stack_drag()
        if self._board_id is None:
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
        self._sync.park_stack_in_group(self._board_id, source_stack_id, insert_slot=chosen_slot)

    def get_segment_widgets(self) -> list[tuple[str, Gtk.Widget, str]]:
        """Expose stack, grouping column, and card UI widgets for internal segment numbering overlay."""
        return list(self._segment_entries)

    def _update_center_max_width(self) -> None:
        count = max(1, len(self._ordered_stack_ids))
        gap_extra = (
            STACK_DROP_GAP_WIDTH + COLUMN_SPACING * 2
            if self._active_stack_drop_target is not None
            and self._active_stack_drop_target[0] == "main"
            else 0
        )
        max_group_w = count * MAX_COLUMN_WIDTH + max(0, count - 1) * COLUMN_SPACING + gap_extra
        self._center_bin.set_max_width(max_group_w)

    def _cancel_gap_clear_timer(self) -> None:
        if self._stack_gap_clear_timer_id is not None:
            try:
                GLib.source_remove(self._stack_gap_clear_timer_id)
            except Exception:
                pass
            self._stack_gap_clear_timer_id = None

    def _schedule_gap_clear(self) -> None:
        self._cancel_gap_clear_timer()
        if not self._alive:
            return
        self._stack_gap_clear_timer_id = GLib.timeout_add(180, self._clear_stack_drop_gap_idle)

    def _clear_stack_drop_gap_idle(self) -> bool:
        self._stack_gap_clear_timer_id = None
        if self._alive:
            self._set_active_stack_drop_target(None)
        return GLib.SOURCE_REMOVE

    def _set_active_stack_drop_target(self, target: tuple[str, int] | None) -> None:
        if target is not None and self._dragging_stack_id is not None:
            zone, slot_idx = target
            zone_ids = self._ordered_stack_ids if zone == "main" else self._grouped_stack_ids
            if self._dragging_stack_id in zone_ids:
                src_idx = zone_ids.index(self._dragging_stack_id)
                # Suppress no-op gaps directly adjacent to the dragged column's own current slot.
                if slot_idx == src_idx or slot_idx == src_idx + 1:
                    target = None

        if target == self._active_stack_drop_target:
            return
        self._active_stack_drop_target = target
        for zone_name, gaps in self._stack_gap_widgets_by_zone.items():
            for idx, gap in enumerate(gaps):
                gap.set_visible(target is not None and target[0] == zone_name and idx == target[1])
        self._update_center_max_width()

    def _build_stack_drop_gap(
        self,
        board_id: int,
        slot_idx: int,
        stack_ids: list[int],
        zone: str = "main",
    ) -> Gtk.Box:
        gap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        gap.set_size_request(STACK_DROP_GAP_WIDTH, -1)
        gap.set_vexpand(True)
        gap.get_style_context().add_class("deck-stack-drop-gap")
        gap.set_no_show_all(True)
        gap.set_visible(False)

        gap.drag_dest_set(
            Gtk.DestDefaults.ALL,
            [DRAG_TARGET_CARD],
            Gdk.DragAction.MOVE,
        )
        gap.connect("drag-motion", self._on_gap_drag_motion, zone, slot_idx)
        gap.connect("drag-leave", self._on_gap_drag_leave)
        gap.connect("drag-data-received", self._on_gap_dropped, board_id, zone, slot_idx, stack_ids)
        return gap

    def _cancel_card_gap_clear_timer(self) -> None:
        if self._card_gap_clear_timer_id is not None:
            try:
                GLib.source_remove(self._card_gap_clear_timer_id)
            except Exception:
                pass
            self._card_gap_clear_timer_id = None

    def _schedule_card_gap_clear(self) -> None:
        self._cancel_card_gap_clear_timer()
        if not self._alive:
            return
        self._card_gap_clear_timer_id = GLib.timeout_add(180, self._clear_card_drop_gap_idle)

    def _clear_card_drop_gap_idle(self) -> bool:
        self._card_gap_clear_timer_id = None
        if self._alive:
            self._set_active_card_drop_target(None)
        return GLib.SOURCE_REMOVE

    def _set_active_card_drop_target(self, target: tuple[int, str, int] | None) -> None:
        if target is not None and self._dragging_card_info is not None:
            src_stack_id, src_card_id = self._dragging_card_info
            tgt_stack_id, tgt_section, slot_idx = target
            if src_stack_id == tgt_stack_id:
                section_ids = self._stack_section_card_ids.get((tgt_stack_id, tgt_section), [])
                if src_card_id in section_ids:
                    src_idx = section_ids.index(src_card_id)
                    if slot_idx == src_idx or slot_idx == src_idx + 1:
                        target = None

        if target == self._active_card_drop_target:
            return
        self._active_card_drop_target = target
        for (sid, sec), gap_rows in self._card_gap_rows.items():
            for idx, gap_row in enumerate(gap_rows):
                gap_row.set_visible(
                    target is not None
                    and target[0] == sid
                    and target[1] == sec
                    and idx == target[2]
                )
        for sid, clarify_box in self._clarify_boxes.items():
            ctx = clarify_box.get_style_context()
            if target is not None and target[0] == sid and target[1] == "clarify":
                ctx.add_class("deck-clarify-zone-drop")
            else:
                ctx.remove_class("deck-clarify-zone-drop")

    def _build_card_drop_gap_row(
        self,
        board_id: int,
        stack_id: int,
        section: str,
        slot_idx: int,
        ordered_card_ids: list[int],
    ) -> Gtk.ListBoxRow:
        gap_row = Gtk.ListBoxRow()
        gap_row.set_activatable(False)
        gap_row.set_selectable(False)
        gap_row.set_can_focus(False)

        gap_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        gap_box.set_size_request(-1, CARD_DROP_GAP_HEIGHT)
        gap_box.get_style_context().add_class(
            "deck-card-drop-gap-clarify" if section == "clarify" else "deck-card-drop-gap"
        )
        gap_row.add(gap_box)
        gap_row.show_all()
        gap_row.set_no_show_all(True)
        gap_row.set_visible(False)

        gap_row.drag_dest_set(
            Gtk.DestDefaults.ALL,
            [DRAG_TARGET_CARD],
            Gdk.DragAction.MOVE,
        )
        gap_row.connect("drag-motion", self._on_card_gap_drag_motion, stack_id, section, slot_idx)
        gap_row.connect("drag-leave", self._on_card_gap_drag_leave)
        gap_row.connect(
            "drag-data-received",
            self._on_card_gap_dropped,
            board_id,
            stack_id,
            section,
            slot_idx,
            ordered_card_ids,
        )
        return gap_row

    def _format_local_datetime(self, raw: str | None) -> str:
        """Convert an ISO-8601 UTC/local timestamp into compact localized date/time text."""
        if not raw:
            return ""
        text = str(raw).strip()
        if not text:
            return ""
        is_german = self._tr._("Due") == "Fällig"
        date_fmt = "%d.%m.%Y" if is_german else "%Y-%m-%d"
        try:
            normalized = text.replace("Z", "+00:00")
            parsed = datetime.fromisoformat(normalized)
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone()
            if "T" in text or " " in text:
                return parsed.strftime(f"{date_fmt} %H:%M")
            return parsed.strftime(date_fmt)
        except ValueError:
            return text[:16].replace("T", " ")

    @staticmethod
    def _get_due_status(raw: str | None) -> str:
        """Return 'overdue', 'soon' (<= 24h), or 'normal' for an ISO-8601 due date."""
        if not raw:
            return "normal"
        text = str(raw).strip()
        if not text:
            return "normal"
        try:
            normalized = text.replace("Z", "+00:00")
            parsed = datetime.fromisoformat(normalized)
            now_local = datetime.now().astimezone()
            if "T" not in text and " " not in text:
                due_day = parsed.date()
                today_day = now_local.date()
                if due_day < today_day:
                    return "overdue"
                if due_day == today_day:
                    return "soon"
                return "normal"
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=now_local.tzinfo)
            else:
                parsed = parsed.astimezone()
            delta_s = (parsed - now_local).total_seconds()
            if delta_s < 0:
                return "overdue"
            if delta_s <= 86400:
                return "soon"
            return "normal"
        except ValueError:
            return "normal"

    @staticmethod
    def _pick_icon_name(*candidates: str) -> str:
        """Return the first symbolic icon name available in the active Mint/GTK icon theme."""
        theme = Gtk.IconTheme.get_default()
        if theme is not None:
            for name in candidates:
                if theme.has_icon(name):
                    return name
        return candidates[-1]

    @staticmethod
    def _build_vertical_dots_icon() -> Gtk.Box:
        """Render a strictly vertical three-dot glyph (⋮) independent of icon theme orientation."""
        dots_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        dots_box.set_valign(Gtk.Align.CENTER)
        dots_box.set_halign(Gtk.Align.CENTER)
        dots_box.get_style_context().add_class("deck-vdots")
        for _ in range(3):
            dot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            dot.set_size_request(3, 3)
            dot.set_halign(Gtk.Align.CENTER)
            dot.set_valign(Gtk.Align.CENTER)
            dot.get_style_context().add_class("deck-vdot")
            dots_box.pack_start(dot, False, False, 0)
        return dots_box

    @staticmethod
    def _normalize_hex6(raw: Any, fallback: str = "317CCC") -> str:
        text = str(raw or "").strip().lstrip("#").upper()
        if len(text) == 6 and all(ch in "0123456789ABCDEF" for ch in text):
            return text
        return fallback

    @staticmethod
    def _tag_contrast_fg(hex6: str) -> str:
        r = int(hex6[0:2], 16) / 255.0
        g = int(hex6[2:4], 16) / 255.0
        b = int(hex6[4:6], 16) / 255.0
        luminance = 0.299 * r + 0.587 * g + 0.114 * b
        return "#1f2328" if luminance > 0.62 else "#ffffff"

    def _sync_tag_css(self, stacks: list[dict[str, Any]]) -> None:
        """Load dynamic CSS classes for all Nextcloud Deck tag colors present in the board."""
        hex_colors: set[str] = set()
        for stack in stacks:
            for card in stack.get("cards") or []:
                for lbl in card.get("labels") or []:
                    if isinstance(lbl, dict):
                        hex_colors.add(self._normalize_hex6(lbl.get("color")))
        if not hex_colors:
            return
        rules: list[str] = []
        for hex6 in sorted(hex_colors):
            fg = self._tag_contrast_fg(hex6)
            rules.append(
                f".deck-tag-c-{hex6} {{ background-color: #{hex6}; color: {fg}; }}"
            )
        self._tag_css_provider.load_from_data("\n".join(rules).encode("utf-8"))

    def set_boards(self, boards: list[dict[str, Any]]) -> None:
        """Keep the list of available boards synchronized for cross-board card moves."""
        self._boards = list(boards)

    def get_first_stack_id(self) -> int | None:
        """Return the ID of the leftmost stack in the active board."""
        if not self._stacks_data:
            return None
        ordered = sorted(self._stacks_data, key=lambda s: int(s.get("order", 0)))
        return int(ordered[0]["id"])

    def set_filter_query(self, query: str) -> None:
        """Re-render columns filtered by title or description substring."""
        self._filter_query = query
        if self._board_id is not None:
            self.render_stacks(self._board_id, self._stacks_data)

    def open_create_stack_dialog(self) -> None:
        """Open the stack creation dialog for the currently active board."""
        if self._board_id is None:
            return
        self._open_create_stack_dialog(self._board_id, len(self._stacks_data))

    def render_stacks(self, board_id: int, stacks: list[dict[str, Any]]) -> None:
        """Rebuild centered max-600px main columns and horizontal side-by-side grouped columns."""
        self._board_id = board_id
        self._stacks_data = stacks
        # Reset transient pointer/drag state so rebuilding mid-drop can never lock out clicks.
        self._dragging_card = False
        self._dragging_card_info = None
        self._dragging_card_box = None
        self._active_card_drop_target = None
        self._cancel_card_gap_clear_timer()
        self._dragging_stack_id = None
        self._dragging_column_widget = None
        self._active_stack_drop_target = None
        self._cancel_gap_clear_timer()
        self._press_state = None
        self._card_widgets.clear()
        self._card_scroll_targets.clear()
        self._card_stack_map.clear()
        self._card_gap_rows.clear()
        self._stack_card_ids.clear()
        self._stack_section_card_ids.clear()
        self._stack_active_counts.clear()
        self._stack_wip_limits.clear()
        self._clarify_boxes.clear()
        self._segment_entries.clear()
        self._stack_gap_widgets_by_zone = {"main": [], "group": []}

        for child in self._columns_box.get_children():
            self._columns_box.remove(child)
            child.destroy()

        for child in self._group_columns_box.get_children():
            self._group_columns_box.remove(child)
            child.destroy()

        # Reset horizontal size group so equal-width sizing matches the freshly built columns.
        self._column_size_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self._sync_tag_css(stacks)

        ordered_all = sorted(stacks, key=lambda s: int(s.get("order", 0)))
        existing_ids = {int(s["id"]) for s in ordered_all}
        persisted_grouped = [
            sid for sid in self._sync.get_grouped_stack_ids(board_id) if sid in existing_ids
        ]
        grouped_set = set(persisted_grouped)
        stack_by_id = {int(s["id"]): s for s in ordered_all}

        main_stacks = [s for s in ordered_all if int(s["id"]) not in grouped_set]
        grouped_stacks = [stack_by_id[sid] for sid in persisted_grouped if sid in stack_by_id]

        main_stack_ids = [int(s["id"]) for s in main_stacks]
        self._ordered_stack_ids = list(main_stack_ids)
        self._grouped_stack_ids = list(persisted_grouped)

        if main_stacks:
            # Interleave N+1 drop-gap slots with N equal-width columns: [gap0, col0, gap1, col1, ..., gapN].
            first_gap = self._build_stack_drop_gap(board_id, 0, main_stack_ids, zone="main")
            self._stack_gap_widgets_by_zone["main"].append(first_gap)
            self._columns_box.pack_start(first_gap, False, False, 0)

            for idx, stack in enumerate(main_stacks):
                column = self._build_stack_column(board_id, stack, idx, main_stack_ids, zone="main")
                self._column_size_group.add_widget(column)
                self._columns_box.pack_start(column, True, True, 0)

                after_gap = self._build_stack_drop_gap(board_id, idx + 1, main_stack_ids, zone="main")
                self._stack_gap_widgets_by_zone["main"].append(after_gap)
                self._columns_box.pack_start(after_gap, False, False, 0)
        elif grouped_stacks:
            # Empty main Kanban drop zone when all columns are currently parked on the right.
            empty_drop = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            empty_drop.set_hexpand(True)
            empty_drop.set_vexpand(True)
            empty_drop.set_valign(Gtk.Align.CENTER)
            empty_drop.set_halign(Gtk.Align.CENTER)
            empty_drop.get_style_context().add_class("deck-main-empty-drop")
            empty_lbl = Gtk.Label(label=self._tr._("Drag a parked column here to restore it"))
            empty_lbl.set_justify(Gtk.Justification.CENTER)
            empty_lbl.set_line_wrap(True)
            empty_drop.pack_start(empty_lbl, False, False, 0)
            empty_drop.drag_dest_set(
                Gtk.DestDefaults.ALL,
                [DRAG_TARGET_CARD],
                Gdk.DragAction.MOVE,
            )
            empty_drop.connect("drag-motion", self._on_gap_drag_motion, "main", 0)
            empty_drop.connect("drag-data-received", self._on_gap_dropped, board_id, "main", 0, main_stack_ids)
            self._columns_box.pack_start(empty_drop, True, True, 0)

        # Populate the collapsible right-hand Kanban Column Group sidebar horizontally side-by-side.
        if self._group_sidebar_open:
            self._segment_entries.append(("group-sidebar", self._group_sidebar, "tr"))

        if not grouped_stacks:
            empty_h_policy = getattr(Gtk.PolicyType, "EXTERNAL", Gtk.PolicyType.AUTOMATIC)
            self._group_scroll.set_policy(empty_h_policy, Gtk.PolicyType.NEVER)
            self._group_scroll.set_min_content_width(240)
            self._group_scroll.set_max_content_width(GROUP_EMPTY_MAX_WIDTH)
            self._group_sidebar.set_size_request(-1, -1)
            empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            empty_box.set_hexpand(True)
            empty_box.set_valign(Gtk.Align.CENTER)
            empty_box.get_style_context().add_class("deck-group-empty")
            hint_lbl = Gtk.Label(label=self._tr._("Drag a column here to park it"))
            hint_lbl.set_justify(Gtk.Justification.CENTER)
            hint_lbl.set_line_wrap(True)
            hint_lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            hint_lbl.set_width_chars(32)
            hint_lbl.set_max_width_chars(36)
            empty_box.pack_start(hint_lbl, False, False, 0)
            self._group_columns_box.pack_start(empty_box, True, True, 0)
        else:
            desired_group_w = min(max(304, len(grouped_stacks) * 296 + 24), 640)
            self._group_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
            self._group_scroll.set_min_content_width(min(desired_group_w, 304))
            self._group_scroll.set_max_content_width(desired_group_w)
            self._group_sidebar.set_size_request(desired_group_w, -1)

            group_first_gap = self._build_stack_drop_gap(board_id, 0, persisted_grouped, zone="group")
            self._stack_gap_widgets_by_zone["group"].append(group_first_gap)
            self._group_columns_box.pack_start(group_first_gap, False, False, 0)

            for idx, parked_stack in enumerate(grouped_stacks):
                parked_col = self._build_stack_column(
                    board_id,
                    parked_stack,
                    idx,
                    persisted_grouped,
                    zone="group",
                )
                parked_col.set_size_request(GROUP_COLUMN_MIN_WIDTH, -1)
                self._group_columns_box.pack_start(parked_col, False, False, 0)

                group_after_gap = self._build_stack_drop_gap(
                    board_id,
                    idx + 1,
                    persisted_grouped,
                    zone="group",
                )
                self._stack_gap_widgets_by_zone["group"].append(group_after_gap)
                self._group_columns_box.pack_start(group_after_gap, False, False, 0)

        self._update_center_max_width()
        self._main_area.show_all()
        self._group_sidebar.show_all()
        self._notify_group_state_changed()
        if self._on_layout_changed is not None:
            GLib.idle_add(self._notify_layout_changed)

    def _build_stack_menu_button(
        self,
        board_id: int,
        stack: dict[str, Any],
        is_grouped: bool = False,
    ) -> Gtk.MenuButton:
        """Build a strictly vertical three-dots dropdown consolidating Add Card, Edit, Group/Restore, and Delete."""
        stack_id = int(stack["id"])
        menu_btn = Gtk.MenuButton()
        menu_btn.set_relief(Gtk.ReliefStyle.NONE)
        menu_btn.set_can_focus(False)
        menu_btn.set_tooltip_text(self._tr._("Column Actions"))
        menu_btn.add(self._build_vertical_dots_icon())

        popover = Gtk.Popover.new(menu_btn)
        popover.set_position(Gtk.PositionType.BOTTOM)
        popover.get_style_context().add_class("deck-column-menu-popover")

        menu_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)

        def _make_item(icon_name: str, label_text: str, callback, destructive: bool = False) -> Gtk.Button:
            btn = Gtk.Button()
            btn.set_relief(Gtk.ReliefStyle.NONE)
            btn.set_can_focus(False)
            btn.get_style_context().add_class("deck-column-menu-item")
            if destructive:
                btn.get_style_context().add_class("deck-column-menu-destructive")
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            img = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.MENU)
            lbl = Gtk.Label(label=label_text)
            lbl.set_xalign(0.0)
            row_box.pack_start(img, False, False, 0)
            row_box.pack_start(lbl, True, True, 0)
            btn.add(row_box)

            def _on_click(_b) -> None:
                popover.popdown()
                callback()

            btn.connect("clicked", _on_click)
            return btn

        menu_box.pack_start(
            _make_item(
                "list-add-symbolic",
                self._tr._("New Card"),
                lambda: self.open_create_card_dialog(board_id, stack_id),
            ),
            False,
            False,
            0,
        )
        menu_box.pack_start(
            _make_item(
                "document-edit-symbolic",
                self._tr._("Edit Stack"),
                lambda: self._open_edit_stack_dialog(board_id, stack),
            ),
            False,
            False,
            0,
        )
        if is_grouped:
            menu_box.pack_start(
                _make_item(
                    self._pick_icon_name("pan-start-symbolic", "go-previous-symbolic"),
                    self._tr._("Restore to Board"),
                    lambda: self._sync.unpark_stack_from_group(board_id, stack_id),
                ),
                False,
                False,
                0,
            )
        else:
            menu_box.pack_start(
                _make_item(
                    self._pick_icon_name("pan-end-symbolic", "go-next-symbolic"),
                    self._tr._("Park in Column Group"),
                    lambda: self._sync.park_stack_in_group(board_id, stack_id),
                ),
                False,
                False,
                0,
            )

        menu_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)
        menu_box.pack_start(
            _make_item(
                "user-trash-symbolic",
                self._tr._("Delete Stack"),
                lambda: self._sync.delete_stack(board_id=board_id, stack_id=stack_id),
                destructive=True,
            ),
            False,
            False,
            0,
        )

        menu_box.show_all()
        popover.add(menu_box)
        menu_btn.set_popover(popover)
        return menu_btn

    def _notify_layout_changed(self) -> bool:
        if self._alive and self._on_layout_changed is not None:
            self._on_layout_changed()
        return GLib.SOURCE_REMOVE

    def _build_stack_column(
        self,
        board_id: int,
        stack: dict[str, Any],
        stack_index: int,
        stack_ids: list[int],
        zone: str = "main",
    ) -> Gtk.Box:
        stack_id = int(stack["id"])
        wip_limit = int(stack.get("wipLimit") or 0)
        has_wip_split = wip_limit > 0
        raw_cards = stack.get("cards") or []
        cards = sorted(
            [c for c in raw_cards if not c.get("archived") and self._matches_filter(c)],
            key=lambda c: int(c.get("order", 0)),
        )
        clarify_flag_ids = self._sync.get_clarify_card_ids() if has_wip_split else set()
        if has_wip_split:
            non_clarify = [c for c in cards if int(c["id"]) not in clarify_flag_ids]
            explicit_clarify = [c for c in cards if int(c["id"]) in clarify_flag_ids]
            active_cards = non_clarify[:wip_limit]
            clarify_cards = non_clarify[wip_limit:] + explicit_clarify
        else:
            active_cards = cards
            clarify_cards = []

        display_cards = active_cards + clarify_cards
        ordered_card_ids = [int(c["id"]) for c in display_cards]
        active_card_ids = [int(c["id"]) for c in active_cards]
        clarify_card_ids = [int(c["id"]) for c in clarify_cards]

        self._stack_card_ids[stack_id] = list(ordered_card_ids)
        self._stack_section_card_ids[(stack_id, "active")] = list(active_card_ids)
        self._stack_section_card_ids[(stack_id, "clarify")] = list(clarify_card_ids)
        self._stack_active_counts[stack_id] = len(active_cards)
        self._stack_wip_limits[stack_id] = wip_limit

        # Column keeps clean neutral styling; only the lower "Zu klären" zone is color-highlighted.
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        column.set_hexpand(zone == "main")
        column.set_vexpand(True)
        column.get_style_context().add_class("deck-column")

        # Two-row column header styled with the live GTK window-frame color.
        header_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        header_box.get_style_context().add_class("deck-column-header")

        # Row 1: Full-width centered column title with inline card/WIP count.
        drag_title_event = Gtk.EventBox()
        drag_title_event.set_visible_window(False)
        drag_title_event.set_above_child(True)
        drag_title_event.set_hexpand(True)
        drag_title_event.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        drag_title_event.set_tooltip_text(self._tr._("Drag to reorder stack"))
        drag_title_event.connect("realize", self._on_set_grab_cursor)

        count_suffix = f"({len(cards)}/{wip_limit})" if wip_limit > 0 else f"({len(cards)})"
        title_lbl = Gtk.Label(label=f"{stack.get('title', '')} {count_suffix}")
        title_lbl.set_xalign(0.5)
        title_lbl.set_halign(Gtk.Align.CENTER)
        title_lbl.set_hexpand(True)
        title_lbl.set_justify(Gtk.Justification.CENTER)
        title_lbl.set_line_wrap(True)
        title_lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        title_lbl.set_width_chars(1)
        title_lbl.set_max_width_chars(24)
        title_lbl.get_style_context().add_class("deck-column-title")
        drag_title_event.add(title_lbl)

        drag_title_event.drag_source_set(
            Gdk.ModifierType.BUTTON1_MASK,
            [DRAG_TARGET_CARD],
            Gdk.DragAction.MOVE,
        )
        drag_title_event.connect("drag-begin", self._on_stack_drag_begin, stack_id, column)
        drag_title_event.connect("drag-end", self._on_stack_drag_end)
        drag_title_event.connect("drag-failed", self._on_stack_drag_failed)
        drag_title_event.connect("drag-data-get", self._on_stack_drag_get, board_id, stack_id)
        header_box.pack_start(drag_title_event, False, True, 0)

        # Row 2: Column drag icon on the left, management actions on the right.
        actions_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)

        drag_icon_event = Gtk.EventBox()
        drag_icon_event.set_visible_window(False)
        drag_icon_event.set_above_child(True)
        drag_icon_event.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        drag_icon_event.set_tooltip_text(self._tr._("Drag to reorder stack"))
        drag_icon_event.connect("realize", self._on_set_grab_cursor)

        col_icon_name = self._pick_icon_name(
            "view-column-symbolic",
            "view-dual-symbolic",
            "view-list-symbolic",
        )
        col_icon = Gtk.Image.new_from_icon_name(col_icon_name, Gtk.IconSize.MENU)
        col_icon.set_opacity(0.72)
        col_icon.set_halign(Gtk.Align.START)
        drag_icon_event.add(col_icon)

        drag_icon_event.drag_source_set(
            Gdk.ModifierType.BUTTON1_MASK,
            [DRAG_TARGET_CARD],
            Gdk.DragAction.MOVE,
        )
        drag_icon_event.connect("drag-begin", self._on_stack_drag_begin, stack_id, column)
        drag_icon_event.connect("drag-end", self._on_stack_drag_end)
        drag_icon_event.connect("drag-failed", self._on_stack_drag_failed)
        drag_icon_event.connect("drag-data-get", self._on_stack_drag_get, board_id, stack_id)
        actions_row.pack_start(drag_icon_event, True, True, 0)

        # Consolidated strictly vertical three-dots dropdown (Add Card, Edit Stack, Park/Restore, Delete Stack).
        menu_btn = self._build_stack_menu_button(board_id, stack, is_grouped=(zone == "group"))
        actions_row.pack_end(menu_btn, False, False, 0)

        header_box.pack_start(actions_row, False, False, 0)
        column.pack_start(header_box, False, False, 0)

        # Allow plugins (e.g., wip_limits) to annotate stack headers.
        self._plugins.dispatch(
            "on_stack_render",
            stack=stack,
            card_count=len(cards),
            header_widget=actions_row,
        )

        body_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        body_box.get_style_context().add_class("deck-column-body")
        body_box.set_vexpand(True)

        self._segment_entries.append(("stack-header", header_box, "tl"))
        self._segment_entries.append(("stack-body", body_box, "br"))

        list_scroll = Gtk.ScrolledWindow()
        list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        list_scroll.set_shadow_type(Gtk.ShadowType.NONE)
        list_scroll.get_style_context().add_class("deck-column-scroll")
        list_scroll.set_vexpand(True)
        list_scroll.get_vadjustment().connect(
            "value-changed", lambda *_: self._notify_layout_changed()
        )

        column_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        column_content.set_vexpand(True)

        listbox = Gtk.ListBox()
        listbox.get_style_context().add_class("deck-card-list")
        listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        listbox.set_vexpand(not has_wip_split)

        # Register column, header, drag handles, and active listbox as drop targets for the active WIP zone.
        for drop_widget in (column, header_box, drag_title_event, drag_icon_event, actions_row, listbox):
            drop_widget.drag_dest_set(
                Gtk.DestDefaults.ALL,
                [DRAG_TARGET_CARD],
                Gdk.DragAction.MOVE,
            )
            drop_widget.connect(
                "drag-data-received",
                self._on_column_dropped,
                board_id,
                stack_id,
                stack_index,
                stack_ids,
                ordered_card_ids,
                column,
                zone,
                "active",
            )
            drop_widget.connect(
                "drag-motion",
                self._on_drag_motion,
                column,
                stack_index,
                zone,
                stack_id,
                "active",
                len(active_card_ids),
            )
            drop_widget.connect("drag-leave", self._on_drag_leave, column)

        # Populate Upper Active WIP zone: [gap0, card0, gap1, ..., gapA].
        active_gap_rows: list[Gtk.ListBoxRow] = []
        first_active_gap = self._build_card_drop_gap_row(
            board_id, stack_id, "active", 0, ordered_card_ids
        )
        active_gap_rows.append(first_active_gap)
        listbox.add(first_active_gap)

        for card_idx, card in enumerate(active_cards):
            row = self._build_card_row(
                board_id,
                stack_id,
                stack_index,
                column,
                card,
                card_idx,
                ordered_card_ids,
                stack_ids,
                zone=zone,
                section="active",
            )
            listbox.add(row)
            self._card_stack_map[int(card["id"])] = stack_id
            self._card_scroll_targets[int(card["id"])] = (list_scroll, column_content, row)

            after_gap = self._build_card_drop_gap_row(
                board_id, stack_id, "active", card_idx + 1, ordered_card_ids
            )
            active_gap_rows.append(after_gap)
            listbox.add(after_gap)

        self._card_gap_rows[(stack_id, "active")] = active_gap_rows
        column_content.pack_start(listbox, not has_wip_split, True, 0)

        # Split lower section at the WIP boundary: color-highlighted "Zu klären" clarification zone.
        if has_wip_split:
            clarify_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            clarify_box.get_style_context().add_class("deck-clarify-zone")
            if clarify_cards:
                clarify_box.get_style_context().add_class("deck-clarify-zone-active")
            self._clarify_boxes[stack_id] = clarify_box

            clarify_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            clarify_header.get_style_context().add_class("deck-clarify-header")
            clarify_icon = Gtk.Image.new_from_icon_name(
                self._pick_icon_name("dialog-warning-symbolic", "dialog-question-symbolic"),
                Gtk.IconSize.MENU,
            )
            clarify_title = Gtk.Label(label=self._tr._("To Clarify"))
            clarify_title.set_xalign(0.0)
            clarify_title.get_style_context().add_class("deck-clarify-title")
            clarify_header.pack_start(clarify_icon, False, False, 0)
            clarify_header.pack_start(clarify_title, True, True, 0)
            if clarify_cards:
                clarify_count = Gtk.Label(label=str(len(clarify_cards)))
                clarify_count.get_style_context().add_class("deck-clarify-count")
                clarify_header.pack_end(clarify_count, False, False, 0)
            clarify_box.pack_start(clarify_header, False, False, 0)

            clarify_listbox = Gtk.ListBox()
            clarify_listbox.get_style_context().add_class("deck-card-list")
            clarify_listbox.set_selection_mode(Gtk.SelectionMode.NONE)

            clarify_gap_rows: list[Gtk.ListBoxRow] = []
            first_clarify_gap = self._build_card_drop_gap_row(
                board_id, stack_id, "clarify", 0, ordered_card_ids
            )
            clarify_gap_rows.append(first_clarify_gap)
            clarify_listbox.add(first_clarify_gap)

            if not clarify_cards:
                hint_row = Gtk.ListBoxRow()
                hint_row.set_activatable(False)
                hint_row.set_selectable(False)
                hint_row.set_can_focus(False)
                hint_lbl = Gtk.Label(label=self._tr._("Drop cards needing clarification here"))
                hint_lbl.set_xalign(0.5)
                hint_lbl.set_line_wrap(True)
                hint_lbl.get_style_context().add_class("deck-clarify-hint")
                hint_row.add(hint_lbl)
                clarify_listbox.add(hint_row)
            else:
                for c_idx, card in enumerate(clarify_cards):
                    row = self._build_card_row(
                        board_id,
                        stack_id,
                        stack_index,
                        column,
                        card,
                        c_idx,
                        ordered_card_ids,
                        stack_ids,
                        zone=zone,
                        section="clarify",
                    )
                    clarify_listbox.add(row)
                    self._card_stack_map[int(card["id"])] = stack_id
                    self._card_scroll_targets[int(card["id"])] = (list_scroll, column_content, row)

                    after_c_gap = self._build_card_drop_gap_row(
                        board_id, stack_id, "clarify", c_idx + 1, ordered_card_ids
                    )
                    clarify_gap_rows.append(after_c_gap)
                    clarify_listbox.add(after_c_gap)

            self._card_gap_rows[(stack_id, "clarify")] = clarify_gap_rows
            clarify_box.pack_start(clarify_listbox, False, False, 0)

            for c_drop_widget in (clarify_box, clarify_header, clarify_listbox):
                c_drop_widget.drag_dest_set(
                    Gtk.DestDefaults.ALL,
                    [DRAG_TARGET_CARD],
                    Gdk.DragAction.MOVE,
                )
                c_drop_widget.connect(
                    "drag-data-received",
                    self._on_column_dropped,
                    board_id,
                    stack_id,
                    stack_index,
                    stack_ids,
                    ordered_card_ids,
                    column,
                    zone,
                    "clarify",
                )
                c_drop_widget.connect(
                    "drag-motion",
                    self._on_drag_motion,
                    column,
                    stack_index,
                    zone,
                    stack_id,
                    "clarify",
                    len(clarify_card_ids),
                )
                c_drop_widget.connect("drag-leave", self._on_drag_leave, column)

            column_content.pack_start(clarify_box, False, False, 0)

        list_scroll.add(column_content)
        body_box.pack_start(list_scroll, True, True, 0)
        column.pack_start(body_box, True, True, 0)
        return column

    def _build_card_row(
        self,
        board_id: int,
        stack_id: int,
        stack_index: int,
        column: Gtk.Box,
        card: dict[str, Any],
        card_index: int,
        ordered_card_ids: list[int],
        stack_ids: list[int],
        zone: str = "main",
        section: str = "active",
    ) -> Gtk.ListBoxRow:
        card_id = int(card["id"])
        is_expanded = card_id == self._expanded_card_id

        row = Gtk.ListBoxRow()
        row.set_activatable(False)
        row.set_selectable(False)
        row.set_can_focus(False)

        card_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card_box.get_style_context().add_class("deck-card")
        if is_expanded:
            card_box.get_style_context().add_class("deck-card-active")

        # Always-visible Card Header styled with the live window-frame color.
        # Action buttons sit as siblings outside header_event so clicks do not toggle accordion or drag.
        card_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        card_header.get_style_context().add_class("deck-card-header")
        if is_expanded:
            card_header.get_style_context().add_class("deck-card-header-expanded")

        header_event = Gtk.EventBox()
        header_event.set_visible_window(False)
        header_event.set_above_child(True)
        header_event.set_can_focus(False)
        header_event.set_hexpand(True)
        header_event.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        header_event.set_tooltip_text(
            self._tr._("Click to expand, double-click to edit, right-click for menu")
        )

        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        title_row.set_margin_start(4)
        title_row.set_margin_end(2)
        title_row.set_margin_top(4)
        title_row.set_margin_bottom(4)

        chevron = Gtk.Image.new_from_icon_name(
            "pan-down-symbolic" if is_expanded else "pan-end-symbolic",
            Gtk.IconSize.MENU,
        )
        chevron.set_valign(Gtk.Align.START)
        title_row.pack_start(chevron, False, False, 0)

        title = Gtk.Label(label=str(card.get("title", "")))
        title.set_xalign(0.0)
        title.set_line_wrap(True)
        title.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        title.set_width_chars(1)
        title.set_max_width_chars(20)
        title.get_style_context().add_class("deck-card-title")
        title_row.pack_start(title, True, True, 0)

        header_event.add(title_row)
        card_header.pack_start(header_event, True, True, 0)

        # Card Edit action button (Move-to-Board / Move-to-Column live in the right-click context menu).
        edit_btn = Gtk.Button.new_from_icon_name("document-edit-symbolic", Gtk.IconSize.MENU)
        edit_btn.set_relief(Gtk.ReliefStyle.NONE)
        edit_btn.set_can_focus(False)
        edit_btn.set_valign(Gtk.Align.START)
        edit_btn.get_style_context().add_class("deck-card-edit-btn")
        edit_btn.set_tooltip_text(self._tr._("Edit Deck Card"))
        edit_btn.connect(
            "clicked",
            lambda *_: self._open_edit_card_dialog(board_id, stack_id, card),
        )
        card_header.pack_start(edit_btn, False, False, 0)

        card_box.pack_start(card_header, False, False, 0)

        # Always-visible Nextcloud Deck Tags strip (positioned directly ABOVE the Due Date).
        interactive_widgets: list[Gtk.Widget] = [header_event]
        card_labels = [
            lbl
            for lbl in (card.get("labels") or [])
            if isinstance(lbl, dict) and str(lbl.get("title") or "").strip()
        ]
        if card_labels:
            tags_event = Gtk.EventBox()
            tags_event.set_visible_window(False)
            tags_event.set_above_child(True)
            tags_event.set_can_focus(False)
            tags_event.add_events(
                Gdk.EventMask.BUTTON_PRESS_MASK
                | Gdk.EventMask.BUTTON_RELEASE_MASK
                | Gdk.EventMask.POINTER_MOTION_MASK
            )
            tags_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            tags_bar.get_style_context().add_class("deck-card-tags-bar")

            tags_flow = Gtk.FlowBox()
            tags_flow.set_selection_mode(Gtk.SelectionMode.NONE)
            tags_flow.set_homogeneous(False)
            tags_flow.set_row_spacing(4)
            tags_flow.set_column_spacing(4)
            tags_flow.set_max_children_per_line(12)
            tags_flow.set_can_focus(False)
            tags_flow.set_hexpand(True)
            tags_flow.get_style_context().add_class("deck-card-tags-flow")

            for lbl in card_labels:
                hex6 = self._normalize_hex6(lbl.get("color"))
                tag_lbl = Gtk.Label(label=str(lbl.get("title", "")).strip())
                tag_lbl.set_xalign(0.0)
                tag_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                tag_lbl.set_max_width_chars(24)
                tag_ctx = tag_lbl.get_style_context()
                tag_ctx.add_class("deck-card-tag")
                tag_ctx.add_class(f"deck-tag-c-{hex6}")
                tags_flow.add(tag_lbl)

            tags_bar.pack_start(tags_flow, True, True, 0)
            tags_event.add(tags_bar)
            card_box.pack_start(tags_event, False, False, 0)
            interactive_widgets.append(tags_event)

        # Always-visible Due Date strip positioned directly BELOW the Tags (Start Date removed from card view).
        due_fmt = self._format_local_datetime(card.get("duedate"))
        if due_fmt:
            schedule_event = Gtk.EventBox()
            schedule_event.set_visible_window(False)
            schedule_event.set_above_child(True)
            schedule_event.set_can_focus(False)
            schedule_event.add_events(
                Gdk.EventMask.BUTTON_PRESS_MASK
                | Gdk.EventMask.BUTTON_RELEASE_MASK
                | Gdk.EventMask.POINTER_MOTION_MASK
            )
            schedule_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            schedule_bar.get_style_context().add_class(
                "deck-card-schedule-below-tags" if card_labels else "deck-card-schedule-bar"
            )

            due_status = self._get_due_status(card.get("duedate"))
            schedule_lbl = Gtk.Label()
            due_text_esc = GLib.markup_escape_text(f"{self._tr._('Due')}: {due_fmt}")
            if due_status in ("overdue", "soon"):
                try:
                    from clockenstein_ng.theme import theme_accent_hex

                    accent = theme_accent_hex("red" if due_status == "overdue" else "amber", self)
                except Exception:
                    accent = "#F87171" if due_status == "overdue" else "#FBBF24"
                prefix_icon = "⚠ " if due_status == "overdue" else "⏰ "
                schedule_lbl.set_markup(
                    f"<span foreground='{accent}'><b>{prefix_icon}{due_text_esc}</b></span>"
                )
                schedule_bar.get_style_context().add_class(
                    "deck-card-due-overdue" if due_status == "overdue" else "deck-card-due-soon"
                )
            else:
                schedule_lbl.set_text(f"{self._tr._('Due')}: {due_fmt}")
            schedule_lbl.set_xalign(0.0)
            schedule_lbl.set_line_wrap(True)
            schedule_lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            schedule_lbl.set_width_chars(1)
            schedule_lbl.set_max_width_chars(24)
            schedule_lbl.get_style_context().add_class("deck-card-schedule")
            schedule_bar.pack_start(schedule_lbl, True, True, 0)

            schedule_event.add(schedule_bar)
            card_box.pack_start(schedule_event, False, False, 0)
            interactive_widgets.append(schedule_event)

        # Collapsible Accordion Description Body (only description is hidden when collapsed).
        body_outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        body_outer.get_style_context().add_class("deck-card-body")

        desc_event = Gtk.EventBox()
        desc_event.set_visible_window(False)
        desc_event.set_above_child(True)
        desc_event.set_can_focus(False)
        desc_event.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        desc_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        # Dispatch plugin hook (e.g., markdown_preview) to render the full card description.
        self._plugins.dispatch("on_card_render", card=card, container=desc_box)

        if not desc_box.get_children():
            description = str(card.get("description") or "").strip()
            desc_lbl = Gtk.Label(label=description if description else self._tr._("No description"))
            desc_lbl.set_xalign(0.0)
            desc_lbl.set_line_wrap(True)
            desc_lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            desc_lbl.set_width_chars(1)
            desc_lbl.set_max_width_chars(24)
            if not description:
                desc_lbl.get_style_context().add_class("deck-card-muted")
            desc_box.pack_start(desc_lbl, False, False, 0)

        desc_event.add(desc_box)
        body_outer.pack_start(desc_event, False, False, 0)
        interactive_widgets.append(desc_event)

        # Pre-show children once, then guard body_outer with no_show_all so render_stacks().show_all()
        # respects collapsed state while expanding/collapsing remains an instant visibility flip.
        body_outer.show_all()
        body_outer.set_no_show_all(True)
        body_outer.set_visible(is_expanded)

        has_static_below = bool(card_labels or due_fmt)
        if is_expanded or has_static_below:
            card_header.get_style_context().add_class("deck-card-header-top")

        card_box.pack_start(body_outer, False, False, 0)
        row.add(card_box)

        # Register card widgets so accordion switching collapses the previous card immediately.
        self._card_widgets[card_id] = (card_box, body_outer, chevron, card_header, has_static_below)
        self._segment_entries.append(("card-header", card_header, "tl"))
        self._segment_entries.append(("card-body", body_outer, "br"))

        # Bind single-click accordion toggle, double-click edit, and Drag-and-Drop source.
        for interactive in interactive_widgets:
            interactive.drag_source_set(
                Gdk.ModifierType.BUTTON1_MASK,
                [DRAG_TARGET_CARD],
                Gdk.DragAction.MOVE,
            )
            interactive.connect("drag-begin", self._on_card_drag_begin, stack_id, card_id, card_box)
            interactive.connect("drag-end", self._on_card_drag_end)
            interactive.connect("drag-failed", self._on_card_drag_failed)
            interactive.connect("drag-data-get", self._on_card_drag_get, board_id, stack_id, card_id)
            interactive.connect(
                "button-press-event",
                self._on_card_button_press,
                board_id,
                stack_id,
                card,
            )
            interactive.connect(
                "button-release-event",
                self._on_card_button_release,
                card_id,
            )

        # Register card as a drop target for live Row-Gap card sorting and two-zone Column-Gap drops.
        for drop_target in [row, *interactive_widgets]:
            drop_target.drag_dest_set(
                Gtk.DestDefaults.ALL,
                [DRAG_TARGET_CARD],
                Gdk.DragAction.MOVE,
            )
            drop_target.connect(
                "drag-motion",
                self._on_card_drag_motion,
                card_box,
                column,
                stack_id,
                stack_index,
                card_index,
                zone,
                section,
            )
            drop_target.connect("drag-leave", self._on_card_drag_leave)
            drop_target.connect(
                "drag-data-received",
                self._on_card_dropped,
                board_id,
                stack_id,
                stack_index,
                column,
                card_id,
                card_index,
                ordered_card_ids,
                stack_ids,
                zone,
                section,
            )

        return row

    def _set_card_ui_expanded(self, card_id: int, expanded: bool) -> None:
        widgets = self._card_widgets.get(card_id)
        if widgets is None:
            return
        card_box, body_outer, chevron, card_header, has_static_below = widgets
        if expanded:
            body_outer.set_no_show_all(False)
            body_outer.show_all()
            body_outer.set_no_show_all(True)
            body_outer.set_visible(True)
        else:
            body_outer.set_visible(False)
        chevron.set_from_icon_name(
            "pan-down-symbolic" if expanded else "pan-end-symbolic",
            Gtk.IconSize.MENU,
        )
        card_ctx = card_box.get_style_context()
        header_ctx = card_header.get_style_context()
        if expanded:
            card_ctx.add_class("deck-card-active")
            header_ctx.add_class("deck-card-header-expanded")
            header_ctx.add_class("deck-card-header-top")
        else:
            card_ctx.remove_class("deck-card-active")
            header_ctx.remove_class("deck-card-header-expanded")
            if has_static_below:
                header_ctx.add_class("deck-card-header-top")
            else:
                header_ctx.remove_class("deck-card-header-top")

    def _toggle_card_expanded(self, card_id: int) -> None:
        """Enforce strict accordion behavior instantaneously: at most one card open at a time."""
        previous_id = self._expanded_card_id
        if previous_id == card_id:
            self._expanded_card_id = None
            self._set_card_ui_expanded(card_id, False)
        else:
            if previous_id is not None:
                self._set_card_ui_expanded(previous_id, False)
            self._expanded_card_id = card_id
            self._set_card_ui_expanded(card_id, True)
        if self._on_layout_changed is not None:
            GLib.idle_add(self._notify_layout_changed)

    def focus_and_expand_card(self, card_id: int) -> bool:
        """Open a searched card via accordion logic (auto-opening the right column group if needed) and scroll to it."""
        if card_id not in self._card_widgets:
            return False
        stack_id = self._card_stack_map.get(card_id)
        if stack_id is not None and stack_id in self._grouped_stack_ids and not self._group_sidebar_open:
            self.set_group_sidebar_open(True)
        previous_id = self._expanded_card_id
        if previous_id is not None and previous_id != card_id:
            self._set_card_ui_expanded(previous_id, False)
        self._expanded_card_id = card_id
        self._set_card_ui_expanded(card_id, True)
        GLib.idle_add(self._scroll_card_into_view, card_id)
        if self._on_layout_changed is not None:
            GLib.idle_add(self._notify_layout_changed)
        return True

    def _scroll_card_into_view(self, card_id: int) -> bool:
        if not self._alive:
            return GLib.SOURCE_REMOVE
        target = self._card_scroll_targets.get(card_id)
        if target is None:
            return GLib.SOURCE_REMOVE
        list_scroll, listbox, row = target
        try:
            coords = row.translate_coordinates(listbox, 0, 0)
            row_y = coords[1] if coords is not None else row.get_allocation().y
            row_h = max(1, row.get_allocated_height())
            vadj = list_scroll.get_vadjustment()
            if vadj is not None:
                page = vadj.get_page_size()
                upper = max(0.0, vadj.get_upper() - page)
                desired = max(0.0, min(upper, float(row_y) - max(0.0, (page - row_h) / 2.0)))
                vadj.set_value(desired)
        except Exception:
            pass
        return GLib.SOURCE_REMOVE

    def _on_card_button_press(
        self,
        _widget,
        event: Gdk.EventButton,
        board_id: int,
        stack_id: int,
        card: dict[str, Any],
    ) -> bool:
        if event.button == 3 and event.type == Gdk.EventType.BUTTON_PRESS:
            self._press_state = None
            self._dragging_card = False
            self._open_card_context_menu(board_id, stack_id, card, event)
            return True
        if event.button != 1:
            return False
        card_id = int(card["id"])
        if event.type == Gdk.EventType._2BUTTON_PRESS:
            self._press_state = None
            self._dragging_card = False
            self._open_edit_card_dialog(board_id, stack_id, card)
            return True
        if event.type == Gdk.EventType.BUTTON_PRESS:
            # A fresh button press guarantees no prior drag is still in flight.
            self._dragging_card = False
            self._press_state = (card_id, float(event.x_root), float(event.y_root))
        return False

    def _open_card_context_menu(
        self,
        board_id: int,
        stack_id: int,
        card: dict[str, Any],
        event: Gdk.EventButton,
    ) -> None:
        """Show a native GTK3 right-click context menu on a card for moving and editing."""
        menu = Gtk.Menu()
        card_id = int(card["id"])

        other_boards = [
            b for b in self._boards if int(b["id"]) != board_id and not b.get("archived")
        ]
        if other_boards:
            move_board_item = Gtk.MenuItem(label=self._tr._("Move to Board"))
            boards_submenu = Gtk.Menu()
            for target_board in other_boards:
                target_board_id = int(target_board["id"])
                b_item = Gtk.MenuItem(label=str(target_board.get("title", "")))
                b_item.connect(
                    "activate",
                    lambda *_args, tbid=target_board_id: self._sync.move_card_to_board(
                        source_board_id=board_id,
                        source_stack_id=stack_id,
                        card_id=card_id,
                        target_board_id=tbid,
                    ),
                )
                boards_submenu.append(b_item)

            boards_submenu.append(Gtk.SeparatorMenuItem())
            choose_item = Gtk.MenuItem(label=self._tr._("Choose Board & Column..."))
            choose_item.connect(
                "activate",
                lambda *_args: self._open_move_to_board_dialog(board_id, stack_id, card, other_boards),
            )
            boards_submenu.append(choose_item)
            move_board_item.set_submenu(boards_submenu)
            menu.append(move_board_item)

        other_stacks = [
            s
            for s in sorted(self._stacks_data, key=lambda st: int(st.get("order", 0)))
            if int(s["id"]) != stack_id
        ]
        if other_stacks:
            move_col_item = Gtk.MenuItem(label=self._tr._("Move to Column"))
            cols_submenu = Gtk.Menu()
            for target_stack in other_stacks:
                target_stack_id = int(target_stack["id"])
                s_item = Gtk.MenuItem(label=str(target_stack.get("title", "")))
                s_item.connect(
                    "activate",
                    lambda *_args, tsid=target_stack_id: self._sync.move_card(
                        board_id,
                        stack_id,
                        card_id,
                        tsid,
                    ),
                )
                cols_submenu.append(s_item)
            move_col_item.set_submenu(cols_submenu)
            menu.append(move_col_item)

        if other_boards or other_stacks:
            menu.append(Gtk.SeparatorMenuItem())

        if self._stack_wip_limits.get(stack_id, 0) > 0:
            in_clarify = card_id in self._stack_section_card_ids.get((stack_id, "clarify"), [])
            clarify_label = (
                self._tr._("Move back to active WIP")
                if in_clarify
                else self._tr._("Move to 'To Clarify'")
            )
            clarify_item = Gtk.MenuItem(label=clarify_label)
            target_order_clarify = 0 if in_clarify else len(self._stack_card_ids.get(stack_id, []))
            clarify_item.connect(
                "activate",
                lambda *_args, cid=card_id, sid=stack_id, to=target_order_clarify, cl=not in_clarify: self._sync.move_card(
                    board_id=board_id,
                    source_stack_id=sid,
                    card_id=cid,
                    target_stack_id=sid,
                    target_order=to,
                    clarify=cl,
                ),
            )
            menu.append(clarify_item)
            menu.append(Gtk.SeparatorMenuItem())

        edit_item = Gtk.MenuItem(label=self._tr._("Edit Deck Card"))
        edit_item.connect(
            "activate",
            lambda *_args: self._open_edit_card_dialog(board_id, stack_id, card),
        )
        menu.append(edit_item)

        menu.show_all()
        self._card_context_menu = menu
        menu.popup_at_pointer(event)

    def _on_card_button_release(
        self,
        _widget,
        event: Gdk.EventButton,
        card_id: int,
    ) -> bool:
        if event.button != 1:
            return False
        press = self._press_state
        self._press_state = None
        if self._dragging_card or press is None:
            self._dragging_card = False
            return False
        pressed_card_id, start_x, start_y = press
        if pressed_card_id != card_id:
            return False
        if abs(float(event.x_root) - start_x) < 10.0 and abs(float(event.y_root) - start_y) < 10.0:
            self._toggle_card_expanded(card_id)
        return False

    @staticmethod
    def _on_set_grab_cursor(widget: Gtk.Widget) -> None:
        if isinstance(widget, Gtk.EventBox) and not widget.get_visible_window():
            return
        gdk_win = widget.get_window()
        if gdk_win is not None:
            cursor = Gdk.Cursor.new_from_name(widget.get_display(), "grab")
            if cursor is not None:
                gdk_win.set_cursor(cursor)

    def _on_stack_drag_begin(
        self,
        _widget,
        context: Gdk.DragContext,
        stack_id: int,
        column: Gtk.Box,
    ) -> None:
        self._dragging_stack_id = stack_id
        self._dragging_column_widget = column
        column.get_style_context().add_class("deck-column-dragging")
        Gtk.drag_set_icon_name(context, "view-column-symbolic", 0, 0)

    def _finish_stack_drag(self) -> None:
        self._cancel_gap_clear_timer()
        if self._dragging_column_widget is not None:
            try:
                self._dragging_column_widget.get_style_context().remove_class("deck-column-dragging")
            except Exception:
                pass
        self._group_sidebar.get_style_context().remove_class("deck-group-drop")
        self._dragging_column_widget = None
        self._dragging_stack_id = None
        self._set_active_stack_drop_target(None)

    def _on_stack_drag_end(self, _widget, _context: Gdk.DragContext) -> None:
        self._finish_stack_drag()

    def _on_stack_drag_failed(self, _widget, _context: Gdk.DragContext, _result) -> bool:
        self._finish_stack_drag()
        return False

    @staticmethod
    def _on_stack_drag_get(
        _widget,
        _ctx,
        selection: Gtk.SelectionData,
        _info: int,
        _time: int,
        board_id: int,
        stack_id: int,
    ) -> None:
        payload = json.dumps({"type": "stack", "board_id": board_id, "stack_id": stack_id})
        selection.set_text(payload, -1)

    def _compute_stack_insert_slot(
        self,
        widget: Gtk.Widget,
        x: int,
        column: Gtk.Box,
        stack_index: int,
    ) -> int:
        coords = widget.translate_coordinates(column, x, 0)
        col_x = coords[0] if coords is not None else x
        col_w = max(1, column.get_allocated_width())
        return stack_index if col_x < (col_w / 2.0) else stack_index + 1

    def _commit_stack_reorder_at_slot(
        self,
        board_id: int,
        source_stack_id: int,
        stack_ids: list[int],
        insert_slot: int,
        zone: str = "main",
    ) -> None:
        if zone == "group":
            self._sync.park_stack_in_group(board_id, source_stack_id, insert_slot=insert_slot)
            return
        # If the dragged column came from the right-hand Column Group, unpark it into this exact main slot.
        if source_stack_id in self._grouped_stack_ids or source_stack_id not in stack_ids:
            self._sync.unpark_stack_from_group(board_id, source_stack_id, insert_slot=insert_slot)
            return
        src_idx = stack_ids.index(source_stack_id)
        remaining = [sid for sid in stack_ids if sid != source_stack_id]
        target_idx = insert_slot - (1 if src_idx < insert_slot else 0)
        target_idx = max(0, min(len(remaining), target_idx))
        if target_idx == src_idx:
            return
        remaining.insert(target_idx, source_stack_id)
        full_order = remaining + [gid for gid in self._grouped_stack_ids if gid not in remaining]
        self._sync.reorder_stacks(board_id, full_order)

    def _on_gap_drag_motion(
        self,
        _widget,
        ctx: Gdk.DragContext,
        _x: int,
        _y: int,
        time: int,
        zone: str,
        slot_idx: int,
    ) -> bool:
        Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time)
        if self._dragging_stack_id is not None:
            self._cancel_gap_clear_timer()
            self._set_active_stack_drop_target((zone, slot_idx))
        return True

    def _on_gap_drag_leave(self, _widget, _ctx, _time: int) -> None:
        if self._dragging_stack_id is not None:
            self._schedule_gap_clear()

    def _on_gap_dropped(
        self,
        _widget,
        _ctx,
        _x: int,
        _y: int,
        selection: Gtk.SelectionData,
        _info: int,
        _time: int,
        board_id: int,
        zone: str,
        slot_idx: int,
        stack_ids: list[int],
    ) -> None:
        self._finish_stack_drag()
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
        self._commit_stack_reorder_at_slot(board_id, source_stack_id, stack_ids, slot_idx, zone=zone)

    def _on_card_drag_begin(
        self,
        _widget,
        context: Gdk.DragContext,
        stack_id: int,
        card_id: int,
        card_box: Gtk.Box,
    ) -> None:
        self._dragging_card = True
        self._dragging_card_info = (stack_id, card_id)
        self._dragging_card_box = card_box
        self._press_state = None
        card_box.get_style_context().add_class("deck-card-dragging")
        Gtk.drag_set_icon_name(context, "view-grid-symbolic", 0, 0)

    def _finish_card_drag(self) -> None:
        self._cancel_card_gap_clear_timer()
        if self._dragging_card_box is not None:
            try:
                self._dragging_card_box.get_style_context().remove_class("deck-card-dragging")
            except Exception:
                pass
        self._dragging_card = False
        self._dragging_card_info = None
        self._dragging_card_box = None
        self._press_state = None
        self._set_active_card_drop_target(None)

    def _on_card_drag_end(self, _widget, _context: Gdk.DragContext) -> None:
        self._finish_card_drag()

    def _on_card_drag_failed(self, _widget, _context: Gdk.DragContext, _result) -> bool:
        self._finish_card_drag()
        return False

    @staticmethod
    def _on_card_drag_get(
        _widget,
        _ctx,
        selection: Gtk.SelectionData,
        _info: int,
        _time: int,
        board_id: int,
        stack_id: int,
        card_id: int,
    ) -> None:
        payload = json.dumps(
            {
                "type": "card",
                "board_id": board_id,
                "stack_id": stack_id,
                "card_id": card_id,
            }
        )
        selection.set_text(payload, -1)

    def _commit_card_move_at_slot(
        self,
        board_id: int,
        source_stack_id: int,
        source_card_id: int,
        target_stack_id: int,
        ordered_card_ids: list[int],
        insert_slot: int,
        section: str = "active",
    ) -> None:
        has_wip_split = self._stack_wip_limits.get(target_stack_id, 0) > 0
        target_clarify: bool | None = (section == "clarify") if has_wip_split else None
        active_count = self._stack_active_counts.get(target_stack_id, len(ordered_card_ids))
        full_slot = (active_count + insert_slot) if (has_wip_split and section == "clarify") else insert_slot

        if source_stack_id == target_stack_id:
            if source_card_id not in ordered_card_ids:
                return
            src_idx = ordered_card_ids.index(source_card_id)
            src_in_clarify = source_card_id in self._stack_section_card_ids.get((target_stack_id, "clarify"), [])
            remaining = [cid for cid in ordered_card_ids if cid != source_card_id]
            target_order = full_slot - (1 if src_idx < full_slot else 0)
            target_order = max(0, min(len(remaining), target_order))
            clarify_changed = target_clarify is not None and (target_clarify != src_in_clarify)
            if target_order == src_idx and not clarify_changed:
                return
        else:
            target_order = max(0, min(len(ordered_card_ids), full_slot))

        self._sync.move_card(
            board_id=board_id,
            source_stack_id=source_stack_id,
            card_id=source_card_id,
            target_stack_id=target_stack_id,
            target_order=target_order,
            clarify=target_clarify,
        )

    def _on_card_gap_drag_motion(
        self,
        _widget,
        ctx: Gdk.DragContext,
        _x: int,
        _y: int,
        time: int,
        stack_id: int,
        section: str,
        slot_idx: int,
    ) -> bool:
        Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time)
        if self._dragging_card:
            self._cancel_card_gap_clear_timer()
            self._set_active_card_drop_target((stack_id, section, slot_idx))
        return True

    def _on_card_gap_drag_leave(self, _widget, _ctx, _time: int) -> None:
        if self._dragging_card:
            self._schedule_card_gap_clear()

    def _on_card_gap_dropped(
        self,
        _widget,
        _ctx,
        _x: int,
        _y: int,
        selection: Gtk.SelectionData,
        _info: int,
        _time: int,
        board_id: int,
        target_stack_id: int,
        section: str,
        slot_idx: int,
        ordered_card_ids: list[int],
    ) -> None:
        self._finish_card_drag()
        text = selection.get_text()
        if not text:
            return
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            return
        if data.get("type", "card") != "card":
            return
        try:
            source_stack_id = int(data["stack_id"])
            source_card_id = int(data["card_id"])
        except (ValueError, KeyError, TypeError):
            return
        self._commit_card_move_at_slot(
            board_id,
            source_stack_id,
            source_card_id,
            target_stack_id,
            ordered_card_ids,
            slot_idx,
            section=section,
        )

    def _on_card_drag_motion(
        self,
        widget: Gtk.Widget,
        ctx: Gdk.DragContext,
        x: int,
        y: int,
        time: int,
        card_box: Gtk.Box,
        column: Gtk.Box,
        stack_id: int,
        stack_index: int,
        card_index: int,
        zone: str,
        section: str,
    ) -> bool:
        Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time)
        if self._dragging_stack_id is not None:
            self._cancel_gap_clear_timer()
            slot_idx = self._compute_stack_insert_slot(widget, x, column, stack_index)
            self._set_active_stack_drop_target((zone, slot_idx))
            return True

        self._cancel_card_gap_clear_timer()
        coords = widget.translate_coordinates(card_box, 0, y)
        card_y = coords[1] if coords is not None else y
        card_h = max(1, card_box.get_allocated_height())
        slot_idx = card_index if card_y < (card_h / 2.0) else card_index + 1
        self._set_active_card_drop_target((stack_id, section, slot_idx))
        return True

    def _on_card_drag_leave(self, _widget, _ctx, _time: int) -> None:
        if self._dragging_stack_id is not None:
            self._schedule_gap_clear()
        elif self._dragging_card:
            self._schedule_card_gap_clear()

    def _on_card_dropped(
        self,
        widget: Gtk.Widget,
        _ctx,
        x: int,
        y: int,
        selection: Gtk.SelectionData,
        _info: int,
        _time: int,
        board_id: int,
        target_stack_id: int,
        stack_index: int,
        column: Gtk.Box,
        target_card_id: int,
        card_index: int,
        ordered_card_ids: list[int],
        stack_ids: list[int],
        zone: str,
        section: str,
    ) -> None:
        text = selection.get_text()
        if not text:
            self._finish_stack_drag()
            self._finish_card_drag()
            return
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            self._finish_stack_drag()
            self._finish_card_drag()
            return

        drag_type = data.get("type", "card")
        if drag_type == "stack":
            active = self._active_stack_drop_target
            insert_slot = (
                active[1]
                if active is not None and active[0] == zone
                else self._compute_stack_insert_slot(widget, x, column, stack_index)
            )
            self._finish_stack_drag()
            try:
                source_stack_id = int(data["stack_id"])
            except (ValueError, KeyError, TypeError):
                return
            self._commit_stack_reorder_at_slot(board_id, source_stack_id, stack_ids, insert_slot, zone=zone)
            return

        if drag_type != "card":
            self._finish_card_drag()
            return

        active_card_target = self._active_card_drop_target
        insert_after = y >= (max(1, widget.get_allocated_height()) / 2.0)
        insert_slot = (
            active_card_target[2]
            if active_card_target is not None
            and active_card_target[0] == target_stack_id
            and active_card_target[1] == section
            else card_index + (1 if insert_after else 0)
        )
        self._finish_card_drag()

        try:
            source_stack_id = int(data["stack_id"])
            source_card_id = int(data["card_id"])
        except (ValueError, KeyError, TypeError):
            return

        if source_card_id == target_card_id and source_stack_id == target_stack_id:
            return

        self._commit_card_move_at_slot(
            board_id,
            source_stack_id,
            source_card_id,
            target_stack_id,
            ordered_card_ids,
            insert_slot,
            section=section,
        )

    def _on_drag_motion(
        self,
        widget: Gtk.Widget,
        ctx: Gdk.DragContext,
        x: int,
        _y: int,
        time: int,
        column: Gtk.Box,
        stack_index: int,
        zone: str,
        stack_id: int,
        section: str,
        section_card_count: int,
    ) -> bool:
        Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time)
        if self._dragging_stack_id is not None:
            self._cancel_gap_clear_timer()
            slot_idx = self._compute_stack_insert_slot(widget, x, column, stack_index)
            self._set_active_stack_drop_target((zone, slot_idx))
            column.get_style_context().remove_class("deck-column-drop")
        else:
            self._cancel_card_gap_clear_timer()
            self._set_active_card_drop_target((stack_id, section, section_card_count))
            column.get_style_context().add_class("deck-column-drop")
        return True

    def _on_drag_leave(self, _widget, _ctx, _time: int, column: Gtk.Box) -> None:
        column.get_style_context().remove_class("deck-column-drop")
        if self._dragging_stack_id is not None:
            self._schedule_gap_clear()
        elif self._dragging_card:
            self._schedule_card_gap_clear()

    def _on_column_dropped(
        self,
        widget: Gtk.Widget,
        _ctx,
        x: int,
        _y: int,
        selection: Gtk.SelectionData,
        _info: int,
        _time: int,
        board_id: int,
        target_stack_id: int,
        stack_index: int,
        stack_ids: list[int],
        ordered_card_ids: list[int],
        column: Gtk.Box,
        zone: str,
        section: str = "active",
    ) -> None:
        column.get_style_context().remove_class("deck-column-drop")
        text = selection.get_text()
        if not text:
            self._finish_stack_drag()
            self._finish_card_drag()
            return
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            self._finish_stack_drag()
            self._finish_card_drag()
            return

        drag_type = data.get("type", "card")
        if drag_type == "stack":
            active = self._active_stack_drop_target
            insert_slot = (
                active[1]
                if active is not None and active[0] == zone
                else self._compute_stack_insert_slot(widget, x, column, stack_index)
            )
            self._finish_stack_drag()
            try:
                source_stack_id = int(data["stack_id"])
            except (ValueError, KeyError, TypeError):
                return
            self._commit_stack_reorder_at_slot(board_id, source_stack_id, stack_ids, insert_slot, zone=zone)
            return

        if drag_type != "card":
            self._finish_card_drag()
            return

        active_card_target = self._active_card_drop_target
        if active_card_target is not None and active_card_target[0] == target_stack_id:
            target_section = active_card_target[1]
            insert_slot = active_card_target[2]
        else:
            target_section = section
            insert_slot = len(self._stack_section_card_ids.get((target_stack_id, section), []))
        self._finish_card_drag()

        try:
            source_stack_id = int(data["stack_id"])
            source_card_id = int(data["card_id"])
        except (ValueError, KeyError, TypeError):
            return

        self._commit_card_move_at_slot(
            board_id,
            source_stack_id,
            source_card_id,
            target_stack_id,
            ordered_card_ids,
            insert_slot,
            section=target_section,
        )

    def _open_move_to_board_dialog(
        self,
        source_board_id: int,
        source_stack_id: int,
        card: dict[str, Any],
        other_boards: list[dict[str, Any]],
    ) -> None:
        """Let the user pick a destination board and stack to migrate a card."""
        dialog = Gtk.Dialog(
            title=self._tr._("Move to Board"),
            transient_for=self._parent_window,
            flags=Gtk.DialogFlags.MODAL,
        )
        dialog.set_default_size(380, 180)
        dialog.add_button(self._tr._("Cancel"), Gtk.ResponseType.CANCEL)
        move_btn = dialog.add_button(self._tr._("Move"), Gtk.ResponseType.OK)
        move_btn.get_style_context().add_class("suggested-action")
        move_btn.set_sensitive(False)

        area = dialog.get_content_area()
        area.set_spacing(10)
        area.set_margin_start(16)
        area.set_margin_end(16)
        area.set_margin_top(12)
        area.set_margin_bottom(12)

        board_lbl = Gtk.Label(label=self._tr._("Target Board"))
        board_lbl.set_xalign(0.0)
        area.pack_start(board_lbl, False, False, 0)

        board_combo = Gtk.ComboBoxText()
        for board in other_boards:
            board_combo.append(str(board["id"]), str(board.get("title", "")))
        area.pack_start(board_combo, False, False, 0)

        stack_lbl = Gtk.Label(label=self._tr._("Target Stack"))
        stack_lbl.set_xalign(0.0)
        area.pack_start(stack_lbl, False, False, 0)

        stack_combo = Gtk.ComboBoxText()
        area.pack_start(stack_combo, False, False, 0)

        dialog_alive = {"open": True}

        def _load_stacks_for_selected_board(*_args) -> None:
            active_id = board_combo.get_active_id()
            if not active_id:
                return
            selected_board_id = int(active_id)
            stack_combo.remove_all()
            stack_combo.append("", self._tr._("Loading stacks..."))
            stack_combo.set_active(0)
            move_btn.set_sensitive(False)

            def _on_stacks(stacks: list[dict[str, Any]], _err: str | None) -> None:
                if not dialog_alive["open"]:
                    return
                if board_combo.get_active_id() != str(selected_board_id):
                    return
                stack_combo.remove_all()
                ordered = sorted(stacks, key=lambda s: int(s.get("order", 0)))
                for st in ordered:
                    stack_combo.append(str(st["id"]), str(st.get("title", "")))
                if ordered:
                    stack_combo.set_active(0)
                    move_btn.set_sensitive(True)
                else:
                    stack_combo.append("", self._tr._("Target board has no stacks"))
                    stack_combo.set_active(0)
                    move_btn.set_sensitive(False)

            self._sync.fetch_board_stacks_async(selected_board_id, _on_stacks)

        board_combo.connect("changed", _load_stacks_for_selected_board)
        board_combo.set_active(0)
        dialog.show_all()

        response = dialog.run()
        dialog_alive["open"] = False
        if response == Gtk.ResponseType.OK:
            t_board = board_combo.get_active_id()
            t_stack = stack_combo.get_active_id()
            if t_board and t_stack:
                self._sync.move_card_to_board(
                    source_board_id=source_board_id,
                    source_stack_id=source_stack_id,
                    card_id=int(card["id"]),
                    target_board_id=int(t_board),
                    target_stack_id=int(t_stack),
                )
        dialog.destroy()

    def open_create_card_dialog(self, board_id: int, stack_id: int) -> None:
        """Prompt for a new card and persist it (with Nextcloud Deck tags) via POST /cards."""
        board_labels = self._sync.get_board_labels(board_id)
        dialog = CardEditorDialogGtk3(
            parent=self._parent_window,
            plugin_manager=self._plugins,
            translator=self._tr,
            board_labels=board_labels,
        )
        if dialog.run() == Gtk.ResponseType.OK:
            data = dialog.get_card_payload()
            if data["title"]:
                self._sync.create_card(
                    board_id=board_id,
                    stack_id=stack_id,
                    title=data["title"],
                    description=data["description"],
                    duedate=data["duedate"],
                    startdate=data["startdate"],
                    label_ids=data["label_ids"],
                    new_labels=data["new_labels"],
                )
        dialog.destroy()

    def _open_edit_card_dialog(
        self,
        board_id: int,
        stack_id: int,
        card: dict[str, Any],
    ) -> None:
        """Open CardEditorDialogGtk3 and submit PUT /cards/{card_id} + Nextcloud Deck label sync."""
        board_labels = self._sync.get_board_labels(board_id)
        dialog = CardEditorDialogGtk3(
            parent=self._parent_window,
            plugin_manager=self._plugins,
            translator=self._tr,
            card=card,
            board_labels=board_labels,
        )
        if dialog.run() == Gtk.ResponseType.OK:
            data = dialog.get_card_payload()
            if data["title"]:
                self._sync.update_card(
                    board_id=board_id,
                    stack_id=stack_id,
                    card=card,
                    title=data["title"],
                    description=data["description"],
                    duedate=data["duedate"],
                    startdate=data["startdate"],
                    update_dates=True,
                    label_ids=data["label_ids"],
                    new_labels=data["new_labels"],
                    update_labels=True,
                )
        dialog.destroy()

    def _open_create_stack_dialog(self, board_id: int, next_order: int) -> None:
        dialog = Gtk.Dialog(
            title=self._tr._("Add Stack"),
            transient_for=self._parent_window,
            flags=Gtk.DialogFlags.MODAL,
        )
        dialog.add_button(self._tr._("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(self._tr._("Save"), Gtk.ResponseType.OK)

        area = dialog.get_content_area()
        area.set_spacing(8)
        area.set_margin_start(14)
        area.set_margin_end(14)
        area.set_margin_top(10)
        area.set_margin_bottom(10)

        entry = Gtk.Entry()
        entry.set_placeholder_text(self._tr._("Stack title"))
        area.pack_start(entry, False, False, 0)

        wip_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        wip_lbl = Gtk.Label(label=self._tr._("WIP Limit (0 = unlimited)"))
        wip_lbl.set_xalign(0.0)
        wip_row.pack_start(wip_lbl, True, True, 0)

        wip_spin = Gtk.SpinButton.new_with_range(0, 99, 1)
        wip_spin.set_value(0)
        wip_row.pack_end(wip_spin, False, False, 0)
        area.pack_start(wip_row, False, False, 0)

        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            title = entry.get_text().strip()
            if title:
                self._sync.create_stack(
                    board_id=board_id,
                    title=title,
                    order=next_order,
                    wip_limit=int(wip_spin.get_value()),
                )
        dialog.destroy()

    def _open_edit_stack_dialog(self, board_id: int, stack: dict[str, Any]) -> None:
        dialog = Gtk.Dialog(
            title=self._tr._("Edit Stack"),
            transient_for=self._parent_window,
            flags=Gtk.DialogFlags.MODAL,
        )
        dialog.add_button(self._tr._("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(self._tr._("Save"), Gtk.ResponseType.OK)

        area = dialog.get_content_area()
        area.set_spacing(8)
        area.set_margin_start(14)
        area.set_margin_end(14)
        area.set_margin_top(10)
        area.set_margin_bottom(10)

        entry = Gtk.Entry()
        entry.set_text(str(stack.get("title", "")))
        area.pack_start(entry, False, False, 0)

        wip_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        wip_lbl = Gtk.Label(label=self._tr._("WIP Limit (0 = unlimited)"))
        wip_lbl.set_xalign(0.0)
        wip_row.pack_start(wip_lbl, True, True, 0)

        wip_spin = Gtk.SpinButton.new_with_range(0, 99, 1)
        wip_spin.set_value(int(stack.get("wipLimit") or 0))
        wip_row.pack_end(wip_spin, False, False, 0)
        area.pack_start(wip_row, False, False, 0)

        dialog.show_all()
        if dialog.run() == Gtk.ResponseType.OK:
            new_title = entry.get_text().strip()
            if new_title:
                self._sync.update_stack(
                    board_id=board_id,
                    stack_id=int(stack["id"]),
                    title=new_title,
                    order=int(stack.get("order", 0)),
                    wip_limit=int(wip_spin.get_value()),
                )
        dialog.destroy()

    def _matches_filter(self, card: dict[str, Any]) -> bool:
        if not self._filter_query:
            return True
        tag_text = " ".join(
            str(lbl.get("title") or "")
            for lbl in (card.get("labels") or [])
            if isinstance(lbl, dict)
        )
        haystack = f"{card.get('title', '')} {card.get('description', '')} {tag_text}".lower()
        return self._filter_query in haystack
