"""Vollstaendige GTK3-Dialoge: Termin-Editor (mit Konflikt- & Nur-Lesen-Warnung) und Schnelleingabe."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from .ics import export_ics, import_ics
from .storage import (
    CALENDAR_PALETTE,
    GERMAN_WEEKDAYS_SHORT,
    find_conflicts,
    format_german_date,
    generate_random_test_events,
    parse_dt,
    parse_german_quick_add,
)

GERMAN_MONTHS_SHORT = [
    "Jan.",
    "Feb.",
    "März",
    "Apr.",
    "Mai",
    "Juni",
    "Juli",
    "Aug.",
    "Sep.",
    "Okt.",
    "Nov.",
    "Dez.",
]


class DatePickerButton(Gtk.MenuButton):
    """Moderner GTK3-Datumsauswaehler mit Popover-Kalender und Schnellwahl-Buttons."""

    def __init__(
        self,
        initial_iso: str = "",
        allow_clear: bool = False,
        placeholder: str = "Datum wählen…",
        on_changed: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__()
        self._allow_clear = allow_clear
        self._placeholder = placeholder
        self._on_changed = on_changed
        self._syncing = False
        self._value: date | None = self._parse_iso(initial_iso)

        self._label = Gtk.Label()
        self._label.set_xalign(0.0)
        self._label.get_style_context().add_class("cn-mono")
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        cal_icon = Gtk.Image.new_from_icon_name("x-office-calendar-symbolic", Gtk.IconSize.MENU)
        btn_box.pack_start(cal_icon, False, False, 0)
        btn_box.pack_start(self._label, True, True, 0)
        arrow = Gtk.Label(label="▾")
        arrow.get_style_context().add_class("dim-label")
        btn_box.pack_end(arrow, False, False, 0)
        self.add(btn_box)

        self._popover = Gtk.Popover()
        self._popover.set_relative_to(self)
        pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        pop_box.set_border_width(10)

        self._calendar = Gtk.Calendar()
        self._calendar.set_display_options(
            Gtk.CalendarDisplayOptions.SHOW_HEADING
            | Gtk.CalendarDisplayOptions.SHOW_DAY_NAMES
            | Gtk.CalendarDisplayOptions.SHOW_WEEK_NUMBERS
        )
        self._calendar.connect("day-selected", self._on_cal_selected)
        self._calendar.connect("day-selected-double-click", lambda *_: self._popover.popdown())
        pop_box.pack_start(self._calendar, False, False, 0)

        quick_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for lbl, delta in [("Heute", 0), ("Morgen", 1), ("+7 Tage", 7)]:
            qbtn = Gtk.Button.new_with_label(lbl)
            qbtn.connect("clicked", self._on_quick_pick, delta)
            quick_row.pack_start(qbtn, False, False, 0)
        if allow_clear:
            clr_btn = Gtk.Button.new_with_label("Leeren")
            clr_btn.connect("clicked", self._on_clear_clicked)
            quick_row.pack_end(clr_btn, False, False, 0)
        pop_box.pack_start(quick_row, False, False, 0)
        pop_box.show_all()

        self._popover.add(pop_box)
        self.set_popover(self._popover)
        self._sync_ui()

    @staticmethod
    def _parse_iso(val: str) -> date | None:
        clean = (val or "").strip()[:10]
        if not clean:
            return None
        try:
            return date.fromisoformat(clean)
        except ValueError:
            return None

    def _sync_ui(self) -> None:
        self._syncing = True
        try:
            if self._value is not None:
                wd = GERMAN_WEEKDAYS_SHORT[self._value.isoweekday() - 1]
                self._label.set_text(
                    f"{wd}., {self._value.day:02d}. {GERMAN_MONTHS_SHORT[self._value.month - 1]} {self._value.year}"
                )
                self._calendar.select_month(self._value.month - 1, self._value.year)
                self._calendar.select_day(self._value.day)
            else:
                self._label.set_text(self._placeholder)
                today = date.today()
                self._calendar.select_month(today.month - 1, today.year)
                self._calendar.select_day(today.day)
        finally:
            self._syncing = False

    def _on_cal_selected(self, cal: Gtk.Calendar) -> None:
        if self._syncing:
            return
        y, m, d = cal.get_date()
        self._value = date(y, m + 1, d)
        self._sync_ui()
        if self._on_changed:
            self._on_changed(self.get_iso_date())

    def _on_quick_pick(self, _btn: Gtk.Button, delta_days: int) -> None:
        base = self._value if (delta_days == 7 and self._value is not None) else date.today()
        self.set_iso_date((base + timedelta(days=delta_days)).isoformat(), notify=True)
        self._popover.popdown()

    def _on_clear_clicked(self, _btn: Gtk.Button) -> None:
        self._value = None
        self._sync_ui()
        if self._on_changed:
            self._on_changed("")
        self._popover.popdown()

    def get_iso_date(self) -> str:
        return self._value.isoformat() if self._value is not None else ""

    def set_iso_date(self, iso_str: str, notify: bool = False) -> None:
        self._value = self._parse_iso(iso_str)
        self._sync_ui()
        if notify and self._on_changed:
            self._on_changed(self.get_iso_date())


def _mount_slide_revealer(dialog: Gtk.Dialog, inner_box: Gtk.Widget, duration_ms: int = 500) -> Gtk.Revealer:
    """Wrappt den Dialoginhalt in einen 500ms-Slide-Revealer beim Oeffnen."""
    content = dialog.get_content_area()
    content.set_border_width(0)
    revealer = Gtk.Revealer()
    revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
    revealer.set_transition_duration(duration_ms)
    revealer.set_reveal_child(False)
    revealer.add(inner_box)
    content.pack_start(revealer, True, True, 0)
    GLib.idle_add(lambda: revealer.set_reveal_child(True) or False)
    return revealer


def open_event_editor_dialog(
    parent: Gtk.Window,
    store: dict[str, Any],
    event: dict[str, Any] | None,
    initial_slot: tuple[datetime, datetime] | None,
    on_save: Callable[[dict[str, Any]], None],
    on_delete: Callable[[str], None],
    on_duplicate: Callable[[dict[str, Any]], None],
) -> None:
    sources = store.get("sources", [])
    writable = [
        s for s in sources if not s.get("read_only") and s.get("sync_status") != "offline_readonly"
    ]
    default_cal = (
        event["calendar_id"]
        if event
        else (writable[0]["id"] if writable else (sources[0]["id"] if sources else ""))
    )

    if event:
        s_dt = parse_dt(event["start"])
        e_dt = parse_dt(event["end"])
    elif initial_slot:
        s_dt, e_dt = initial_slot
    else:
        s_dt = datetime.now().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        e_dt = s_dt + timedelta(hours=1)

    dialog = Gtk.Dialog(
        title="Termin bearbeiten" if event else "Neuer Termin",
        transient_for=parent,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.set_default_size(560, 520)

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    body.set_border_width(16)

    warn_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    warn_box.get_style_context().add_class("cn-warn-banner")
    warn_lbl = Gtk.Label()
    warn_lbl.set_xalign(0.0)
    warn_lbl.set_line_wrap(True)
    warn_box.pack_start(warn_lbl, False, False, 0)
    body.pack_start(warn_box, False, False, 0)

    grid = Gtk.Grid(column_spacing=12, row_spacing=10)

    title_entry = Gtk.Entry(placeholder_text="z. B. Architektur-Besprechung")
    title_entry.set_text(event.get("title", "") if event else "")

    cal_combo = Gtk.ComboBoxText()
    for src in sources:
        locked = bool(src.get("read_only")) or src.get("sync_status") == "offline_readonly"
        cal_combo.append(src["id"], f"{src['name']}{' (Nur-Lesen)' if locked else ''}")
    cal_combo.set_active_id(default_cal)

    all_day_check = Gtk.CheckButton.new_with_label("Ganztägiger Termin")
    all_day_check.set_active(bool(event.get("all_day")) if event else False)

    start_date_iso = s_dt.strftime("%Y-%m-%d")
    end_date_iso = e_dt.strftime("%Y-%m-%d")
    if end_date_iso < start_date_iso:
        end_date_iso = start_date_iso

    span_lbl = Gtk.Label()
    span_lbl.set_xalign(0.0)

    start_time_entry = Gtk.Entry(text=s_dt.strftime("%H:%M"))
    start_time_entry.set_width_chars(6)
    start_time_entry.set_placeholder_text("HH:MM")
    end_time_entry = Gtk.Entry(text=e_dt.strftime("%H:%M"))
    end_time_entry.set_width_chars(6)
    end_time_entry.set_placeholder_text("HH:MM")

    start_picker: DatePickerButton
    end_picker: DatePickerButton

    def _on_start_date_changed(new_iso: str) -> None:
        if new_iso and end_picker.get_iso_date() < new_iso:
            end_picker.set_iso_date(new_iso, notify=False)
        refresh_warnings()

    def _on_end_date_changed(new_iso: str) -> None:
        s_iso = start_picker.get_iso_date()
        if new_iso and s_iso and new_iso < s_iso:
            end_picker.set_iso_date(s_iso, notify=False)
        refresh_warnings()

    start_picker = DatePickerButton(initial_iso=start_date_iso, on_changed=_on_start_date_changed)
    end_picker = DatePickerButton(initial_iso=end_date_iso, on_changed=_on_end_date_changed)

    start_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    start_row.pack_start(start_picker, True, True, 0)
    start_row.pack_start(start_time_entry, False, False, 0)

    end_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    end_row.pack_start(end_picker, True, True, 0)
    end_row.pack_start(end_time_entry, False, False, 0)

    rec_combo = Gtk.ComboBoxText()
    for key, lbl in [
        ("none", "Keine Wiederholung"),
        ("daily", "Täglich"),
        ("weekdays", "Werktags (Mo–Fr)"),
        ("weekly", "Wöchentlich"),
        ("monthly", "Monatlich"),
        ("yearly", "Jährlich"),
    ]:
        rec_combo.append(key, lbl)
    rec_combo.set_active_id(event.get("recurrence", "none") if event else "none")

    rem_combo = Gtk.ComboBoxText()
    for key, lbl in [
        ("none", "Keine Erinnerung"),
        ("0", "Zum Startzeitpunkt"),
        ("5", "5 Minuten vorher"),
        ("10", "10 Minuten vorher"),
        ("15", "15 Minuten vorher"),
        ("30", "30 Minuten vorher"),
        ("60", "1 Stunde vorher"),
        ("1440", "1 Tag vorher"),
    ]:
        rem_combo.append(key, lbl)
    rem_val = "none" if (event and event.get("reminder_minutes") is None) else str(
        event.get("reminder_minutes", 15) if event else 15
    )
    rem_combo.set_active_id(rem_val)

    loc_entry = Gtk.Entry(placeholder_text="Ort oder Videolink")
    loc_entry.set_text(event.get("location", "") if event else "")

    desc_view = Gtk.TextView()
    desc_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    desc_view.get_buffer().set_text(event.get("description", "") if event else "")
    desc_scroll = Gtk.ScrolledWindow()
    desc_scroll.set_size_request(-1, 80)
    desc_scroll.set_shadow_type(Gtk.ShadowType.IN)
    desc_scroll.add(desc_view)

    rows = [
        ("Titel:", title_entry),
        ("Kalenderquelle:", cal_combo),
        ("", all_day_check),
        ("Beginn:", start_row),
        ("Ende:", end_row),
        ("", span_lbl),
        ("Wiederholung:", rec_combo),
        ("Erinnerung:", rem_combo),
        ("Ort:", loc_entry),
        ("Notizen:", desc_scroll),
    ]
    for idx, (label_text, widget) in enumerate(rows):
        if label_text:
            lbl = Gtk.Label(label=label_text)
            lbl.set_xalign(0.0)
            grid.attach(lbl, 0, idx, 1, 1)
        widget.set_hexpand(True)
        grid.attach(widget, 1, idx, 1, 1)

    body.pack_start(grid, True, True, 0)

    # Aktionsleiste (Loeschen, Duplizieren, Abbrechen, Speichern)
    action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    action_row.set_margin_top(8)

    del_btn = Gtk.Button.new_with_label("Löschen")
    dup_btn = Gtk.Button.new_with_label("Duplizieren")
    if event:
        action_row.pack_start(del_btn, False, False, 0)
        action_row.pack_start(dup_btn, False, False, 0)

    cancel_btn = Gtk.Button.new_with_label("Abbrechen")
    save_btn = Gtk.Button.new_with_label("Speichern")
    save_btn.get_style_context().add_class("cn-primary-btn")
    action_row.pack_end(save_btn, False, False, 0)
    action_row.pack_end(cancel_btn, False, False, 0)
    body.pack_start(action_row, False, False, 0)

    _mount_slide_revealer(dialog, body, duration_ms=500)

    source_map = {s["id"]: s for s in sources}

    def refresh_warnings(*_args: Any) -> None:
        cal_id = cal_combo.get_active_id() or default_cal
        src = source_map.get(cal_id, {})
        locked = bool(src.get("read_only")) or src.get("sync_status") == "offline_readonly"
        is_all_day = all_day_check.get_active()
        start_time_entry.set_visible(not is_all_day)
        end_time_entry.set_visible(not is_all_day)
        start_picker.set_sensitive(not locked)
        end_picker.set_sensitive(not locked)
        start_time_entry.set_sensitive(not locked)
        end_time_entry.set_sensitive(not locked)

        s_iso = start_picker.get_iso_date() or start_date_iso
        e_iso = end_picker.get_iso_date() or s_iso
        try:
            d_span = (date.fromisoformat(e_iso) - date.fromisoformat(s_iso)).days + 1
        except ValueError:
            d_span = 1
        if d_span > 1:
            span_lbl.set_markup(
                f"<span foreground='#1E8E5A'><small><b>Mehrtägiger Termin · {d_span} Tage</b></small></span>"
            )
            span_lbl.show()
        else:
            span_lbl.hide()

        messages: list[str] = []
        time_valid = True
        if locked:
            if src.get("sync_status") == "offline_readonly":
                messages.append(
                    f"Offline-Nur-Lesen-Cache ({src.get('name')}): Zwischengespeicherte Termine sind lesbar, Änderungen gesperrt."
                )
            else:
                messages.append(f"Schreibgeschützter Kalender ({src.get('name')}).")

        if e_iso < s_iso:
            time_valid = False
            messages.append("Das Enddatum darf nicht vor dem Startdatum liegen.")
        elif not is_all_day:
            try:
                cur_s = parse_dt(f"{s_iso}T{start_time_entry.get_text().strip()}")
                cur_e = parse_dt(f"{e_iso}T{end_time_entry.get_text().strip()}")
                if cur_e <= cur_s:
                    time_valid = False
                    messages.append("Das Ende muss nach dem Beginn liegen.")
                else:
                    confs = find_conflicts(store, cur_s, cur_e, exclude_event_id=event["id"] if event else None)
                    if confs:
                        summary = " · ".join(
                            f"{c[2]['title']} ({c[0].strftime('%H:%M')}–{c[1].strftime('%H:%M')})"
                            for c in confs[:2]
                        )
                        messages.append(f"Zeitliche Überschneidung: {summary}")
            except ValueError:
                pass

        save_btn.set_sensitive(not locked and time_valid)
        del_btn.set_sensitive(not locked)
        dup_btn.set_sensitive(not locked)

        if messages:
            warn_lbl.set_text("\n".join(messages))
            warn_box.show_all()
        else:
            warn_box.hide()

    cal_combo.connect("changed", refresh_warnings)
    all_day_check.connect("toggled", refresh_warnings)
    start_time_entry.connect("changed", refresh_warnings)
    end_time_entry.connect("changed", refresh_warnings)

    cancel_btn.connect("clicked", lambda *_: dialog.response(Gtk.ResponseType.CANCEL))
    save_btn.connect("clicked", lambda *_: dialog.response(Gtk.ResponseType.OK))
    del_btn.connect("clicked", lambda *_: dialog.response(101))
    dup_btn.connect("clicked", lambda *_: dialog.response(102))

    dialog.show_all()
    refresh_warnings()

    resp = dialog.run()
    if resp == Gtk.ResponseType.OK:
        title = title_entry.get_text().strip()
        if title:
            s_day_str = start_picker.get_iso_date() or start_date_iso
            e_day_str = end_picker.get_iso_date() or s_day_str
            if e_day_str < s_day_str:
                e_day_str = s_day_str
            is_all_day = all_day_check.get_active()
            start_str = (
                f"{s_day_str}T00:00"
                if is_all_day
                else f"{s_day_str}T{start_time_entry.get_text().strip() or '10:00'}"
            )
            end_str = (
                f"{e_day_str}T23:59"
                if is_all_day
                else f"{e_day_str}T{end_time_entry.get_text().strip() or '11:00'}"
            )
            buf = desc_view.get_buffer()
            desc_text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True).strip()
            rem_id = rem_combo.get_active_id()
            payload = {
                "id": event["id"] if event else f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": cal_combo.get_active_id() or default_cal,
                "title": title,
                "location": loc_entry.get_text().strip(),
                "description": desc_text,
                "start": start_str,
                "end": end_str,
                "all_day": is_all_day,
                "reminder_minutes": None if rem_id == "none" else int(rem_id or "15"),
                "recurrence": rec_combo.get_active_id() or "none",
            }
            on_save(payload)
    elif resp == 101 and event:
        on_delete(event["id"])
    elif resp == 102 and event:
        on_duplicate(event)

    dialog.destroy()


def open_quick_add_dialog(
    parent: Gtk.Window,
    store: dict[str, Any],
    base_day: date,
    on_create: Callable[[dict[str, Any]], None],
) -> None:
    writable = [
        s
        for s in store.get("sources", [])
        if not s.get("read_only") and s.get("sync_status") != "offline_readonly"
    ]
    if not writable:
        return

    dialog = Gtk.Dialog(
        title="Schnelleingabe (Strg+K)",
        transient_for=parent,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.set_default_size(500, 210)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    body.set_border_width(16)

    entry = Gtk.Entry(placeholder_text='z. B. "Team-Sync morgen 10:00 1h @Büro" oder "Zahnarzt 24.12. 14:30"')
    body.pack_start(entry, False, False, 0)

    preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    preview_box.get_style_context().add_class("cn-panel")
    preview_lbl = Gtk.Label(
        label="Tippen Sie Titel, Datum (heute, morgen, 24.12.), Uhrzeit (14:30), Dauer (45m, 1.5h) und optional @Ort."
    )
    preview_lbl.set_xalign(0.0)
    preview_lbl.set_line_wrap(True)
    preview_box.pack_start(preview_lbl, False, False, 0)
    body.pack_start(preview_box, True, True, 0)

    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    cal_combo = Gtk.ComboBoxText()
    for src in writable:
        cal_combo.append(src["id"], src["name"])
    cal_combo.set_active(0)
    footer.pack_start(cal_combo, False, False, 0)

    create_btn = Gtk.Button.new_with_label("Termin anlegen")
    create_btn.get_style_context().add_class("cn-primary-btn")
    create_btn.set_sensitive(False)
    cancel_btn = Gtk.Button.new_with_label("Abbrechen")
    footer.pack_end(create_btn, False, False, 0)
    footer.pack_end(cancel_btn, False, False, 0)
    body.pack_start(footer, False, False, 0)

    _mount_slide_revealer(dialog, body, duration_ms=500)

    parsed_holder: dict[str, Any] = {"data": None}

    def on_changed(*_args: Any) -> None:
        parsed = parse_german_quick_add(entry.get_text(), base_day)
        parsed_holder["data"] = parsed
        if parsed:
            time_str = (
                "Ganztägig"
                if parsed["all_day"]
                else f"{parsed['start'].strftime('%H:%M')} – {parsed['end'].strftime('%H:%M')}"
            )
            loc = f" · {parsed['location']}" if parsed["location"] else ""
            preview_lbl.set_markup(
                f"<b>{GLib.markup_escape_text(parsed['title'])}</b>\n"
                f"{format_german_date(parsed['start'].date())} · <tt>{time_str}</tt>{GLib.markup_escape_text(loc)}"
            )
            create_btn.set_sensitive(True)
        else:
            preview_lbl.set_text(
                "Tippen Sie Titel, Datum (heute, morgen, 24.12.), Uhrzeit (14:30), Dauer (45m, 1.5h) und optional @Ort."
            )
            create_btn.set_sensitive(False)

    entry.connect("changed", on_changed)
    entry.connect("activate", lambda *_: dialog.response(Gtk.ResponseType.OK) if parsed_holder["data"] else None)
    cancel_btn.connect("clicked", lambda *_: dialog.response(Gtk.ResponseType.CANCEL))
    create_btn.connect("clicked", lambda *_: dialog.response(Gtk.ResponseType.OK))

    dialog.show_all()
    if dialog.run() == Gtk.ResponseType.OK and parsed_holder["data"]:
        p = parsed_holder["data"]
        on_create(
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": cal_combo.get_active_id() or writable[0]["id"],
                "title": p["title"],
                "location": p["location"],
                "description": "",
                "start": p["start"].strftime("%Y-%m-%dT%H:%M"),
                "end": p["end"].strftime("%Y-%m-%dT%H:%M"),
                "all_day": p["all_day"],
                "reminder_minutes": 15,
                "recurrence": "none",
            }
        )
    dialog.destroy()


def open_settings_dialog(
    parent: Gtk.Window,
    get_store: Callable[[], dict[str, Any]],
    on_settings_changed: Callable[[], None],
    on_theme_changed: Callable[[], None],
    on_sync_calendars: Callable[[], None],
    on_reset_demo: Callable[[], None],
) -> None:
    """Einstellungsfenster mit Reitern fuer Module, Theme & Darstellung sowie Kalenderauswahl."""
    dialog = Gtk.Dialog(
        title="Einstellungen",
        transient_for=parent,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.set_default_size(680, 540)
    dialog.add_button("Schließen", Gtk.ResponseType.CLOSE)

    content = dialog.get_content_area()
    content.set_border_width(12)
    content.set_spacing(10)

    notebook = Gtk.Notebook()
    content.pack_start(notebook, True, True, 0)

    updating = {"flag": False}

    # ------------------------------------------------------------------
    # REITER 1: MODULE (Aufgaben, Wecker & Timer, Weltzeit)
    # ------------------------------------------------------------------
    mod_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    mod_page.set_border_width(16)

    m_hdr = Gtk.Label()
    m_hdr.set_markup("<b>Zuschaltbare Module</b>")
    m_hdr.set_xalign(0.0)
    m_sub = Gtk.Label(
        label="Alle Module sind standardmäßig aktiv. Deaktivierte Module werden aus der Seitenleiste ausgeblendet; bestehende Einträge bleiben erhalten."
    )
    m_sub.set_xalign(0.0)
    m_sub.set_line_wrap(True)
    m_sub.get_style_context().add_class("dim-label")
    mod_page.pack_start(m_hdr, False, False, 0)
    mod_page.pack_start(m_sub, False, False, 0)

    mod_list = Gtk.ListBox()
    mod_list.set_selection_mode(Gtk.SelectionMode.NONE)
    mod_switches: dict[str, Gtk.Switch] = {}

    module_defs = [
        (
            "tasks",
            "Aufgaben & Zeitblockung",
            "Aufgabenliste mit Prioritäten, Filtern und Ein-Klick-Zeitblockung im Kalender.",
        ),
        (
            "clocks",
            "Wecker & Fokus-Timer",
            "Wiederkehrende Desktop-Wecker (Mo–So) sowie Hintergrund-Pomodoro-Timer.",
        ),
        (
            "worldclock",
            "Weltzeit",
            "Internationale Zeitzonen mit interaktivem Zeitversatz-Regler für Meetings.",
        ),
    ]

    def on_module_switched(sw: Gtk.Switch, _pspec: Any, mod_key: str) -> None:
        if updating["flag"]:
            return
        store = get_store()
        store["settings"].setdefault("modules", {})[mod_key] = sw.get_active()
        on_settings_changed()

    cur_modules = get_store()["settings"].get("modules", {})
    for mod_key, title, desc in module_defs:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.set_border_width(10)
        txt_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t_l = Gtk.Label()
        t_l.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>")
        t_l.set_xalign(0.0)
        d_l = Gtk.Label(label=desc)
        d_l.set_xalign(0.0)
        d_l.set_line_wrap(True)
        d_l.get_style_context().add_class("dim-label")
        txt_box.pack_start(t_l, False, False, 0)
        txt_box.pack_start(d_l, False, False, 0)
        row.pack_start(txt_box, True, True, 0)

        sw = Gtk.Switch()
        sw.set_valign(Gtk.Align.CENTER)
        sw.set_active(bool(cur_modules.get(mod_key, True)))
        sw.connect("notify::active", on_module_switched, mod_key)
        mod_switches[mod_key] = sw
        row.pack_end(sw, False, False, 0)
        mod_list.add(row)

    mod_page.pack_start(mod_list, False, False, 0)
    notebook.append_page(mod_page, Gtk.Label(label="Module"))

    # ------------------------------------------------------------------
    # REITER 2: THEME & DARSTELLUNG
    # ------------------------------------------------------------------
    theme_scrolled = Gtk.ScrolledWindow()
    theme_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    theme_scrolled.set_overlay_scrolling(False)
    theme_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    theme_page.set_border_width(16)

    th_hdr = Gtk.Label()
    th_hdr.set_markup("<b>Farbschema / Theme</b>")
    th_hdr.set_xalign(0.0)
    theme_page.pack_start(th_hdr, False, False, 0)

    theme_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    theme_row.pack_start(Gtk.Label(label="Bevorzugtes Theme:"), False, False, 0)
    theme_combo = Gtk.ComboBoxText()
    theme_combo.append("system", "GTK3 / System")
    theme_combo.append("light", "Hell")
    theme_combo.append("dark", "Dunkel")
    theme_combo.set_active_id(get_store()["settings"].get("theme", "system"))
    theme_row.pack_start(theme_combo, False, False, 0)
    theme_page.pack_start(theme_row, False, False, 0)

    gtk3_prio_check = Gtk.CheckButton.new_with_label(
        "GTK3-Systemtheme vor Desktop-Portalen priorisieren"
    )
    gtk3_prio_check.set_active(bool(get_store()["settings"].get("prefer_gtk3_theme", True)))
    theme_page.pack_start(gtk3_prio_check, False, False, 0)

    theme_page.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 4)

    sb_hdr = Gtk.Label()
    sb_hdr.set_markup("<b>Linke Seitenleiste</b>")
    sb_hdr.set_xalign(0.0)
    theme_page.pack_start(sb_hdr, False, False, 0)

    cal_count_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    cal_count_row.pack_start(Gtk.Label(label="Mini-Kalender:"), False, False, 0)
    cal_count_combo = Gtk.ComboBoxText()
    cal_count_combo.append("1", "1 Kalender (nur aktueller Monat)")
    cal_count_combo.append("3", "3 Kalender (Vor-, aktueller & Folgemonat)")
    cur_cal_cnt = 1 if int(get_store()["settings"].get("sidebar_calendar_count", 3)) == 1 else 3
    cal_count_combo.set_active_id(str(cur_cal_cnt))
    cal_count_row.pack_start(cal_count_combo, False, False, 0)
    theme_page.pack_start(cal_count_row, False, False, 0)

    width_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    width_row.pack_start(Gtk.Label(label="Spaltenbreite:"), False, False, 0)
    cur_sb_width = max(220, min(420, int(get_store()["settings"].get("sidebar_width", 272))))
    sidebar_width_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 220, 420, 8)
    sidebar_width_scale.set_draw_value(False)
    sidebar_width_scale.set_value(cur_sb_width)
    sidebar_width_scale.set_hexpand(True)
    width_val_lbl = Gtk.Label(label=f"{cur_sb_width} px")
    width_val_lbl.get_style_context().add_class("cn-mono")
    width_val_lbl.set_width_chars(7)
    width_reset_btn = Gtk.Button.new_with_label("Standard")
    width_row.pack_start(sidebar_width_scale, True, True, 0)
    width_row.pack_start(width_val_lbl, False, False, 0)
    width_row.pack_end(width_reset_btn, False, False, 0)
    theme_page.pack_start(width_row, False, False, 0)

    theme_page.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 4)

    wh_hdr = Gtk.Label()
    wh_hdr.set_markup("<b>Kernarbeitszeit (Tages- &amp; Wochenansicht)</b>")
    wh_hdr.set_xalign(0.0)
    theme_page.pack_start(wh_hdr, False, False, 0)

    work_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    work_row.pack_start(Gtk.Label(label="Arbeitszeiten:"), False, False, 0)
    ws_spin = Gtk.SpinButton.new_with_range(5, 12, 1)
    we_spin = Gtk.SpinButton.new_with_range(14, 22, 1)
    ws_spin.set_value(int(get_store()["settings"].get("workday_start_hour", 8)))
    we_spin.set_value(int(get_store()["settings"].get("workday_end_hour", 18)))
    work_row.pack_start(ws_spin, False, False, 0)
    work_row.pack_start(Gtk.Label(label="bis"), False, False, 0)
    work_row.pack_start(we_spin, False, False, 0)
    work_row.pack_start(Gtk.Label(label="Uhr"), False, False, 0)
    theme_page.pack_start(work_row, False, False, 0)

    collapse_off_check = Gtk.CheckButton.new_with_label(
        "Zeiten außerhalb der Kernzeiten in Tages- und Wochenansicht einklappen"
    )
    collapse_off_check.set_active(bool(get_store()["settings"].get("collapse_off_hours", False)))
    theme_page.pack_start(collapse_off_check, False, False, 0)

    theme_page.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 4)

    desc_hdr = Gtk.Label()
    desc_hdr.set_markup("<b>Terminbeschreibungen anzeigen</b>")
    desc_hdr.set_xalign(0.0)
    theme_page.pack_start(desc_hdr, False, False, 0)

    desc_sub = Gtk.Label(
        label="Für jede Ansicht einzeln festlegen, ob Terminbeschreibungen direkt eingeblendet werden."
    )
    desc_sub.set_xalign(0.0)
    desc_sub.set_line_wrap(True)
    desc_sub.get_style_context().add_class("dim-label")
    theme_page.pack_start(desc_sub, False, False, 0)

    desc_list = Gtk.ListBox()
    desc_list.set_selection_mode(Gtk.SelectionMode.NONE)
    desc_switches: dict[str, Gtk.Switch] = {}
    desc_defs = [
        (
            "show_description_day",
            True,
            "Tagesansicht",
            "Beschreibung direkt in den Terminblöcken der Tagesansicht anzeigen",
        ),
        (
            "show_description_week",
            False,
            "Wochenansicht",
            "Beschreibung in den Terminblöcken der Wochenansicht anzeigen",
        ),
        (
            "show_description_agenda",
            True,
            "Agendaansicht",
            "Beschreibung unterhalb der Termindetails in der Agenda anzeigen",
        ),
    ]

    def on_desc_switched(sw: Gtk.Switch, _pspec: Any, setting_key: str) -> None:
        if updating["flag"]:
            return
        get_store()["settings"][setting_key] = sw.get_active()
        on_settings_changed()

    cur_settings = get_store()["settings"]
    for s_key, default_val, title, sub_txt in desc_defs:
        d_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        d_row.set_border_width(8)
        d_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        dt_l = Gtk.Label()
        dt_l.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>")
        dt_l.set_xalign(0.0)
        ds_l = Gtk.Label(label=sub_txt)
        ds_l.set_xalign(0.0)
        ds_l.set_line_wrap(True)
        ds_l.get_style_context().add_class("dim-label")
        d_txt.pack_start(dt_l, False, False, 0)
        d_txt.pack_start(ds_l, False, False, 0)
        d_row.pack_start(d_txt, True, True, 0)

        d_sw = Gtk.Switch()
        d_sw.set_valign(Gtk.Align.CENTER)
        d_sw.set_active(bool(cur_settings.get(s_key, default_val)))
        d_sw.connect("notify::active", on_desc_switched, s_key)
        desc_switches[s_key] = d_sw
        d_row.pack_end(d_sw, False, False, 0)
        desc_list.add(d_row)

    theme_page.pack_start(desc_list, False, False, 0)

    def on_theme_combo_changed(_combo: Gtk.ComboBoxText) -> None:
        if updating["flag"]:
            return
        get_store()["settings"]["theme"] = theme_combo.get_active_id() or "system"
        on_theme_changed()

    def on_gtk3_prio_toggled(cb: Gtk.CheckButton) -> None:
        if updating["flag"]:
            return
        get_store()["settings"]["prefer_gtk3_theme"] = cb.get_active()
        on_theme_changed()

    def on_cal_count_changed(_combo: Gtk.ComboBoxText) -> None:
        if updating["flag"]:
            return
        val = 1 if cal_count_combo.get_active_id() == "1" else 3
        get_store()["settings"]["sidebar_calendar_count"] = val
        on_settings_changed()

    def on_sidebar_width_changed(_scale: Gtk.Scale) -> None:
        w = max(220, min(420, int(round(sidebar_width_scale.get_value()))))
        width_val_lbl.set_text(f"{w} px")
        if updating["flag"]:
            return
        get_store()["settings"]["sidebar_width"] = w
        on_settings_changed()

    def on_sidebar_width_reset(*_args: Any) -> None:
        sidebar_width_scale.set_value(272)

    def on_workhours_changed(*_args: Any) -> None:
        if updating["flag"]:
            return
        settings = get_store()["settings"]
        settings["workday_start_hour"] = int(ws_spin.get_value())
        settings["workday_end_hour"] = int(we_spin.get_value())
        on_settings_changed()

    def on_collapse_off_toggled(cb: Gtk.CheckButton) -> None:
        if updating["flag"]:
            return
        get_store()["settings"]["collapse_off_hours"] = cb.get_active()
        on_settings_changed()

    theme_combo.connect("changed", on_theme_combo_changed)
    gtk3_prio_check.connect("toggled", on_gtk3_prio_toggled)
    cal_count_combo.connect("changed", on_cal_count_changed)
    sidebar_width_scale.connect("value-changed", on_sidebar_width_changed)
    width_reset_btn.connect("clicked", on_sidebar_width_reset)
    ws_spin.connect("value-changed", on_workhours_changed)
    we_spin.connect("value-changed", on_workhours_changed)
    collapse_off_check.connect("toggled", on_collapse_off_toggled)

    theme_scrolled.add(theme_page)
    notebook.append_page(theme_scrolled, Gtk.Label(label="Theme & Darstellung"))

    # ------------------------------------------------------------------
    # REITER 3: KALENDERAUSWAHL, QUELLEN & ICS
    # ------------------------------------------------------------------
    cal_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    cal_page.set_border_width(14)

    cal_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    cal_hdr = Gtk.Label()
    cal_hdr.set_markup("<b>Aktive Kalender auswählen &amp; verwalten</b>")
    cal_hdr.set_xalign(0.0)
    cal_top.pack_start(cal_hdr, True, True, 0)

    sync_btn = Gtk.Button.new_with_label("Synchronisieren")
    cal_top.pack_end(sync_btn, False, False, 0)
    cal_page.pack_start(cal_top, False, False, 0)

    src_scrolled = Gtk.ScrolledWindow()
    src_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    src_scrolled.set_min_content_height(180)
    sources_list = Gtk.ListBox()
    sources_list.set_selection_mode(Gtk.SelectionMode.NONE)
    src_scrolled.add(sources_list)
    cal_page.pack_start(src_scrolled, True, True, 0)

    # Neue Kalenderquelle anlegen
    add_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    add_panel.get_style_context().add_class("cn-panel")
    ah = Gtk.Label()
    ah.set_markup("<small><b>Neue Kalenderquelle hinzufügen</b></small>")
    ah.set_xalign(0.0)
    add_panel.pack_start(ah, False, False, 0)

    add_row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    src_name_entry = Gtk.Entry(placeholder_text="Kalendername (z. B. Verein, Nextcloud)")
    src_provider = Gtk.ComboBoxText()
    src_provider.append("local", "Lokal (Offline)")
    src_provider.append("caldav", "CalDAV / Nextcloud")
    src_provider.append("google", "Google Kalender")
    src_provider.append("webcal", "WebCal-Abo (Nur-Lesen)")
    src_provider.set_active_id("local")
    add_row1.pack_start(src_name_entry, True, True, 0)
    add_row1.pack_start(src_provider, False, False, 0)
    add_panel.pack_start(add_row1, False, False, 0)

    add_row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    src_color = Gtk.ComboBoxText()
    for cname, chex in CALENDAR_PALETTE:
        src_color.append(chex, f"{cname} ({chex})")
    src_color.set_active(0)
    src_url_entry = Gtk.Entry(placeholder_text="Optionale Server- / Feed-URL")
    add_src_btn = Gtk.Button.new_with_label("+ Anlegen")
    add_src_btn.get_style_context().add_class("cn-primary-btn")
    add_row2.pack_start(src_color, False, False, 0)
    add_row2.pack_start(src_url_entry, True, True, 0)
    add_row2.pack_end(add_src_btn, False, False, 0)
    add_panel.pack_start(add_row2, False, False, 0)
    cal_page.pack_start(add_panel, False, False, 0)

    # ICS Export / Import + Testtermine + Beispieldaten zuruecksetzen
    bottom_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    exp_btn = Gtk.Button.new_with_label("Als .ics exportieren")
    imp_btn = Gtk.Button.new_with_label(".ics importieren")
    gen_test_btn = Gtk.Button.new_with_label("+ 12 Testtermine")
    reset_btn = Gtk.Button.new_with_label("Beispieldaten zurücksetzen")
    bottom_actions.pack_start(exp_btn, False, False, 0)
    bottom_actions.pack_start(imp_btn, False, False, 0)
    bottom_actions.pack_end(reset_btn, False, False, 0)
    bottom_actions.pack_end(gen_test_btn, False, False, 0)
    cal_page.pack_start(bottom_actions, False, False, 0)

    def refresh_dialog_controls() -> None:
        updating["flag"] = True
        try:
            store = get_store()
            mods = store["settings"].get("modules", {})
            for mk, sw in mod_switches.items():
                sw.set_active(bool(mods.get(mk, True)))
            theme_combo.set_active_id(store["settings"].get("theme", "system"))
            gtk3_prio_check.set_active(bool(store["settings"].get("prefer_gtk3_theme", True)))
            cnt = 1 if int(store["settings"].get("sidebar_calendar_count", 3)) == 1 else 3
            cal_count_combo.set_active_id(str(cnt))
            sb_w = max(220, min(420, int(store["settings"].get("sidebar_width", 272))))
            sidebar_width_scale.set_value(sb_w)
            width_val_lbl.set_text(f"{sb_w} px")
            ws_spin.set_value(int(store["settings"].get("workday_start_hour", 8)))
            we_spin.set_value(int(store["settings"].get("workday_end_hour", 18)))
            collapse_off_check.set_active(bool(store["settings"].get("collapse_off_hours", False)))
            for s_key, default_val, _title, _sub in desc_defs:
                desc_switches[s_key].set_active(bool(store["settings"].get(s_key, default_val)))

            for child in sources_list.get_children():
                sources_list.remove(child)

            events = store.get("events", [])
            sources = store.get("sources", [])
            for src in sources:
                count = sum(1 for e in events if e.get("calendar_id") == src["id"])
                status = src.get("sync_status", "local")
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                row.set_border_width(8)

                vis_cb = Gtk.CheckButton()
                vis_cb.set_active(bool(src.get("visible", True)))
                vis_cb.connect("toggled", on_toggle_visible, src["id"])
                row.pack_start(vis_cb, False, False, 0)

                info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                n_lbl = Gtk.Label()
                n_lbl.set_markup(
                    f"<span foreground='{src.get('color', '#1E8E5A')}'>●</span> <b>{GLib.markup_escape_text(src['name'])}</b>"
                )
                n_lbl.set_xalign(0.0)
                status_txt = (
                    "<span foreground='#D97706'>Offline · Nur-Lesen-Cache</span>"
                    if status == "offline_readonly"
                    else ("Lokal" if status == "local" else "<span foreground='#1E8E5A'>Verbunden</span>")
                )
                m_lbl = Gtk.Label()
                m_lbl.set_markup(
                    f"<small>{src.get('provider', 'local')} · <tt>{count} Termine</tt> · {status_txt}</small>"
                )
                m_lbl.set_xalign(0.0)
                info.pack_start(n_lbl, False, False, 0)
                info.pack_start(m_lbl, False, False, 0)
                row.pack_start(info, True, True, 0)

                if src.get("provider") != "local":
                    off_btn = Gtk.Button.new_with_label(
                        "Verbinden" if status == "offline_readonly" else "Offline-Cache"
                    )
                    off_btn.connect("clicked", on_toggle_offline, src["id"])
                    row.pack_start(off_btn, False, False, 0)

                if len(sources) > 1:
                    del_btn = Gtk.Button.new_with_label("Entfernen")
                    del_btn.connect("clicked", on_delete_source, src["id"])
                    row.pack_end(del_btn, False, False, 0)

                sources_list.add(row)
            sources_list.show_all()
        finally:
            updating["flag"] = False

    def on_toggle_visible(cb: Gtk.CheckButton, source_id: str) -> None:
        if updating["flag"]:
            return
        for src in get_store()["sources"]:
            if src["id"] == source_id:
                src["visible"] = cb.get_active()
        on_settings_changed()

    def on_toggle_offline(_btn: Gtk.Button, source_id: str) -> None:
        for src in get_store()["sources"]:
            if src["id"] == source_id:
                src["sync_status"] = (
                    "synced" if src.get("sync_status") == "offline_readonly" else "offline_readonly"
                )
        on_settings_changed()
        refresh_dialog_controls()

    def on_delete_source(_btn: Gtk.Button, source_id: str) -> None:
        store = get_store()
        store["sources"] = [s for s in store["sources"] if s["id"] != source_id]
        store["events"] = [e for e in store["events"] if e.get("calendar_id") != source_id]
        on_settings_changed()
        refresh_dialog_controls()

    def on_add_source(*_args: Any) -> None:
        name = src_name_entry.get_text().strip()
        if not name:
            return
        prov = src_provider.get_active_id() or "local"
        get_store()["sources"].append(
            {
                "id": f"cal_{uuid.uuid4().hex[:8]}",
                "name": name,
                "provider": prov,
                "color": src_color.get_active_id() or "#1E8E5A",
                "visible": True,
                "read_only": prov == "webcal",
                "sync_status": "local" if prov == "local" else "synced",
                "remote_url": src_url_entry.get_text().strip(),
            }
        )
        src_name_entry.set_text("")
        src_url_entry.set_text("")
        on_settings_changed()
        refresh_dialog_controls()

    def on_export_ics(*_args: Any) -> None:
        fc = Gtk.FileChooserDialog(
            title="Kalender als .ics exportieren",
            parent=dialog,
            action=Gtk.FileChooserAction.SAVE,
        )
        fc.add_buttons("Abbrechen", Gtk.ResponseType.CANCEL, "Speichern", Gtk.ResponseType.OK)
        fc.set_current_name("clockenstein-ng.ics")
        if fc.run() == Gtk.ResponseType.OK:
            filename = fc.get_filename()
            if filename:
                with open(filename, "w", encoding="utf-8") as fh:
                    fh.write(export_ics(get_store()["events"]))
        fc.destroy()

    def on_import_ics(*_args: Any) -> None:
        fc = Gtk.FileChooserDialog(
            title=".ics-Datei importieren",
            parent=dialog,
            action=Gtk.FileChooserAction.OPEN,
        )
        fc.add_buttons("Abbrechen", Gtk.ResponseType.CANCEL, "Öffnen", Gtk.ResponseType.OK)
        if fc.run() == Gtk.ResponseType.OK:
            filename = fc.get_filename()
            if filename:
                store = get_store()
                target = next(
                    (s["id"] for s in store["sources"] if not s.get("read_only")),
                    store["sources"][0]["id"],
                )
                with open(filename, "r", encoding="utf-8", errors="ignore") as fh:
                    imported = import_ics(fh.read(), target)
                store["events"].extend(imported)
                on_settings_changed()
                refresh_dialog_controls()
        fc.destroy()

    def on_sync_clicked(*_args: Any) -> None:
        on_sync_calendars()
        refresh_dialog_controls()

    def on_generate_test_events(*_args: Any) -> None:
        store = get_store()
        extra = generate_random_test_events(store.get("sources", []), count=12)
        store["events"].extend(extra)
        on_settings_changed()
        refresh_dialog_controls()

    def on_reset_clicked(*_args: Any) -> None:
        on_reset_demo()
        refresh_dialog_controls()

    sync_btn.connect("clicked", on_sync_clicked)
    add_src_btn.connect("clicked", on_add_source)
    exp_btn.connect("clicked", on_export_ics)
    imp_btn.connect("clicked", on_import_ics)
    gen_test_btn.connect("clicked", on_generate_test_events)
    reset_btn.connect("clicked", on_reset_clicked)

    notebook.append_page(cal_page, Gtk.Label(label="Kalenderauswahl"))

    refresh_dialog_controls()
    dialog.show_all()
    dialog.run()
    dialog.destroy()


def open_task_editor_dialog(
    parent: Gtk.Window | None,
    store: dict[str, Any],
    task: dict[str, Any],
    on_save: Callable[[dict[str, Any]], None],
) -> None:
    dialog = Gtk.Dialog(
        title="Aufgabe bearbeiten",
        transient_for=parent if isinstance(parent, Gtk.Window) else None,
        flags=Gtk.DialogFlags.MODAL,
    )
    dialog.set_default_size(480, 410)

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    body.set_border_width(18)

    grid = Gtk.Grid(column_spacing=12, row_spacing=10)

    def add_row(row_idx: int, label_text: str, widget: Gtk.Widget) -> None:
        lbl = Gtk.Label(label=label_text)
        lbl.set_xalign(0.0)
        grid.attach(lbl, 0, row_idx, 1, 1)
        widget.set_hexpand(True)
        grid.attach(widget, 1, row_idx, 1, 1)

    title_entry = Gtk.Entry(text=str(task.get("title", "")))
    title_entry.set_placeholder_text("Aufgabentitel…")
    title_entry.set_activates_default(True)
    add_row(0, "Titel", title_entry)

    prio_combo = Gtk.ComboBoxText()
    prio_combo.append("high", "Hoch")
    prio_combo.append("medium", "Mittel")
    prio_combo.append("low", "Niedrig")
    prio_combo.set_active_id(str(task.get("priority", "medium")))
    if prio_combo.get_active_id() is None:
        prio_combo.set_active_id("medium")
    add_row(1, "Priorität", prio_combo)

    dur_combo = Gtk.ComboBoxText()
    current_dur = int(task.get("duration_minutes", 45))
    dur_options = [15, 30, 45, 60, 90, 120]
    if current_dur not in dur_options:
        dur_options.append(current_dur)
        dur_options.sort()
    for mins in dur_options:
        dur_combo.append(str(mins), f"{mins} Min. Zeitblock")
    dur_combo.set_active_id(str(current_dur))
    add_row(2, "Dauer", dur_combo)

    due_picker = DatePickerButton(
        initial_iso=str(task.get("due_date") or ""),
        allow_clear=True,
        placeholder="Kein Fälligkeitsdatum",
    )
    add_row(3, "Fällig am", due_picker)

    cal_combo = Gtk.ComboBoxText()
    sources = store.get("sources", [])
    writable = [
        s for s in sources if not s.get("read_only") and s.get("sync_status") != "offline_readonly"
    ]
    current_cal_id = str(task.get("calendar_id") or "")
    added_ids: set[str] = set()
    for src in writable:
        cal_combo.append(src["id"], src["name"])
        added_ids.add(src["id"])
    if current_cal_id and current_cal_id not in added_ids:
        current_src = next((s for s in sources if s["id"] == current_cal_id), None)
        if current_src:
            cal_combo.append(current_src["id"], current_src["name"])
            added_ids.add(current_src["id"])
    if not added_ids and sources:
        cal_combo.append(sources[0]["id"], sources[0]["name"])
    if current_cal_id:
        cal_combo.set_active_id(current_cal_id)
    if cal_combo.get_active_id() is None:
        cal_combo.set_active(0)
    add_row(4, "Kalender", cal_combo)

    completed_cb = Gtk.CheckButton.new_with_label("Aufgabe erledigt")
    completed_cb.set_active(bool(task.get("completed")))
    add_row(5, "Status", completed_cb)

    notes_view = Gtk.TextView()
    notes_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    notes_buf = notes_view.get_buffer()
    notes_buf.set_text(str(task.get("notes") or ""))
    notes_scroll = Gtk.ScrolledWindow()
    notes_scroll.set_min_content_height(96)
    notes_scroll.set_shadow_type(Gtk.ShadowType.IN)
    notes_scroll.set_vexpand(True)
    notes_scroll.add(notes_view)
    add_row(6, "Notizen", notes_scroll)

    body.pack_start(grid, True, True, 0)

    action_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    cancel_btn = Gtk.Button.new_with_label("Abbrechen")
    cancel_btn.connect("clicked", lambda *_: dialog.response(Gtk.ResponseType.CANCEL))
    save_btn = Gtk.Button.new_with_label("Speichern")
    save_btn.get_style_context().add_class("cn-primary-btn")
    save_btn.set_can_default(True)
    save_btn.connect("clicked", lambda *_: dialog.response(Gtk.ResponseType.OK))

    def _sync_save_sensitivity(*_args: Any) -> None:
        save_btn.set_sensitive(bool(title_entry.get_text().strip()))

    title_entry.connect("changed", _sync_save_sensitivity)
    _sync_save_sensitivity()

    action_bar.pack_end(save_btn, False, False, 0)
    action_bar.pack_end(cancel_btn, False, False, 0)
    body.pack_end(action_bar, False, False, 0)

    _mount_slide_revealer(dialog, body, duration_ms=500)

    dialog.set_default(save_btn)
    dialog.show_all()

    if dialog.run() == Gtk.ResponseType.OK:
        new_title = title_entry.get_text().strip()
        if new_title:
            start_it, end_it = notes_buf.get_bounds()
            new_notes = notes_buf.get_text(start_it, end_it, True).strip()
            on_save(
                {
                    "title": new_title,
                    "notes": new_notes,
                    "priority": prio_combo.get_active_id() or "medium",
                    "duration_minutes": int(dur_combo.get_active_id() or str(current_dur)),
                    "due_date": due_picker.get_iso_date(),
                    "calendar_id": cal_combo.get_active_id() or current_cal_id,
                    "completed": completed_cb.get_active(),
                }
            )
    dialog.destroy()


