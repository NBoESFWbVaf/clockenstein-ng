"""Native GTK3-Systemanwendung fuer clockenstein-ng (Linux Mint / XApp)."""

from __future__ import annotations

import sys
import uuid
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from . import __app_id__, __app_name__, __version__
from .daemon import send_desktop_notification
from .ics import export_ics, import_ics
from .storage import (
    event_occurs_on_date,
    find_next_free_slot,
    load_store,
    parse_dt,
    save_store,
)
from .theme import apply_preferred_gtk3_theme


class ClockensteinWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application) -> None:
        super().__init__(application=app, title=f"{__app_name__} v{__version__}")
        self.set_default_size(1120, 720)
        self.set_icon_name("x-office-calendar")

        self.store: dict[str, Any] = load_store()
        self.selected_date: date = date.today()
        self.timer_seconds_left: int = 25 * 60
        self.timer_running: bool = False
        self.timer_source_id: int | None = None

        # GTK3-Theme-Vorrang direkt anwenden
        apply_preferred_gtk3_theme(
            mode=self.store["settings"].get("theme", "system"),
            prefer_gtk3=self.store["settings"].get("prefer_gtk3_theme", True),
        )

        # Haupt-Container: native Fensterleiste (WM-Schaltflaechen Minimieren/Maximieren/Schliessen)
        # + obere Werkzeugleiste + Seiten-Stack
        main_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(150)

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        toolbar.set_border_width(8)
        toolbar.get_style_context().add_class("primary-toolbar")

        new_event_btn = Gtk.Button.new_with_label("Neuer Termin")
        new_event_btn.get_style_context().add_class("suggested-action")
        new_event_btn.connect("clicked", lambda *_: self.open_event_dialog())
        toolbar.pack_start(new_event_btn, False, False, 0)

        switcher = Gtk.StackSwitcher()
        switcher.set_stack(self.stack)
        switcher.set_halign(Gtk.Align.CENTER)
        toolbar.pack_start(switcher, True, True, 0)

        self.theme_combo = Gtk.ComboBoxText()
        self.theme_combo.append("system", "GTK3 / System")
        self.theme_combo.append("light", "Hell")
        self.theme_combo.append("dark", "Dunkel")
        self.theme_combo.set_active_id(self.store["settings"].get("theme", "system"))
        self.theme_combo.connect("changed", self.on_theme_changed)
        toolbar.pack_end(self.theme_combo, False, False, 0)

        main_vbox.pack_start(toolbar, False, False, 0)
        main_vbox.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        # Seiten aufbauen
        self.stack.add_titled(self._build_calendar_page(), "calendar", "Kalender")
        self.stack.add_titled(self._build_tasks_page(), "tasks", "Aufgaben")
        self.stack.add_titled(self._build_clocks_page(), "clocks", "Wecker & Timer")
        self.stack.add_titled(self._build_worldclock_page(), "worldclock", "Weltzeit")
        self.stack.add_titled(self._build_sources_page(), "sources", "Quellen & ICS")

        main_vbox.pack_start(self.stack, True, True, 0)
        self.add(main_vbox)
        self.refresh_all()
        self.show_all()

        # Weltzeituhr alle 15 Sekunden aktualisieren
        GLib.timeout_add_seconds(15, self._tick_world_clocks)

    def persist(self) -> None:
        save_store(self.store)

    def on_theme_changed(self, combo: Gtk.ComboBoxText) -> None:
        mode = combo.get_active_id() or "system"
        self.store["settings"]["theme"] = mode
        self.persist()
        apply_preferred_gtk3_theme(
            mode=mode,
            prefer_gtk3=self.store["settings"].get("prefer_gtk3_theme", True),
        )

    # ------------------------------------------------------------------
    # 1. KALENDER
    # ------------------------------------------------------------------
    def _build_calendar_page(self) -> Gtk.Widget:
        paned = Gtk.Paned.new(Gtk.Orientation.HORIZONTAL)
        paned.set_position(320)

        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        left_box.set_border_width(14)

        self.gtk_calendar = Gtk.Calendar()
        self.gtk_calendar.set_display_options(
            Gtk.CalendarDisplayOptions.SHOW_HEADING
            | Gtk.CalendarDisplayOptions.SHOW_DAY_NAMES
            | Gtk.CalendarDisplayOptions.SHOW_WEEK_NUMBERS
        )
        self.gtk_calendar.connect("day-selected", self.on_calendar_day_selected)
        left_box.pack_start(self.gtk_calendar, False, False, 0)

        today_btn = Gtk.Button.new_with_label("Heute auswählen")
        today_btn.connect("clicked", self.on_jump_today)
        left_box.pack_start(today_btn, False, False, 0)

        cal_header = Gtk.Label(label="<b>Kalenderfilter</b>")
        cal_header.set_use_markup(True)
        cal_header.set_xalign(0.0)
        left_box.pack_start(cal_header, False, False, 4)

        self.source_filter_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        left_box.pack_start(self.source_filter_box, False, False, 0)

        paned.pack1(left_box, False, False)

        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right_box.set_border_width(14)

        self.day_heading_label = Gtk.Label()
        self.day_heading_label.set_xalign(0.0)
        right_box.pack_start(self.day_heading_label, False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.day_events_list = Gtk.ListBox()
        self.day_events_list.set_selection_mode(Gtk.SelectionMode.NONE)
        scrolled.add(self.day_events_list)
        right_box.pack_start(scrolled, True, True, 0)

        paned.pack2(right_box, True, False)
        return paned

    def on_calendar_day_selected(self, cal: Gtk.Calendar) -> None:
        year, month0, day = cal.get_date()
        self.selected_date = date(year, month0 + 1, day)
        self.refresh_day_events()

    def on_jump_today(self, *_args: Any) -> None:
        today = date.today()
        self.selected_date = today
        self.gtk_calendar.select_month(today.month - 1, today.year)
        self.gtk_calendar.select_day(today.day)
        self.refresh_day_events()

    def refresh_source_filters(self) -> None:
        for child in self.source_filter_box.get_children():
            self.source_filter_box.remove(child)

        for src in self.store["sources"]:
            status = " (Nur-Lesen)" if (src.get("read_only") or src.get("sync_status") == "offline_readonly") else ""
            cb = Gtk.CheckButton.new_with_label(f"{src['name']}{status}")
            cb.set_active(bool(src.get("visible", True)))
            cb.connect("toggled", self._on_toggle_source_vis, src["id"])
            self.source_filter_box.pack_start(cb, False, False, 0)

        self.source_filter_box.show_all()

    def _on_toggle_source_vis(self, btn: Gtk.CheckButton, source_id: str) -> None:
        for src in self.store["sources"]:
            if src["id"] == source_id:
                src["visible"] = btn.get_active()
        self.persist()
        self.refresh_day_events()

    def refresh_day_events(self) -> None:
        self.day_heading_label.set_markup(
            f"<big><b>Termine am {self.selected_date.strftime('%d.%m.%Y')} (KW {self.selected_date.isocalendar().week})</b></big>"
        )

        for row in self.day_events_list.get_children():
            self.day_events_list.remove(row)

        visible_ids = {s["id"] for s in self.store["sources"] if s.get("visible", True)}
        source_map = {s["id"]: s for s in self.store["sources"]}

        day_items: list[tuple[datetime, datetime, dict[str, Any]]] = []
        for ev in self.store["events"]:
            if ev.get("calendar_id") not in visible_ids:
                continue
            occ = event_occurs_on_date(ev, self.selected_date)
            if occ:
                day_items.append((occ[0], occ[1], ev))

        day_items.sort(key=lambda item: item[0])

        if not day_items:
            empty = Gtk.Label(label="Keine Termine für diesen Tag.")
            empty.set_margin_top(24)
            self.day_events_list.add(empty)
        else:
            for start_dt, end_dt, ev in day_items:
                src = source_map.get(ev["calendar_id"], {})
                locked = bool(src.get("read_only")) or src.get("sync_status") == "offline_readonly"
                row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                row_box.set_border_width(10)

                time_text = "Ganztägig" if ev.get("all_day") else f"{start_dt.strftime('%H:%M')}–{end_dt.strftime('%H:%M')}"
                time_lbl = Gtk.Label(label=f"<tt>{time_text}</tt>")
                time_lbl.set_use_markup(True)
                time_lbl.set_width_chars(13)
                time_lbl.set_xalign(0.0)
                row_box.pack_start(time_lbl, False, False, 0)

                info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                title_lbl = Gtk.Label()
                title_lbl.set_markup(f"<b>{GLib.markup_escape_text(ev['title'])}</b>")
                title_lbl.set_xalign(0.0)
                info_box.pack_start(title_lbl, False, False, 0)

                meta_parts = [src.get("name", "Kalender")]
                if ev.get("location"):
                    meta_parts.append(ev["location"])
                if ev.get("recurrence", "none") != "none":
                    meta_parts.append(f"Serie: {ev['recurrence']}")
                if locked:
                    meta_parts.append("Nur-Lesen")
                meta_lbl = Gtk.Label(label=" · ".join(meta_parts))
                meta_lbl.set_xalign(0.0)
                meta_lbl.get_style_context().add_class("dim-label")
                info_box.pack_start(meta_lbl, False, False, 0)
                row_box.pack_start(info_box, True, True, 0)

                if not locked:
                    del_btn = Gtk.Button.new_with_label("Löschen")
                    del_btn.connect("clicked", self._on_delete_event, ev["id"])
                    row_box.pack_end(del_btn, False, False, 0)

                self.day_events_list.add(row_box)

        self.day_events_list.show_all()

    def _on_delete_event(self, _btn: Gtk.Button, event_id: str) -> None:
        self.store["events"] = [e for e in self.store["events"] if e["id"] != event_id]
        self.persist()
        self.refresh_day_events()

    def open_event_dialog(self) -> None:
        writable = [
            s for s in self.store["sources"]
            if not s.get("read_only") and s.get("sync_status") != "offline_readonly"
        ]
        if not writable:
            return

        dialog = Gtk.Dialog(
            title="Neuer Termin",
            transient_for=self,
            flags=Gtk.DialogFlags.MODAL,
        )
        dialog.add_buttons(
            "Abbrechen", Gtk.ResponseType.CANCEL,
            "Speichern", Gtk.ResponseType.OK,
        )
        dialog.set_default_size(440, 320)

        grid = Gtk.Grid(column_spacing=10, row_spacing=10)
        grid.set_border_width(14)

        title_entry = Gtk.Entry(placeholder_text="Titel des Termins")
        cal_combo = Gtk.ComboBoxText()
        for src in writable:
            cal_combo.append(src["id"], src["name"])
        cal_combo.set_active(0)

        date_entry = Gtk.Entry(text=self.selected_date.isoformat())
        start_entry = Gtk.Entry(text="10:00")
        end_entry = Gtk.Entry(text="11:00")
        loc_entry = Gtk.Entry(placeholder_text="Ort (optional)")

        rec_combo = Gtk.ComboBoxText()
        for key, label in [
            ("none", "Einmalig"),
            ("daily", "Täglich"),
            ("weekdays", "Werktags (Mo–Fr)"),
            ("weekly", "Wöchentlich"),
            ("monthly", "Monatlich"),
            ("yearly", "Jährlich"),
        ]:
            rec_combo.append(key, label)
        rec_combo.set_active_id("none")

        rows = [
            ("Titel:", title_entry),
            ("Kalender:", cal_combo),
            ("Datum (JJJJ-MM-TT):", date_entry),
            ("Beginn (HH:MM):", start_entry),
            ("Ende (HH:MM):", end_entry),
            ("Wiederholung:", rec_combo),
            ("Ort:", loc_entry),
        ]
        for idx, (label_text, widget) in enumerate(rows):
            lbl = Gtk.Label(label=label_text)
            lbl.set_xalign(0.0)
            grid.attach(lbl, 0, idx, 1, 1)
            widget.set_hexpand(True)
            grid.attach(widget, 1, idx, 1, 1)

        dialog.get_content_area().add(grid)
        dialog.show_all()

        if dialog.run() == Gtk.ResponseType.OK:
            title = title_entry.get_text().strip()
            if title:
                day_str = date_entry.get_text().strip() or self.selected_date.isoformat()
                s_str = f"{day_str}T{start_entry.get_text().strip() or '10:00'}"
                e_str = f"{day_str}T{end_entry.get_text().strip() or '11:00'}"
                self.store["events"].append(
                    {
                        "id": f"ev_{uuid.uuid4().hex[:8]}",
                        "calendar_id": cal_combo.get_active_id() or writable[0]["id"],
                        "title": title,
                        "location": loc_entry.get_text().strip(),
                        "description": "",
                        "start": s_str,
                        "end": e_str,
                        "all_day": False,
                        "reminder_minutes": 15,
                        "recurrence": rec_combo.get_active_id() or "none",
                    }
                )
                self.persist()
                self.refresh_day_events()
        dialog.destroy()

    # ------------------------------------------------------------------
    # 2. AUFGABEN & ZEITBLOCKUNG
    # ------------------------------------------------------------------
    def _build_tasks_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_border_width(16)

        form = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.task_entry = Gtk.Entry(placeholder_text="Neue Aufgabe hinzufügen…")
        self.task_entry.set_hexpand(True)
        self.task_entry.connect("activate", self.on_add_task)
        self.task_duration_spin = Gtk.SpinButton.new_with_range(15, 240, 15)
        self.task_duration_spin.set_value(45)
        add_btn = Gtk.Button.new_with_label("Hinzufügen")
        add_btn.connect("clicked", self.on_add_task)
        form.pack_start(self.task_entry, True, True, 0)
        form.pack_start(Gtk.Label(label="Min.:"), False, False, 0)
        form.pack_start(self.task_duration_spin, False, False, 0)
        form.pack_start(add_btn, False, False, 0)
        box.pack_start(form, False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        self.tasks_list = Gtk.ListBox()
        self.tasks_list.set_selection_mode(Gtk.SelectionMode.NONE)
        scrolled.add(self.tasks_list)
        box.pack_start(scrolled, True, True, 0)
        return box

    def on_add_task(self, *_args: Any) -> None:
        title = self.task_entry.get_text().strip()
        if not title:
            return
        self.store["tasks"].insert(
            0,
            {
                "id": f"task_{uuid.uuid4().hex[:8]}",
                "title": title,
                "priority": "medium",
                "duration_minutes": int(self.task_duration_spin.get_value()),
                "due_date": date.today().isoformat(),
                "calendar_id": self.store["sources"][0]["id"],
                "completed": False,
            },
        )
        self.task_entry.set_text("")
        self.persist()
        self.refresh_tasks()

    def refresh_tasks(self) -> None:
        for row in self.tasks_list.get_children():
            self.tasks_list.remove(row)

        for task in self.store["tasks"]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.set_border_width(8)

            cb = Gtk.CheckButton.new_with_label(
                f"{task['title']} ({task.get('duration_minutes', 30)} Min.)"
            )
            cb.set_active(bool(task.get("completed")))
            cb.connect("toggled", self._on_toggle_task, task["id"])
            row.pack_start(cb, True, True, 0)

            if not task.get("completed"):
                tb_btn = Gtk.Button.new_with_label("Zeitblock planen")
                tb_btn.connect("clicked", self._on_timebox_task, task["id"])
                row.pack_start(tb_btn, False, False, 0)

            del_btn = Gtk.Button.new_with_label("Löschen")
            del_btn.connect("clicked", self._on_delete_task, task["id"])
            row.pack_end(del_btn, False, False, 0)

            self.tasks_list.add(row)
        self.tasks_list.show_all()

    def _on_toggle_task(self, btn: Gtk.CheckButton, task_id: str) -> None:
        for t in self.store["tasks"]:
            if t["id"] == task_id:
                t["completed"] = btn.get_active()
        self.persist()
        self.refresh_tasks()

    def _on_delete_task(self, _btn: Gtk.Button, task_id: str) -> None:
        self.store["tasks"] = [t for t in self.store["tasks"] if t["id"] != task_id]
        self.persist()
        self.refresh_tasks()

    def _on_timebox_task(self, _btn: Gtk.Button, task_id: str) -> None:
        task = next((t for t in self.store["tasks"] if t["id"] == task_id), None)
        if not task:
            return
        start_dt, end_dt = find_next_free_slot(self.store, int(task.get("duration_minutes", 45)))
        self.store["events"].append(
            {
                "id": f"ev_tb_{uuid.uuid4().hex[:8]}",
                "calendar_id": task.get("calendar_id", self.store["sources"][0]["id"]),
                "title": f"Zeitblock: {task['title']}",
                "location": "",
                "description": "",
                "start": start_dt.strftime("%Y-%m-%dT%H:%M"),
                "end": end_dt.strftime("%Y-%m-%dT%H:%M"),
                "all_day": False,
                "reminder_minutes": 10,
                "recurrence": "none",
            }
        )
        self.persist()
        self.refresh_day_events()
        send_desktop_notification(
            "Zeitblock eingeplant",
            f"{task['title']} am {start_dt.strftime('%d.%m. %H:%M')}–{end_dt.strftime('%H:%M')}",
        )

    # ------------------------------------------------------------------
    # 3. WECKER & FOKUS-TIMER
    # ------------------------------------------------------------------
    def _build_clocks_page(self) -> Gtk.Widget:
        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        outer.set_border_width(16)

        # Links: Wecker
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        left.set_hexpand(True)
        lbl = Gtk.Label()
        lbl.set_markup("<b>Wiederkehrende Wecker</b>")
        lbl.set_xalign(0.0)
        left.pack_start(lbl, False, False, 0)

        add_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.alarm_time_entry = Gtk.Entry(text="07:30")
        self.alarm_time_entry.set_width_chars(6)
        self.alarm_label_entry = Gtk.Entry(placeholder_text="Beschriftung")
        self.alarm_label_entry.set_hexpand(True)
        self.alarm_label_entry.connect("activate", self.on_add_alarm)
        add_alarm_btn = Gtk.Button.new_with_label("Hinzufügen")
        add_alarm_btn.connect("clicked", self.on_add_alarm)
        add_box.pack_start(self.alarm_time_entry, False, False, 0)
        add_box.pack_start(self.alarm_label_entry, True, True, 0)
        add_box.pack_start(add_alarm_btn, False, False, 0)
        left.pack_start(add_box, False, False, 0)

        self.alarms_list = Gtk.ListBox()
        self.alarms_list.set_selection_mode(Gtk.SelectionMode.NONE)
        left.pack_start(self.alarms_list, True, True, 0)
        outer.pack_start(left, True, True, 0)

        # Rechts: Fokus-Timer
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        right.set_size_request(300, -1)
        t_head = Gtk.Label()
        t_head.set_markup("<b>Fokus- &amp; Pomodoro-Timer</b>")
        t_head.set_xalign(0.0)
        right.pack_start(t_head, False, False, 0)

        self.timer_display = Gtk.Label()
        self.timer_display.set_markup("<span size='32000' font_family='monospace'>25:00</span>")
        right.pack_start(self.timer_display, False, False, 12)

        ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.timer_toggle_btn = Gtk.Button.new_with_label("Starten")
        self.timer_toggle_btn.connect("clicked", self.on_toggle_timer)
        reset_btn = Gtk.Button.new_with_label("Zurücksetzen")
        reset_btn.connect("clicked", self.on_reset_timer)
        ctrl.pack_start(self.timer_toggle_btn, True, True, 0)
        ctrl.pack_start(reset_btn, True, True, 0)
        right.pack_start(ctrl, False, False, 0)

        presets = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for mins in (5, 15, 25, 50):
            p_btn = Gtk.Button.new_with_label(f"{mins} Min.")
            p_btn.connect("clicked", self._set_timer_minutes, mins)
            presets.pack_start(p_btn, True, True, 0)
        right.pack_start(presets, False, False, 0)

        outer.pack_start(right, False, False, 0)
        return outer

    def on_add_alarm(self, *_args: Any) -> None:
        t_val = self.alarm_time_entry.get_text().strip() or "07:30"
        lbl = self.alarm_label_entry.get_text().strip() or "Wecker"
        self.store["alarms"].append(
            {
                "id": f"alarm_{uuid.uuid4().hex[:8]}",
                "label": lbl,
                "time": t_val,
                "days": [1, 2, 3, 4, 5],
                "enabled": True,
                "snooze_minutes": 10,
            }
        )
        self.alarm_label_entry.set_text("")
        self.persist()
        self.refresh_alarms()

    def refresh_alarms(self) -> None:
        for row in self.alarms_list.get_children():
            self.alarms_list.remove(row)
        for alarm in self.store["alarms"]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.set_border_width(8)
            lbl = Gtk.Label()
            lbl.set_markup(f"<tt><b>{alarm['time']}</b></tt>  {GLib.markup_escape_text(alarm['label'])}")
            lbl.set_xalign(0.0)
            row.pack_start(lbl, True, True, 0)

            sw = Gtk.Switch()
            sw.set_active(bool(alarm.get("enabled")))
            sw.connect("notify::active", self._on_toggle_alarm, alarm["id"])
            row.pack_start(sw, False, False, 0)

            del_btn = Gtk.Button.new_with_label("Löschen")
            del_btn.connect("clicked", self._on_delete_alarm, alarm["id"])
            row.pack_end(del_btn, False, False, 0)
            self.alarms_list.add(row)
        self.alarms_list.show_all()

    def _on_toggle_alarm(self, sw: Gtk.Switch, _pspec: Any, alarm_id: str) -> None:
        for a in self.store["alarms"]:
            if a["id"] == alarm_id:
                a["enabled"] = sw.get_active()
        self.persist()

    def _on_delete_alarm(self, _btn: Gtk.Button, alarm_id: str) -> None:
        self.store["alarms"] = [a for a in self.store["alarms"] if a["id"] != alarm_id]
        self.persist()
        self.refresh_alarms()

    def _update_timer_label(self) -> None:
        mins, secs = divmod(self.timer_seconds_left, 60)
        self.timer_display.set_markup(
            f"<span size='32000' font_family='monospace'>{mins:02d}:{secs:02d}</span>"
        )

    def _set_timer_minutes(self, _btn: Gtk.Button, mins: int) -> None:
        self.timer_running = False
        self.timer_toggle_btn.set_label("Starten")
        self.timer_seconds_left = mins * 60
        self._update_timer_label()

    def on_toggle_timer(self, *_args: Any) -> None:
        self.timer_running = not self.timer_running
        self.timer_toggle_btn.set_label("Pausieren" if self.timer_running else "Starten")
        if self.timer_running and self.timer_source_id is None:
            self.timer_source_id = GLib.timeout_add_seconds(1, self._tick_timer)

    def on_reset_timer(self, *_args: Any) -> None:
        self.timer_running = False
        self.timer_toggle_btn.set_label("Starten")
        self.timer_seconds_left = 25 * 60
        self._update_timer_label()

    def _tick_timer(self) -> bool:
        if not self.timer_running:
            self.timer_source_id = None
            return False
        if self.timer_seconds_left <= 1:
            self.timer_seconds_left = 0
            self.timer_running = False
            self.timer_source_id = None
            self.timer_toggle_btn.set_label("Starten")
            self._update_timer_label()
            send_desktop_notification("Fokus-Timer abgelaufen", "Ihre Fokusphase ist beendet.")
            return False
        self.timer_seconds_left -= 1
        self._update_timer_label()
        return True

    # ------------------------------------------------------------------
    # 4. WELTZEITUHR
    # ------------------------------------------------------------------
    def _build_worldclock_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_border_width(16)
        self.worldclock_list = Gtk.ListBox()
        self.worldclock_list.set_selection_mode(Gtk.SelectionMode.NONE)
        box.pack_start(self.worldclock_list, True, True, 0)
        return box

    def _tick_world_clocks(self) -> bool:
        self.refresh_world_clocks()
        return True

    def refresh_world_clocks(self) -> None:
        for row in self.worldclock_list.get_children():
            self.worldclock_list.remove(row)
        now_utc = datetime.now(ZoneInfo("UTC"))
        for entry in self.store.get("world_clocks", []):
            tz = ZoneInfo(entry["time_zone"])
            local_dt = now_utc.astimezone(tz)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.set_border_width(10)
            name_lbl = Gtk.Label()
            name_lbl.set_markup(
                f"<b>{GLib.markup_escape_text(entry['city'])}</b>  <small>{entry['time_zone']}</small>"
            )
            name_lbl.set_xalign(0.0)
            row.pack_start(name_lbl, True, True, 0)
            time_lbl = Gtk.Label()
            time_lbl.set_markup(
                f"<span size='16000' font_family='monospace'><b>{local_dt.strftime('%H:%M')}</b></span>  {local_dt.strftime('%d.%m.')}"
            )
            row.pack_end(time_lbl, False, False, 0)
            self.worldclock_list.add(row)
        self.worldclock_list.show_all()

    # ------------------------------------------------------------------
    # 5. KALENDERQUELLEN & ICS
    # ------------------------------------------------------------------
    def _build_sources_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_border_width(16)

        ics_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        exp_btn = Gtk.Button.new_with_label("Als .ics exportieren")
        exp_btn.connect("clicked", self.on_export_ics)
        imp_btn = Gtk.Button.new_with_label(".ics importieren")
        imp_btn.connect("clicked", self.on_import_ics)
        ics_bar.pack_start(exp_btn, False, False, 0)
        ics_bar.pack_start(imp_btn, False, False, 0)
        box.pack_start(ics_bar, False, False, 0)

        self.sources_list = Gtk.ListBox()
        self.sources_list.set_selection_mode(Gtk.SelectionMode.NONE)
        box.pack_start(self.sources_list, True, True, 0)
        return box

    def refresh_sources_page(self) -> None:
        for row in self.sources_list.get_children():
            self.sources_list.remove(row)
        for src in self.store["sources"]:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.set_border_width(10)
            status = src.get("sync_status", "local")
            lbl = Gtk.Label()
            lbl.set_markup(
                f"<b>{GLib.markup_escape_text(src['name'])}</b>  ({src.get('provider', 'local')} · Status: {status})"
            )
            lbl.set_xalign(0.0)
            row.pack_start(lbl, True, True, 0)

            if src.get("provider") != "local":
                toggle_btn = Gtk.Button.new_with_label(
                    "Wieder verbinden" if status == "offline_readonly" else "Offline-Cache testen"
                )
                toggle_btn.connect("clicked", self._on_toggle_offline_source, src["id"])
                row.pack_end(toggle_btn, False, False, 0)

            self.sources_list.add(row)
        self.sources_list.show_all()

    def _on_toggle_offline_source(self, _btn: Gtk.Button, source_id: str) -> None:
        for src in self.store["sources"]:
            if src["id"] == source_id:
                src["sync_status"] = (
                    "synced" if src.get("sync_status") == "offline_readonly" else "offline_readonly"
                )
        self.persist()
        self.refresh_all()

    def on_export_ics(self, *_args: Any) -> None:
        dialog = Gtk.FileChooserDialog(
            title="Kalender als .ics exportieren",
            parent=self,
            action=Gtk.FileChooserAction.SAVE,
        )
        dialog.add_buttons("Abbrechen", Gtk.ResponseType.CANCEL, "Speichern", Gtk.ResponseType.OK)
        dialog.set_current_name("clockenstein-ng.ics")
        if dialog.run() == Gtk.ResponseType.OK:
            filename = dialog.get_filename()
            if filename:
                with open(filename, "w", encoding="utf-8") as fh:
                    fh.write(export_ics(self.store["events"]))
        dialog.destroy()

    def on_import_ics(self, *_args: Any) -> None:
        dialog = Gtk.FileChooserDialog(
            title=".ics-Datei importieren",
            parent=self,
            action=Gtk.FileChooserAction.OPEN,
        )
        dialog.add_buttons("Abbrechen", Gtk.ResponseType.CANCEL, "Öffnen", Gtk.ResponseType.OK)
        if dialog.run() == Gtk.ResponseType.OK:
            filename = dialog.get_filename()
            if filename:
                with open(filename, "r", encoding="utf-8", errors="ignore") as fh:
                    imported = import_ics(fh.read(), self.store["sources"][0]["id"])
                self.store["events"].extend(imported)
                self.persist()
                self.refresh_day_events()
        dialog.destroy()

    def refresh_all(self) -> None:
        self.refresh_source_filters()
        self.refresh_day_events()
        self.refresh_tasks()
        self.refresh_alarms()
        self.refresh_world_clocks()
        self.refresh_sources_page()


class ClockensteinApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id=__app_id__, flags=Gio.ApplicationFlags.FLAGS_NONE)

    def do_activate(self) -> None:
        win = self.props.active_window
        if not win:
            win = ClockensteinWindow(self)
        win.show_all()
        win.present()


def main(argv: list[str] | None = None) -> int:
    app = ClockensteinApp()
    return app.run(argv if argv is not None else sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
