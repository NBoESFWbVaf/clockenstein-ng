"""Hauptfenster der nativen Linux-GTK3-Systemanwendung clockenstein-ng (Layout 1:1 zur Vorschau)."""

from __future__ import annotations

import calendar
import copy
import sys
import threading
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from . import __app_id__, __app_name__, __version__
from .calendar_views import CalendarViewsWidget, SidebarMiniCalendar
from .contacts_workspace import ContactsPage
from .daemon import send_desktop_notification
from .deck_workspace import DeckKanbanPage
from .dialogs import SettingsPage, open_event_editor_dialog, open_quick_add_dialog
from .ics import touch_sync_metadata
from .notes_workspace import NotesPage
from .storage import (
    GERMAN_MONTHS,
    default_store,
    format_german_date,
    get_day_instances,
    load_store,
    save_store,
    start_of_week,
)
from .sync import (
    SyncError,
    delete_caldav_event,
    delete_caldav_task,
    is_demo_placeholder_source,
    merge_background_sync_items,
    merge_pending_deletes,
    push_caldav_event,
    push_caldav_task,
    sync_source,
)
from .theme import apply_preferred_gtk3_theme, install_app_css
from .weather import WeatherPage, alert_meets_min_severity, format_temp
from .workspaces import ClocksPage, TasksPage, WorldClockPage


SECTION_TITLES = {
    "calendar": "Kalender",
    "tasks": "Aufgaben & Zeitblockung",
    "deck": "Deck Kanban",
    "contacts": "Adressbuch",
    "notes": "Notizen & Tagesjournal",
    "clocks": "Wecker & Fokus-Timer",
    "worldclock": "Weltzeituhr & Zeitzonen-Planer",
    "weather": "Wetter & Vorhersage",
    "settings": "Einstellungen",
}


class ClockensteinWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application) -> None:
        super().__init__(application=app, title=__app_name__)
        # Native Fensterdekoration des Window Managers beibehalten (Minimieren/Maximieren/Schliessen)
        self.set_default_size(1280, 780)
        self.set_position(Gtk.WindowPosition.CENTER)

        install_app_css()
        self.store: dict[str, Any] = load_store()
        self.active_section: str = "calendar"
        self.view_mode: str = "week"
        self.selected_date: date = date.today()
        self.mini_center_year: int = self.selected_date.year
        self.mini_center_month: int = self.selected_date.month
        self.timer_running: bool = False
        self.timer_left: int = 0

        self._alive: bool = True
        self._timer_ids: dict[str, int] = {}
        self._syncing_ui: bool = False
        self._syncing_calendar: bool = False
        self._remote_sync_running: bool = False

        self.apply_theme()

        # Hauptcontainer: 3-Zonen-Topbar oben + [264px Sidebar | Arbeitsbereich] darunter
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(root)

        self._build_topbar(root)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        root.pack_start(body, True, True, 0)

        self._build_sidebar(body)
        self._build_main_stack(body)

        self.connect("key-press-event", self._on_key_press)
        self.connect("destroy", self._on_window_destroy)
        self._timer_ids["minute"] = GLib.timeout_add_seconds(60, self._on_minute_tick)
        self._timer_ids["startup_sync"] = GLib.timeout_add_seconds(3, self._on_startup_sync_once)
        self._timer_ids["periodic_sync"] = GLib.timeout_add_seconds(600, self._on_periodic_sync_tick)
        self._timer_ids["weather_poll"] = GLib.timeout_add_seconds(900, self._on_weather_poll_tick)

        self.refresh_all()
        # GTK 3: explizites show_all(), sonst bleibt das Fenster leer
        self.show_all()
        self._sync_module_visibility()
        self._sync_sidebar_layout()
        self._update_topbar_mode()
        self._update_timer_badge()
        self.settings_page.sync_form_visibility()

    # ------------------------------------------------------------------
    # TOPBAR (3 Zonen: Marke | Datumsnavigation & Ansichten | Aktionen)
    # ------------------------------------------------------------------
    def _build_topbar(self, parent: Gtk.Box) -> None:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        bar.get_style_context().add_class("cn-topbar")

        # Zone 1: Zurueck-Pfeil (in Einstellungen) oder "+ Neuer Termin"
        self.brand_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.back_to_cal_btn = Gtk.Button()
        back_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        back_box.pack_start(
            Gtk.Image.new_from_icon_name("go-previous-symbolic", Gtk.IconSize.BUTTON),
            False,
            False,
            0,
        )
        back_box.pack_start(Gtk.Label(label="Kalender"), False, False, 0)
        self.back_to_cal_btn.add(back_box)
        self.back_to_cal_btn.set_tooltip_text("Zurück zur Kalenderansicht (Esc)")
        self.back_to_cal_btn.connect("clicked", lambda *_: self.switch_section("calendar"))
        self.brand_box.pack_start(self.back_to_cal_btn, False, False, 0)

        self.new_ev_btn = Gtk.Button.new_with_label("+ Neuer Termin")
        self.new_ev_btn.get_style_context().add_class("cn-primary-btn")
        self.new_ev_btn.set_tooltip_text("Neuen Termin erstellen")
        self.new_ev_btn.connect("clicked", self._on_primary_action_clicked)
        self.brand_box.pack_start(self.new_ev_btn, False, False, 0)
        bar.pack_start(self.brand_box, False, False, 0)

        # Zone 2a: Kalender-Navigation + Ansichten (nur in section == 'calendar')
        self.cal_controls_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)

        today_btn = Gtk.Button.new_with_label("Heute")
        today_btn.set_tooltip_text("Zu heute springen (Taste T)")
        today_btn.connect("clicked", lambda *_: self.go_today())
        self.cal_controls_box.pack_start(today_btn, False, False, 0)

        nav_linked = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        nav_linked.get_style_context().add_class("linked")
        prev_btn = Gtk.Button.new_from_icon_name("go-previous-symbolic", Gtk.IconSize.BUTTON)
        prev_btn.set_tooltip_text("Vorheriger Zeitraum")
        prev_btn.connect("clicked", lambda *_: self.step_period(-1))
        next_btn = Gtk.Button.new_from_icon_name("go-next-symbolic", Gtk.IconSize.BUTTON)
        next_btn.set_tooltip_text("Nächster Zeitraum")
        next_btn.connect("clicked", lambda *_: self.step_period(1))
        nav_linked.pack_start(prev_btn, False, False, 0)
        nav_linked.pack_start(next_btn, False, False, 0)
        self.cal_controls_box.pack_start(nav_linked, False, False, 0)

        self.period_label = Gtk.Label()
        self.period_label.set_xalign(0.0)
        self.period_label.set_margin_start(4)
        self.period_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.period_label.set_width_chars(4)
        self.cal_controls_box.pack_start(self.period_label, True, True, 0)

        view_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        view_box.get_style_context().add_class("linked")
        view_box.get_style_context().add_class("cn-segmented")
        self.view_buttons: dict[str, Gtk.ToggleButton] = {}
        for mode_id, mode_lbl, shortcut in [
            ("day", "Tag", "D"),
            ("week", "Woche", "W"),
            ("month", "Monat", "M"),
            ("agenda", "Agenda", "A"),
            ("year", "Jahr", "J"),
        ]:
            tb = Gtk.ToggleButton(label=mode_lbl)
            tb.set_tooltip_text(f"{mode_lbl}-Ansicht (Taste {shortcut})")
            tb.set_active(mode_id == self.view_mode)
            tb.connect("toggled", self._on_view_button_toggled, mode_id)
            self.view_buttons[mode_id] = tb
            view_box.pack_start(tb, False, False, 0)
        self.cal_controls_box.pack_end(view_box, False, False, 0)
        bar.pack_start(self.cal_controls_box, True, True, 0)

        # Zone 2b: Titel fuer Nicht-Kalender-Bereiche
        self.section_header_lbl = Gtk.Label()
        self.section_header_lbl.set_xalign(0.0)
        self.section_header_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.section_header_lbl.get_style_context().add_class("cn-section-title")
        bar.pack_start(self.section_header_lbl, True, True, 0)

        # Zone 3: Timer-Badge, Schnelleingabe (Strg+K), Einstellungen (Strg+,)
        right_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        self.timer_badge_btn = Gtk.Button.new_with_label("Timer 25:00")
        self.timer_badge_btn.get_style_context().add_class("cn-primary-btn")
        self.timer_badge_btn.get_style_context().add_class("cn-mono")
        self.timer_badge_btn.set_tooltip_text("Laufenden Fokus-Timer öffnen")
        self.timer_badge_btn.connect("clicked", lambda *_: self.switch_section("clocks"))
        right_box.pack_start(self.timer_badge_btn, False, False, 0)

        self.quick_btn = Gtk.Button.new_with_label("Schnelleingabe")
        self.quick_btn.set_tooltip_text("Termin in natürlicher Sprache anlegen (Strg+K)")
        self.quick_btn.connect("clicked", lambda *_: self.open_quick_add())
        right_box.pack_start(self.quick_btn, False, False, 0)

        self.settings_btn = Gtk.Button()
        settings_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        settings_box.pack_start(
            Gtk.Image.new_from_icon_name("emblem-system-symbolic", Gtk.IconSize.BUTTON),
            False,
            False,
            0,
        )
        settings_box.pack_start(Gtk.Label(label="Einstellungen"), False, False, 0)
        self.settings_btn.add(settings_box)
        self.settings_btn.set_tooltip_text("Einstellungen öffnen / schließen (Strg+,)")
        self.settings_btn.connect("clicked", lambda *_: self.open_settings())
        right_box.pack_start(self.settings_btn, False, False, 0)

        bar.pack_end(right_box, False, False, 0)
        parent.pack_start(bar, False, False, 0)

    # ------------------------------------------------------------------
    # LINKE SEITENLEISTE (264px: + Neuer Termin, Navigation, Mini-Kalender, Filter)
    # ------------------------------------------------------------------
    def _build_sidebar(self, parent: Gtk.Box) -> None:
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sidebar.set_size_request(272, -1)
        sidebar.get_style_context().add_class("cn-sidebar")
        self.sidebar = sidebar

        # Vertikale Navigation oben fixiert (wie in der Web-Vorschau)
        self.nav_list = Gtk.ListBox()
        self.nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.nav_list.set_margin_top(8)
        self.nav_list.set_margin_bottom(4)
        self.nav_list.get_style_context().add_class("cn-sidebar-nav")
        self.nav_rows: dict[str, Gtk.ListBoxRow] = {}
        self.nav_badges: dict[str, Gtk.Label] = {}

        nav_items = [
            ("calendar", "Kalender", "x-office-calendar-symbolic"),
            ("tasks", "Aufgaben", "emblem-ok-symbolic"),
            ("deck", "Deck Kanban", "view-grid-symbolic"),
            ("contacts", "Adressbuch", "x-office-address-book-symbolic"),
            ("notes", "Notizen", "accessories-text-editor-symbolic"),
            ("weather", "Wetter", "weather-few-clouds-symbolic"),
            ("clocks", "Wecker & Timer", "alarm-symbolic"),
            ("worldclock", "Weltzeit", "preferences-system-time-symbolic"),
        ]
        for sec_id, label, icon_name in nav_items:
            row = Gtk.ListBoxRow()
            row.section_id = sec_id  # type: ignore[attr-defined]
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            ic = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.MENU)
            lbl = Gtk.Label(label=label)
            lbl.set_xalign(0.0)
            badge = Gtk.Label(label="")
            badge.get_style_context().add_class("dim-label")
            badge.get_style_context().add_class("cn-mono")
            hbox.pack_start(ic, False, False, 0)
            hbox.pack_start(lbl, True, True, 0)
            hbox.pack_end(badge, False, False, 0)
            row.add(hbox)
            self.nav_rows[sec_id] = row
            self.nav_badges[sec_id] = badge
            self.nav_list.add(row)

        self.nav_list.select_row(self.nav_rows["calendar"])
        self.nav_list.connect("row-selected", self._on_nav_row_selected)
        sidebar.pack_start(self.nav_list, False, False, 0)

        sidebar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        # Kontextabhaengiger Mittelteil: Mini-Kalender (Standard) ODER Deck-Boards (in Deck-Ansicht)
        self.sidebar_content_stack = Gtk.Stack()
        self.sidebar_content_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.sidebar_content_stack.set_hhomogeneous(False)
        self.sidebar_content_stack.set_vhomogeneous(False)

        # Seite 1: Scrollbare 1- oder 3-Monats-Mini-Kalender
        cal_scrolled = Gtk.ScrolledWindow()
        cal_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        cal_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        cal_wrap.set_margin_start(10)
        cal_wrap.set_margin_end(10)
        cal_wrap.set_margin_top(10)
        cal_wrap.set_margin_bottom(10)

        mini_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.mini_header_lbl = Gtk.Label()
        self.mini_header_lbl.set_markup("<small><b>3-MONATS-ANSICHT</b></small>")
        self.mini_header_lbl.set_xalign(0.0)
        self.mini_header_lbl.get_style_context().add_class("dim-label")
        mini_hdr.pack_start(self.mini_header_lbl, True, True, 0)

        mini_nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        mini_nav.get_style_context().add_class("linked")
        m_prev = Gtk.Button.new_from_icon_name("go-previous-symbolic", Gtk.IconSize.MENU)
        m_prev.set_tooltip_text("Einen Monat zurück")
        m_prev.connect("clicked", lambda *_: self._shift_mini_triplet(-1))
        m_today = Gtk.Button.new_with_label("Heute")
        m_today.set_tooltip_text("Zum aktuellen Monat springen")
        m_today.connect("clicked", lambda *_: self._reset_mini_triplet_today())
        m_next = Gtk.Button.new_from_icon_name("go-next-symbolic", Gtk.IconSize.MENU)
        m_next.set_tooltip_text("Einen Monat vor")
        m_next.connect("clicked", lambda *_: self._shift_mini_triplet(1))
        mini_nav.pack_start(m_prev, False, False, 0)
        mini_nav.pack_start(m_today, False, False, 0)
        mini_nav.pack_start(m_next, False, False, 0)
        mini_hdr.pack_end(mini_nav, False, False, 0)
        cal_wrap.pack_start(mini_hdr, False, False, 0)

        self.mini_calendars: list[tuple[int, SidebarMiniCalendar]] = []
        for offset in (-1, 0, 1):
            cal = SidebarMiniCalendar(on_select_date=self._on_mini_calendar_date_selected)
            self.mini_calendars.append((offset, cal))
            cal_wrap.pack_start(cal, False, False, 0)

        cal_scrolled.add(cal_wrap)
        self.sidebar_content_stack.add_named(cal_scrolled, "calendars")

        # Seite 2: Dock-Slot fuer die Deck-Kanban-Boards-Spalte mit allen Funktionen
        self.deck_boards_slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.sidebar_content_stack.add_named(self.deck_boards_slot, "deck_boards")

        # Seite 3: Dock-Slot fuer die Wetter-Standorte (Orte, Aktualisieren, Stand, Ort hinzufuegen)
        self.weather_locations_slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.sidebar_content_stack.add_named(self.weather_locations_slot, "weather_locations")
        self.sidebar_content_stack.set_visible_child_name("calendars")

        sidebar.pack_start(self.sidebar_content_stack, True, True, 0)

        # Ruhige Fusszeile
        sidebar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)
        footer = Gtk.Label(label=f"Lokal gespeichert · v{__version__}")
        footer.set_xalign(0.0)
        footer.set_margin_start(12)
        footer.set_margin_end(12)
        footer.set_margin_top(8)
        footer.set_margin_bottom(8)
        footer.get_style_context().add_class("dim-label")
        sidebar.pack_start(footer, False, False, 0)

        parent.pack_start(sidebar, False, False, 0)

    # ------------------------------------------------------------------
    # RECHTER ARBEITSBEREICH (Gtk.Stack mit allen 5 Ansichten)
    # ------------------------------------------------------------------
    def _build_main_stack(self, parent: Gtk.Box) -> None:
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.stack.set_hhomogeneous(False)
        self.stack.set_vhomogeneous(False)

        self.calendar_views = CalendarViewsWidget(
            store=self.store,
            on_select_date=self.set_selected_date,
            on_change_view=self.set_view_mode,
            on_click_event=self.open_event_by_id,
            on_create_slot=lambda s, e: self.open_event_editor(None, (s, e)),
            on_move_event=self._on_move_event,
            on_open_weather_date=self._on_open_weather_for_date,
        )
        self.tasks_page = TasksPage(
            get_store=lambda: self.store,
            on_mutate=self.persist_and_refresh,
            on_task_upsert=self._push_task_async,
            on_task_delete=self._delete_task_remote_async,
            on_event_upsert=self._push_event_async,
        )
        self.deck_page = DeckKanbanPage(
            parent_window=self,
            on_card_count_changed=self._refresh_sidebar_badges,
            external_sidebar=True,
        )
        self.deck_boards_slot.pack_start(
            self.deck_page.get_boards_sidebar_widget(), True, True, 0
        )
        self.contacts_page = ContactsPage(
            get_store=lambda: self.store,
            on_mutate=self.persist_and_refresh,
            on_open_settings=self._open_settings_tab,
        )
        self.notes_page = NotesPage(
            get_store=lambda: self.store,
            on_mutate=self.persist_and_refresh,
            on_open_settings=self._open_settings_tab,
            on_persist_quiet=self.persist_quiet,
        )
        self.clocks_page = ClocksPage(
            get_store=lambda: self.store,
            on_mutate=self.persist_and_refresh,
            on_timer_state_changed=self._on_timer_state_changed,
        )
        self.world_clock_page = WorldClockPage(
            get_store=lambda: self.store,
            on_mutate=self.persist_and_refresh,
            on_schedule_meeting=self._on_schedule_world_meeting,
        )
        self.weather_page = WeatherPage(
            get_store=lambda: self.store,
            on_mutate=self.persist_and_refresh,
            on_snapshot_updated=self._on_weather_snapshot_updated,
            external_sidebar=True,
        )
        self.weather_locations_slot.pack_start(
            self.weather_page.get_locations_sidebar_widget(), True, True, 0
        )
        self.settings_page = SettingsPage(
            parent_window=self,
            get_store=lambda: self.store,
            on_settings_changed=self._on_settings_mutated,
            on_theme_changed=self._on_theme_setting_changed,
            on_sync_calendars=self._on_sync_calendars,
            on_reset_demo=self._on_reset_demo_data,
        )

        self.stack.add_named(self.calendar_views, "calendar")
        self.stack.add_named(self.tasks_page, "tasks")
        self.stack.add_named(self.deck_page, "deck")
        self.stack.add_named(self.contacts_page, "contacts")
        self.stack.add_named(self.notes_page, "notes")
        self.stack.add_named(self.clocks_page, "clocks")
        self.stack.add_named(self.world_clock_page, "worldclock")
        self.stack.add_named(self.weather_page, "weather")
        self.stack.add_named(self.settings_page, "settings")

        parent.pack_start(self.stack, True, True, 0)

    # ------------------------------------------------------------------
    # THEME, MODULE, NAVIGATION & AKTUALISIERUNG
    # ------------------------------------------------------------------
    def apply_theme(self) -> None:
        mode = self.store["settings"].get("theme", "system")
        prefer_gtk3 = bool(self.store["settings"].get("prefer_gtk3_theme", True))
        apply_preferred_gtk3_theme(mode=mode, prefer_gtk3=prefer_gtk3)

    def _on_theme_setting_changed(self) -> None:
        save_store(self.store)
        self.apply_theme()
        self.refresh_all()

    def _on_settings_mutated(self) -> None:
        self.persist_and_refresh()
        if bool(self.store["settings"].get("modules", {}).get("weather", False)):
            self.weather_page.refresh_default_location(force=False)

    def _on_open_weather_for_date(self, date_iso: str) -> None:
        if not bool(self.store["settings"].get("modules", {}).get("weather", False)):
            return
        self.weather_page.focus_date(date_iso)
        self.switch_section("weather")

    def _on_weather_snapshot_updated(self, loc_id: str, snap: dict[str, Any]) -> None:
        if not self._alive:
            return
        default_loc = self.weather_page.get_default_location()
        if default_loc and default_loc.get("id") == loc_id:
            self.calendar_views.set_weather_snapshot(snap)
            self._refresh_sidebar_badges()
            if self.active_section == "calendar":
                self.calendar_views.render(self.store, self.view_mode, self.selected_date)
            # Neue Unwetterwarnungen als Desktop-Benachrichtigung melden
            settings = self.store.get("settings", {})
            if bool(settings.get("modules", {}).get("weather", False)) and bool(
                settings.get("weather_alerts_enabled", True)
            ):
                min_sev = str(settings.get("weather_alert_min_severity", "moderate"))
                seen = self.store.setdefault("weather_seen_alerts", [])
                seen_set = set(seen)
                changed = False
                for al in snap.get("alerts") or []:
                    aid = str(al.get("id") or "")
                    if not aid or aid in seen_set:
                        continue
                    if not alert_meets_min_severity(str(al.get("severity", "moderate")), min_sev):
                        continue
                    seen.append(aid)
                    seen_set.add(aid)
                    changed = True
                    headline = str(al.get("headline") or "Wetterwarnung")
                    desc = str(al.get("description") or f"Standort: {default_loc['name']}")
                    send_desktop_notification(
                        f"Wetterwarnung ({default_loc['name']}): {headline}",
                        desc[:240],
                    )
                if changed:
                    self.store["weather_seen_alerts"] = seen[-200:]
                    save_store(self.store)

    def _on_weather_poll_tick(self) -> bool:
        if not self._alive:
            self._timer_ids.pop("weather_poll", None)
            return False
        if bool(self.store["settings"].get("modules", {}).get("weather", False)):
            self.weather_page.refresh_default_location(force=True)
        return True

    def _sync_module_visibility(self) -> None:
        mods = self.store["settings"].get("modules", {})
        optional_default_off = ("weather", "contacts", "notes")
        all_mods = ("tasks", "deck", "contacts", "notes", "clocks", "worldclock", "weather")
        for mod_key in all_mods:
            enabled = bool(mods.get(mod_key, mod_key not in optional_default_off))
            row = self.nav_rows.get(mod_key)
            if row is not None:
                row.set_visible(enabled)
        if self.active_section in all_mods and not bool(
            mods.get(self.active_section, self.active_section not in optional_default_off)
        ):
            self.switch_section("calendar")

    def _sync_sidebar_layout(self) -> None:
        settings = self.store["settings"]
        width = max(220, min(420, int(settings.get("sidebar_width", 272))))
        self.sidebar.set_size_request(width, -1)

        cal_count = 1 if int(settings.get("sidebar_calendar_count", 3)) == 1 else 3
        self.mini_header_lbl.set_markup(
            "<small><b>3-MONATS-ANSICHT</b></small>"
            if cal_count == 3
            else "<small><b>MONATSÜBERSICHT</b></small>"
        )
        for offset, cal in self.mini_calendars:
            cal.set_visible(cal_count == 3 or offset == 0)

    def _open_settings_tab(self, tab_id: str) -> None:
        self.switch_section("settings")
        self.settings_page.select_tab(tab_id)

    def open_settings(self) -> None:
        if self.active_section == "settings":
            self.switch_section("calendar")
        else:
            self.switch_section("settings")

    def _on_nav_row_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None or self._syncing_ui:
            return
        sec_id = getattr(row, "section_id", "calendar")
        self.switch_section(sec_id)

    def switch_section(self, section_id: str) -> None:
        self.active_section = section_id
        if section_id == "settings":
            self.settings_page.refresh()
        elif section_id == "contacts":
            self.contacts_page.refresh()
        elif section_id == "notes":
            self.notes_page.refresh()
        elif section_id == "weather":
            self.weather_page.refresh()
            self.weather_page.refresh_active_location(force=False)
        if hasattr(self, "deck_page"):
            self.deck_page.set_active_foreground(section_id == "deck")
        self.stack.set_visible_child_name(section_id)

        self._syncing_ui = True
        try:
            if section_id in self.nav_rows:
                self.nav_list.select_row(self.nav_rows[section_id])
        finally:
            self._syncing_ui = False

        self._update_topbar_mode()
        self._update_timer_badge()

    def _on_primary_action_clicked(self, *_args: Any) -> None:
        if self.active_section == "contacts":
            self.contacts_page.start_new_contact()
        elif self.active_section == "notes":
            self.notes_page.start_new_note()
        else:
            self.open_event_editor(None, None)

    def _update_topbar_mode(self) -> None:
        is_cal = self.active_section == "calendar"
        is_settings = self.active_section == "settings"
        is_deck = self.active_section == "deck"
        is_weather = self.active_section == "weather"
        self.back_to_cal_btn.set_visible(is_settings)
        self.new_ev_btn.set_visible(not is_settings)
        if self.active_section == "contacts":
            self.new_ev_btn.set_label("+ Neuer Kontakt")
            self.new_ev_btn.set_tooltip_text("Neuen Kontakt anlegen")
        elif self.active_section == "notes":
            self.new_ev_btn.set_label("+ Neue Notiz")
            self.new_ev_btn.set_tooltip_text("Neue Notiz anlegen")
        else:
            self.new_ev_btn.set_label("+ Neuer Termin")
            self.new_ev_btn.set_tooltip_text("Neuen Termin erstellen")
        self.quick_btn.set_visible(not is_settings)
        self.sidebar.set_visible(not is_settings)
        if hasattr(self, "sidebar_content_stack"):
            if is_deck:
                self.sidebar_content_stack.set_visible_child_name("deck_boards")
            elif is_weather:
                self.sidebar_content_stack.set_visible_child_name("weather_locations")
            else:
                self.sidebar_content_stack.set_visible_child_name("calendars")
        self.cal_controls_box.set_visible(is_cal)
        self.section_header_lbl.set_visible(not is_cal)
        ctx = self.settings_btn.get_style_context()
        if is_settings:
            ctx.add_class("cn-topbar-btn-active")
        else:
            ctx.remove_class("cn-topbar-btn-active")
        if not is_cal:
            self.section_header_lbl.set_text(SECTION_TITLES.get(self.active_section, __app_name__))
        else:
            self._update_period_heading()

    def _update_period_heading(self) -> None:
        d = self.selected_date
        if self.view_mode == "year":
            txt = f"Jahr {d.year}"
        elif self.view_mode == "month":
            txt = f"{GERMAN_MONTHS[d.month - 1]} {d.year}"
        elif self.view_mode == "week":
            ws = start_of_week(d)
            we = ws + timedelta(days=6)
            kw = ws.isocalendar().week
            if ws.month == we.month:
                txt = f"{ws.day}. – {we.day}. {GERMAN_MONTHS[we.month - 1]} {we.year} · KW {kw}"
            else:
                txt = (
                    f"{ws.day}. {GERMAN_MONTHS[ws.month - 1][:3]}. – "
                    f"{we.day}. {GERMAN_MONTHS[we.month - 1][:3]}. {we.year} · KW {kw}"
                )
        elif self.view_mode == "day":
            txt = f"{format_german_date(d)} · KW {d.isocalendar().week}"
        else:
            txt = f"Agenda · {GERMAN_MONTHS[d.month - 1]} {d.year}"
        self.period_label.set_markup(f"<b>{GLib.markup_escape_text(txt)}</b>")

    def _on_view_button_toggled(self, btn: Gtk.ToggleButton, mode_id: str) -> None:
        if self._syncing_ui:
            return
        if not btn.get_active():
            if mode_id == self.view_mode:
                self._syncing_ui = True
                btn.set_active(True)
                self._syncing_ui = False
            return
        self.set_view_mode(mode_id)

    def set_view_mode(self, mode_id: str) -> None:
        self.view_mode = mode_id
        self._syncing_ui = True
        try:
            for k, tb in self.view_buttons.items():
                tb.set_active(k == mode_id)
        finally:
            self._syncing_ui = False
        self._update_period_heading()
        self.calendar_views.render(self.store, self.view_mode, self.selected_date)

    def set_selected_date(self, new_date: date) -> None:
        self.selected_date = new_date
        self._sync_mini_calendar_date()
        self._update_period_heading()
        self.calendar_views.render(self.store, self.view_mode, self.selected_date)

    def go_today(self) -> None:
        self.set_selected_date(date.today())

    def step_period(self, direction: int) -> None:
        d = self.selected_date
        if self.view_mode == "year":
            year = d.year + direction
            last_day = calendar.monthrange(year, d.month)[1]
            self.set_selected_date(date(year, d.month, min(d.day, last_day)))
        elif self.view_mode == "month":
            month = d.month + direction
            year = d.year
            if month < 1:
                month = 12
                year -= 1
            elif month > 12:
                month = 1
                year += 1
            last_day = calendar.monthrange(year, month)[1]
            self.set_selected_date(date(year, month, min(d.day, last_day)))
        elif self.view_mode == "week":
            self.set_selected_date(d + timedelta(days=7 * direction))
        elif self.view_mode == "day":
            self.set_selected_date(d + timedelta(days=direction))
        else:
            self.set_selected_date(d + timedelta(days=14 * direction))

    @staticmethod
    def _shift_year_month(year: int, month: int, delta: int) -> tuple[int, int]:
        total = year * 12 + (month - 1) + delta
        return total // 12, (total % 12) + 1

    def _shift_mini_triplet(self, delta: int) -> None:
        self.mini_center_year, self.mini_center_month = self._shift_year_month(
            self.mini_center_year, self.mini_center_month, delta
        )
        self._render_mini_calendars()

    def _reset_mini_triplet_today(self) -> None:
        today = date.today()
        self.mini_center_year = today.year
        self.mini_center_month = today.month
        self._render_mini_calendars()

    def _sync_mini_calendar_date(self) -> None:
        self.mini_center_year = self.selected_date.year
        self.mini_center_month = self.selected_date.month
        self._render_mini_calendars()

    def _render_mini_calendars(self) -> None:
        self._refresh_mini_calendar_marks()

    def _refresh_mini_calendar_marks(self) -> None:
        show_kw = bool(self.store["settings"].get("show_week_numbers", True))
        for offset, cal in self.mini_calendars:
            y, m = self._shift_year_month(
                self.mini_center_year, self.mini_center_month, offset
            )
            days_in_month = calendar.monthrange(y, m)[1]
            marked_days = {
                day_num
                for day_num in range(1, days_in_month + 1)
                if get_day_instances(self.store, date(y, m, day_num), only_visible=True)
            }
            cal.set_month(
                year=y,
                month=m,
                selected_date=self.selected_date,
                marked_days=marked_days,
                show_week_numbers=show_kw,
                is_center=(offset == 0),
            )

    def _on_mini_calendar_date_selected(self, chosen: date) -> None:
        if self._syncing_calendar:
            return
        self.selected_date = chosen
        self._sync_mini_calendar_date()
        if self.active_section != "calendar":
            self.switch_section("calendar")
        self._update_period_heading()
        self.calendar_views.render(self.store, self.view_mode, self.selected_date)

    def _refresh_sidebar_badges(self) -> None:
        open_tasks = sum(1 for t in self.store.get("tasks", []) if not t.get("completed"))
        active_alarms = sum(1 for a in self.store.get("alarms", []) if a.get("enabled"))
        open_deck_cards = self.deck_page.get_open_card_count() if hasattr(self, "deck_page") else 0
        contacts_count = len(self.store.get("contacts") or [])
        notes_count = len(self.store.get("notes") or [])

        self.nav_badges["tasks"].set_text(str(open_tasks) if open_tasks else "")
        if "deck" in self.nav_badges:
            self.nav_badges["deck"].set_text(str(open_deck_cards) if open_deck_cards else "")
        if "contacts" in self.nav_badges:
            self.nav_badges["contacts"].set_text(str(contacts_count) if contacts_count else "")
        if "notes" in self.nav_badges:
            self.nav_badges["notes"].set_text(str(notes_count) if notes_count else "")
        self.nav_badges["clocks"].set_text(str(active_alarms) if active_alarms else "")
        if "weather" in self.nav_badges and hasattr(self, "weather_page"):
            snap = self.weather_page.get_default_snapshot()
            unit = str(self.store["settings"].get("weather_unit", "celsius"))
            if snap and snap.get("current"):
                self.nav_badges["weather"].set_text(
                    format_temp(snap["current"].get("temperature"), unit, with_unit=False)
                )
            else:
                self.nav_badges["weather"].set_text("")

    def _has_real_remote_sources(self) -> bool:
        for src in self.store.get("sources", []):
            prov = str(src.get("provider") or "local").lower()
            if prov == "local":
                continue
            if src.get("sync_backend") == "mint_clockenstein":
                return True
            if not is_demo_placeholder_source(src):
                return True
        return False

    def _on_startup_sync_once(self) -> bool:
        self._timer_ids.pop("startup_sync", None)
        if not self._alive:
            return False
        if self._has_real_remote_sources():
            self._on_sync_calendars(silent=True)
        if bool(self.store["settings"].get("modules", {}).get("weather", False)):
            self.weather_page.refresh_default_location(force=False)
        return False

    def _on_periodic_sync_tick(self) -> bool:
        if not self._alive:
            self._timer_ids.pop("periodic_sync", None)
            return False
        if self._has_real_remote_sources() and not self._remote_sync_running:
            self._on_sync_calendars(silent=True)
        return True

    def _on_sync_calendars(
        self,
        *_args: Any,
        on_done: Callable[[str], None] | None = None,
        silent: bool = False,
        source_ids: set[str] | None = None,
    ) -> None:
        if self._remote_sync_running:
            if on_done is not None:
                on_done("Synchronisation läuft bereits…")
            return

        target_sources = [
            copy.deepcopy(s)
            for s in self.store.get("sources", [])
            if (source_ids is None or s["id"] in source_ids)
            and str(s.get("provider") or "local").lower() != "local"
            and (s.get("sync_backend") == "mint_clockenstein" or not is_demo_placeholder_source(s))
        ]
        if not target_sources:
            msg = "Alle lokalen Kalender sind aktuell (noch keine externe Nextcloud-/CalDAV-Quelle aktiv)."
            if on_done is not None:
                on_done(msg)
            if not silent:
                send_desktop_notification("clockenstein-ng Synchronisation", msg)
            return

        self._remote_sync_running = True
        for src in self.store.get("sources", []):
            if any(t["id"] == src["id"] for t in target_sources):
                src["sync_status"] = "syncing"
        events_snapshot = copy.deepcopy(self.store.get("events", []))
        tasks_snapshot = copy.deepcopy(self.store.get("tasks", []))
        pending_deletes_snapshot = {
            s["id"]: copy.deepcopy(s.get("pending_deletes") or []) for s in target_sources
        }

        def _worker() -> None:
            synced_count = 0
            total_events = 0
            total_tasks = 0
            errors: list[str] = []
            updated_sources: dict[str, dict[str, Any]] = {}
            updated_events_by_source: dict[str, list[dict[str, Any]]] = {}
            updated_tasks_by_source: dict[str, list[dict[str, Any]]] = {}

            for src_copy in target_sources:
                src_id = src_copy["id"]
                src_events = [e for e in events_snapshot if e.get("calendar_id") == src_id]
                src_tasks = [t for t in tasks_snapshot if t.get("calendar_id") == src_id]
                try:
                    merged_evs, merged_tsks, pulled_ev_cnt, pulled_tsk_cnt = sync_source(
                        src_copy, src_events, src_tasks
                    )
                    updated_sources[src_id] = src_copy
                    updated_events_by_source[src_id] = [
                        e for e in merged_evs if e.get("calendar_id") == src_id
                    ]
                    updated_tasks_by_source[src_id] = [
                        t for t in merged_tsks if t.get("calendar_id") == src_id
                    ]
                    synced_count += 1
                    total_events += pulled_ev_cnt
                    total_tasks += pulled_tsk_cnt
                except SyncError as exc:
                    src_copy["sync_status"] = "error" if exc.is_auth_error else "offline_readonly"
                    src_copy["error_message"] = str(exc)
                    updated_sources[src_id] = src_copy
                    errors.append(f"{src_copy.get('name', src_id)}: {exc}")
                except Exception as exc:
                    src_copy["sync_status"] = "offline_readonly"
                    src_copy["error_message"] = str(exc)
                    updated_sources[src_id] = src_copy
                    errors.append(f"{src_copy.get('name', src_id)}: {exc}")

            def _apply_on_main() -> bool:
                self._remote_sync_running = False
                if not self._alive:
                    return False
                active_source_ids: set[str] = set()
                for idx, cur_src in enumerate(self.store.get("sources", [])):
                    sid = cur_src["id"]
                    active_source_ids.add(sid)
                    if sid in updated_sources:
                        new_src = updated_sources[sid]
                        cur_src["sync_status"] = new_src.get("sync_status", "synced")
                        if new_src.get("last_synced_at"):
                            cur_src["last_synced_at"] = new_src["last_synced_at"]
                        if new_src.get("error_message"):
                            cur_src["error_message"] = new_src["error_message"]
                        else:
                            cur_src.pop("error_message", None)
                        cur_src["pending_deletes"] = merge_pending_deletes(
                            pending_deletes_snapshot.get(sid, []),
                            list(cur_src.get("pending_deletes") or []),
                            list(new_src.get("pending_deletes") or []),
                        )
                        self.store["sources"][idx] = cur_src

                if updated_events_by_source:
                    synced_ids = set(updated_events_by_source.keys()) & active_source_ids
                    current_events = self.store.get("events", [])
                    kept_events = [
                        e for e in current_events if e.get("calendar_id") not in synced_ids
                    ]
                    for sid in synced_ids:
                        kept_events.extend(
                            merge_background_sync_items(
                                sid,
                                events_snapshot,
                                current_events,
                                updated_events_by_source[sid],
                            )
                        )
                    self.store["events"] = kept_events

                if updated_tasks_by_source:
                    synced_task_ids = set(updated_tasks_by_source.keys()) & active_source_ids
                    current_tasks = self.store.get("tasks", [])
                    kept_tasks = [
                        t for t in current_tasks if t.get("calendar_id") not in synced_task_ids
                    ]
                    for sid in synced_task_ids:
                        kept_tasks.extend(
                            merge_background_sync_items(
                                sid,
                                tasks_snapshot,
                                current_tasks,
                                updated_tasks_by_source[sid],
                            )
                        )
                    self.store["tasks"] = kept_tasks

                self.persist_and_refresh()

                if errors and synced_count == 0:
                    summary = f"Sync fehlgeschlagen: {errors[0]}"
                elif errors:
                    summary = (
                        f"{synced_count} Kalender synchronisiert ({total_events} Termine, {total_tasks} Aufgaben), "
                        f"{len(errors)} im Offline-/Fehlerstatus."
                    )
                else:
                    summary = (
                        f"{synced_count} Kalender synchronisiert ({total_events} Termine, {total_tasks} Aufgaben)."
                    )

                if on_done is not None:
                    on_done(summary)
                if not silent:
                    send_desktop_notification("clockenstein-ng Synchronisation", summary)
                return False

            GLib.idle_add(_apply_on_main)

        threading.Thread(target=_worker, daemon=True, name="clockenstein-caldav-sync").start()

    def _find_source(self, calendar_id: str | None) -> dict[str, Any] | None:
        if not calendar_id:
            return None
        return next((s for s in self.store.get("sources", []) if s.get("id") == calendar_id), None)

    def _push_event_async(self, event_id: str) -> None:
        ev = next((e for e in self.store.get("events", []) if e.get("id") == event_id), None)
        if ev is None:
            return
        src = self._find_source(ev.get("calendar_id"))
        if (
            src is None
            or src.get("provider") != "caldav"
            or src.get("read_only")
            or is_demo_placeholder_source(src)
        ):
            return

        ev["sync_pending"] = "upsert"
        save_store(self.store)
        src_copy = copy.deepcopy(src)
        ev_copy = copy.deepcopy(ev)
        ev_uid = str(ev.get("remote_uid") or "").strip()
        related_copy = (
            [
                copy.deepcopy(other)
                for other in self.store.get("events", [])
                if other.get("id") != event_id
                and other.get("calendar_id") == ev.get("calendar_id")
                and str(other.get("remote_uid") or "").strip() == ev_uid
            ]
            if ev_uid
            else []
        )

        def _worker() -> None:
            try:
                updated = push_caldav_event(src_copy, ev_copy, all_events=related_copy)

                def _finish_ok() -> bool:
                    if not self._alive:
                        return False
                    new_uid = updated.get("remote_uid", "")
                    new_href = updated.get("remote_href", "")
                    new_etag = updated.get("remote_etag", "")
                    for cur_ev in self.store.get("events", []):
                        if cur_ev.get("id") == event_id:
                            cur_ev["remote_uid"] = new_uid
                            cur_ev["remote_href"] = new_href
                            if new_etag:
                                cur_ev["remote_etag"] = new_etag
                            cur_ev.pop("sync_pending", None)
                        elif (
                            new_uid
                            and cur_ev.get("calendar_id") == src_copy["id"]
                            and str(cur_ev.get("remote_uid") or "").strip() == new_uid
                        ):
                            if new_href:
                                cur_ev["remote_href"] = new_href
                            if new_etag:
                                cur_ev["remote_etag"] = new_etag
                            cur_ev.pop("sync_pending", None)
                    cur_src = self._find_source(src_copy["id"])
                    if cur_src is not None:
                        cur_src["sync_status"] = "synced"
                        cur_src.pop("error_message", None)
                    save_store(self.store)
                    return False

                GLib.idle_add(_finish_ok)
            except SyncError as exc:
                def _finish_err() -> bool:
                    if not self._alive:
                        return False
                    cur_src = self._find_source(src_copy["id"])
                    if cur_src is not None:
                        cur_src["sync_status"] = "error" if exc.is_auth_error else "offline_readonly"
                        cur_src["error_message"] = str(exc)
                    save_store(self.store)
                    return False

                GLib.idle_add(_finish_err)

        threading.Thread(target=_worker, daemon=True, name="clockenstein-caldav-push").start()

    def _delete_event_remote_async(self, src_copy: dict[str, Any], ev_copy: dict[str, Any]) -> None:
        if (
            src_copy.get("provider") != "caldav"
            or src_copy.get("read_only")
            or is_demo_placeholder_source(src_copy)
        ):
            return
        if not ev_copy.get("remote_href") and not ev_copy.get("remote_uid"):
            return

        def _worker() -> None:
            try:
                delete_caldav_event(src_copy, ev_copy)
            except SyncError as exc:
                def _queue_delete() -> bool:
                    if not self._alive:
                        return False
                    cur_src = self._find_source(src_copy["id"])
                    if cur_src is not None:
                        if exc.is_network_error:
                            cur_src.setdefault("pending_deletes", []).append(
                                {
                                    "remote_href": str(ev_copy.get("remote_href") or ""),
                                    "remote_uid": str(ev_copy.get("remote_uid") or ""),
                                    "remote_etag": str(ev_copy.get("remote_etag") or ""),
                                }
                            )
                            cur_src["sync_status"] = "offline_readonly"
                        elif exc.is_auth_error:
                            cur_src["sync_status"] = "error"
                        cur_src["error_message"] = str(exc)
                        save_store(self.store)
                    return False

                GLib.idle_add(_queue_delete)

        threading.Thread(target=_worker, daemon=True, name="clockenstein-caldav-delete").start()

    def _push_task_async(self, task_id: str) -> None:
        task = next((t for t in self.store.get("tasks", []) if t.get("id") == task_id), None)
        if task is None:
            return
        src = self._find_source(task.get("calendar_id"))
        if (
            src is None
            or src.get("provider") != "caldav"
            or src.get("read_only")
            or is_demo_placeholder_source(src)
        ):
            return
        supp = src.get("supported_components")
        if isinstance(supp, list) and supp and "VTODO" not in [str(c).upper() for c in supp]:
            return

        task["sync_pending"] = "upsert"
        save_store(self.store)
        src_copy = copy.deepcopy(src)
        task_copy = copy.deepcopy(task)

        def _worker() -> None:
            try:
                updated = push_caldav_task(src_copy, task_copy)

                def _finish_ok() -> bool:
                    if not self._alive:
                        return False
                    for cur_t in self.store.get("tasks", []):
                        if cur_t.get("id") == task_id:
                            cur_t["remote_uid"] = updated.get("remote_uid", "")
                            cur_t["remote_href"] = updated.get("remote_href", "")
                            if updated.get("remote_etag"):
                                cur_t["remote_etag"] = updated["remote_etag"]
                            cur_t.pop("sync_pending", None)
                            break
                    cur_src = self._find_source(src_copy["id"])
                    if cur_src is not None:
                        cur_src["sync_status"] = "synced"
                        cur_src.pop("error_message", None)
                    save_store(self.store)
                    return False

                GLib.idle_add(_finish_ok)
            except SyncError as exc:
                def _finish_err() -> bool:
                    if not self._alive:
                        return False
                    cur_src = self._find_source(src_copy["id"])
                    if cur_src is not None:
                        cur_src["sync_status"] = "error" if exc.is_auth_error else "offline_readonly"
                        cur_src["error_message"] = str(exc)
                    save_store(self.store)
                    return False

                GLib.idle_add(_finish_err)

        threading.Thread(target=_worker, daemon=True, name="clockenstein-caldav-task-push").start()

    def _delete_task_remote_async(self, src_copy: dict[str, Any], task_copy: dict[str, Any]) -> None:
        if (
            src_copy.get("provider") != "caldav"
            or src_copy.get("read_only")
            or is_demo_placeholder_source(src_copy)
        ):
            return
        if not task_copy.get("remote_href") and not task_copy.get("remote_uid"):
            return

        def _worker() -> None:
            try:
                delete_caldav_task(src_copy, task_copy)
            except SyncError as exc:
                def _queue_delete() -> bool:
                    if not self._alive:
                        return False
                    cur_src = self._find_source(src_copy["id"])
                    if cur_src is not None:
                        if exc.is_network_error:
                            cur_src.setdefault("pending_deletes", []).append(
                                {
                                    "remote_href": str(task_copy.get("remote_href") or ""),
                                    "remote_uid": str(task_copy.get("remote_uid") or ""),
                                    "remote_etag": str(task_copy.get("remote_etag") or ""),
                                }
                            )
                            cur_src["sync_status"] = "offline_readonly"
                        elif exc.is_auth_error:
                            cur_src["sync_status"] = "error"
                        cur_src["error_message"] = str(exc)
                        save_store(self.store)
                    return False

                GLib.idle_add(_queue_delete)

        threading.Thread(target=_worker, daemon=True, name="clockenstein-caldav-task-delete").start()

    # ------------------------------------------------------------------
    # TERMIN-DIALOGE, SCHNELLEINGABE & TIMER-BADGE
    # ------------------------------------------------------------------
    def open_event_by_id(self, event_id: str) -> None:
        ev = next((e for e in self.store.get("events", []) if e["id"] == event_id), None)
        if ev:
            self.open_event_editor(ev, None)

    def open_event_editor(
        self,
        event: dict[str, Any] | None,
        initial_slot: tuple[datetime, datetime] | None,
    ) -> None:
        open_event_editor_dialog(
            parent=self,
            store=self.store,
            event=event,
            initial_slot=initial_slot,
            on_save=self._on_save_event,
            on_delete=self._on_delete_event,
            on_duplicate=self._on_duplicate_event,
            on_create_task=self._on_create_task_from_event,
            on_open_tasks=self._on_open_tasks_from_dialog,
        )

    def _on_create_task_from_event(
        self,
        task_payload: dict[str, Any],
        source_event_id: str | None = None,
    ) -> None:
        touch_sync_metadata(task_payload, is_new=True, is_task=True)
        self.store.setdefault("tasks", []).insert(0, task_payload)
        if source_event_id:
            for ev in self.store.get("events", []):
                if ev.get("id") == source_event_id:
                    ev["linked_task_id"] = task_payload["id"]
                    break
        self.persist_and_refresh()
        self._push_task_async(task_payload["id"])

    def _on_open_tasks_from_dialog(self) -> None:
        modules = self.store.setdefault("settings", {}).setdefault("modules", {})
        if not modules.get("tasks", True):
            modules["tasks"] = True
            self.persist_and_refresh()
        self.switch_section("tasks")

    def _on_save_event(self, payload: dict[str, Any]) -> None:
        events = self.store["events"]
        idx = next((i for i, e in enumerate(events) if e["id"] == payload["id"]), None)
        old_ev: dict[str, Any] | None = copy.deepcopy(events[idx]) if idx is not None else None

        if old_ev is not None:
            if old_ev.get("calendar_id") == payload.get("calendar_id"):
                for meta_key in (
                    "remote_uid",
                    "remote_href",
                    "remote_etag",
                    "recurrence_id",
                    "status",
                    "extra_ics_siblings",
                ):
                    if meta_key in old_ev and meta_key not in payload:
                        payload[meta_key] = old_ev[meta_key]
            else:
                old_src = self._find_source(old_ev.get("calendar_id"))
                if old_src is not None:
                    self._delete_event_remote_async(copy.deepcopy(old_src), old_ev)
                for meta_key in (
                    "remote_uid",
                    "remote_href",
                    "remote_etag",
                    "recurrence_id",
                    "extra_ics_siblings",
                ):
                    payload.pop(meta_key, None)
            for rt_key in ("extra_ics_lines", "extra_ics_subcomponents"):
                if rt_key in old_ev and rt_key not in payload:
                    payload[rt_key] = old_ev[rt_key]
            if "alarms" in payload and isinstance(payload.get("extra_ics_subcomponents"), list):
                cleaned_subs = [
                    blk
                    for blk in payload["extra_ics_subcomponents"]
                    if not (isinstance(blk, list) and blk and str(blk[0]).strip().upper() == "BEGIN:VALARM")
                ]
                if cleaned_subs:
                    payload["extra_ics_subcomponents"] = cleaned_subs
                else:
                    payload.pop("extra_ics_subcomponents", None)
            if old_ev.get("recurrence") == payload.get("recurrence"):
                for rec_key in ("rrule", "exdates", "rdates"):
                    if rec_key in old_ev and rec_key not in payload:
                        payload[rec_key] = old_ev[rec_key]
            touch_sync_metadata(payload, is_new=False, prev=old_ev, is_task=False)
            events[idx] = payload
        else:
            touch_sync_metadata(payload, is_new=True, is_task=False)
            events.append(payload)

        self.persist_and_refresh()
        self._push_event_async(payload["id"])

    def _on_move_event(
        self,
        event_id: str,
        new_start: datetime,
        new_end: datetime,
        new_all_day: bool,
    ) -> None:
        source_map = {s["id"]: s for s in self.store.get("sources", [])}
        for ev in self.store.get("events", []):
            if ev.get("id") != event_id:
                continue
            src = source_map.get(ev.get("calendar_id"), {})
            if src.get("read_only") or src.get("sync_status") == "offline_readonly":
                return
            ev["all_day"] = bool(new_all_day)
            if new_all_day:
                ev["start"] = f"{new_start.strftime('%Y-%m-%d')}T00:00"
                ev["end"] = f"{new_end.strftime('%Y-%m-%d')}T23:59"
            else:
                ev["start"] = new_start.strftime("%Y-%m-%dT%H:%M")
                ev["end"] = new_end.strftime("%Y-%m-%dT%H:%M")
            touch_sync_metadata(ev, is_new=False, prev=ev, is_task=False)
            self.persist_and_refresh()
            self._push_event_async(event_id)
            return

    def _on_delete_event(self, event_id: str) -> None:
        deleted_ev = next((e for e in self.store.get("events", []) if e["id"] == event_id), None)
        old_src = self._find_source(deleted_ev.get("calendar_id")) if deleted_ev else None

        self.store["events"] = [e for e in self.store["events"] if e["id"] != event_id]
        for t in self.store.get("tasks", []):
            if t.get("scheduled_event_id") == event_id:
                t.pop("scheduled_event_id", None)
        self.persist_and_refresh()

        if deleted_ev is not None and old_src is not None:
            self._delete_event_remote_async(copy.deepcopy(old_src), copy.deepcopy(deleted_ev))

    def _on_duplicate_event(self, payload: dict[str, Any]) -> None:
        cloned = copy.deepcopy(payload)
        cloned["id"] = f"ev_{uuid.uuid4().hex[:8]}"
        cloned["title"] = f"{payload['title']} (Kopie)"
        for meta_key in (
            "remote_uid",
            "remote_href",
            "remote_etag",
            "sync_pending",
            "recurrence_id",
            "extra_ics_siblings",
            "sequence",
            "created_at",
            "last_modified",
        ):
            cloned.pop(meta_key, None)
        touch_sync_metadata(cloned, is_new=True, is_task=False)
        self.store["events"].append(cloned)
        self.persist_and_refresh()
        self._push_event_async(cloned["id"])

    def open_quick_add(self) -> None:
        open_quick_add_dialog(
            parent=self,
            store=self.store,
            base_day=self.selected_date,
            on_create=self._on_save_event,
        )

    def _on_schedule_world_meeting(self, start_dt: datetime) -> None:
        self.switch_section("calendar")
        self.set_selected_date(start_dt.date())
        self.open_event_editor(None, (start_dt, start_dt + timedelta(hours=1)))

    def _on_timer_state_changed(self, running: bool, seconds_left: int) -> None:
        if not self._alive:
            return
        self.timer_running = running
        self.timer_left = seconds_left
        self._update_timer_badge()

    def _update_timer_badge(self) -> None:
        clocks_enabled = bool(self.store["settings"].get("modules", {}).get("clocks", True))
        show = self.timer_running and clocks_enabled and self.active_section != "clocks"
        if show:
            mins, secs = divmod(self.timer_left, 60)
            self.timer_badge_btn.set_label(f"Timer {mins:02d}:{secs:02d}")
        self.timer_badge_btn.set_visible(show)

    def _on_reset_demo_data(self) -> None:
        self.store = default_store()
        self.persist_and_refresh()
        self.apply_theme()

    # ------------------------------------------------------------------
    # TASTATURKUERZEL & MINUETLICHES UPDATE
    # ------------------------------------------------------------------
    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        key_name = (Gdk.keyval_name(event.keyval) or "").lower()

        if ctrl and key_name == "k":
            self.open_quick_add()
            return True
        if ctrl and key_name == "comma":
            self.open_settings()
            return True

        focused = self.get_focus()
        if isinstance(focused, (Gtk.Entry, Gtk.TextView, Gtk.SpinButton)):
            return False

        if key_name == "escape" and self.active_section == "settings":
            self.switch_section("calendar")
            return True

        if self.active_section in ("settings", "deck"):
            return False

        if key_name == "t":
            self.switch_section("calendar")
            self.go_today()
            return True
        if key_name == "n":
            self.open_quick_add()
            return True
        if key_name in ("d", "w", "m", "a", "j", "y"):
            mapping = {
                "d": "day",
                "w": "week",
                "m": "month",
                "a": "agenda",
                "j": "year",
                "y": "year",
            }
            self.switch_section("calendar")
            self.set_view_mode(mapping[key_name])
            return True
        if self.active_section == "calendar" and key_name == "left":
            self.step_period(-1)
            return True
        if self.active_section == "calendar" and key_name == "right":
            self.step_period(1)
            return True
        return False

    def _on_window_destroy(self, *_args: Any) -> None:
        self._alive = False
        for source_id in list(self._timer_ids.values()):
            try:
                GLib.source_remove(source_id)
            except Exception:
                pass
        self._timer_ids.clear()
        if hasattr(self, "deck_page"):
            self.deck_page.shutdown()
        if hasattr(self, "notes_page"):
            self.notes_page.shutdown()
        if hasattr(self, "contacts_page"):
            self.contacts_page.shutdown()

    def _on_minute_tick(self) -> bool:
        if not self._alive:
            self._timer_ids.pop("minute", None)
            return False
        if self.active_section == "calendar":
            tick_result = self.calendar_views.tick_minute(
                self.store, self.view_mode, self.selected_date
            )
            if tick_result == "full_render":
                self._refresh_sidebar_badges()
                self._sync_mini_calendar_date()
        elif self.active_section == "worldclock":
            self.world_clock_page.refresh()
        return True

    def persist_quiet(self) -> None:
        """Speichert Änderungen und aktualisiert Sidebar-Zähler ohne kompletten Seiten-Neuaufbau."""
        save_store(self.store)
        if self._alive:
            self._refresh_sidebar_badges()

    def persist_and_refresh(self) -> None:
        save_store(self.store)
        self.refresh_all()

    def refresh_all(self) -> None:
        self._refresh_sidebar_badges()
        self._sync_module_visibility()
        self._sync_sidebar_layout()
        self._sync_mini_calendar_date()
        self._update_period_heading()
        self._update_timer_badge()

        self.calendar_views.set_weather_snapshot(self.weather_page.get_default_snapshot())
        self.calendar_views.render(self.store, self.view_mode, self.selected_date)
        self.tasks_page.refresh()
        if self.active_section == "contacts":
            self.contacts_page.refresh()
        if self.active_section == "notes":
            self.notes_page.refresh()
        self.clocks_page.refresh()
        self.world_clock_page.refresh()
        self.weather_page.refresh()
        self.settings_page.refresh()


class ClockensteinApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id=__app_id__, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.win: ClockensteinWindow | None = None

    def _on_win_destroyed(self, win: ClockensteinWindow) -> None:
        if self.win is win:
            self.win = None

    def do_activate(self) -> None:
        if self.win is None:
            self.win = ClockensteinWindow(self)
            self.win.connect("destroy", self._on_win_destroyed)
        self.win.show_all()
        self.win._sync_module_visibility()
        self.win._sync_sidebar_layout()
        self.win._update_topbar_mode()
        self.win._update_timer_badge()
        self.win.settings_page.sync_form_visibility()
        self.win.present()


def main(argv: list[str] | None = None) -> int:
    app = ClockensteinApp()
    return app.run(argv if argv is not None else sys.argv)
