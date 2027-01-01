"""Kalenderansichten (Monat, Woche, Tag mit Freie-Zeit-Finder, Agenda) in nativem GTK3 + Cairo."""

from __future__ import annotations

import calendar
import math
import time
from datetime import date, datetime, timedelta
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from .storage import (
    GERMAN_MONTHS,
    GERMAN_WEEKDAYS_FULL,
    GERMAN_WEEKDAYS_SHORT,
    find_conflicts,
    find_next_free_slots,
    format_german_date,
    get_calendar_markers_by_date,
    get_day_instances,
    get_default_weather_hemisphere_is_south,
    get_month_grid_days,
    get_range_instances,
    is_leap_year,
    parse_dt,
    start_of_week,
)
from .weather import (
    MoonPhaseWidget,
    WeatherIconWidget,
    format_temp,
    get_moon_phase_info,
    get_wmo_meta,
)
from .theme import hex_to_rgba_tuple, theme_accent_hex

HOUR_HEIGHT = 40
TIME_AXIS_WIDTH = 64
DND_EVENT_TARGETS = [Gtk.TargetEntry.new("text/plain", Gtk.TargetFlags.SAME_APP, 0)]


_EVENT_CHIP_PROVIDERS: dict[tuple[str, bool], Gtk.CssProvider] = {}


def _apply_event_surface_css(widget: Gtk.Widget, hex_color: str, is_agenda: bool = False) -> None:
    """Gibt Termin-Chips/-Zeilen eine kraeftige, kaum transparente Flaeche mit Farbakzent."""
    clean = (hex_color or "#1E8E5A").strip()
    if not clean.startswith("#") or len(clean) != 7:
        clean = "#1E8E5A"
    key = (clean.lower(), is_agenda)
    provider = _EVENT_CHIP_PROVIDERS.get(key)
    if provider is None:
        r, g, b = hex_to_rgba_tuple(clean)
        ri, gi_c, bi = int(round(r * 255)), int(round(g * 255)), int(round(b * 255))
        mix_factor = 0.18 if is_agenda else 0.30
        border_alpha = 0.52 if is_agenda else 0.78
        radius = 6 if is_agenda else 4
        css = (
            f"button {{"
            f"  background-image: none;"
            f"  background-color: mix(@theme_base_color, {clean}, {mix_factor:.2f});"
            f"  border: 1px solid rgba({ri}, {gi_c}, {bi}, {border_alpha:.2f});"
            f"  border-left: 3px solid {clean};"
            f"  border-radius: {radius}px;"
            f"}}"
            f"button:hover {{"
            f"  background-image: none;"
            f"  background-color: mix(@theme_base_color, {clean}, {min(0.45, mix_factor + 0.08):.2f});"
            f"}}"
        ).encode("utf-8")
        provider = Gtk.CssProvider()
        provider.load_from_data(css)
        _EVENT_CHIP_PROVIDERS[key] = provider
    widget.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


_SPECIAL_MARKER_PROVIDERS: dict[tuple[str, bool], Gtk.CssProvider] = {}


def _apply_special_marker_css(widget: Gtk.Widget, hex_color: str, is_agenda: bool = False) -> None:
    """Dezente, klar unterscheidbare Farbflaeche fuer Zeitumstellungen & Jahreszeiten."""
    clean = (hex_color or "#6366F1").strip()
    if not clean.startswith("#") or len(clean) != 7:
        clean = "#6366F1"
    key = (clean.lower(), is_agenda)
    provider = _SPECIAL_MARKER_PROVIDERS.get(key)
    if provider is None:
        r, g, b = hex_to_rgba_tuple(clean)
        ri, gi_c, bi = int(round(r * 255)), int(round(g * 255)), int(round(b * 255))
        mix_factor = 0.14 if is_agenda else 0.20
        border_alpha = 0.45 if is_agenda else 0.60
        radius = 6 if is_agenda else 4
        css = (
            f"* {{"
            f"  background-image: none;"
            f"  background-color: mix(@theme_base_color, {clean}, {mix_factor:.2f});"
            f"  border: 1px solid rgba({ri}, {gi_c}, {bi}, {border_alpha:.2f});"
            f"  border-left: 3px solid {clean};"
            f"  border-radius: {radius}px;"
            f"}}"
        ).encode("utf-8")
        provider = Gtk.CssProvider()
        provider.load_from_data(css)
        _SPECIAL_MARKER_PROVIDERS[key] = provider
    widget.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def _rounded_rect(cr: Any, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


class SidebarMiniCalendar(Gtk.DrawingArea):
    """Kompakter GTK3+Cairo Mini-Kalender fuer die Seitenleiste mit klaren Termin-Markierungspunkten."""

    def __init__(self, on_select_date: Callable[[date], None]) -> None:
        super().__init__()
        self.on_select_date = on_select_date
        today = date.today()
        self._year: int = today.year
        self._month: int = today.month
        self._selected_date: date = today
        self._marked_days: set[int] = set()
        self._show_week_numbers: bool = True
        self._is_center: bool = False
        self._hover_day: int | None = None
        self._day_boxes: list[tuple[float, float, float, float, int]] = []

        self.set_size_request(180, 188)
        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        self.connect("draw", self._on_draw)
        self.connect("button-press-event", self._on_button_press)
        self.connect("motion-notify-event", self._on_motion)
        self.connect("leave-notify-event", self._on_leave)

    def _compute_weeks(self) -> list[list[int]]:
        first_wd, days_in_month = calendar.monthrange(self._year, self._month)
        cells: list[int] = [0] * first_wd + list(range(1, days_in_month + 1))
        while len(cells) % 7 != 0:
            cells.append(0)
        return [cells[i : i + 7] for i in range(0, len(cells), 7)]

    def set_month(
        self,
        year: int,
        month: int,
        selected_date: date,
        marked_days: set[int],
        show_week_numbers: bool = True,
        is_center: bool = False,
    ) -> None:
        self._year = year
        self._month = month
        self._selected_date = selected_date
        self._marked_days = set(marked_days)
        self._show_week_numbers = show_week_numbers
        self._is_center = is_center
        weeks = self._compute_weeks()
        needed_h = 8 + 22 + 18 + len(weeks) * 24 + 8
        self.set_size_request(180, needed_h)
        self.queue_resize()
        self.queue_draw()

    def _hit_test_day(self, x: float, y: float) -> int | None:
        for bx, by, bw, bh, day_num in self._day_boxes:
            if bx <= x <= bx + bw and by <= y <= by + bh:
                return day_num
        return None

    def _on_motion(self, _widget: Gtk.Widget, event: Gdk.EventMotion) -> bool:
        hovered = self._hit_test_day(event.x, event.y)
        if hovered != self._hover_day:
            self._hover_day = hovered
            self.queue_draw()
        return False

    def _on_leave(self, _widget: Gtk.Widget, _event: Gdk.EventCrossing) -> bool:
        if self._hover_day is not None:
            self._hover_day = None
            self.queue_draw()
        return False

    def _on_button_press(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button != 1:
            return False
        day_num = self._hit_test_day(event.x, event.y)
        if day_num is not None:
            self.on_select_date(date(self._year, self._month, day_num))
            return True
        return False

    def _on_draw(self, widget: Gtk.Widget, cr: Any) -> bool:
        alloc = widget.get_allocation()
        w = float(alloc.width)
        h = float(alloc.height)
        if w < 40 or h < 40:
            return False

        style_ctx = widget.get_style_context()
        fg = style_ctx.get_color(Gtk.StateFlags.NORMAL)
        bg_found, bg = style_ctx.lookup_color("theme_bg_color")
        if not bg_found:
            bg = Gdk.RGBA(0.95, 0.96, 0.97, 1.0)
        base_found, base = style_ctx.lookup_color("theme_base_color")
        if not base_found:
            base = Gdk.RGBA(1.0, 1.0, 1.0, 1.0)
        border_found, border = style_ctx.lookup_color("borders")
        if not border_found:
            border = Gdk.RGBA(0.7, 0.72, 0.75, 1.0)
        is_dark = (base.red + base.green + base.blue) / 3.0 < 0.45

        # Einheitliche abgerundete Karte (gleicher Radius fuer alle Mini-Kalender)
        _rounded_rect(cr, 0.5, 0.5, max(1.0, w - 1.0), max(1.0, h - 1.0), 8.0)
        cr.set_source_rgba(bg.red, bg.green, bg.blue, 0.65 if is_dark else 0.55)
        cr.fill_preserve()
        cr.set_source_rgba(border.red, border.green, border.blue, 0.85)
        cr.set_line_width(1.0)
        cr.stroke()

        pad_x = 8.0
        pad_top = 7.0
        inner_w = max(40.0, w - 2.0 * pad_x)

        # Monatsname + Jahr (ohne extra Rahmen)
        title_layout = PangoCairo.create_layout(cr)
        title_layout.set_font_description(Pango.FontDescription("Sans Bold 8.5"))
        title_layout.set_text(f"{GERMAN_MONTHS[self._month - 1]} {self._year}", -1)
        if self._is_center:
            if is_dark:
                cr.set_source_rgba(0.43, 0.91, 0.72, 0.98)
            else:
                cr.set_source_rgba(0.08, 0.47, 0.30, 0.98)
        else:
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.92)
        cr.move_to(pad_x + 2.0, pad_top)
        PangoCairo.show_layout(cr, title_layout)

        cols = 8 if self._show_week_numbers else 7
        col_w = inner_w / float(cols)
        header_y = pad_top + 21.0

        hdr_font = Pango.FontDescription("Sans 7.2")
        kw_font = Pango.FontDescription("monospace 7.0")
        day_font = Pango.FontDescription("monospace 7.8")
        day_bold_font = Pango.FontDescription("monospace Bold 7.8")

        # Kopfzeile: KW + Mo..So
        headers = (["KW"] if self._show_week_numbers else []) + list(GERMAN_WEEKDAYS_SHORT)
        for idx, text in enumerate(headers):
            hl = PangoCairo.create_layout(cr)
            hl.set_font_description(kw_font if (self._show_week_numbers and idx == 0) else hdr_font)
            hl.set_text(text, -1)
            tw, _th = hl.get_pixel_size()
            cx = pad_x + idx * col_w + (col_w - tw) / 2.0
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.45 if (self._show_week_numbers and idx == 0) else 0.62)
            cr.move_to(cx, header_y)
            PangoCairo.show_layout(cr, hl)

        weeks = self._compute_weeks()
        grid_top = header_y + 18.0
        row_h = 24.0
        today = date.today()
        self._day_boxes = []

        for w_idx, row in enumerate(weeks):
            ry = grid_top + w_idx * row_h

            # KW-Spalte
            if self._show_week_numbers:
                first_day = next((d for d in row if d > 0), 1)
                kw = date(self._year, self._month, first_day).isocalendar().week
                kl = PangoCairo.create_layout(cr)
                kl.set_font_description(kw_font)
                kl.set_text(f"{kw:02d}", -1)
                kw_w, kw_h = kl.get_pixel_size()
                cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.45)
                cr.move_to(pad_x + (col_w - kw_w) / 2.0, ry + (row_h - kw_h) / 2.0 - 1.0)
                PangoCairo.show_layout(cr, kl)

            for d_idx, day_num in enumerate(row):
                if day_num <= 0:
                    continue
                col_idx = d_idx + (1 if self._show_week_numbers else 0)
                cell_x = pad_x + col_idx * col_w
                cell_y = ry
                self._day_boxes.append((cell_x, cell_y, col_w, row_h, day_num))

                cur_date = date(self._year, self._month, day_num)
                is_selected = cur_date == self._selected_date
                is_today = cur_date == today
                is_hovered = self._hover_day == day_num
                has_event = day_num in self._marked_days

                pill_w = min(col_w - 2.0, 24.0)
                pill_h = row_h - 2.0
                pill_x = cell_x + (col_w - pill_w) / 2.0
                pill_y = cell_y + 1.0

                if is_selected:
                    _rounded_rect(cr, pill_x, pill_y, pill_w, pill_h, 5.0)
                    cr.set_source_rgba(0.118, 0.557, 0.353, 1.0)
                    cr.fill()
                elif is_today:
                    _rounded_rect(cr, pill_x, pill_y, pill_w, pill_h, 5.0)
                    cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.18 if is_dark else 0.12)
                    cr.fill()
                elif is_hovered:
                    _rounded_rect(cr, pill_x, pill_y, pill_w, pill_h, 5.0)
                    cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.10)
                    cr.fill()

                dl = PangoCairo.create_layout(cr)
                dl.set_font_description(day_bold_font if (is_selected or is_today) else day_font)
                dl.set_text(str(day_num), -1)
                dw, dh = dl.get_pixel_size()
                if is_selected:
                    cr.set_source_rgba(1.0, 1.0, 1.0, 1.0)
                else:
                    cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.94 if is_today else 0.88)
                text_y = pill_y + (pill_h - dh) / 2.0 - (2.0 if has_event else 0.5)
                cr.move_to(pill_x + (pill_w - dw) / 2.0, text_y)
                PangoCairo.show_layout(cr, dl)

                # Klar sichtbarer Termin-Markierungspunkt unter dem Datum
                if has_event:
                    if is_selected:
                        cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
                    elif is_dark:
                        cr.set_source_rgba(0.29, 0.87, 0.62, 0.98)
                    else:
                        cr.set_source_rgba(0.118, 0.557, 0.353, 0.98)
                    cr.arc(pill_x + pill_w / 2.0, pill_y + pill_h - 3.6, 2.2, 0, 2 * math.pi)
                    cr.fill()

        return False


class TimelineCanvas(Gtk.DrawingArea):
    """24-Stunden-Zeitraster (Woche & Tag) mit Cairo-Darstellung, 500ms Randzeiten-Slide & Drag&Drop."""

    def __init__(
        self,
        store: dict[str, Any],
        days: list[date],
        on_click_event: Callable[[str], None],
        on_create_slot: Callable[[datetime, datetime], None],
        on_move_event: Callable[[str, datetime, datetime, bool], None] | None = None,
        work_start: int = 8,
        work_end: int = 18,
        collapsed: bool = False,
        show_description: bool = False,
        scrolled_window: Gtk.ScrolledWindow | None = None,
    ) -> None:
        super().__init__()
        self.store = store
        self.days = days
        self.on_click_event = on_click_event
        self.on_create_slot = on_create_slot
        self.on_move_event = on_move_event
        self.work_start = max(0, min(22, work_start))
        self.work_end = max(self.work_start + 1, min(24, work_end))
        self.show_description = show_description
        self.scrolled_window = scrolled_window
        self._collapse_progress: float = 1.0 if collapsed else 0.0
        self._anim_source_id: int = 0
        self.hit_boxes: list[dict[str, Any]] = []
        self._drag: dict[str, Any] | None = None

        init_hours = (self.work_end - self.work_start) if collapsed else 24
        self.set_size_request(360, max(1, init_hours) * HOUR_HEIGHT)
        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        self.connect("draw", self.on_draw)
        self.connect("button-press-event", self.on_button_press)
        self.connect("motion-notify-event", self.on_motion_notify)
        self.connect("button-release-event", self.on_button_release)
        self.connect("destroy", self._on_destroy)

    def _on_destroy(self, *_args: Any) -> None:
        if self._anim_source_id:
            GLib.source_remove(self._anim_source_id)
            self._anim_source_id = 0

    def _metrics(self) -> tuple[float, float, float, float, float]:
        p = max(0.0, min(1.0, self._collapse_progress))
        core_hours = max(1, self.work_end - self.work_start)
        collapsed_bars_h = (28.0 if self.work_start > 0 else 0.0) + (28.0 if self.work_end < 24 else 0.0)
        viewport_h = 0.0
        if self.scrolled_window is not None:
            viewport_h = float(self.scrolled_window.get_allocated_height())
        if viewport_h <= 1.0:
            viewport_h = float(self.get_allocation().height)
        expanded_core_h = (
            max(float(HOUR_HEIGHT), (viewport_h - collapsed_bars_h) / core_hours)
            if viewport_h > 1.0
            else float(HOUR_HEIGHT)
        )
        off_h = float(HOUR_HEIGHT) * (1.0 - p)
        core_h = float(HOUR_HEIGHT) + (expanded_core_h - float(HOUR_HEIGHT)) * p
        early_h = self.work_start * off_h
        core_total_h = core_hours * core_h
        late_h = (24 - self.work_end) * off_h
        total_h = max(1.0, early_h + core_total_h + late_h)
        return off_h, core_h, early_h, core_total_h, total_h

    def _minute_to_y(self, minute: float) -> float:
        off_h, core_h, early_h, core_total_h, _total_h = self._metrics()
        m = max(0.0, min(24.0 * 60.0, minute))
        ws_min = self.work_start * 60.0
        we_min = self.work_end * 60.0
        if m <= ws_min:
            return (m / 60.0) * off_h
        if m <= we_min:
            return early_h + ((m - ws_min) / 60.0) * core_h
        return early_h + core_total_h + ((m - we_min) / 60.0) * off_h

    def _y_to_minute(self, y: float) -> float:
        off_h, core_h, early_h, core_total_h, _total_h = self._metrics()
        ws_min = self.work_start * 60.0
        we_min = self.work_end * 60.0
        if off_h > 0.5 and y < early_h:
            return max(0.0, (y / off_h) * 60.0)
        if y <= early_h + core_total_h:
            return ws_min + ((y - early_h) / max(1.0, core_h)) * 60.0
        if off_h > 0.5:
            return min(24.0 * 60.0, we_min + ((y - early_h - core_total_h) / off_h) * 60.0)
        return we_min

    def animate_collapse(
        self, collapse: bool, duration_ms: int = 500, anchor: str = "default"
    ) -> None:
        if self._anim_source_id:
            GLib.source_remove(self._anim_source_id)
            self._anim_source_id = 0

        start_p = self._collapse_progress
        target_p = 1.0 if collapse else 0.0
        if abs(target_p - start_p) < 0.001:
            self._collapse_progress = target_p
            self.set_vexpand(collapse)
            self.queue_resize()
            self.queue_draw()
            return

        start_t = time.monotonic()
        duration_s = max(0.05, duration_ms / 1000.0)
        vadj = (
            self.scrolled_window.get_vadjustment()
            if (
                self.scrolled_window is not None
                and not self.scrolled_window.in_destruction()
                and self.scrolled_window.get_parent() is not None
            )
            else None
        )
        start_scroll = vadj.get_value() if vadj is not None else 0.0
        if collapse:
            target_scroll = 0.0
        elif anchor == "top":
            target_scroll = 0.0
        elif anchor == "bottom":
            viewport_h = (
                float(self.scrolled_window.get_allocated_height())
                if self.scrolled_window is not None
                else 600.0
            )
            target_scroll = max(0.0, float(24 * HOUR_HEIGHT) - viewport_h)
        else:
            target_scroll = float(max(0, (self.work_start - 1) * HOUR_HEIGHT))

        def _tick() -> bool:
            elapsed = time.monotonic() - start_t
            raw_t = min(1.0, elapsed / duration_s)
            eased = (
                4.0 * raw_t * raw_t * raw_t
                if raw_t < 0.5
                else 1.0 - ((-2.0 * raw_t + 2.0) ** 3) / 2.0
            )
            self._collapse_progress = start_p + (target_p - start_p) * eased
            _off_h, _core_h, _early_h, _core_tot, total_h = self._metrics()
            self.set_size_request(360, max(120, int(round(total_h))))
            if vadj is not None:
                vadj.set_value(start_scroll + (target_scroll - start_scroll) * eased)
            self.queue_draw()
            if raw_t >= 1.0:
                self._collapse_progress = target_p
                self.set_vexpand(collapse)
                self._anim_source_id = 0
                self.queue_resize()
                self.queue_draw()
                return False
            return True

        self._anim_source_id = GLib.timeout_add(16, _tick)

    def update_data(self, store: dict[str, Any], days: list[date]) -> None:
        self.store = store
        self.days = days
        self.queue_draw()

    def _compute_day_layout(
        self, day: date
    ) -> list[tuple[datetime, datetime, dict[str, Any], int, int, bool]]:
        timed = [
            item
            for item in get_day_instances(self.store, day, only_visible=True)
            if not item[2].get("all_day")
        ]
        timed.sort(key=lambda item: item[0])
        columns: list[list[tuple[datetime, datetime, dict[str, Any]]]] = []
        placed: list[tuple[datetime, datetime, dict[str, Any], int, bool]] = []

        for s, e, ev in timed:
            col_idx = -1
            for idx, col_items in enumerate(columns):
                if col_items[-1][1] <= s:
                    col_items.append((s, e, ev))
                    col_idx = idx
                    break
            if col_idx == -1:
                columns.append([(s, e, ev)])
                col_idx = len(columns) - 1
            has_conflict = len(find_conflicts(self.store, s, e, exclude_event_id=ev["id"])) > 0
            placed.append((s, e, ev, col_idx, has_conflict))

        max_cols = max(1, len(columns))
        return [
            (s, e, ev, col, max_cols if conflict else 1, conflict)
            for s, e, ev, col, conflict in placed
        ]

    def on_draw(self, widget: Gtk.Widget, cr: Any) -> bool:
        alloc = widget.get_allocation()
        width = float(alloc.width)
        p = max(0.0, min(1.0, self._collapse_progress))
        fully_collapsed = p >= 0.999
        off_h, core_h, early_h, core_total_h, total_h = self._metrics()
        height = max(float(alloc.height), total_h)
        vis_start_min = self.work_start * 60 if fully_collapsed else 0
        vis_end_min = self.work_end * 60 if fully_collapsed else 24 * 60
        num_days = max(1, len(self.days))
        col_w = max(40.0, (width - TIME_AXIS_WIDTH) / num_days)

        style_ctx = widget.get_style_context()
        fg_rgba = style_ctx.get_color(Gtk.StateFlags.NORMAL)
        bg_found, bg_rgba = style_ctx.lookup_color("theme_base_color")
        if not bg_found:
            bg_rgba = Gdk.RGBA(1.0, 1.0, 1.0, 1.0)
        is_dark = (bg_rgba.red + bg_rgba.green + bg_rgba.blue) / 3.0 < 0.45

        # Grundflaeche
        cr.set_source_rgba(bg_rgba.red, bg_rgba.green, bg_rgba.blue, 1.0)
        cr.rectangle(0, 0, width, height)
        cr.fill()

        # Schattierung ausserhalb der Arbeitszeiten (gleitet mit off_h auf 0)
        shade_alpha = (0.08 if is_dark else 0.035) * (1.0 - p)
        if shade_alpha > 0.002:
            cr.set_source_rgba(0.5, 0.55, 0.62, shade_alpha)
            if early_h > 0.5:
                cr.rectangle(TIME_AXIS_WIDTH, 0, width - TIME_AXIS_WIDTH, early_h)
                cr.fill()
            late_h = (24 - self.work_end) * off_h
            if late_h > 0.5:
                cr.rectangle(
                    TIME_AXIS_WIDTH,
                    early_h + core_total_h,
                    width - TIME_AXIS_WIDTH,
                    late_h,
                )
                cr.fill()

        # Linke Stundenachse leicht absetzen
        cr.set_source_rgba(0.5, 0.55, 0.62, 0.06 if is_dark else 0.03)
        cr.rectangle(0, 0, TIME_AXIS_WIDTH, height)
        cr.fill()

        # Horizontale 1px-Stundenlinien + exakte Stundenbeschriftung
        line_alpha = 0.16 if is_dark else 0.11
        label_font = Pango.FontDescription("monospace 8")

        for h in range(24):
            is_core = self.work_start <= h < self.work_end
            slot_h = core_h if is_core else off_h
            if slot_h < 0.5:
                continue
            y = self._minute_to_y(h * 60.0)
            y_px = math.floor(y) + 0.5
            row_fade = 1.0 if is_core else max(0.0, 1.0 - p * 1.25)
            cr.set_source_rgba(fg_rgba.red, fg_rgba.green, fg_rgba.blue, line_alpha * row_fade)
            cr.set_line_width(1.0)
            cr.move_to(TIME_AXIS_WIDTH, y_px)
            cr.line_to(width, y_px)
            cr.stroke()

            if slot_h >= 10.0:
                layout = PangoCairo.create_layout(cr)
                layout.set_font_description(label_font)
                layout.set_text(f"{h:02d}:00", -1)
                tw, th = layout.get_pixel_size()
                is_first = (h == self.work_start) if fully_collapsed else (h == 0)
                label_y = y + 2.0 if is_first else y - th / 2.0
                cr.set_source_rgba(fg_rgba.red, fg_rgba.green, fg_rgba.blue, 0.55 * row_fade)
                cr.move_to(TIME_AXIS_WIDTH - tw - 8.0, label_y)
                PangoCairo.show_layout(cr, layout)

        # Vertikale 1px-Tagesspalten
        cr.set_source_rgba(fg_rgba.red, fg_rgba.green, fg_rgba.blue, 0.18 if is_dark else 0.14)
        cr.set_line_width(1.0)
        for i in range(num_days + 1):
            x_px = math.floor(TIME_AXIS_WIDTH + i * col_w) + 0.5
            cr.move_to(x_px, 0)
            cr.line_to(x_px, height)
            cr.stroke()

        # Terminbloecke zeichnen + Hit-Boxes erfassen
        self.hit_boxes = []
        source_map = {s["id"]: s for s in self.store.get("sources", [])}
        title_font = Pango.FontDescription("Sans Bold 8.5")
        meta_font = Pango.FontDescription("monospace 7.5")
        desc_font = Pango.FontDescription("Sans 7.8")

        now = datetime.now()
        today = now.date()

        for day_idx, day in enumerate(self.days):
            col_x = TIME_AXIS_WIDTH + day_idx * col_w
            for s_dt, e_dt, ev, col, total_cols, has_conflict in self._compute_day_layout(day):
                start_min = (s_dt.hour * 60 + s_dt.minute) if s_dt.date() == day else 0
                raw_end_min = (e_dt.hour * 60 + e_dt.minute) if e_dt.date() == day else 24 * 60
                end_min = min(24 * 60, max(start_min + 25, raw_end_min))
                strictly_off = end_min <= self.work_start * 60 or start_min >= self.work_end * 60
                if fully_collapsed and strictly_off:
                    continue

                draw_start = max(vis_start_min, start_min) if fully_collapsed else start_min
                draw_end = min(vis_end_min, end_min) if fully_collapsed else end_min
                top_y = self._minute_to_y(draw_start) + 1.0
                bot_y = self._minute_to_y(draw_end)
                raw_h = bot_y - top_y
                box_h = max(0.0, raw_h - 1.0) if strictly_off else max(18.0, raw_h - 1.0)
                if box_h < 1.0:
                    continue
                sub_w = col_w / total_cols
                box_x = col_x + col * sub_w + 3.0
                box_w = max(24.0, sub_w - 6.0)

                src = source_map.get(ev["calendar_id"], {})
                r, g, b = hex_to_rgba_tuple(src.get("color", "#1E8E5A"))
                locked = bool(src.get("read_only")) or src.get("sync_status") == "offline_readonly"
                is_being_dragged = bool(
                    self._drag and self._drag.get("dragging") and self._drag.get("ev_id") == ev["id"]
                )
                fade = 0.35 if is_being_dragged else (max(0.0, 1.0 - p * 1.25) if strictly_off else 1.0)

                rx = math.floor(box_x) + 0.5
                ry = math.floor(top_y) + 0.5
                rw = max(1.0, math.floor(box_w))
                rh = max(1.0, math.floor(box_h))

                # Deckende, farbige Flaeche (mischt Kalenderfarbe mit Hintergrund, damit Rasterlinien nicht durchscheinen)
                mix_ratio = 0.40 if is_dark else 0.28
                fill_r = bg_rgba.red * (1.0 - mix_ratio) + r * mix_ratio
                fill_g = bg_rgba.green * (1.0 - mix_ratio) + g * mix_ratio
                fill_b = bg_rgba.blue * (1.0 - mix_ratio) + b * mix_ratio

                _rounded_rect(cr, rx, ry, rw, rh, 4.0)
                cr.set_source_rgba(fill_r, fill_g, fill_b, 0.97 * fade)
                cr.fill()

                # Kraeftiger 3px Farbakzent links (sauber in die abgerundete Karte geclippt)
                cr.save()
                _rounded_rect(cr, rx, ry, rw, rh, 4.0)
                cr.clip()
                if has_conflict:
                    cr.set_source_rgba(0.85, 0.47, 0.02, 0.98 * fade)
                else:
                    cr.set_source_rgba(r, g, b, 0.98 * fade)
                cr.rectangle(rx, ry, 3.0, rh)
                cr.fill()
                cr.restore()

                _rounded_rect(cr, rx, ry, rw, rh, 4.0)
                if has_conflict:
                    cr.set_source_rgba(0.85, 0.47, 0.02, 0.95 * fade)
                else:
                    cr.set_source_rgba(r, g, b, 0.85 * fade)
                cr.set_line_width(1.0)
                cr.stroke()

                self.hit_boxes.append(
                    {
                        "x": box_x,
                        "y": top_y,
                        "w": box_w,
                        "h": box_h,
                        "ev_id": ev["id"],
                        "day_idx": day_idx,
                        "start_dt": s_dt,
                        "end_dt": e_dt,
                        "start_min": start_min,
                        "duration_min": max(15, int(round((e_dt - s_dt).total_seconds() / 60.0))),
                        "locked": locked,
                        "color": (r, g, b),
                        "title": ev.get("title", "Termin"),
                    }
                )

                # Clip Text sauber in den Terminblock
                cr.save()
                cr.rectangle(box_x + 5.0, top_y + 1.0, max(1.0, box_w - 9.0), max(1.0, box_h - 2.0))
                cr.clip()

                # Farbpunkt
                cr.set_source_rgba(r, g, b, fade)
                cr.arc(box_x + 10.0, top_y + 9.0, 2.8, 0, 2 * math.pi)
                cr.fill()

                # Titel
                t_layout = PangoCairo.create_layout(cr)
                t_layout.set_font_description(title_font)
                t_layout.set_ellipsize(Pango.EllipsizeMode.END)
                t_layout.set_width(int(max(10.0, box_w - 21.0) * Pango.SCALE))
                prefix = "⚠ " if has_conflict else ""
                t_layout.set_text(f"{prefix}{ev.get('title', 'Termin')}", -1)
                cr.set_source_rgba(fg_rgba.red, fg_rgba.green, fg_rgba.blue, 0.98 * fade)
                cr.move_to(box_x + 16.0, top_y + 2.0)
                PangoCairo.show_layout(cr, t_layout)

                # Uhrzeit + Ort + optionale Beschreibung
                desc_clean = " ".join((ev.get("description") or "").split())
                want_desc = self.show_description and bool(desc_clean)
                if box_h >= 28.0:
                    m_layout = PangoCairo.create_layout(cr)
                    m_layout.set_font_description(meta_font)
                    m_layout.set_ellipsize(Pango.EllipsizeMode.END)
                    m_layout.set_width(int(max(10.0, box_w - 13.0) * Pango.SCALE))
                    loc = f" · {ev['location']}" if ev.get("location") else ""
                    if want_desc and box_h < 44.0:
                        m_layout.set_text(
                            f"{s_dt.strftime('%H:%M')}–{e_dt.strftime('%H:%M')} · {desc_clean}",
                            -1,
                        )
                    else:
                        m_layout.set_text(f"{s_dt.strftime('%H:%M')}–{e_dt.strftime('%H:%M')}{loc}", -1)
                    cr.set_source_rgba(fg_rgba.red, fg_rgba.green, fg_rgba.blue, 0.84 * fade)
                    cr.move_to(box_x + 7.0, top_y + 16.0)
                    PangoCairo.show_layout(cr, m_layout)

                if want_desc and box_h >= 44.0:
                    d_layout = PangoCairo.create_layout(cr)
                    d_layout.set_font_description(desc_font)
                    d_layout.set_wrap(Pango.WrapMode.WORD_CHAR)
                    d_layout.set_ellipsize(Pango.EllipsizeMode.END)
                    d_layout.set_width(int(max(10.0, box_w - 13.0) * Pango.SCALE))
                    d_layout.set_height(int(max(10.0, box_h - 32.0) * Pango.SCALE))
                    d_layout.set_text(desc_clean, -1)
                    cr.set_source_rgba(fg_rgba.red, fg_rgba.green, fg_rgba.blue, 0.88 * fade)
                    cr.move_to(box_x + 7.0, top_y + 29.0)
                    PangoCairo.show_layout(cr, d_layout)

                cr.restore()

            # Rote 1px-Live-Zeitlinie auf dem heutigen Tag
            now_min = now.hour * 60 + now.minute
            if day == today and vis_start_min <= now_min <= vis_end_min:
                now_y = self._minute_to_y(float(now_min))
                now_y_px = math.floor(now_y) + 0.5
                cr.set_source_rgba(0.88, 0.11, 0.28, 0.95)
                cr.arc(col_x, now_y_px, 3.2, 0, 2 * math.pi)
                cr.fill()
                cr.set_line_width(1.0)
                cr.move_to(col_x, now_y_px)
                cr.line_to(col_x + col_w, now_y_px)
                cr.stroke()

        # Live-Vorschau beim Drag&Drop eines Terminblocks
        if self._drag and self._drag.get("dragging") and self.days:
            d = self._drag
            t_day_idx = max(0, min(len(self.days) - 1, int(d["target_day_idx"])))
            t_start_min = int(d["target_start_min"])
            dur_min = int(d["duration_min"])
            t_end_min = min(24 * 60, t_start_min + dur_min)
            draw_start = max(vis_start_min, t_start_min)
            draw_end = min(vis_end_min, max(draw_start + 15, t_end_min))
            gx = TIME_AXIS_WIDTH + t_day_idx * col_w + 3.0
            gw = max(24.0, col_w - 6.0)
            gy = self._minute_to_y(float(draw_start)) + 1.0
            gh = max(22.0, self._minute_to_y(float(draw_end)) - gy - 1.0)
            gr, gg, gb = d["color"]

            cr.save()
            _rounded_rect(
                cr,
                math.floor(gx) + 0.5,
                math.floor(gy) + 0.5,
                max(1.0, math.floor(gw)),
                max(1.0, math.floor(gh)),
                4.0,
            )
            cr.set_source_rgba(gr, gg, gb, 0.32 if is_dark else 0.24)
            cr.fill_preserve()
            cr.set_source_rgba(gr, gg, gb, 0.95)
            cr.set_dash([4.0, 3.0])
            cr.set_line_width(1.5)
            cr.stroke()
            cr.set_dash([])

            cr.rectangle(gx + 4.0, gy + 1.0, max(1.0, gw - 8.0), max(1.0, gh - 2.0))
            cr.clip()
            sh, sm = divmod(t_start_min, 60)
            eh, em = divmod(min(23 * 60 + 59, t_start_min + dur_min), 60)
            g_layout = PangoCairo.create_layout(cr)
            g_layout.set_font_description(title_font)
            g_layout.set_ellipsize(Pango.EllipsizeMode.END)
            g_layout.set_width(int(max(10.0, gw - 12.0) * Pango.SCALE))
            g_layout.set_text(f"{sh:02d}:{sm:02d}–{eh:02d}:{em:02d} · {d['title']}", -1)
            cr.set_source_rgba(fg_rgba.red, fg_rgba.green, fg_rgba.blue, 0.98)
            cr.move_to(gx + 6.0, gy + 3.0)
            PangoCairo.show_layout(cr, g_layout)
            cr.restore()

        return False

    def _set_cursor(self, cursor_name: str | None) -> None:
        gdk_win = self.get_window()
        if gdk_win is None:
            return
        if cursor_name:
            cursor = Gdk.Cursor.new_from_name(gdk_win.get_display(), cursor_name)
            gdk_win.set_cursor(cursor)
        else:
            gdk_win.set_cursor(None)

    def on_button_press(self, widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button != 1:
            return False

        # Zuerst pruefen, ob ein bestehender Terminblock gedrueckt wurde (Klick oder Drag&Drop)
        for box in reversed(self.hit_boxes):
            bx, by, bw, bh = box["x"], box["y"], box["w"], box["h"]
            if bx <= event.x <= bx + bw and by <= event.y <= by + bh:
                self._drag = {
                    "ev_id": box["ev_id"],
                    "orig_start": box["start_dt"],
                    "orig_end": box["end_dt"],
                    "duration_min": box["duration_min"],
                    "locked": box["locked"],
                    "color": box["color"],
                    "title": box["title"],
                    "press_x": event.x,
                    "press_y": event.y,
                    "offset_y": max(0.0, min(bh, event.y - by)),
                    "dragging": False,
                    "target_day_idx": box["day_idx"],
                    "target_start_min": box["start_min"],
                }
                return True

        # Sonst leeren Zeitslot geklickt -> neuen Termin an dieser Uhrzeit anlegen
        if event.x >= TIME_AXIS_WIDTH and self.days:
            alloc = widget.get_allocation()
            col_w = max(40.0, (alloc.width - TIME_AXIS_WIDTH) / len(self.days))
            day_idx = int((event.x - TIME_AXIS_WIDTH) // col_w)
            day_idx = max(0, min(len(self.days) - 1, day_idx))
            clicked_min = self._y_to_minute(event.y)
            hour = max(0, min(23, int(clicked_min // 60)))
            clicked_day = self.days[day_idx]
            start_dt = datetime(clicked_day.year, clicked_day.month, clicked_day.day, hour, 0)
            end_dt = start_dt + timedelta(hours=1)
            self.on_create_slot(start_dt, end_dt)
            return True

        return False

    def on_motion_notify(self, widget: Gtk.Widget, event: Gdk.EventMotion) -> bool:
        if not self._drag or self._drag.get("locked") or not self.on_move_event or not self.days:
            return False

        d = self._drag
        if not d["dragging"]:
            if math.hypot(event.x - d["press_x"], event.y - d["press_y"]) < 6.0:
                return False
            d["dragging"] = True
            self._set_cursor("grabbing")

        alloc = widget.get_allocation()
        col_w = max(40.0, (alloc.width - TIME_AXIS_WIDTH) / len(self.days))
        day_idx = int((event.x - TIME_AXIS_WIDTH) // col_w)
        day_idx = max(0, min(len(self.days) - 1, day_idx))

        fully_collapsed = self._collapse_progress >= 0.999
        vis_start_min = self.work_start * 60 if fully_collapsed else 0
        vis_end_min = self.work_end * 60 if fully_collapsed else 24 * 60
        raw_y = event.y - d["offset_y"]
        raw_min = self._y_to_minute(raw_y)
        snapped = int(round(raw_min / 15.0) * 15)
        max_start = max(vis_start_min, vis_end_min - 15)
        snapped = max(vis_start_min, min(max_start, snapped))

        if d["target_day_idx"] != day_idx or d["target_start_min"] != snapped:
            d["target_day_idx"] = day_idx
            d["target_start_min"] = snapped
            self.queue_draw()
        return True

    def on_button_release(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button != 1 or not self._drag:
            return False

        d = self._drag
        self._drag = None
        self._set_cursor(None)
        self.queue_draw()

        if d["dragging"] and self.on_move_event and self.days:
            target_day = self.days[max(0, min(len(self.days) - 1, int(d["target_day_idx"])))]
            sh, sm = divmod(int(d["target_start_min"]), 60)
            new_start = datetime(target_day.year, target_day.month, target_day.day, sh, sm)
            new_end = new_start + timedelta(minutes=int(d["duration_min"]))
            day_limit = datetime(target_day.year, target_day.month, target_day.day, 23, 59)
            if d["orig_start"].date() == d["orig_end"].date() and new_end > day_limit:
                new_end = day_limit
            if new_start != d["orig_start"] or new_end != d["orig_end"]:
                self.on_move_event(d["ev_id"], new_start, new_end, False)
            return True

        self.on_click_event(d["ev_id"])
        return True


class CalendarViewsWidget(Gtk.Box):
    """Container fuer alle 5 Kalenderansichten: Jahr, Monat, Woche, Tag (+ Freie Slots) und Agenda."""

    def __init__(
        self,
        store: dict[str, Any],
        on_select_date: Callable[[date], None],
        on_change_view: Callable[[str], None],
        on_click_event: Callable[[str], None],
        on_create_slot: Callable[[datetime, datetime], None],
        on_move_event: Callable[[str, datetime, datetime, bool], None] | None = None,
        on_open_weather_date: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.store = store
        self.view_mode = "week"
        self.selected_date = date.today()
        self.agenda_query = ""
        self.free_slot_duration = 60
        self._last_collapse_setting: bool | None = None
        self._off_hours_collapsed: bool = bool(store.get("settings", {}).get("collapse_off_hours", False))
        self._last_weekend_setting: bool | None = None
        self._weekend_collapsed: bool = bool(store.get("settings", {}).get("collapse_weekend", False))
        self._weather_snapshot: dict[str, Any] | None = None
        self._active_timeline_canvas: TimelineCanvas | None = None
        self._last_rendered_today: date = date.today()

        self.on_select_date = on_select_date
        self.on_change_view = on_change_view
        self.on_click_event = on_click_event
        self.on_create_slot = on_create_slot
        self.on_move_event = on_move_event
        self.on_open_weather_date = on_open_weather_date

        self.content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.pack_start(self.content_box, True, True, 0)

    def set_weather_snapshot(self, snapshot: dict[str, Any] | None) -> None:
        self._weather_snapshot = snapshot

    def _build_weather_chip(self, day: date, compact: bool) -> Gtk.Widget | None:
        settings = self.store.get("settings", {})
        if not bool(settings.get("modules", {}).get("weather", False)):
            return None
        if not bool(settings.get("weather_show_in_calendar", True)):
            return None
        if not self._weather_snapshot:
            return None
        day_iso = day.isoformat()
        daily_entry = next(
            (d for d in (self._weather_snapshot.get("daily") or []) if d.get("date") == day_iso),
            None,
        )
        if not daily_entry:
            return None

        unit = str(settings.get("weather_unit", "celsius"))
        wmo = get_wmo_meta(daily_entry.get("weather_code", 0), True)
        has_alert = any(
            str(al.get("onset", ""))[:10] <= day_iso <= (str(al.get("expires", ""))[:10] or day_iso)
            for al in (self._weather_snapshot.get("alerts") or [])
            if al.get("onset")
        )
        t_max = format_temp(daily_entry.get("temp_max"), unit, with_unit=False)
        t_min = format_temp(daily_entry.get("temp_min"), unit, with_unit=False)
        rain_p = int(daily_entry.get("precipitation_probability_max", 0))

        btn = Gtk.Button()
        btn.set_relief(Gtk.ReliefStyle.NONE)
        btn.set_valign(Gtk.Align.CENTER)
        btn.get_style_context().add_class("cn-weather-cal-btn")
        chip_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        if has_alert:
            al_lbl = Gtk.Label()
            al_lbl.set_markup(f"<span foreground='{theme_accent_hex('amber', self)}'>⚠</span>")
            chip_box.pack_start(al_lbl, False, False, 0)
        icon_size = 20 if compact else 22
        chip_box.pack_start(WeatherIconWidget(wmo["icon_key"], size=icon_size), False, False, 0)
        if compact:
            lbl = Gtk.Label()
            lbl.set_markup(f"<small><b>{t_max}</b></small>")
            lbl.get_style_context().add_class("cn-mono")
            chip_box.pack_start(lbl, False, False, 0)
        else:
            txt_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            txt_col.set_valign(Gtk.Align.CENTER)
            temp_lbl = Gtk.Label()
            temp_lbl.set_markup(f"<small><b>{t_max}</b>/{t_min}</small>")
            temp_lbl.set_xalign(1.0)
            temp_lbl.get_style_context().add_class("cn-mono")
            txt_col.pack_start(temp_lbl, False, False, 0)
            if rain_p >= 20:
                rain_lbl = Gtk.Label()
                rain_lbl.set_markup(
                    f"<span size='x-small' foreground='{theme_accent_hex('sky', self)}'>{rain_p}%</span>"
                )
                rain_lbl.set_xalign(1.0)
                rain_lbl.get_style_context().add_class("cn-mono")
                txt_col.pack_start(rain_lbl, False, False, 0)
            chip_box.pack_start(txt_col, False, False, 0)
        btn.add(chip_box)
        btn.set_tooltip_text(
            f"{wmo['label']} · Max {t_max} / Min {t_min} · Regen {rain_p}% (Klicken für Wetterdetails)"
        )
        if self.on_open_weather_date:
            btn.connect("clicked", lambda _b, iso=day_iso: self.on_open_weather_date(iso))
        return btn

    def _is_event_locked(self, ev: dict[str, Any]) -> bool:
        for src in self.store.get("sources", []):
            if src.get("id") == ev.get("calendar_id"):
                return bool(src.get("read_only")) or src.get("sync_status") == "offline_readonly"
        return False

    def _attach_event_drag_source(self, widget: Gtk.Widget, ev: dict[str, Any]) -> None:
        if not self.on_move_event or self._is_event_locked(ev):
            return
        widget.drag_source_set(
            Gdk.ModifierType.BUTTON1_MASK,
            DND_EVENT_TARGETS,
            Gdk.DragAction.MOVE,
        )
        widget.connect(
            "drag-data-get",
            lambda _w, _ctx, sel, _info, _time, eid=ev["id"]: sel.set_text(eid, -1),
        )

    def _attach_day_drop_target(
        self,
        widget: Gtk.Widget,
        target_day: date,
        force_all_day: bool = False,
    ) -> None:
        if not self.on_move_event:
            return
        widget.drag_dest_set(Gtk.DestDefaults.ALL, DND_EVENT_TARGETS, Gdk.DragAction.MOVE)

        def on_motion(w: Gtk.Widget, _ctx: Any, _x: int, _y: int, _time: int) -> bool:
            w.get_style_context().add_class("cn-drop-target")
            return True

        def on_leave(w: Gtk.Widget, _ctx: Any, _time: int) -> None:
            w.get_style_context().remove_class("cn-drop-target")

        def on_received(
            w: Gtk.Widget,
            _ctx: Any,
            _x: int,
            _y: int,
            sel: Gtk.SelectionData,
            _info: int,
            _time: int,
        ) -> None:
            w.get_style_context().remove_class("cn-drop-target")
            ev_id = (sel.get_text() or "").strip()
            if not ev_id or not self.on_move_event:
                return
            ev = next((e for e in self.store.get("events", []) if e.get("id") == ev_id), None)
            if not ev or self._is_event_locked(ev):
                return
            orig_start = parse_dt(ev["start"])
            orig_end = parse_dt(ev["end"])
            all_day = True if force_all_day else bool(ev.get("all_day"))
            if all_day:
                span_days = max(0, (orig_end.date() - orig_start.date()).days)
                new_start = datetime(target_day.year, target_day.month, target_day.day, 0, 0)
                end_day = target_day + timedelta(days=span_days)
                new_end = datetime(end_day.year, end_day.month, end_day.day, 23, 59)
            else:
                duration = max(timedelta(minutes=15), orig_end - orig_start)
                new_start = datetime(
                    target_day.year,
                    target_day.month,
                    target_day.day,
                    orig_start.hour,
                    orig_start.minute,
                )
                new_end = new_start + duration
            self.on_move_event(ev_id, new_start, new_end, all_day)

        widget.connect("drag-motion", on_motion)
        widget.connect("drag-leave", on_leave)
        widget.connect("drag-data-received", on_received)

    def _clear_timeline_canvas(self, canvas: TimelineCanvas) -> None:
        if self._active_timeline_canvas is canvas:
            self._active_timeline_canvas = None

    def tick_minute(self, store: dict[str, Any], view_mode: str, selected_date: date) -> str:
        """Aktualisiert beim Minutentakt leichtgewichtig nur die Zeitlinie oder bei Datumswechsel komplett."""
        today = date.today()
        if today != self._last_rendered_today:
            self.render(store, view_mode, selected_date)
            return "full_render"
        if view_mode in ("day", "week") and self._active_timeline_canvas is not None:
            self._active_timeline_canvas.queue_draw()
            return "redraw_timeline"
        return "noop"

    def render(self, store: dict[str, Any], view_mode: str, selected_date: date) -> None:
        self.store = store
        self.view_mode = view_mode
        self.selected_date = selected_date
        self._last_rendered_today = date.today()
        self._active_timeline_canvas = None
        collapse_setting = bool(store.get("settings", {}).get("collapse_off_hours", False))
        if self._last_collapse_setting != collapse_setting:
            self._last_collapse_setting = collapse_setting
            self._off_hours_collapsed = collapse_setting

        weekend_setting = bool(store.get("settings", {}).get("collapse_weekend", False))
        if self._last_weekend_setting != weekend_setting:
            self._last_weekend_setting = weekend_setting
            self._weekend_collapsed = weekend_setting

        for child in self.content_box.get_children():
            self.content_box.remove(child)

        if view_mode == "year":
            widget = self._build_year_view()
        elif view_mode == "month":
            widget = self._build_month_view()
        elif view_mode == "week":
            week_start = start_of_week(selected_date)
            days = [week_start + timedelta(days=i) for i in range(7)]
            widget = self._build_timeline_view(days, include_day_rail=False)
        elif view_mode == "day":
            widget = self._build_timeline_view([selected_date], include_day_rail=True)
        else:
            widget = self._build_agenda_view()

        self.content_box.pack_start(widget, True, True, 0)
        self.content_box.show_all()

    def _get_special_markers_map(self, years: set[int]) -> dict[date, list[dict[str, Any]]]:
        settings = self.store.get("settings", {})
        show_dst = bool(settings.get("show_dst_changes", False))
        show_seasons = bool(settings.get("show_seasons", False))
        if not (show_dst or show_seasons) or not years:
            return {}
        return get_calendar_markers_by_date(
            years=years,
            show_dst=show_dst,
            show_seasons=show_seasons,
            southern_hemisphere=get_default_weather_hemisphere_is_south(self.store),
        )

    def _build_special_marker_chip(
        self,
        marker: dict[str, Any],
        compact: bool = True,
        muted: bool = False,
    ) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        box.get_style_context().add_class("cn-special-marker")
        color = str(marker.get("color", "#6366F1"))
        _apply_special_marker_css(box, color, is_agenda=False)
        if muted:
            box.set_opacity(0.60)

        symbol = GLib.markup_escape_text(str(marker.get("symbol", "★")))
        if compact:
            text_val = GLib.markup_escape_text(str(marker.get("short_label", "")))
            markup = f"<span foreground='{color}'><b>{symbol}</b></span> <small>{text_val}</small>"
        else:
            label_txt = GLib.markup_escape_text(str(marker.get("label", "")))
            time_str = str(marker.get("time_str", "")).strip()
            time_part = (
                f" <span alpha='75%'><small>· {GLib.markup_escape_text(time_str)}</small></span>"
                if time_str
                else ""
            )
            markup = f"<span foreground='{color}'><b>{symbol}</b></span> <small><b>{label_txt}</b></small>{time_part}"

        lbl = Gtk.Label()
        lbl.set_markup(markup)
        lbl.set_xalign(0.0)
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        lbl.set_width_chars(1)
        box.pack_start(lbl, True, True, 0)
        box.set_tooltip_text(str(marker.get("detail") or marker.get("label") or ""))
        return box

    # ------------------------------------------------------------------
    # JAHRESANSICHT (12 Monate, volle Hoehe & responsives 1–4-Spalten-Raster)
    # ------------------------------------------------------------------
    def _build_year_view(self) -> Gtk.Widget:
        year = self.selected_date.year
        today = date.today()
        settings = self.store.get("settings", {})
        show_leap_banner = bool(settings.get("show_leap_year_in_year", False)) and is_leap_year(year)
        special_markers = self._get_special_markers_map({year})

        scrolled = Gtk.ScrolledWindow()
        # EXTERNAL blendet horizontale Scrollbalken aus, ohne die Fensterbreite
        # an ein 4-Spalten-Raster zu fesseln -> echtes 4 -> 3 -> 2 -> 1 Umbrechen!
        scrolled.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_overlay_scrolling(False)
        scrolled.set_min_content_width(220)
        scrolled.set_propagate_natural_width(False)
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)

        source_map = {s["id"]: s for s in self.store.get("sources", [])}
        year_instances = get_range_instances(
            self.store,
            date(year, 1, 1),
            date(year, 12, 31),
            only_visible=True,
        )

        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        grid.set_border_width(14)
        grid.set_hexpand(True)
        grid.set_vexpand(True)
        grid.set_column_homogeneous(True)
        grid.set_row_homogeneous(True)

        def calc_cols(avail_w: int) -> int:
            if avail_w >= 980:
                return 4
            if avail_w >= 720:
                return 3
            if avail_w >= 460:
                return 2
            return 1

        initial_w = self.get_allocation().width
        initial_cols = calc_cols(max(0, initial_w - 18)) if initial_w > 1 else 4
        month_cards: list[Gtk.Widget] = []

        for month_idx in range(12):
            month_num = month_idx + 1
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            card.set_hexpand(True)
            card.set_vexpand(True)
            card.set_size_request(-1, 196)
            card.get_style_context().add_class("cn-panel")
            card.get_style_context().add_class("cn-year-card")
            if year == today.year and month_num == today.month:
                card.get_style_context().add_class("cn-year-month-current")

            days_in_month = calendar.monthrange(year, month_num)[1]
            month_event_total = 0
            day_events_cache: dict[int, list[tuple[datetime, datetime, dict[str, Any]]]] = {}
            month_specials: list[tuple[date, dict[str, Any]]] = []
            for d_num in range(1, days_in_month + 1):
                day_key = date(year, month_num, d_num)
                items = year_instances.get(day_key)
                if items:
                    day_events_cache[d_num] = items
                    month_event_total += len(items)
                for m in special_markers.get(day_key, ()):
                    month_specials.append((day_key, m))

            # Monats-Kopfzeile
            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            m_btn = Gtk.Button()
            m_btn.set_relief(Gtk.ReliefStyle.NONE)
            m_lbl = Gtk.Label()
            if year == today.year and month_num == today.month:
                m_lbl.set_markup(f"<span foreground='#1E8E5A'><b>{GERMAN_MONTHS[month_idx]}</b></span>")
            else:
                m_lbl.set_markup(f"<b>{GERMAN_MONTHS[month_idx]}</b>")
            m_lbl.set_xalign(0.0)
            m_btn.add(m_lbl)
            m_btn.set_tooltip_text(f"{GERMAN_MONTHS[month_idx]} {year} öffnen")
            m_btn.connect("clicked", self._on_year_month_jump, date(year, month_num, 1))
            hdr.pack_start(m_btn, False, False, 0)

            if month_event_total > 0:
                cnt_lbl = Gtk.Label(
                    label=f"{month_event_total} {'Termin' if month_event_total == 1 else 'Termine'}"
                )
                cnt_lbl.get_style_context().add_class("dim-label")
                cnt_lbl.get_style_context().add_class("cn-mono")
                hdr.pack_end(cnt_lbl, False, False, 0)
            card.pack_start(hdr, False, False, 0)

            # Kompakte Spaltenkoepfe (KW + Mo..So)
            wd_grid = Gtk.Grid(column_spacing=2, row_spacing=0)
            wd_grid.set_column_homogeneous(True)
            wd_grid.set_hexpand(True)
            kw_hdr = Gtk.Label(label="KW")
            kw_hdr.get_style_context().add_class("dim-label")
            kw_hdr.get_style_context().add_class("cn-year-kw")
            wd_grid.attach(kw_hdr, 0, 0, 1, 1)
            for col_i, wd in enumerate(GERMAN_WEEKDAYS_SHORT):
                wd_lbl = Gtk.Label(label=wd)
                wd_lbl.get_style_context().add_class("dim-label")
                wd_grid.attach(wd_lbl, col_i + 1, 0, 1, 1)
            card.pack_start(wd_grid, False, False, 0)

            # 8-Spalten Wochenraster (fuellt 100% der verbleibenden Kartenhoehe)
            m_grid = Gtk.Grid(column_spacing=2, row_spacing=2)
            m_grid.set_column_homogeneous(True)
            m_grid.set_row_homogeneous(True)
            m_grid.set_hexpand(True)
            m_grid.set_vexpand(True)

            first_wd = date(year, month_num, 1).isoweekday() - 1  # Mo=0..So=6
            month_cells: list[date | None] = [None] * first_wd + [
                date(year, month_num, d_num) for d_num in range(1, days_in_month + 1)
            ]
            while len(month_cells) % 7 != 0:
                month_cells.append(None)

            for w_idx in range(len(month_cells) // 7):
                row_cells = month_cells[w_idx * 7 : w_idx * 7 + 7]
                first_valid = next((c for c in row_cells if c is not None), None)
                kw_num = first_valid.isocalendar().week if first_valid else 0
                kw_lbl = Gtk.Label(label=str(kw_num) if kw_num else "")
                kw_lbl.set_hexpand(True)
                kw_lbl.set_vexpand(True)
                kw_lbl.get_style_context().add_class("dim-label")
                kw_lbl.get_style_context().add_class("cn-year-kw")
                m_grid.attach(kw_lbl, 0, w_idx, 1, 1)

                for col_i, day_obj in enumerate(row_cells):
                    if day_obj is None:
                        continue
                    d_num = day_obj.day
                    day_btn = Gtk.Button()
                    day_btn.set_relief(Gtk.ReliefStyle.NONE)
                    day_btn.set_hexpand(True)
                    day_btn.set_vexpand(True)
                    ctx = day_btn.get_style_context()
                    ctx.add_class("cn-year-day-btn")

                    evs = day_events_cache.get(d_num, [])
                    day_markers = special_markers.get(day_obj, [])
                    if day_obj == today:
                        ctx.add_class("cn-year-day-today")
                    elif day_obj == self.selected_date:
                        ctx.add_class("cn-year-day-selected")
                    elif day_markers:
                        ctx.add_class("cn-year-day-special")

                    lbl = Gtk.Label()
                    tooltip_parts = [f"{format_german_date(day_obj)} · KW {kw_num}"]
                    if evs:
                        tooltip_parts.append(
                            f"{len(evs)} {'Termin' if len(evs) == 1 else 'Termine'}"
                        )
                    if day_markers:
                        for dm in day_markers:
                            tooltip_parts.append(str(dm.get("detail") or dm.get("label") or ""))

                    if evs:
                        first_src = source_map.get(evs[0][2]["calendar_id"], {})
                        dot_col = "#ffffff" if day_obj == today else first_src.get("color", "#1E8E5A")
                        lbl.set_markup(f"{d_num}<span foreground='{dot_col}'>·</span>")
                    elif day_markers:
                        m_col = "#ffffff" if day_obj == today else str(day_markers[0].get("color", "#6366F1"))
                        lbl.set_markup(f"{d_num}<span foreground='{m_col}'>•</span>")
                    else:
                        lbl.set_text(str(d_num))
                    day_btn.set_tooltip_text("\n".join(tooltip_parts))
                    day_btn.add(lbl)
                    day_btn.connect("clicked", self._on_month_day_jump, day_obj)
                    m_grid.attach(day_btn, col_i + 1, w_idx, 1, 1)

            card.pack_start(m_grid, True, True, 0)

            if month_specials:
                markers_footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                markers_footer.get_style_context().add_class("cn-year-month-markers")
                for m_day, m_info in month_specials:
                    m_btn_item = Gtk.Button()
                    m_btn_item.set_relief(Gtk.ReliefStyle.NONE)
                    m_btn_item.get_style_context().add_class("cn-year-month-marker-btn")
                    m_col = str(m_info.get("color", "#6366F1"))
                    m_sym = GLib.markup_escape_text(str(m_info.get("symbol", "★")))
                    m_short = GLib.markup_escape_text(str(m_info.get("short_label", "")))
                    ml = Gtk.Label()
                    ml.set_markup(
                        f"<span foreground='{m_col}'><b>{m_sym}</b></span> "
                        f"<small><b>{m_day.day:02d}.</b> {m_short}</small>"
                    )
                    ml.set_xalign(0.0)
                    ml.set_ellipsize(Pango.EllipsizeMode.END)
                    ml.set_width_chars(1)
                    m_btn_item.add(ml)
                    m_btn_item.set_tooltip_text(str(m_info.get("detail") or m_info.get("label") or ""))
                    m_btn_item.connect("clicked", self._on_month_day_jump, m_day)
                    markers_footer.pack_start(m_btn_item, False, False, 0)
                card.pack_start(markers_footer, False, False, 0)

            month_cards.append(card)
            grid.attach(card, month_idx % initial_cols, month_idx // initial_cols, 1, 1)

        layout_state = {"cols": initial_cols, "queued": 0, "idle_id": 0, "alive": True}

        def apply_year_columns(new_cols: int) -> bool:
            layout_state["queued"] = 0
            layout_state["idle_id"] = 0
            if (
                not layout_state["alive"]
                or grid.in_destruction()
                or grid.get_parent() is None
                or layout_state["cols"] == new_cols
            ):
                return False
            layout_state["cols"] = new_cols
            for c in month_cards:
                if c.get_parent() is grid:
                    grid.remove(c)
            for idx, c in enumerate(month_cards):
                grid.attach(c, idx % new_cols, idx // new_cols, 1, 1)
            grid.show_all()
            grid.queue_resize()
            return False

        def on_year_size_allocate(_widget: Gtk.Widget, alloc: Gdk.Rectangle) -> None:
            if not layout_state["alive"] or alloc.width <= 1:
                return
            avail_w = max(0, alloc.width - 18)
            new_cols = calc_cols(avail_w)
            if new_cols != layout_state["cols"] and layout_state["queued"] != new_cols:
                if layout_state["idle_id"]:
                    GLib.source_remove(layout_state["idle_id"])
                    layout_state["idle_id"] = 0
                layout_state["queued"] = new_cols
                layout_state["idle_id"] = GLib.idle_add(apply_year_columns, new_cols)

        def on_year_destroy(*_args: Any) -> None:
            layout_state["alive"] = False
            if layout_state["idle_id"]:
                GLib.source_remove(layout_state["idle_id"])
                layout_state["idle_id"] = 0

        scrolled.connect("destroy", on_year_destroy)
        scrolled.connect("size-allocate", on_year_size_allocate)
        scrolled.add(grid)

        if not show_leap_banner:
            return scrolled

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.set_hexpand(True)
        outer.set_vexpand(True)

        banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        banner.get_style_context().add_class("cn-leap-year-banner")
        banner_lbl = Gtk.Label()
        banner_lbl.set_markup(
            f"<span foreground='#1E8E5A'><b>Schaltjahr {year}</b></span>"
            f" · 366 Tage · Zusätzlicher Schalttag am 29. Februar"
        )
        banner_lbl.set_xalign(0.0)
        banner_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        banner.pack_start(banner_lbl, True, True, 0)

        jump_btn = Gtk.Button.new_with_label("29. Feb. öffnen")
        jump_btn.set_relief(Gtk.ReliefStyle.NONE)
        jump_btn.get_style_context().add_class("cn-leap-year-jump-btn")
        jump_btn.connect("clicked", self._on_month_day_jump, date(year, 2, 29))
        banner.pack_end(jump_btn, False, False, 0)

        outer.pack_start(banner, False, False, 0)
        outer.pack_start(scrolled, True, True, 0)
        return outer

    def _on_year_month_jump(self, _btn: Gtk.Button, target: date) -> None:
        self.on_select_date(target)
        self.on_change_view("month")

    # ------------------------------------------------------------------
    # MONATSANSICHT (Exakte Monatswochen 4–6 Zeilen, buendige Spalten & KW)
    # ------------------------------------------------------------------
    def _build_month_view(self) -> Gtk.Widget:
        days = get_month_grid_days(self.selected_date.year, self.selected_date.month)
        num_weeks = max(1, len(days) // 7)
        source_map = {s["id"]: s for s in self.store.get("sources", [])}
        today = date.today()
        kw_col_w = 48
        special_markers = self._get_special_markers_map({d.year for d in days})
        show_moon_phases = bool(
            self.store.get("settings", {}).get("show_moon_phases_in_month", False)
        )
        moon_lat: float | None = None
        local_utc_offset = 0
        if show_moon_phases:
            w_locs = self.store.get("weather_locations") or []
            def_loc = next((loc for loc in w_locs if loc.get("is_default")), None)
            if def_loc is None and w_locs:
                def_loc = w_locs[0]
            if isinstance(def_loc, dict) and def_loc.get("latitude") is not None:
                try:
                    moon_lat = float(def_loc["latitude"])
                except (TypeError, ValueError):
                    moon_lat = None
            offset_td = datetime.now().astimezone().utcoffset()
            if offset_td is not None:
                local_utc_offset = int(offset_td.total_seconds())

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_overlay_scrolling(False)
        scrolled.set_min_content_width(220)
        scrolled.set_propagate_natural_width(False)
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)

        month_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        month_container.set_hexpand(True)
        month_container.set_vexpand(True)

        # Kopfzeile: [KW 48px] + [7 homogene Wochentagsspalten Mo..So]
        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        header_row.set_hexpand(True)

        kw_hdr = Gtk.Label(label="KW")
        kw_hdr.set_size_request(kw_col_w, -1)
        kw_hdr.get_style_context().add_class("cn-month-header")
        kw_hdr.get_style_context().add_class("cn-mono")
        header_row.pack_start(kw_hdr, False, False, 0)

        wd_grid = Gtk.Grid()
        wd_grid.set_column_homogeneous(True)
        wd_grid.set_hexpand(True)
        for idx, wd in enumerate(GERMAN_WEEKDAYS_FULL):
            lbl = Gtk.Label(label=wd)
            lbl.set_hexpand(True)
            lbl.set_xalign(0.0)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_width_chars(1)
            lbl.get_style_context().add_class("cn-month-header")
            wd_grid.attach(lbl, idx, 0, 1, 1)
        header_row.pack_start(wd_grid, True, True, 0)
        month_container.pack_start(header_row, False, False, 0)

        # Wochenzeilen (nur 4, 5 oder 6 Wochen, exakt zum gewaehlten Monat)
        weeks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        weeks_box.set_homogeneous(True)
        weeks_box.set_hexpand(True)
        weeks_box.set_vexpand(True)

        for week_idx in range(num_weeks):
            row_days = days[week_idx * 7 : week_idx * 7 + 7]
            kw = row_days[0].isocalendar().week

            week_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            week_row.set_hexpand(True)
            week_row.set_vexpand(True)

            # KW-Zelle exakt in derselben Zeile und Hoehe wie die 7 Tageszellen
            kw_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            kw_box.set_size_request(kw_col_w, -1)
            kw_box.set_vexpand(True)
            kw_box.get_style_context().add_class("cn-kw-cell")
            kw_lbl = Gtk.Label(label=f"{kw:02d}")
            kw_lbl.set_halign(Gtk.Align.CENTER)
            kw_lbl.set_valign(Gtk.Align.START)
            kw_lbl.set_margin_top(4)
            kw_lbl.get_style_context().add_class("dim-label")
            kw_box.pack_start(kw_lbl, False, False, 0)
            week_row.pack_start(kw_box, False, False, 0)

            # 7 exakt homogene Tagesspalten (pixelgenau unter Mo..So)
            row_days_grid = Gtk.Grid()
            row_days_grid.set_column_homogeneous(True)
            row_days_grid.set_hexpand(True)
            row_days_grid.set_vexpand(True)

            for col_idx, day in enumerate(row_days):
                in_month = day.month == self.selected_date.month
                cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                cell.set_hexpand(True)
                cell.set_vexpand(True)
                cell.set_size_request(0, 96)
                ctx = cell.get_style_context()
                ctx.add_class("cn-month-cell")
                if not in_month:
                    ctx.add_class("cn-month-cell-muted")
                elif day == today:
                    ctx.add_class("cn-month-cell-today")
                self._attach_day_drop_target(cell, day, force_all_day=False)

                top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
                day_btn = Gtk.Button.new_with_label(str(day.day))
                day_btn.set_relief(Gtk.ReliefStyle.NONE)
                day_btn.get_style_context().add_class("cn-mono")
                if day == today:
                    day_btn.get_style_context().add_class("cn-day-header-today")
                elif not in_month:
                    day_btn.get_style_context().add_class("dim-label")
                day_btn.connect("clicked", self._on_month_day_jump, day)
                top_row.pack_start(day_btn, False, False, 0)

                w_chip = self._build_weather_chip(day, compact=True)
                if w_chip is not None:
                    top_row.pack_start(w_chip, False, False, 0)

                if show_moon_phases:
                    moon = get_moon_phase_info(
                        date_iso=day.isoformat(),
                        latitude=moon_lat,
                        utc_offset_seconds=local_utc_offset,
                        is_today=False,
                    )
                    moon_widget = MoonPhaseWidget(
                        phase=float(moon["phase"]),
                        illumination=int(moon["illumination"]),
                        size=18,
                        southern_hemisphere=bool(moon["southern_hemisphere"]),
                    )
                    moon_widget.set_tooltip_text(
                        f"{moon['label']} ({moon['illumination']} %) · {moon['hemisphere_label']}"
                    )
                    if not in_month:
                        moon_widget.set_opacity(0.55)
                    top_row.pack_end(moon_widget, False, False, 0)

                add_btn = Gtk.Button.new_with_label("+")
                add_btn.set_relief(Gtk.ReliefStyle.NONE)
                add_btn.set_tooltip_text(f"Termin am {day.strftime('%d.%m.%Y')} anlegen")
                add_btn.connect(
                    "clicked",
                    lambda _b, d=day: self.on_create_slot(
                        datetime(d.year, d.month, d.day, 10, 0),
                        datetime(d.year, d.month, d.day, 11, 0),
                    ),
                )
                top_row.pack_end(add_btn, False, False, 0)
                cell.pack_start(top_row, False, False, 0)

                for marker in special_markers.get(day, ()):
                    cell.pack_start(
                        self._build_special_marker_chip(marker, compact=True, muted=not in_month),
                        False,
                        False,
                        0,
                    )

                day_events = get_day_instances(self.store, day, only_visible=True)
                for s_dt, _e_dt, ev in day_events[:3]:
                    src = source_map.get(ev["calendar_id"], {})
                    color = src.get("color", "#1E8E5A")
                    time_prefix = "" if ev.get("all_day") else f"{s_dt.strftime('%H:%M')} "
                    chip = Gtk.Button()
                    chip.set_relief(Gtk.ReliefStyle.NONE)
                    chip.get_style_context().add_class("cn-event-chip")
                    _apply_event_surface_css(chip, color, is_agenda=False)
                    lbl = Gtk.Label()
                    lbl.set_markup(
                        f"<span foreground='{color}'>●</span> <small>{GLib.markup_escape_text(time_prefix + ev['title'])}</small>"
                    )
                    lbl.set_xalign(0.0)
                    lbl.set_ellipsize(Pango.EllipsizeMode.END)
                    lbl.set_width_chars(1)
                    chip.add(lbl)
                    chip.connect("clicked", lambda _b, eid=ev["id"]: self.on_click_event(eid))
                    self._attach_event_drag_source(chip, ev)
                    cell.pack_start(chip, False, False, 0)

                if len(day_events) > 3:
                    more_btn = Gtk.Button.new_with_label(f"+{len(day_events) - 3} weitere")
                    more_btn.set_relief(Gtk.ReliefStyle.NONE)
                    more_btn.connect("clicked", self._on_month_day_jump, day)
                    cell.pack_start(more_btn, False, False, 0)

                row_days_grid.attach(cell, col_idx, 0, 1, 1)

            week_row.pack_start(row_days_grid, True, True, 0)
            weeks_box.pack_start(week_row, True, True, 0)

        month_container.pack_start(weeks_box, True, True, 0)
        scrolled.add(month_container)
        return scrolled

    def _on_month_day_jump(self, _btn: Gtk.Button, target: date) -> None:
        self.on_select_date(target)
        self.on_change_view("day")

    # ------------------------------------------------------------------
    # WOCHEN- & TAGESANSICHT (24h Cairo-Zeitraster + Ganztägig + Freie Slots)
    # ------------------------------------------------------------------
    def _build_timeline_view(self, days: list[date], include_day_rail: bool) -> Gtk.Widget:
        main_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)

        timeline_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        today = date.today()
        source_map = {s["id"]: s for s in self.store.get("sources", [])}

        is_week_view = (not include_day_rail) and len(days) == 7
        weekend_days = days[5:7] if is_week_view else []
        weekend_collapsed = is_week_view and self._weekend_collapsed
        visible_days = days[:5] if weekend_collapsed else days
        special_markers = self._get_special_markers_map({d.year for d in days})

        # Tages-Kopfzeile (exakt buendig mit Ganztägig-Leiste & Cairo-Zeitraster)
        hdr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        kw_lbl = Gtk.Label(label=f"KW {visible_days[0].isocalendar().week}")
        kw_lbl.set_size_request(TIME_AXIS_WIDTH, -1)
        kw_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        kw_lbl.set_width_chars(1)
        kw_lbl.set_xalign(0.5)
        kw_lbl.get_style_context().add_class("cn-kw-header")
        kw_lbl.get_style_context().add_class("cn-mono")
        hdr_box.pack_start(kw_lbl, False, False, 0)

        days_hdr_grid = Gtk.Grid()
        days_hdr_grid.set_column_homogeneous(True)
        days_hdr_grid.set_column_spacing(0)
        days_hdr_grid.set_hexpand(True)
        for day_idx, day in enumerate(visible_days):
            cell_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            cell_box.set_hexpand(True)
            if day_idx < len(visible_days) - 1:
                cell_box.get_style_context().add_class("cn-day-header-cell")
            btn = Gtk.Button()
            btn.set_relief(Gtk.ReliefStyle.NONE)
            btn.get_style_context().add_class("cn-day-header-btn")
            wd = GERMAN_WEEKDAYS_FULL[day.isoweekday() - 1]
            today_tag = " · Heute" if day == today else ""
            lbl = Gtk.Label()
            if day == today:
                lbl.set_markup(
                    f"<small>{wd}</small>\n<span foreground='{theme_accent_hex('emerald', self)}'><b>{day.day}</b><small>{today_tag}</small></span>"
                )
            else:
                lbl.set_markup(f"<small>{wd}</small>\n<b>{day.day}</b>")
            lbl.set_xalign(0.0)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.set_width_chars(1)
            btn.add(lbl)
            btn.connect("clicked", lambda _b, d=day: self.on_select_date(d))
            cell_box.pack_start(btn, True, True, 0)

            has_weekend_collapse = is_week_view and not weekend_collapsed and day_idx == 6
            w_chip = self._build_weather_chip(day, compact=False)
            if w_chip is not None:
                if has_weekend_collapse:
                    w_chip.set_margin_end(2)
                cell_box.pack_start(w_chip, False, False, 0)

            if has_weekend_collapse:
                collapse_btn = Gtk.Button()
                collapse_btn.set_relief(Gtk.ReliefStyle.NONE)
                collapse_btn.set_valign(Gtk.Align.START)
                collapse_btn.set_size_request(20, 20)
                collapse_btn.get_style_context().add_class("cn-weekend-collapse-btn")
                collapse_btn.set_tooltip_text("Samstag & Sonntag einklappen")
                collapse_btn.add(Gtk.Image.new_from_icon_name("pan-end-symbolic", Gtk.IconSize.MENU))
                collapse_btn.connect("clicked", self._on_toggle_weekend, True)
                cell_box.pack_end(collapse_btn, False, False, 0)

            days_hdr_grid.attach(cell_box, day_idx, 0, 1, 1)
        hdr_box.pack_start(days_hdr_grid, True, True, 0)
        hdr_sb_spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        hdr_box.pack_start(hdr_sb_spacer, False, False, 0)
        timeline_col.pack_start(hdr_box, False, False, 0)
        timeline_col.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        show_desc = bool(
            self.store["settings"].get(
                "show_description_day" if include_day_rail else "show_description_week",
                True if include_day_rail else False,
            )
        )

        # Ganztägig-Leiste (identische Spaltenbreiten wie Kopfzeile & Zeitraster)
        allday_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        allday_row.get_style_context().add_class("cn-allday-strip")
        ad_lbl = Gtk.Label()
        ad_lbl.set_markup("<small>Ganztägig</small>")
        ad_lbl.set_size_request(TIME_AXIS_WIDTH, 30)
        ad_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        ad_lbl.set_width_chars(1)
        ad_lbl.set_xalign(0.5)
        ad_lbl.get_style_context().add_class("dim-label")
        ad_lbl.get_style_context().add_class("cn-allday-label")
        allday_row.pack_start(ad_lbl, False, False, 0)

        ad_cols = Gtk.Grid()
        ad_cols.set_column_homogeneous(True)
        ad_cols.set_column_spacing(0)
        ad_cols.set_hexpand(True)
        for day_idx, day in enumerate(visible_days):
            col_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            col_box.set_hexpand(True)
            if day_idx < len(visible_days) - 1:
                col_box.get_style_context().add_class("cn-allday-col")
            else:
                col_box.set_border_width(3)
            self._attach_day_drop_target(col_box, day, force_all_day=True)
            for marker in special_markers.get(day, ()):
                col_box.pack_start(
                    self._build_special_marker_chip(marker, compact=not include_day_rail),
                    False,
                    False,
                    0,
                )
            all_days = [
                ev
                for _s, _e, ev in get_day_instances(self.store, day, only_visible=True)
                if ev.get("all_day")
            ]
            for ev in all_days:
                src = source_map.get(ev["calendar_id"], {})
                color = src.get("color", "#1E8E5A")
                b = Gtk.Button()
                b.set_relief(Gtk.ReliefStyle.NONE)
                b.get_style_context().add_class("cn-event-chip")
                _apply_event_surface_css(b, color, is_agenda=False)
                l = Gtk.Label()
                desc_snippet = " ".join((ev.get("description") or "").split())
                desc_markup = (
                    f" <span alpha='70%'><small>· {GLib.markup_escape_text(desc_snippet)}</small></span>"
                    if (show_desc and desc_snippet)
                    else ""
                )
                l.set_markup(
                    f"<span foreground='{color}'>●</span> <small><b>{GLib.markup_escape_text(ev['title'])}</b></small>{desc_markup}"
                )
                l.set_xalign(0.0)
                l.set_ellipsize(Pango.EllipsizeMode.END)
                l.set_width_chars(1)
                b.add(l)
                b.connect("clicked", lambda _btn, eid=ev["id"]: self.on_click_event(eid))
                self._attach_event_drag_source(b, ev)
                col_box.pack_start(b, False, False, 0)
            ad_cols.attach(col_box, day_idx, 0, 1, 1)
        allday_row.pack_start(ad_cols, True, True, 0)
        ad_sb_spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        allday_row.pack_start(ad_sb_spacer, False, False, 0)
        timeline_col.pack_start(allday_row, False, False, 0)

        # Scrollbares Zeitraster (Cairo) + 500ms slidend einklappbare Randzeiten
        work_start = max(0, min(22, int(self.store["settings"].get("workday_start_hour", 8))))
        work_end = max(work_start + 1, min(24, int(self.store["settings"].get("workday_end_hour", 18))))
        collapse_setting = bool(self.store["settings"].get("collapse_off_hours", False))
        collapsed = self._off_hours_collapsed

        recollapse_revealer = Gtk.Revealer()
        recollapse_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        recollapse_revealer.set_transition_duration(500)
        recollapse_btn = Gtk.Button()
        recollapse_btn.set_relief(Gtk.ReliefStyle.NONE)
        recollapse_btn.get_style_context().add_class("cn-offhours-bar")
        rc_lbl = Gtk.Label(
            label=f"▾  Randzeiten (00:00–{work_start:02d}:00 & {work_end:02d}:00–24:00) wieder einklappen"
        )
        rc_lbl.set_xalign(0.0)
        rc_lbl.get_style_context().add_class("dim-label")
        recollapse_btn.add(rc_lbl)
        recollapse_revealer.add(recollapse_btn)
        recollapse_revealer.set_reveal_child(not collapsed and collapse_setting)
        timeline_col.pack_start(recollapse_revealer, False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(
            Gtk.PolicyType.NEVER,
            Gtk.PolicyType.AUTOMATIC if collapsed else Gtk.PolicyType.ALWAYS,
        )
        scrolled.set_overlay_scrolling(False)
        v_sb = scrolled.get_vscrollbar()
        if v_sb is not None:
            last_sb_w = [-1]
            alive = [True]
            pending_id = [0]

            def _apply_sb_width() -> bool:
                pending_id[0] = 0
                if not alive[0]:
                    return False
                if hdr_sb_spacer.get_parent() is None or ad_sb_spacer.get_parent() is None:
                    return False
                sb_w = v_sb.get_allocated_width() if v_sb.get_visible() else 0
                if sb_w <= 1:
                    sb_w = 0
                if sb_w != last_sb_w[0]:
                    last_sb_w[0] = sb_w
                    hdr_sb_spacer.set_size_request(sb_w, -1)
                    ad_sb_spacer.set_size_request(sb_w, -1)
                return False

            def _schedule_sb_sync(*_args: Any) -> None:
                if not alive[0] or pending_id[0]:
                    return
                pending_id[0] = GLib.idle_add(_apply_sb_width)

            def _on_timeline_destroy(*_args: Any) -> None:
                alive[0] = False
                if pending_id[0]:
                    GLib.source_remove(pending_id[0])
                    pending_id[0] = 0

            timeline_col.connect("destroy", _on_timeline_destroy)
            scrolled.connect("size-allocate", _schedule_sb_sync)
        scroll_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        scroll_body.set_vexpand(True)

        top_revealer = Gtk.Revealer()
        top_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        top_revealer.set_transition_duration(500)
        if work_start > 0:
            early_count = 0
            for d in visible_days:
                for _s, e_dt, ev in get_day_instances(self.store, d, only_visible=True):
                    if ev.get("all_day"):
                        continue
                    e_min = (e_dt.hour * 60 + e_dt.minute) if e_dt.date() == d else 24 * 60
                    if e_min <= work_start * 60:
                        early_count += 1
            extra = f" · {early_count} {'Termin' if early_count == 1 else 'Termine'}" if early_count else ""
            top_btn = Gtk.Button()
            top_btn.set_relief(Gtk.ReliefStyle.NONE)
            top_btn.get_style_context().add_class("cn-offhours-bar")
            tl = Gtk.Label(label=f"▸  00:00–{work_start:02d}:00 eingeklappt{extra}")
            tl.set_xalign(0.0)
            tl.get_style_context().add_class("dim-label")
            top_btn.add(tl)
            top_revealer.add(top_btn)
            top_revealer.set_reveal_child(collapsed)
            scroll_body.pack_start(top_revealer, False, False, 0)
        else:
            top_btn = None

        canvas = TimelineCanvas(
            store=self.store,
            days=visible_days,
            on_click_event=self.on_click_event,
            on_create_slot=self.on_create_slot,
            on_move_event=self.on_move_event,
            work_start=work_start,
            work_end=work_end,
            collapsed=collapsed,
            show_description=show_desc,
            scrolled_window=scrolled,
        )
        canvas.set_vexpand(collapsed)
        self._active_timeline_canvas = canvas
        canvas.connect("destroy", lambda *_args, c=canvas: self._clear_timeline_canvas(c))
        scroll_body.pack_start(canvas, True, True, 0)

        bot_revealer = Gtk.Revealer()
        bot_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        bot_revealer.set_transition_duration(500)
        if work_end < 24:
            late_count = 0
            for d in visible_days:
                for s_dt, _e, ev in get_day_instances(self.store, d, only_visible=True):
                    if ev.get("all_day"):
                        continue
                    s_min = (s_dt.hour * 60 + s_dt.minute) if s_dt.date() == d else 0
                    if s_min >= work_end * 60:
                        late_count += 1
            extra = f" · {late_count} {'Termin' if late_count == 1 else 'Termine'}" if late_count else ""
            bot_btn = Gtk.Button()
            bot_btn.set_relief(Gtk.ReliefStyle.NONE)
            bot_btn.get_style_context().add_class("cn-offhours-bar")
            bl = Gtk.Label(label=f"▸  {work_end:02d}:00–24:00 eingeklappt{extra}")
            bl.set_xalign(0.0)
            bl.get_style_context().add_class("dim-label")
            bot_btn.add(bl)
            bot_revealer.add(bot_btn)
            bot_revealer.set_reveal_child(collapsed)
            scroll_body.pack_start(bot_revealer, False, False, 0)
        else:
            bot_btn = None

        def _toggle_off_hours_animated(
            _btn: Gtk.Button, collapse_now: bool, anchor: str = "default"
        ) -> None:
            self._off_hours_collapsed = collapse_now
            recollapse_revealer.set_reveal_child(not collapse_now and collapse_setting)
            if top_btn is not None:
                top_revealer.set_reveal_child(collapse_now)
            if bot_btn is not None:
                bot_revealer.set_reveal_child(collapse_now)
            scrolled.set_policy(
                Gtk.PolicyType.NEVER,
                Gtk.PolicyType.AUTOMATIC if collapse_now else Gtk.PolicyType.ALWAYS,
            )
            canvas.animate_collapse(collapse_now, duration_ms=500, anchor=anchor)

        recollapse_btn.connect("clicked", _toggle_off_hours_animated, True, "default")
        if top_btn is not None:
            top_btn.connect("clicked", _toggle_off_hours_animated, False, "top")
        if bot_btn is not None:
            bot_btn.connect("clicked", _toggle_off_hours_animated, False, "bottom")

        scrolled.add(scroll_body)
        timeline_col.pack_start(scrolled, True, True, 0)

        # Automatisch zur Arbeitszeit scrollen (oder ganz oben, wenn eingeklappt);
        # Idle-Quelle bei Zerstoerung des ScrolledWindow sauber abbrechen.
        target_y = 0 if collapsed else max(0, (work_start - 1) * HOUR_HEIGHT)
        scroll_alive = [True]
        scroll_idle_id = [0]

        def _apply_initial_scroll() -> bool:
            scroll_idle_id[0] = 0
            if (
                not scroll_alive[0]
                or scrolled.in_destruction()
                or scrolled.get_parent() is None
            ):
                return False
            vadj = scrolled.get_vadjustment()
            if vadj is not None:
                vadj.set_value(target_y)
            return False

        def _cancel_initial_scroll(*_args: Any) -> None:
            scroll_alive[0] = False
            if scroll_idle_id[0]:
                GLib.source_remove(scroll_idle_id[0])
                scroll_idle_id[0] = 0

        scrolled.connect("destroy", _cancel_initial_scroll)
        scroll_idle_id[0] = GLib.idle_add(_apply_initial_scroll)

        main_box.pack_start(timeline_col, True, True, 0)

        # Eingeklappte Wochenend-Leiste (Samstag & Sonntag) rechts in der Wochenansicht
        if weekend_collapsed and len(weekend_days) == 2:
            main_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
            wk_event_ids: set[tuple[str, str]] = set()
            for wd_day in weekend_days:
                for s_dt, _e_dt, ev in get_day_instances(self.store, wd_day, only_visible=True):
                    wk_event_ids.add((str(ev.get("id", "")), s_dt.isoformat()))
            wk_count = len(wk_event_ids)
            wk_specials = [m for wd_day in weekend_days for m in special_markers.get(wd_day, ())]
            is_wk_selected = self.selected_date in weekend_days

            wk_rail_btn = Gtk.Button()
            wk_rail_btn.set_relief(Gtk.ReliefStyle.NONE)
            wk_rail_btn.set_size_request(42, -1)
            wk_rail_btn.get_style_context().add_class("cn-weekend-rail")
            if is_wk_selected:
                wk_rail_btn.get_style_context().add_class("cn-weekend-rail-active")
            wk_tip = f"Samstag ({weekend_days[0].day}.) & Sonntag ({weekend_days[1].day}.) aufklappen"
            if wk_specials:
                wk_tip += "\n" + "\n".join(
                    str(m.get("detail") or m.get("label") or "") for m in wk_specials
                )
            wk_rail_btn.set_tooltip_text(wk_tip)
            wk_rail_btn.connect("clicked", self._on_toggle_weekend, False)

            rail_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            rail_inner.set_halign(Gtk.Align.CENTER)
            rail_inner.set_valign(Gtk.Align.START)
            rail_inner.pack_start(
                Gtk.Image.new_from_icon_name("pan-start-symbolic", Gtk.IconSize.MENU),
                False,
                False,
                0,
            )
            rot_lbl = Gtk.Label(label="Samstag & Sonntag")
            rot_lbl.set_angle(90)
            rot_lbl.get_style_context().add_class("dim-label")
            rail_inner.pack_start(rot_lbl, False, False, 0)

            dates_lbl = Gtk.Label(label=f"{weekend_days[0].day}–{weekend_days[1].day}")
            dates_lbl.get_style_context().add_class("cn-mono")
            dates_lbl.get_style_context().add_class("dim-label")
            rail_inner.pack_start(dates_lbl, False, False, 0)

            if wk_count > 0:
                cnt_lbl = Gtk.Label(label=str(wk_count))
                cnt_lbl.get_style_context().add_class("cn-weekend-count")
                cnt_lbl.set_tooltip_text(
                    f"{wk_count} {'Termin' if wk_count == 1 else 'Termine'} am Wochenende"
                )
                rail_inner.pack_start(cnt_lbl, False, False, 0)

            if wk_specials:
                sym_text = "".join(str(m.get("symbol", "★")) for m in wk_specials[:2])
                sp_lbl = Gtk.Label(label=sym_text)
                sp_lbl.get_style_context().add_class("cn-weekend-special-badge")
                sp_lbl.set_tooltip_text(
                    "\n".join(str(m.get("detail") or m.get("label") or "") for m in wk_specials)
                )
                rail_inner.pack_start(sp_lbl, False, False, 0)

            wk_rail_btn.add(rail_inner)
            main_box.pack_start(wk_rail_btn, False, False, 0)

        # Rechte Seitenleiste in der Tagesansicht (Tagesübersicht + Freie Zeitfenster)
        if include_day_rail:
            main_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
            rail = self._build_day_free_slots_rail(days[0])
            main_box.pack_start(rail, False, False, 0)

        return main_box

    def _on_toggle_weekend(self, _btn: Gtk.Button, collapse: bool) -> None:
        self._weekend_collapsed = collapse
        self.render(self.store, self.view_mode, self.selected_date)

    def _on_toggle_off_hours(self, _btn: Gtk.Button, collapse: bool) -> None:
        self._off_hours_collapsed = collapse
        self.render(self.store, self.view_mode, self.selected_date)

    def _build_day_free_slots_rail(self, day: date) -> Gtk.Widget:
        rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        rail.set_size_request(295, -1)
        rail.set_border_width(14)

        day_items = get_day_instances(self.store, day, only_visible=True)
        head = Gtk.Label()
        head.set_markup("<b>Tagesübersicht</b>")
        head.set_xalign(0.0)
        rail.pack_start(head, False, False, 0)

        sub = Gtk.Label(
            label=f"{format_german_date(day)}\n{len(day_items)} {'Termin' if len(day_items) == 1 else 'Termine'}"
        )
        sub.set_xalign(0.0)
        sub.get_style_context().add_class("dim-label")
        rail.pack_start(sub, False, False, 0)

        day_specials = self._get_special_markers_map({day.year}).get(day, [])
        for marker in day_specials:
            m_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            m_card.get_style_context().add_class("cn-agenda-special-row")
            m_col = str(marker.get("color", "#6366F1"))
            _apply_special_marker_css(m_card, m_col, is_agenda=True)
            m_sym = GLib.markup_escape_text(str(marker.get("symbol", "★")))
            m_title = GLib.markup_escape_text(str(marker.get("label", "")))
            m_head = Gtk.Label()
            m_head.set_markup(f"<span foreground='{m_col}'><b>{m_sym}</b></span> <b>{m_title}</b>")
            m_head.set_xalign(0.0)
            m_head.set_line_wrap(True)
            m_det = Gtk.Label(label=str(marker.get("detail", "")))
            m_det.set_xalign(0.0)
            m_det.set_line_wrap(True)
            m_det.get_style_context().add_class("dim-label")
            m_card.pack_start(m_head, False, False, 0)
            m_card.pack_start(m_det, False, False, 0)
            rail.pack_start(m_card, False, False, 0)

        rail.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 4)

        slot_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sh_lbl = Gtk.Label()
        sh_lbl.set_markup("<b>Freie Zeitfenster</b>")
        sh_lbl.set_xalign(0.0)
        slot_hdr.pack_start(sh_lbl, True, True, 0)

        dur_combo = Gtk.ComboBoxText()
        for mins in (30, 45, 60, 90):
            dur_combo.append(str(mins), f"{mins} Min.")
        dur_combo.set_active_id(str(self.free_slot_duration))
        dur_combo.connect("changed", self._on_change_slot_duration)
        slot_hdr.pack_end(dur_combo, False, False, 0)
        rail.pack_start(slot_hdr, False, False, 0)

        ws = int(self.store["settings"].get("workday_start_hour", 8))
        we = int(self.store["settings"].get("workday_end_hour", 18))
        info = Gtk.Label(label=f"Konfliktfreie Slots ({ws:02d}:00–{we:02d}:00 Uhr)")
        info.set_xalign(0.0)
        info.get_style_context().add_class("dim-label")
        rail.pack_start(info, False, False, 0)

        slots = find_next_free_slots(self.store, self.free_slot_duration, start_day=day, max_slots=5)
        for s_dt, e_dt in slots:
            wd = GERMAN_WEEKDAYS_FULL[s_dt.isoweekday() - 1]
            card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            card.get_style_context().add_class("cn-panel")
            txt = Gtk.Label()
            txt.set_markup(
                f"<b>{wd}, {s_dt.strftime('%d.%m.')}</b>\n<tt>{s_dt.strftime('%H:%M')} – {e_dt.strftime('%H:%M')}</tt>"
            )
            txt.set_xalign(0.0)
            card.pack_start(txt, True, True, 0)

            book_btn = Gtk.Button.new_with_label("Buchen")
            book_btn.connect("clicked", lambda _b, s=s_dt, e=e_dt: self.on_create_slot(s, e))
            card.pack_end(book_btn, False, False, 0)
            rail.pack_start(card, False, False, 0)

        return rail

    def _on_change_slot_duration(self, combo: Gtk.ComboBoxText) -> None:
        val = combo.get_active_id()
        if val:
            self.free_slot_duration = int(val)
            self.render(self.store, self.view_mode, self.selected_date)

    # ------------------------------------------------------------------
    # AGENDA-ANSICHT (45 Tage + Live-Suche)
    # ------------------------------------------------------------------
    def _build_agenda_view(self) -> Gtk.Widget:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        outer.set_border_width(18)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t_lbl = Gtk.Label(label="Agenda der nächsten 45 Tage")
        t_lbl.set_xalign(0.0)
        t_lbl.get_style_context().add_class("cn-section-title")
        s_lbl = Gtk.Label(label=f"Ab {format_german_date(self.selected_date, False)}")
        s_lbl.set_xalign(0.0)
        s_lbl.get_style_context().add_class("dim-label")
        title_box.pack_start(t_lbl, False, False, 0)
        title_box.pack_start(s_lbl, False, False, 0)
        top.pack_start(title_box, True, True, 0)

        search = Gtk.SearchEntry()
        search.set_placeholder_text("Termine, Orte, Notizen durchsuchen…")
        search.set_text(self.agenda_query)
        search.set_size_request(280, -1)
        search.connect("search-changed", self._on_agenda_search)
        top.pack_end(search, False, False, 0)
        outer.pack_start(top, False, False, 0)
        outer.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_overlay_scrolling(False)
        self.agenda_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.agenda_list_box.set_margin_end(16)
        self._populate_agenda_rows()
        scrolled.add(self.agenda_list_box)
        outer.pack_start(scrolled, True, True, 0)
        return outer

    def _on_agenda_search(self, entry: Gtk.SearchEntry) -> None:
        self.agenda_query = entry.get_text().strip().lower()
        self._populate_agenda_rows()

    def _populate_agenda_rows(self) -> None:
        for child in self.agenda_list_box.get_children():
            self.agenda_list_box.remove(child)

        source_map = {s["id"]: s for s in self.store.get("sources", [])}
        show_agenda_desc = bool(self.store["settings"].get("show_description_agenda", True))
        today = date.today()
        agenda_days = [self.selected_date + timedelta(days=offset) for offset in range(45)]
        special_markers = self._get_special_markers_map({d.year for d in agenda_days})
        found_any = False

        for day in agenda_days:
            items = get_day_instances(self.store, day, only_visible=True)
            day_markers = list(special_markers.get(day, ()))
            if self.agenda_query:
                q = self.agenda_query
                items = [
                    it
                    for it in items
                    if q in it[2].get("title", "").lower()
                    or q in it[2].get("location", "").lower()
                    or q in it[2].get("description", "").lower()
                ]
                day_markers = [
                    m
                    for m in day_markers
                    if q in str(m.get("label", "")).lower()
                    or q in str(m.get("short_label", "")).lower()
                    or q in str(m.get("detail", "")).lower()
                    or (m.get("kind") == "dst" and q in "zeitumstellung sommerzeit winterzeit")
                    or (m.get("kind") == "season" and q in "jahreszeit jahreszeiten tagundnachtgleiche sonnenwende")
                ]
            if not items and not day_markers:
                continue
            found_any = True

            is_today = day == today
            day_sec = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            if is_today:
                day_sec.get_style_context().add_class("cn-agenda-today")
            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            h_lbl = Gtk.Label()
            if is_today:
                h_lbl.set_markup(f"<span foreground='#1E8E5A'><b>{format_german_date(day)}</b></span>")
            else:
                h_lbl.set_markup(f"<b>{format_german_date(day)}</b>")
            h_lbl.set_xalign(0.0)
            hdr.pack_start(h_lbl, False, False, 0)

            if is_today:
                badge = Gtk.Label(label="Heute")
                badge.get_style_context().add_class("cn-today-badge")
                hdr.pack_start(badge, False, False, 0)

            iso = day.isocalendar()
            kw_lbl = Gtk.Label()
            if is_today:
                kw_lbl.set_markup(f"<span foreground='#1E8E5A'><b>KW {iso.week:02d}/{iso.year}</b></span>")
            else:
                kw_lbl.set_text(f"KW {iso.week:02d}/{iso.year}")
                kw_lbl.get_style_context().add_class("dim-label")
            kw_lbl.set_margin_end(4)
            kw_lbl.get_style_context().add_class("cn-mono")
            hdr.pack_end(kw_lbl, False, False, 0)
            day_sec.pack_start(hdr, False, False, 0)

            for marker in day_markers:
                m_color = str(marker.get("color", "#6366F1"))
                m_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
                m_row.get_style_context().add_class("cn-agenda-special-row")
                _apply_special_marker_css(m_row, m_color, is_agenda=True)

                m_sym = GLib.markup_escape_text(str(marker.get("symbol", "★")))
                m_time = str(marker.get("time_str") or "Hinweis")
                mt_lbl = Gtk.Label()
                mt_lbl.set_markup(
                    f"<span foreground='{m_color}'><b>{m_sym}</b></span> <tt>{GLib.markup_escape_text(m_time)}</tt>"
                )
                mt_lbl.set_width_chars(15)
                mt_lbl.set_xalign(0.0)
                mt_lbl.set_valign(Gtk.Align.START)
                m_row.pack_start(mt_lbl, False, False, 0)

                m_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                mn_lbl = Gtk.Label()
                mn_lbl.set_markup(f"<b>{GLib.markup_escape_text(str(marker.get('label', '')))}</b>")
                mn_lbl.set_xalign(0.0)
                kind_tag = "Zeitumstellung" if marker.get("kind") == "dst" else "Jahreszeit"
                md_lbl = Gtk.Label(label=f"{kind_tag} · {marker.get('detail', '')}")
                md_lbl.set_xalign(0.0)
                md_lbl.set_line_wrap(True)
                md_lbl.get_style_context().add_class("dim-label")
                m_info.pack_start(mn_lbl, False, False, 0)
                m_info.pack_start(md_lbl, False, False, 0)
                m_row.pack_start(m_info, True, True, 0)
                day_sec.pack_start(m_row, False, False, 0)

            for s_dt, e_dt, ev in items:
                src = source_map.get(ev["calendar_id"], {})
                color = src.get("color", "#1E8E5A")
                row_btn = Gtk.Button()
                row_btn.set_relief(Gtk.ReliefStyle.NONE)
                _apply_event_surface_css(row_btn, color, is_agenda=True)
                row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
                row_box.set_border_width(6)

                time_str = "Ganztägig" if ev.get("all_day") else f"{s_dt.strftime('%H:%M')}–{e_dt.strftime('%H:%M')}"
                t_lbl = Gtk.Label()
                t_lbl.set_markup(f"<span foreground='{color}'>●</span> <tt>{time_str}</tt>")
                t_lbl.set_width_chars(15)
                t_lbl.set_xalign(0.0)
                t_lbl.set_valign(Gtk.Align.START)
                row_box.pack_start(t_lbl, False, False, 0)

                meta_parts = [src.get("name", "Kalender")]
                if ev.get("location"):
                    meta_parts.append(ev["location"])
                if ev.get("recurrence", "none") != "none":
                    meta_parts.append(f"Serie: {ev['recurrence']}")

                info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                n_lbl = Gtk.Label()
                n_lbl.set_markup(f"<b>{GLib.markup_escape_text(ev['title'])}</b>")
                n_lbl.set_xalign(0.0)
                m_lbl = Gtk.Label(label=" · ".join(meta_parts))
                m_lbl.set_xalign(0.0)
                m_lbl.get_style_context().add_class("dim-label")
                info.pack_start(n_lbl, False, False, 0)
                info.pack_start(m_lbl, False, False, 0)

                desc_text = (ev.get("description") or "").strip()
                if show_agenda_desc and desc_text:
                    d_lbl = Gtk.Label(label=desc_text)
                    d_lbl.set_xalign(0.0)
                    d_lbl.set_line_wrap(True)
                    d_lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
                    d_lbl.set_margin_top(3)
                    d_lbl.get_style_context().add_class("dim-label")
                    info.pack_start(d_lbl, False, False, 0)

                row_box.pack_start(info, True, True, 0)

                row_btn.add(row_box)
                row_btn.connect("clicked", lambda _b, eid=ev["id"]: self.on_click_event(eid))
                day_sec.pack_start(row_btn, False, False, 0)

            self.agenda_list_box.pack_start(day_sec, False, False, 0)

        if not found_any:
            empty = Gtk.Label(label="Keine Termine im gewählten Zeitraum gefunden.")
            empty.set_margin_top(36)
            empty.get_style_context().add_class("dim-label")
            self.agenda_list_box.pack_start(empty, False, False, 0)

        self.agenda_list_box.show_all()
