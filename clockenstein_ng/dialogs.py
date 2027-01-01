"""Vollstaendige GTK3-Dialoge: Termin-Editor (mit Konflikt- & Nur-Lesen-Warnung) und Schnelleingabe."""

from __future__ import annotations

import threading
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from .ics import (
    derive_attachment_label,
    derive_legacy_reminder_minutes,
    export_ics,
    find_self_attendee_index,
    format_task_recurrence_label,
    get_effective_alarms,
    get_effective_attachments,
    get_effective_invitations,
    get_effective_metadata,
    import_ics_components,
    is_custom_rrule,
    is_safe_http_url,
    parse_person_input,
    parse_tag_list_input,
)
from .storage import (
    CALENDAR_PALETTE,
    GERMAN_WEEKDAYS_SHORT,
    find_conflicts,
    format_german_date,
    generate_random_test_events,
    parse_dt,
    parse_german_quick_add,
)
from .contacts_notes_io import (
    discover_carddav_addressbooks,
    sync_carddav_source,
    sync_nextcloud_notes_source,
    test_nextcloud_notes_connection,
)
from .sync import (
    SyncError,
    delete_source_password,
    detect_mint_clockenstein_service,
    discover_caldav_calendars,
    discover_goa_accounts,
    discover_mint_clockenstein_calendars,
    get_goa_password,
    get_secret_backend_label,
    normalize_hex_color,
    store_source_password,
    validate_remote_url,
)
from .weather import search_weather_locations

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


class _AlarmsEditorBox(Gtk.Box):
    """Kompakter GTK3-Editor fuer mehrere RFC-5545-VALARM-Erinnerungen (DISPLAY/EMAIL, START/END, absolut, REPEAT)."""

    def __init__(
        self,
        initial_alarms: list[dict[str, Any]],
        *,
        is_task: bool = False,
        default_date_iso: str = "",
        default_time_hm: str = "09:00",
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._is_task = is_task
        self._default_date_iso = default_date_iso or date.today().isoformat()
        self._default_time_hm = default_time_hm or "09:00"
        self._editable = True
        self._row_states: list[dict[str, Any]] = []

        self._rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.pack_start(self._rows_box, False, False, 0)

        self._empty_lbl = Gtk.Label(label="Keine Erinnerungen konfiguriert")
        self._empty_lbl.set_xalign(0.0)
        self._empty_lbl.get_style_context().add_class("dim-label")
        self.pack_start(self._empty_lbl, False, False, 0)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._add_btn = Gtk.Button.new_with_label("+ Erinnerung hinzufügen")
        self._add_btn.connect("clicked", self._on_add_clicked)
        btn_row.pack_start(self._add_btn, False, False, 0)
        self.pack_start(btn_row, False, False, 0)

        for al in initial_alarms:
            if isinstance(al, dict):
                self._append_alarm_row(dict(al))
        self._sync_empty_state()

    def _timing_presets(self) -> list[tuple[str, str]]:
        end_lbl = "Fälligkeit" if self._is_task else "Ende"
        return [
            ("START:0", "Zum Beginn"),
            ("START:-5", "5 Min. vor Beginn"),
            ("START:-10", "10 Min. vor Beginn"),
            ("START:-15", "15 Min. vor Beginn"),
            ("START:-30", "30 Min. vor Beginn"),
            ("START:-60", "1 Std. vor Beginn"),
            ("START:-1440", "1 Tag vor Beginn"),
            ("END:-15", f"15 Min. vor {end_lbl}"),
            ("END:0", f"Zur {end_lbl}" if self._is_task else f"Zum {end_lbl}"),
            ("ABSOLUTE", "Fester Zeitpunkt…"),
        ]

    def _format_custom_timing_label(self, rel: str, offset: int) -> str:
        end_lbl = "Fälligkeit" if self._is_task else "Ende"
        anchor = end_lbl if rel == "END" else "Beginn"
        if offset == 0:
            return f"Zur {anchor}" if (self._is_task and rel == "END") else f"Zum {anchor}"
        direction = "vor" if offset < 0 else "nach"
        mins = abs(offset)
        if mins % 1440 == 0:
            d_cnt = mins // 1440
            amt = "1 Tag" if d_cnt == 1 else f"{d_cnt} Tagen"
        elif mins % 60 == 0:
            amt = f"{mins // 60} Std."
        else:
            amt = f"{mins} Min."
        return f"{amt} {direction} {anchor}"

    def _sync_empty_state(self) -> None:
        has_rows = len(self._row_states) > 0
        self._empty_lbl.set_visible(not has_rows)
        self._rows_box.set_visible(has_rows)

    def _on_add_clicked(self, _btn: Gtk.Button) -> None:
        default_rel = "END" if self._is_task else "START"
        self._append_alarm_row(
            {
                "id": f"al_{uuid.uuid4().hex[:6]}",
                "action": "DISPLAY",
                "trigger_type": "relative",
                "offset_minutes": -15,
                "related": default_rel,
            }
        )
        self._sync_empty_state()
        self.show_all()
        for st in self._row_states:
            st["sync_subrows"]()
        self._sync_empty_state()

    def _append_alarm_row(self, alarm: dict[str, Any]) -> None:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.get_style_context().add_class("cn-panel")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        act_combo = Gtk.ComboBoxText()
        act_combo.append("DISPLAY", "Hinweis")
        act_combo.append("EMAIL", "E-Mail")
        orig_action = str(alarm.get("action") or "DISPLAY").upper()
        if orig_action == "AUDIO":
            act_combo.append("AUDIO", "Ton")
        elif orig_action not in ("DISPLAY", "EMAIL"):
            orig_action = "DISPLAY"
        act_combo.set_active_id(orig_action)

        timing_combo = Gtk.ComboBoxText()
        presets = self._timing_presets()
        preset_keys = {k for k, _ in presets}
        for k, lbl in presets:
            timing_combo.append(k, lbl)

        trig_type = str(alarm.get("trigger_type") or "relative").lower()
        if trig_type == "absolute":
            timing_combo.set_active_id("ABSOLUTE")
        else:
            rel = "END" if str(alarm.get("related") or "START").upper() == "END" else "START"
            try:
                off = int(alarm.get("offset_minutes", -15))
            except (TypeError, ValueError):
                off = -15
            tkey = f"{rel}:{off}"
            if tkey not in preset_keys:
                timing_combo.append(tkey, self._format_custom_timing_label(rel, off))
            timing_combo.set_active_id(tkey)

        rep_combo = Gtk.ComboBoxText()
        rep_presets = [
            ("none", "Einmalig"),
            ("1:5", "2× alle 5 Min."),
            ("2:10", "3× alle 10 Min."),
            ("2:15", "3× alle 15 Min."),
        ]
        rep_keys = {k for k, _ in rep_presets}
        for k, lbl in rep_presets:
            rep_combo.append(k, lbl)
        orig_rep = alarm.get("repeat")
        orig_rep_dur = alarm.get("repeat_duration_minutes")
        if isinstance(orig_rep, int) and orig_rep >= 1 and isinstance(orig_rep_dur, int) and orig_rep_dur >= 1:
            rkey = f"{orig_rep}:{orig_rep_dur}"
            if rkey not in rep_keys:
                rep_combo.append(rkey, f"{orig_rep + 1}× alle {orig_rep_dur} Min.")
            rep_combo.set_active_id(rkey)
        else:
            rep_combo.set_active_id("none")

        rm_btn = Gtk.Button.new_with_label("×")
        rm_btn.set_tooltip_text("Erinnerung entfernen")

        top.pack_start(act_combo, False, False, 0)
        top.pack_start(timing_combo, True, True, 0)
        top.pack_start(rep_combo, False, False, 0)
        top.pack_end(rm_btn, False, False, 0)
        card.pack_start(top, False, False, 0)

        # Sekundaerzeile fuer absoluten Zeitpunkt
        abs_raw = str(alarm.get("absolute_at") or "").strip()
        abs_date_iso = self._default_date_iso
        abs_time_hm = self._default_time_hm
        if abs_raw:
            try:
                adt = parse_dt(abs_raw)
                abs_date_iso = adt.strftime("%Y-%m-%d")
                abs_time_hm = adt.strftime("%H:%M")
            except ValueError:
                pass
        abs_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        abs_lbl = Gtk.Label(label="Zeitpunkt:")
        abs_lbl.get_style_context().add_class("dim-label")
        abs_picker = DatePickerButton(initial_iso=abs_date_iso)
        abs_time_entry = Gtk.Entry(text=abs_time_hm)
        abs_time_entry.set_width_chars(6)
        abs_time_entry.set_placeholder_text("HH:MM")
        abs_row.pack_start(abs_lbl, False, False, 0)
        abs_row.pack_start(abs_picker, True, True, 0)
        abs_row.pack_start(abs_time_entry, False, False, 0)
        abs_row.set_no_show_all(True)
        card.pack_start(abs_row, False, False, 0)

        # Sekundaerzeile fuer E-Mail-Empfaenger
        orig_attendees = [str(a).strip() for a in (alarm.get("attendees") or []) if str(a).strip()]
        display_emails: list[str] = []
        for att in orig_attendees:
            if att.upper().startswith("ATTENDEE") and ":" in att:
                val_part = att.rsplit(":", 1)[-1].strip()
                display_emails.append(val_part[7:] if val_part.lower().startswith("mailto:") else val_part)
            elif att.lower().startswith("mailto:"):
                display_emails.append(att[7:])
            else:
                display_emails.append(att)
        initial_email_text = ", ".join(display_emails)

        email_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        email_lbl = Gtk.Label(label="Empfänger:")
        email_lbl.get_style_context().add_class("dim-label")
        email_entry = Gtk.Entry(text=initial_email_text)
        email_entry.set_placeholder_text("name@beispiel.de (optional)")
        email_row.pack_start(email_lbl, False, False, 0)
        email_row.pack_start(email_entry, True, True, 0)
        email_row.set_no_show_all(True)
        card.pack_start(email_row, False, False, 0)

        def sync_subrows(*_args: Any) -> None:
            is_abs = timing_combo.get_active_id() == "ABSOLUTE"
            is_email = act_combo.get_active_id() == "EMAIL"
            if is_abs:
                abs_row.set_no_show_all(False)
                abs_row.show_all()
            else:
                abs_row.hide()
                abs_row.set_no_show_all(True)
            if is_email:
                email_row.set_no_show_all(False)
                email_row.show_all()
            else:
                email_row.hide()
                email_row.set_no_show_all(True)

        state: dict[str, Any] = {
            "card": card,
            "orig": dict(alarm),
            "orig_attendees": orig_attendees,
            "initial_email_text": initial_email_text,
            "act_combo": act_combo,
            "timing_combo": timing_combo,
            "rep_combo": rep_combo,
            "abs_picker": abs_picker,
            "abs_time_entry": abs_time_entry,
            "email_entry": email_entry,
            "rm_btn": rm_btn,
            "sync_subrows": sync_subrows,
        }

        def on_remove(_b: Gtk.Button) -> None:
            if state in self._row_states:
                self._row_states.remove(state)
            self._rows_box.remove(card)
            self._sync_empty_state()

        act_combo.connect("changed", sync_subrows)
        timing_combo.connect("changed", sync_subrows)
        rm_btn.connect("clicked", on_remove)

        self._row_states.append(state)
        self._rows_box.pack_start(card, False, False, 0)
        card.set_sensitive(self._editable)
        sync_subrows()

    def set_editable(self, editable: bool) -> None:
        self._editable = editable
        self._add_btn.set_sensitive(editable)
        for st in self._row_states:
            st["card"].set_sensitive(editable)

    def sync_visibility(self) -> None:
        self._sync_empty_state()
        for st in self._row_states:
            st["sync_subrows"]()

    def get_alarms(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for st in self._row_states:
            orig = st["orig"]
            action = st["act_combo"].get_active_id() or "DISPLAY"
            tkey = st["timing_combo"].get_active_id() or "START:-15"
            alarm: dict[str, Any] = {
                "id": str(orig.get("id") or f"al_{uuid.uuid4().hex[:6]}"),
                "action": action,
            }
            if tkey == "ABSOLUTE":
                d_iso = st["abs_picker"].get_iso_date() or self._default_date_iso
                hm = st["abs_time_entry"].get_text().strip() or self._default_time_hm
                alarm["trigger_type"] = "absolute"
                alarm["absolute_at"] = f"{d_iso}T{hm}"
            else:
                rel_part, off_part = tkey.split(":", 1)
                alarm["trigger_type"] = "relative"
                alarm["related"] = "END" if rel_part == "END" else "START"
                try:
                    alarm["offset_minutes"] = int(off_part)
                except ValueError:
                    alarm["offset_minutes"] = -15

            rkey = st["rep_combo"].get_active_id() or "none"
            if rkey != "none" and ":" in rkey:
                rp, dp = rkey.split(":", 1)
                try:
                    rv = int(rp)
                    dv = int(dp)
                    if rv >= 1 and dv >= 1:
                        alarm["repeat"] = rv
                        alarm["repeat_duration_minutes"] = dv
                except ValueError:
                    pass

            if orig.get("description"):
                alarm["description"] = str(orig["description"])
            if orig.get("summary"):
                alarm["summary"] = str(orig["summary"])
            if orig.get("extra_lines"):
                alarm["extra_lines"] = list(orig["extra_lines"])

            if action == "EMAIL":
                cur_txt = st["email_entry"].get_text().strip()
                if cur_txt == st["initial_email_text"] and st["orig_attendees"]:
                    alarm["attendees"] = list(st["orig_attendees"])
                elif cur_txt:
                    parsed_atts = [
                        (p if ":" in p else f"mailto:{p}")
                        for p in (x.strip() for x in cur_txt.split(","))
                        if p
                    ]
                    if parsed_atts:
                        alarm["attendees"] = parsed_atts

            out.append(alarm)
        return out


class _InvitationsEditorBox(Gtk.Box):
    """Kompakter GTK3-Editor fuer ORGANIZER und ATTENDEE inkl. eigener PARTSTAT-Antwort."""

    _PARTSTAT_CHOICES = [
        ("NEEDS-ACTION", "Ausstehend"),
        ("ACCEPTED", "Zugesagt"),
        ("TENTATIVE", "Vielleicht"),
        ("DECLINED", "Abgelehnt"),
    ]

    def __init__(
        self,
        initial_organizer: dict[str, Any] | None,
        initial_attendees: list[dict[str, Any]],
        source: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._orig_organizer = dict(initial_organizer) if isinstance(initial_organizer, dict) else None
        self._source = source
        self._editable = True
        self._attendee_rows: list[dict[str, Any]] = []

        # Organisator-Zeile
        org_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        org_lbl = Gtk.Label(label="Organisator:")
        org_lbl.get_style_context().add_class("dim-label")
        self._org_entry = Gtk.Entry()
        self._org_entry.set_placeholder_text("Name <email@beispiel.de> (optional)")
        self._initial_org_text = self._format_person(self._orig_organizer)
        self._org_entry.set_text(self._initial_org_text)
        org_row.pack_start(org_lbl, False, False, 0)
        org_row.pack_start(self._org_entry, True, True, 0)
        self.pack_start(org_row, False, False, 0)

        # Ein-Klick-Antwort fuer eigenes Konto (PARTSTAT)
        self._rsvp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        rsvp_lbl = Gtk.Label(label="Eigene Antwort:")
        rsvp_lbl.get_style_context().add_class("dim-label")
        self._rsvp_row.pack_start(rsvp_lbl, False, False, 0)
        self._rsvp_buttons: dict[str, Gtk.Button] = {}
        for ps_code, ps_label in [
            ("ACCEPTED", "Zusagen"),
            ("TENTATIVE", "Vielleicht"),
            ("DECLINED", "Ablehnen"),
        ]:
            btn = Gtk.Button.new_with_label(ps_label)
            btn.connect("clicked", self._on_quick_self_partstat, ps_code)
            self._rsvp_buttons[ps_code] = btn
            self._rsvp_row.pack_start(btn, False, False, 0)
        self._rsvp_row.set_no_show_all(True)
        self.pack_start(self._rsvp_row, False, False, 0)

        self._rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.pack_start(self._rows_box, False, False, 0)

        self._empty_lbl = Gtk.Label(label="Keine Teilnehmer eingetragen")
        self._empty_lbl.set_xalign(0.0)
        self._empty_lbl.get_style_context().add_class("dim-label")
        self.pack_start(self._empty_lbl, False, False, 0)

        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._add_entry = Gtk.Entry()
        self._add_entry.set_placeholder_text("Teilnehmer: email@beispiel.de oder Name <email>")
        self._add_entry.connect("activate", self._on_add_attendee)
        self._add_btn = Gtk.Button.new_with_label("+ Hinzufügen")
        self._add_btn.connect("clicked", self._on_add_attendee)
        add_row.pack_start(self._add_entry, True, True, 0)
        add_row.pack_end(self._add_btn, False, False, 0)
        self.pack_start(add_row, False, False, 0)

        for att in initial_attendees:
            if isinstance(att, dict) and str(att.get("email") or "").strip():
                self._append_attendee_row(dict(att))
        self.sync_visibility()

    @staticmethod
    def _format_person(person: dict[str, Any] | None) -> str:
        if not person:
            return ""
        email = str(person.get("email") or "").strip()
        cn = str(person.get("cn") or "").strip()
        if cn and email:
            return f"{cn} <{email}>"
        return email or cn

    def _on_add_attendee(self, *_args: Any) -> None:
        parsed = parse_person_input(self._add_entry.get_text())
        if not parsed:
            return
        cn, email = parsed
        if any(str(st["orig"].get("email") or "").lower() == email.lower() for st in self._attendee_rows):
            self._add_entry.set_text("")
            return
        new_att: dict[str, Any] = {
            "email": email,
            "uri": f"mailto:{email}",
            "partstat": "NEEDS-ACTION",
            "role": "REQ-PARTICIPANT",
            "rsvp": True,
            "cutype": "INDIVIDUAL",
        }
        if cn:
            new_att["cn"] = cn
        self._append_attendee_row(new_att)
        self._add_entry.set_text("")
        self.show_all()
        self.sync_visibility()

    def _append_attendee_row(self, att: dict[str, Any]) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.get_style_context().add_class("cn-panel")

        cn = str(att.get("cn") or "").strip()
        email = str(att.get("email") or "").strip()
        display_txt = f"{cn} ({email})" if (cn and email and cn.lower() != email.lower()) else (email or cn)
        lbl = Gtk.Label(label=display_txt)
        lbl.set_xalign(0.0)
        lbl.set_ellipsize(3)  # Pango.EllipsizeMode.END
        lbl.set_tooltip_text(display_txt)

        ps_combo = Gtk.ComboBoxText()
        for code, label in self._PARTSTAT_CHOICES:
            ps_combo.append(code, label)
        init_ps = str(att.get("partstat") or "NEEDS-ACTION").upper()
        if init_ps == "DELEGATED":
            ps_combo.append("DELEGATED", "Delegiert")
        elif init_ps not in ("NEEDS-ACTION", "ACCEPTED", "TENTATIVE", "DECLINED"):
            init_ps = "NEEDS-ACTION"
        ps_combo.set_active_id(init_ps)

        rm_btn = Gtk.Button.new_with_label("×")
        rm_btn.set_tooltip_text("Teilnehmer entfernen")

        row.pack_start(lbl, True, True, 0)
        row.pack_start(ps_combo, False, False, 0)
        row.pack_end(rm_btn, False, False, 0)

        state: dict[str, Any] = {
            "row": row,
            "orig": dict(att),
            "ps_combo": ps_combo,
            "rm_btn": rm_btn,
        }

        def _on_remove(_b: Gtk.Button) -> None:
            if state in self._attendee_rows:
                self._attendee_rows.remove(state)
            self._rows_box.remove(row)
            self.sync_visibility()

        ps_combo.connect("changed", lambda *_: self._refresh_self_rsvp_bar())
        rm_btn.connect("clicked", _on_remove)

        self._attendee_rows.append(state)
        self._rows_box.pack_start(row, False, False, 0)
        row.set_sensitive(self._editable)

    def _on_quick_self_partstat(self, _btn: Gtk.Button, ps_code: str) -> None:
        idx = find_self_attendee_index([st["orig"] for st in self._attendee_rows], self._source)
        if 0 <= idx < len(self._attendee_rows):
            self._attendee_rows[idx]["ps_combo"].set_active_id(ps_code)
            self._refresh_self_rsvp_bar()

    def _refresh_self_rsvp_bar(self) -> None:
        idx = find_self_attendee_index([st["orig"] for st in self._attendee_rows], self._source)
        if 0 <= idx < len(self._attendee_rows):
            cur_ps = self._attendee_rows[idx]["ps_combo"].get_active_id() or "NEEDS-ACTION"
            for code, btn in self._rsvp_buttons.items():
                ctx = btn.get_style_context()
                if code == cur_ps:
                    ctx.add_class("cn-primary-btn")
                else:
                    ctx.remove_class("cn-primary-btn")
            self._rsvp_row.set_no_show_all(False)
            self._rsvp_row.show_all()
        else:
            self._rsvp_row.hide()
            self._rsvp_row.set_no_show_all(True)

    def set_source(self, source: dict[str, Any] | None) -> None:
        self._source = source
        self._refresh_self_rsvp_bar()

    def set_editable(self, editable: bool) -> None:
        self._editable = editable
        self._org_entry.set_sensitive(editable)
        self._add_entry.set_sensitive(editable)
        self._add_btn.set_sensitive(editable)
        for btn in self._rsvp_buttons.values():
            btn.set_sensitive(editable)
        for st in self._attendee_rows:
            st["row"].set_sensitive(editable)

    def sync_visibility(self) -> None:
        has_rows = len(self._attendee_rows) > 0
        self._empty_lbl.set_visible(not has_rows)
        self._rows_box.set_visible(has_rows)
        self._refresh_self_rsvp_bar()

    def get_invitations(self) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        org_txt = self._org_entry.get_text().strip()
        organizer: dict[str, Any] | None = None
        if org_txt:
            if self._orig_organizer and org_txt == self._initial_org_text:
                organizer = dict(self._orig_organizer)
            else:
                parsed_org = parse_person_input(org_txt)
                if parsed_org:
                    cn, email = parsed_org
                    organizer = {"email": email, "uri": f"mailto:{email}"}
                    if cn:
                        organizer["cn"] = cn
                    if (
                        self._orig_organizer
                        and str(self._orig_organizer.get("email") or "").lower() == email.lower()
                        and self._orig_organizer.get("extra_params")
                    ):
                        organizer["extra_params"] = dict(self._orig_organizer["extra_params"])

        attendees: list[dict[str, Any]] = []
        for st in self._attendee_rows:
            att = dict(st["orig"])
            att["partstat"] = st["ps_combo"].get_active_id() or "NEEDS-ACTION"
            attendees.append(att)
        return organizer, attendees


class _AttachmentsEditorBox(Gtk.Box):
    """Kompakter GTK3-Editor fuer RFC-5545-ATTACH-Dateilinks (inkl. Erhalt eingebetteter BINARY-Anhaenge)."""

    def __init__(
        self,
        initial_attachments: list[dict[str, Any]],
        parent_window: Gtk.Window | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._parent_window = parent_window
        self._editable = True
        self._rows: list[dict[str, Any]] = []

        self._rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.pack_start(self._rows_box, False, False, 0)

        self._empty_lbl = Gtk.Label(label="Keine Anhänge")
        self._empty_lbl.set_xalign(0.0)
        self._empty_lbl.get_style_context().add_class("dim-label")
        self.pack_start(self._empty_lbl, False, False, 0)

        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._url_entry = Gtk.Entry()
        self._url_entry.set_placeholder_text("Dateilink (https://…)")
        self._name_entry = Gtk.Entry()
        self._name_entry.set_placeholder_text("Name (optional)")
        self._name_entry.set_width_chars(14)
        self._add_btn = Gtk.Button.new_with_label("+ Anhang")
        self._url_entry.connect("activate", self._on_add)
        self._name_entry.connect("activate", self._on_add)
        self._add_btn.connect("clicked", self._on_add)
        add_row.pack_start(self._url_entry, True, True, 0)
        add_row.pack_start(self._name_entry, False, False, 0)
        add_row.pack_end(self._add_btn, False, False, 0)
        self.pack_start(add_row, False, False, 0)

        for attach in initial_attachments:
            if isinstance(attach, dict):
                self._append_row(dict(attach))
        self.sync_visibility()

    def _on_add(self, *_args: Any) -> None:
        uri = self._url_entry.get_text().strip()
        if not is_safe_http_url(uri):
            return
        name = self._name_entry.get_text().strip()
        new_att: dict[str, Any] = {
            "id": f"att_{uuid.uuid4().hex[:6]}",
            "uri": uri,
        }
        if name:
            new_att["filename"] = name
        self._append_row(new_att)
        self._url_entry.set_text("")
        self._name_entry.set_text("")
        self.show_all()
        self.sync_visibility()

    def _append_row(self, attach: dict[str, Any]) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.get_style_context().add_class("cn-panel")

        label_text = derive_attachment_label(attach)
        if attach.get("is_binary"):
            badge_lbl = Gtk.Label(label=f"📎 {label_text} (eingebettet)")
            badge_lbl.set_xalign(0.0)
            badge_lbl.set_ellipsize(3)
            row.pack_start(badge_lbl, True, True, 0)
        else:
            uri = str(attach.get("uri") or "").strip()
            fmt = str(attach.get("fmttype") or "").strip()
            disp = f"📎 {label_text}" + (f" ({fmt})" if fmt else "")
            lbl = Gtk.Label(label=disp)
            lbl.set_xalign(0.0)
            lbl.set_ellipsize(3)
            lbl.set_tooltip_text(uri)
            row.pack_start(lbl, True, True, 0)
            if is_safe_http_url(uri):
                open_btn = Gtk.Button.new_with_label("Öffnen")
                open_btn.set_tooltip_text(uri)

                def _open(_b: Gtk.Button, target_uri: str = uri) -> None:
                    try:
                        Gtk.show_uri_on_window(self._parent_window, target_uri, Gdk.CURRENT_TIME)
                    except GLib.Error:
                        pass

                open_btn.connect("clicked", _open)
                row.pack_start(open_btn, False, False, 0)

        rm_btn = Gtk.Button.new_with_label("×")
        rm_btn.set_tooltip_text("Anhang entfernen")
        row.pack_end(rm_btn, False, False, 0)

        state: dict[str, Any] = {"row": row, "data": dict(attach), "rm_btn": rm_btn}

        def _on_remove(_b: Gtk.Button) -> None:
            if state in self._rows:
                self._rows.remove(state)
            self._rows_box.remove(row)
            self.sync_visibility()

        rm_btn.connect("clicked", _on_remove)
        self._rows.append(state)
        self._rows_box.pack_start(row, False, False, 0)
        rm_btn.set_sensitive(self._editable)

    def set_editable(self, editable: bool) -> None:
        self._editable = editable
        self._url_entry.set_sensitive(editable)
        self._name_entry.set_sensitive(editable)
        self._add_btn.set_sensitive(editable)
        for st in self._rows:
            st["rm_btn"].set_sensitive(editable)

    def sync_visibility(self) -> None:
        has_rows = len(self._rows) > 0
        self._empty_lbl.set_visible(not has_rows)
        self._rows_box.set_visible(has_rows)

    def get_attachments(self) -> list[dict[str, Any]]:
        return [dict(st["data"]) for st in self._rows]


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
    idle_id = [0]

    def _reveal_on_idle() -> bool:
        idle_id[0] = 0
        if not revealer.in_destruction() and revealer.get_parent() is not None:
            revealer.set_reveal_child(True)
        return False

    def _cancel_reveal(*_args: Any) -> None:
        if idle_id[0]:
            GLib.source_remove(idle_id[0])
            idle_id[0] = 0

    revealer.connect("destroy", _cancel_reveal)
    idle_id[0] = GLib.idle_add(_reveal_on_idle)
    return revealer


def open_event_editor_dialog(
    parent: Gtk.Window,
    store: dict[str, Any],
    event: dict[str, Any] | None,
    initial_slot: tuple[datetime, datetime] | None,
    on_save: Callable[[dict[str, Any]], None],
    on_delete: Callable[[str], None],
    on_duplicate: Callable[[dict[str, Any]], None],
    on_create_task: Callable[[dict[str, Any], str | None], None] | None = None,
    on_open_tasks: Callable[[], None] | None = None,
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
    dialog.set_default_size(940, 660)

    root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

    # Fixierte moderne Kopfzeile
    header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
    header_box.get_style_context().add_class("cn-dialog-header")
    header_icon = Gtk.Image.new_from_icon_name("x-office-calendar-symbolic", Gtk.IconSize.LARGE_TOOLBAR)
    header_text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    header_title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    header_title_lbl = Gtk.Label()
    header_title_lbl.set_markup(
        f"<b>{'Termin bearbeiten' if event else 'Neuer Termin'}</b>"
    )
    header_title_lbl.set_xalign(0.0)
    span_lbl = Gtk.Label()
    span_lbl.set_xalign(0.0)
    header_title_row.pack_start(header_title_lbl, False, False, 0)
    header_title_row.pack_start(span_lbl, False, False, 0)
    header_sub_lbl = Gtk.Label()
    header_sub_lbl.set_xalign(0.0)
    header_sub_lbl.get_style_context().add_class("dim-label")
    header_text_box.pack_start(header_title_row, False, False, 0)
    header_text_box.pack_start(header_sub_lbl, False, False, 0)
    header_box.pack_start(header_icon, False, False, 0)
    header_box.pack_start(header_text_box, True, True, 0)
    root_box.pack_start(header_box, False, False, 0)

    # Scrollbarer Inhaltsbereich
    form_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    form_container.set_margin_top(16)
    form_container.set_margin_bottom(14)
    form_container.set_margin_start(18)
    form_container.set_margin_end(14)

    # Erfolgshinweis fuer "Als Aufgabe erstellen"
    task_banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    task_banner.get_style_context().add_class("cn-success-banner")
    task_banner_lbl = Gtk.Label(label="✓ Aufgabe aus diesem Termin wurde erstellt.")
    task_banner_lbl.set_xalign(0.0)
    task_banner_lbl.set_line_wrap(True)
    task_banner.pack_start(task_banner_lbl, True, True, 0)
    open_tasks_btn = Gtk.Button.new_with_label("Zu Aufgaben →")
    if on_open_tasks is not None:
        task_banner.pack_end(open_tasks_btn, False, False, 0)
    task_banner.set_no_show_all(True)
    form_container.pack_start(task_banner, False, False, 0)

    warn_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    warn_box.get_style_context().add_class("cn-warn-banner")
    warn_lbl = Gtk.Label()
    warn_lbl.set_xalign(0.0)
    warn_lbl.set_line_wrap(True)
    warn_box.pack_start(warn_lbl, False, False, 0)
    warn_box.set_no_show_all(True)
    form_container.pack_start(warn_box, False, False, 0)

    def _field_box(label_text: str, widget: Gtk.Widget) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lbl = Gtk.Label(label=label_text)
        lbl.set_xalign(0.0)
        lbl.get_style_context().add_class("dim-label")
        box.pack_start(lbl, False, False, 0)
        widget.set_hexpand(True)
        box.pack_start(widget, False, False, 0)
        return box

    def _section_label(text: str) -> Gtk.Label:
        lbl = Gtk.Label(label=text)
        lbl.set_xalign(0.0)
        lbl.get_style_context().add_class("cn-dialog-section")
        return lbl

    # Hero-Titel ueber volle Breite
    title_entry = Gtk.Entry(placeholder_text="z. B. Architektur-Besprechung")
    title_entry.get_style_context().add_class("cn-title-entry")
    title_entry.set_text(event.get("title", "") if event else "")
    form_container.pack_start(_field_box("Titel", title_entry), False, False, 0)

    cal_combo = Gtk.ComboBoxText()
    for src in sources:
        locked = bool(src.get("read_only")) or src.get("sync_status") == "offline_readonly"
        cal_combo.append(src["id"], f"{src['name']}{' (Nur-Lesen)' if locked else ''}")
    cal_combo.set_active_id(default_cal)

    all_day_switch = Gtk.Switch()
    all_day_switch.set_active(bool(event.get("all_day")) if event else False)
    all_day_switch.set_valign(Gtk.Align.CENTER)

    start_date_iso = s_dt.strftime("%Y-%m-%d")
    end_date_iso = e_dt.strftime("%Y-%m-%d")
    if end_date_iso < start_date_iso:
        end_date_iso = start_date_iso

    start_time_entry = Gtk.Entry(text=s_dt.strftime("%H:%M"))
    start_time_entry.get_style_context().add_class("cn-mono")
    start_time_entry.set_placeholder_text("HH:MM")
    end_time_entry = Gtk.Entry(text=e_dt.strftime("%H:%M"))
    end_time_entry.get_style_context().add_class("cn-mono")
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

    initial_event_alarms = (
        get_effective_alarms(event, is_task=False)
        if event
        else [
            {
                "id": f"al_{uuid.uuid4().hex[:6]}",
                "action": "DISPLAY",
                "trigger_type": "relative",
                "offset_minutes": -15,
                "related": "START",
            }
        ]
    )
    alarms_editor = _AlarmsEditorBox(
        initial_event_alarms,
        is_task=False,
        default_date_iso=start_date_iso,
        default_time_hm=s_dt.strftime("%H:%M"),
    )

    ev_meta = (
        get_effective_metadata(event, is_task=False)
        if event
        else {"categories": [], "classification": "", "transp": "OPAQUE", "url": "", "resources": []}
    )

    loc_entry = Gtk.Entry(placeholder_text="z. B. Raum B oder Jitsi")
    loc_entry.set_text(event.get("location", "") if event else "")

    class_combo = Gtk.ComboBoxText()
    class_combo.append("", "Standard")
    class_combo.append("PUBLIC", "Öffentlich")
    class_combo.append("PRIVATE", "Privat")
    class_combo.append("CONFIDENTIAL", "Vertraulich")
    init_cls = str(ev_meta.get("classification") or "").upper()
    if init_cls and init_cls not in ("PUBLIC", "PRIVATE", "CONFIDENTIAL"):
        class_combo.append(init_cls, init_cls)
    class_combo.set_active_id(init_cls)

    transp_combo = Gtk.ComboBoxText()
    transp_combo.append("OPAQUE", "Beschäftigt")
    transp_combo.append("TRANSPARENT", "Frei")
    transp_combo.set_active_id("TRANSPARENT" if ev_meta.get("transp") == "TRANSPARENT" else "OPAQUE")

    cat_entry = Gtk.Entry(placeholder_text="z. B. Arbeit, Projekt")
    cat_entry.set_text(", ".join(ev_meta.get("categories") or []))

    url_entry = Gtk.Entry(placeholder_text="https://…")
    url_entry.set_text(str(ev_meta.get("url") or ""))
    open_url_btn = Gtk.Button.new_with_label("Öffnen")
    open_url_btn.set_tooltip_text("URL im Standardbrowser öffnen")

    def _on_open_ev_url(_btn: Gtk.Button) -> None:
        raw_u = url_entry.get_text().strip()
        if is_safe_http_url(raw_u):
            try:
                Gtk.show_uri_on_window(dialog, raw_u, Gdk.CURRENT_TIME)
            except GLib.Error:
                pass

    open_url_btn.connect("clicked", _on_open_ev_url)
    url_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    url_row.pack_start(url_entry, True, True, 0)
    url_row.pack_end(open_url_btn, False, False, 0)

    res_entry = Gtk.Entry(placeholder_text="z. B. Raum B, Beamer")
    res_entry.set_text(", ".join(ev_meta.get("resources") or []))

    init_org, init_atts = get_effective_invitations(event) if event else (None, [])
    init_source = next((s for s in sources if s.get("id") == default_cal), None)
    invitations_editor = _InvitationsEditorBox(init_org, init_atts, source=init_source)
    attachments_editor = _AttachmentsEditorBox(
        get_effective_attachments(event) if event else [],
        parent_window=dialog,
    )

    # Beschreibungsfeld mit komfortablem inneren Padding
    desc_view = Gtk.TextView()
    desc_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    desc_view.set_top_margin(8)
    desc_view.set_bottom_margin(8)
    desc_view.set_left_margin(10)
    desc_view.set_right_margin(10)
    desc_view.get_buffer().set_text(event.get("description", "") if event else "")
    desc_scroll = Gtk.ScrolledWindow()
    desc_scroll.set_size_request(-1, 112)
    desc_scroll.set_shadow_type(Gtk.ShadowType.NONE)
    desc_scroll.set_overlay_scrolling(False)
    desc_scroll.get_style_context().add_class("cn-textview-frame")
    desc_scroll.add(desc_view)

    # Streng gleichmaessige 50/50-Zweispalten-Ansicht
    columns_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
    columns_box.set_homogeneous(True)

    # LINKE SPALTE (50%): Zeitraum & Ort + Details & Notizen mit einheitlichem 50/50-Raster
    left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    left_col.set_hexpand(True)

    sched_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    sched_hdr.pack_start(_section_label("Zeitraum & Ort"), True, True, 0)
    all_day_lbl = Gtk.Label(label="Ganztägig")
    all_day_lbl.get_style_context().add_class("dim-label")
    sched_hdr.pack_end(all_day_switch, False, False, 0)
    sched_hdr.pack_end(all_day_lbl, False, False, 0)
    left_col.pack_start(sched_hdr, False, False, 0)

    time_grid = Gtk.Grid(column_spacing=10, row_spacing=10)
    time_grid.set_column_homogeneous(True)
    time_grid.attach(_field_box("Startdatum", start_picker), 0, 0, 1, 1)
    time_grid.attach(_field_box("Startzeit", start_time_entry), 1, 0, 1, 1)
    time_grid.attach(_field_box("Enddatum", end_picker), 0, 1, 1, 1)
    time_grid.attach(_field_box("Endzeit", end_time_entry), 1, 1, 1, 1)
    time_grid.attach(_field_box("Kalenderquelle", cal_combo), 0, 2, 1, 1)
    time_grid.attach(_field_box("Ort oder Videolink", loc_entry), 1, 2, 1, 1)
    time_grid.attach(_field_box("Wiederholung", rec_combo), 0, 3, 2, 1)
    left_col.pack_start(time_grid, False, False, 0)

    left_col.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)
    left_col.pack_start(_section_label("Details & Notizen"), False, False, 0)
    left_col.pack_start(_field_box("Beschreibung", desc_scroll), False, False, 0)

    meta_grid = Gtk.Grid(column_spacing=10, row_spacing=10)
    meta_grid.set_column_homogeneous(True)
    meta_grid.attach(_field_box("Sichtbarkeit", class_combo), 0, 0, 1, 1)
    meta_grid.attach(_field_box("Verfügbarkeit", transp_combo), 1, 0, 1, 1)
    meta_grid.attach(_field_box("Kategorien / Tags", cat_entry), 0, 1, 1, 1)
    meta_grid.attach(_field_box("Ressourcen", res_entry), 1, 1, 1, 1)
    meta_grid.attach(_field_box("URL", url_row), 0, 2, 2, 1)
    left_col.pack_start(meta_grid, False, False, 0)

    # RECHTE SPALTE (50%): Erinnerungen, Einladung & Teilnehmer, Anhaenge
    right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    right_col.set_hexpand(True)
    right_col.pack_start(_section_label("Erinnerungen"), False, False, 0)
    right_col.pack_start(alarms_editor, False, False, 0)
    right_col.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)
    right_col.pack_start(_section_label("Einladung & Teilnehmer"), False, False, 0)
    right_col.pack_start(invitations_editor, False, False, 0)
    right_col.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)
    right_col.pack_start(_section_label("Anhänge"), False, False, 0)
    right_col.pack_start(attachments_editor, False, False, 0)

    columns_box.pack_start(left_col, True, True, 0)
    columns_box.pack_start(right_col, True, True, 0)
    form_container.pack_start(columns_box, True, True, 0)

    grid_scroll = Gtk.ScrolledWindow()
    grid_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    grid_scroll.set_shadow_type(Gtk.ShadowType.NONE)
    grid_scroll.set_overlay_scrolling(False)
    grid_scroll.add(form_container)
    root_box.pack_start(grid_scroll, True, True, 0)

    # Fixierte moderne Aktionsleiste
    action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    action_row.get_style_context().add_class("cn-dialog-footer")

    create_task_btn = Gtk.Button.new_with_label("Als Aufgabe erstellen")
    if on_create_task is not None:
        action_row.pack_start(create_task_btn, False, False, 0)

    dup_btn = Gtk.Button.new_with_label("Duplizieren")
    del_btn = Gtk.Button.new_with_label("Löschen")
    if event:
        action_row.pack_start(dup_btn, False, False, 0)
        action_row.pack_start(del_btn, False, False, 0)

    cancel_btn = Gtk.Button.new_with_label("Abbrechen")
    save_btn = Gtk.Button.new_with_label("Speichern")
    save_btn.get_style_context().add_class("cn-primary-btn")
    action_row.pack_end(save_btn, False, False, 0)
    action_row.pack_end(cancel_btn, False, False, 0)
    root_box.pack_start(action_row, False, False, 0)

    _mount_slide_revealer(dialog, root_box, duration_ms=500)

    source_map = {s["id"]: s for s in sources}
    created_task_holder: dict[str, str | None] = {"id": None}

    def refresh_warnings(*_args: Any) -> None:
        cal_id = cal_combo.get_active_id() or default_cal
        src = source_map.get(cal_id, {})
        locked = bool(src.get("read_only")) or src.get("sync_status") == "offline_readonly"
        is_all_day = all_day_switch.get_active()

        src_name = str(src.get("name") or "")
        header_sub_lbl.set_text(
            f"{src_name}{' · Schreibgeschützt' if locked else ''}" if src_name else ""
        )

        start_picker.set_sensitive(not locked)
        end_picker.set_sensitive(not locked)
        start_time_entry.set_sensitive(not locked and not is_all_day)
        end_time_entry.set_sensitive(not locked and not is_all_day)
        all_day_switch.set_sensitive(not locked)
        title_entry.set_sensitive(not locked)
        loc_entry.set_sensitive(not locked)
        rec_combo.set_sensitive(not locked)
        desc_view.set_editable(not locked)
        alarms_editor.set_editable(not locked)
        invitations_editor.set_source(src)
        invitations_editor.set_editable(not locked)
        attachments_editor.set_editable(not locked)
        class_combo.set_sensitive(not locked)
        transp_combo.set_sensitive(not locked)
        cat_entry.set_sensitive(not locked)
        url_entry.set_sensitive(not locked)
        res_entry.set_sensitive(not locked)
        open_url_btn.set_sensitive(is_safe_http_url(url_entry.get_text()))
        create_task_btn.set_sensitive(bool(title_entry.get_text().strip()))

        s_iso = start_picker.get_iso_date() or start_date_iso
        e_iso = end_picker.get_iso_date() or s_iso
        try:
            d_span = (date.fromisoformat(e_iso) - date.fromisoformat(s_iso)).days + 1
        except ValueError:
            d_span = 1
        if d_span > 1:
            span_lbl.set_markup(
                f"<span foreground='#1E8E5A'><small><b>· {d_span} Tage</b></small></span>"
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

        is_transparent = (transp_combo.get_active_id() or "OPAQUE") == "TRANSPARENT"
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
                elif not is_transparent:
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
            warn_box.set_no_show_all(False)
            warn_box.show_all()
        else:
            warn_box.hide()
            warn_box.set_no_show_all(True)

    def _on_create_task_clicked(_btn: Gtk.Button) -> None:
        if on_create_task is None:
            return
        t_title = title_entry.get_text().strip()
        if not t_title:
            return
        s_day_str = start_picker.get_iso_date() or start_date_iso
        e_day_str = end_picker.get_iso_date() or s_day_str
        if e_day_str < s_day_str:
            e_day_str = s_day_str
        is_all_day = all_day_switch.get_active()
        duration_min = 60
        if not is_all_day:
            try:
                cur_s = parse_dt(f"{s_day_str}T{start_time_entry.get_text().strip() or '10:00'}")
                cur_e = parse_dt(f"{e_day_str}T{end_time_entry.get_text().strip() or '11:00'}")
                if cur_e > cur_s:
                    duration_min = max(15, min(480, int((cur_e - cur_s).total_seconds() // 60)))
            except ValueError:
                pass

        cal_id = cal_combo.get_active_id() or default_cal
        cur_src = source_map.get(cal_id, {})
        cur_locked = bool(cur_src.get("read_only")) or cur_src.get("sync_status") == "offline_readonly"
        target_cal = (writable[0]["id"] if writable else cal_id) if cur_locked else cal_id

        buf = desc_view.get_buffer()
        desc_text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True).strip()
        loc_text = loc_entry.get_text().strip()
        note_parts: list[str] = []
        if loc_text:
            note_parts.append(f"Ort: {loc_text}")
        if desc_text:
            note_parts.append(desc_text)

        final_alarms = alarms_editor.get_alarms()
        final_cats = parse_tag_list_input(cat_entry.get_text())
        final_res = parse_tag_list_input(res_entry.get_text())
        final_cls = (class_combo.get_active_id() or "").strip().upper()
        final_url = url_entry.get_text().strip()
        final_organizer, final_attendees = invitations_editor.get_invitations()
        final_attachments = attachments_editor.get_attachments()
        rec_val = rec_combo.get_active_id() or "none"

        task_payload: dict[str, Any] = {
            "id": f"task_{uuid.uuid4().hex[:8]}",
            "title": t_title,
            "notes": "\n\n".join(note_parts),
            "completed": False,
            "status": "NEEDS-ACTION",
            "percent_complete": 0,
            "priority": "medium",
            "start_date": s_day_str,
            "due_date": e_day_str,
            "duration_minutes": duration_min,
            "calendar_id": target_cal,
            "created_at": datetime.now().isoformat(),
        }
        if event:
            task_payload["scheduled_event_id"] = event["id"]
        if rec_val != "none":
            task_payload["recurrence"] = rec_val
        if final_alarms:
            task_payload["alarms"] = final_alarms
        if final_cats:
            task_payload["categories"] = final_cats
        if final_cls:
            task_payload["classification"] = final_cls
        if final_url:
            task_payload["url"] = final_url
        if final_res:
            task_payload["resources"] = final_res
        if final_organizer is not None:
            task_payload["organizer"] = final_organizer
        if final_attendees:
            task_payload["attendees"] = final_attendees
        if final_attachments:
            task_payload["attachments"] = final_attachments

        on_create_task(task_payload, event["id"] if event else None)
        created_task_holder["id"] = task_payload["id"]
        create_task_btn.set_label("Weitere Aufgabe erstellen")
        task_banner.set_no_show_all(False)
        task_banner.show_all()

    cal_combo.connect("changed", refresh_warnings)
    all_day_switch.connect("notify::active", refresh_warnings)
    title_entry.connect("changed", refresh_warnings)
    start_time_entry.connect("changed", refresh_warnings)
    end_time_entry.connect("changed", refresh_warnings)
    transp_combo.connect("changed", refresh_warnings)
    url_entry.connect("changed", refresh_warnings)
    create_task_btn.connect("clicked", _on_create_task_clicked)
    open_tasks_btn.connect("clicked", lambda *_: dialog.response(103))

    cancel_btn.connect("clicked", lambda *_: dialog.response(Gtk.ResponseType.CANCEL))
    save_btn.connect("clicked", lambda *_: dialog.response(Gtk.ResponseType.OK))
    del_btn.connect("clicked", lambda *_: dialog.response(101))
    dup_btn.connect("clicked", lambda *_: dialog.response(102))

    dialog.show_all()
    alarms_editor.sync_visibility()
    invitations_editor.sync_visibility()
    attachments_editor.sync_visibility()
    refresh_warnings()

    resp = dialog.run()
    if resp == Gtk.ResponseType.OK:
        title = title_entry.get_text().strip()
        if title:
            s_day_str = start_picker.get_iso_date() or start_date_iso
            e_day_str = end_picker.get_iso_date() or s_day_str
            if e_day_str < s_day_str:
                e_day_str = s_day_str
            is_all_day = all_day_switch.get_active()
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
            final_alarms = alarms_editor.get_alarms()
            final_cats = parse_tag_list_input(cat_entry.get_text())
            final_res = parse_tag_list_input(res_entry.get_text())
            final_cls = (class_combo.get_active_id() or "").strip().upper()
            final_transp = "TRANSPARENT" if transp_combo.get_active_id() == "TRANSPARENT" else "OPAQUE"
            final_url = url_entry.get_text().strip()
            payload: dict[str, Any] = {
                "id": event["id"] if event else f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": cal_combo.get_active_id() or default_cal,
                "title": title,
                "location": loc_entry.get_text().strip(),
                "description": desc_text,
                "start": start_str,
                "end": end_str,
                "all_day": is_all_day,
                "alarms": final_alarms,
                "reminder_minutes": derive_legacy_reminder_minutes(final_alarms),
                "recurrence": rec_combo.get_active_id() or "none",
                "transp": final_transp,
            }
            if created_task_holder["id"] or (event and event.get("linked_task_id")):
                payload["linked_task_id"] = created_task_holder["id"] or event.get("linked_task_id")
            final_organizer, final_attendees = invitations_editor.get_invitations()
            final_attachments = attachments_editor.get_attachments()
            if final_cats:
                payload["categories"] = final_cats
            if final_cls:
                payload["classification"] = final_cls
            if final_url:
                payload["url"] = final_url
            if final_res:
                payload["resources"] = final_res
            if final_organizer is not None:
                payload["organizer"] = final_organizer
            if final_attendees:
                payload["attendees"] = final_attendees
            if final_attachments:
                payload["attachments"] = final_attachments
            on_save(payload)
    elif resp == 101 and event:
        on_delete(event["id"])
    elif resp == 102 and event:
        on_duplicate(event)
    elif resp == 103 and on_open_tasks is not None:
        dialog.destroy()
        on_open_tasks()
        return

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


class SettingsPage(Gtk.Box):
    """Eigene Einstellungsansicht mit vertikaler Reiterleiste links und Inhaltsbereich rechts."""

    def __init__(
        self,
        parent_window: Gtk.Window,
        get_store: Callable[[], dict[str, Any]],
        on_settings_changed: Callable[[], None],
        on_theme_changed: Callable[[], None],
        on_sync_calendars: Callable[..., None],
        on_reset_demo: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self._parent_window = parent_window
        self._get_store = get_store
        self._on_settings_changed = on_settings_changed
        self._on_theme_changed = on_theme_changed
        self._on_sync_calendars = on_sync_calendars
        self._on_reset_demo = on_reset_demo
        self._updating = False
        self._alive = True
        self.connect("destroy", self._on_destroy)

        # ------------------------------------------------------------------
        # LINKE VERTIKALE REITERLEISTE
        # ------------------------------------------------------------------
        rail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        rail.set_size_request(244, -1)
        rail.get_style_context().add_class("cn-settings-rail")

        rail_hdr = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        rail_hdr.get_style_context().add_class("cn-settings-rail-header")
        rh_title = Gtk.Label()
        rh_title.set_markup("<b>Einstellungen</b>")
        rh_title.set_xalign(0.0)
        rh_sub = Gtk.Label(label="Arbeitsbereich & Kalender anpassen")
        rh_sub.set_xalign(0.0)
        rh_sub.get_style_context().add_class("dim-label")
        rail_hdr.pack_start(rh_title, False, False, 0)
        rail_hdr.pack_start(rh_sub, False, False, 0)
        rail.pack_start(rail_hdr, False, False, 0)

        self._tab_list = Gtk.ListBox()
        self._tab_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._tab_list.get_style_context().add_class("cn-sidebar-nav")
        self._tab_list.set_margin_top(8)
        self._tab_list.set_margin_bottom(8)
        self._tab_rows: dict[str, Gtk.ListBoxRow] = {}

        tab_defs = [
            ("modules", "Module", "Aufgaben, Deck, Adressbuch, Notizen, Wetter", "preferences-other-symbolic"),
            (
                "appearance",
                "Theme & Darstellung",
                "Farbschema, Leiste, Zeiten",
                "preferences-desktop-theme-symbolic",
            ),
            ("calendars", "Kalenderauswahl", "Quellen, Nextcloud, .ics", "x-office-calendar-symbolic"),
            ("contacts_sync", "Adressbuch & CardDAV", "Nextcloud CardDAV, Konten", "x-office-address-book-symbolic"),
            ("notes_sync", "Notizen & Nextcloud", "Nextcloud Notes REST API", "accessories-text-editor-symbolic"),
            ("weather", "Wetter", "Orte, Warnungen, Einheit", "weather-few-clouds-symbolic"),
        ]
        optional_tabs = {"weather", "contacts_sync", "notes_sync"}
        for tab_id, label, sub, icon_name in tab_defs:
            row = Gtk.ListBoxRow()
            row.tab_id = tab_id  # type: ignore[attr-defined]
            if tab_id in optional_tabs:
                row.set_no_show_all(True)
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            hbox.set_margin_top(4)
            hbox.set_margin_bottom(4)
            ic = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.MENU)
            ic.set_valign(Gtk.Align.START)
            ic.set_margin_top(2)
            tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            tl = Gtk.Label()
            tl.set_markup(f"<b>{GLib.markup_escape_text(label)}</b>")
            tl.set_xalign(0.0)
            sl = Gtk.Label()
            sl.set_markup(f"<small>{GLib.markup_escape_text(sub)}</small>")
            sl.set_xalign(0.0)
            sl.get_style_context().add_class("dim-label")
            tbox.pack_start(tl, False, False, 0)
            tbox.pack_start(sl, False, False, 0)
            hbox.pack_start(ic, False, False, 0)
            hbox.pack_start(tbox, True, True, 0)
            row.add(hbox)
            if tab_id in optional_tabs:
                hbox.show_all()
            self._tab_rows[tab_id] = row
            self._tab_list.add(row)

        rail.pack_start(self._tab_list, False, False, 0)
        self.pack_start(rail, False, False, 0)

        # ------------------------------------------------------------------
        # RECHTER INHALTSBEREICH (Gtk.Stack fuer die vertikalen Reiter)
        # ------------------------------------------------------------------
        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self._stack.set_hhomogeneous(False)
        self._stack.set_vhomogeneous(False)
        self.pack_start(self._stack, True, True, 0)

        self._build_modules_tab()
        self._build_appearance_tab()
        self._build_calendars_tab()
        self._build_contacts_sync_tab()
        self._build_notes_sync_tab()
        self._build_weather_tab()

        self._tab_list.select_row(self._tab_rows["modules"])
        self._tab_list.connect("row-selected", self._on_tab_selected)
        self.refresh()

    def _on_destroy(self, *_args: Any) -> None:
        self._alive = False

    def select_tab(self, tab_id: str) -> None:
        row = self._tab_rows.get(tab_id)
        if row is not None and row.get_visible():
            self._tab_list.select_row(row)
            self._stack.set_visible_child_name(tab_id)

    def _sync_weather_tab_visibility(self) -> None:
        mods = self._get_store()["settings"].get("modules", {})
        tab_flags = {
            "weather": bool(mods.get("weather", False)),
            "contacts_sync": bool(mods.get("contacts", False)),
            "notes_sync": bool(mods.get("notes", False)),
        }
        active_tab = self._stack.get_visible_child_name()
        for tab_id, enabled in tab_flags.items():
            row = self._tab_rows.get(tab_id)
            if row is not None:
                row.set_visible(enabled)
            if not enabled and active_tab == tab_id:
                self._tab_list.select_row(self._tab_rows["modules"])
                self._stack.set_visible_child_name("modules")

    def _on_tab_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        tab_id = getattr(row, "tab_id", "modules")
        self._stack.set_visible_child_name(tab_id)

    def _wrap_scrollable_page(self, content: Gtk.Widget) -> Gtk.ScrolledWindow:
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_overlay_scrolling(False)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.set_margin_top(24)
        outer.set_margin_bottom(28)
        outer.set_margin_start(28)
        outer.set_margin_end(28)
        outer.pack_start(content, False, False, 0)
        scrolled.add(outer)
        return scrolled

    # ------------------------------------------------------------------
    # REITER 1: MODULE (Aufgaben, Wecker & Timer, Weltzeit)
    # ------------------------------------------------------------------
    def _build_modules_tab(self) -> None:
        mod_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        m_hdr = Gtk.Label()
        m_hdr.set_markup("<big><b>Zuschaltbare Module</b></big>")
        m_hdr.set_xalign(0.0)
        m_sub = Gtk.Label(
            label="Adressbuch, Notizen und Wetter sind standardmäßig deaktiviert und blenden bei Aktivierung eigene Einstellungsreiter ein. Deaktivierte Module werden aus der Seitenleiste ausgeblendet; bestehende Einträge bleiben erhalten."
        )
        m_sub.set_xalign(0.0)
        m_sub.set_line_wrap(True)
        m_sub.get_style_context().add_class("dim-label")
        mod_page.pack_start(m_hdr, False, False, 0)
        mod_page.pack_start(m_sub, False, False, 0)

        mod_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        mod_panel.get_style_context().add_class("cn-panel")
        mod_list = Gtk.ListBox()
        mod_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._mod_switches: dict[str, Gtk.Switch] = {}

        module_defs = [
            (
                "tasks",
                "Aufgaben & Zeitblockung",
                "Aufgabenliste mit Prioritäten, Filtern und Ein-Klick-Zeitblockung im Kalender.",
            ),
            (
                "deck",
                "Deck Kanban (Nextcloud Deck)",
                "Kanban-Boards mit Spalten, WIP-Splits („Zu klären“), Spaltengruppe, Markdown-Editor, Suche & GOA-Sync.",
            ),
            (
                "contacts",
                "Adressbuch",
                "Kontaktverwaltung mit Gruppen, Favoriten, vCard-Import/Export (.vcf) und Nextcloud-CardDAV-Abgleich (standardmäßig aus).",
            ),
            (
                "notes",
                "Notizen & Tagesjournal",
                "Markdown-Notizen mit Kategorien, Tags, anklickbaren Checklisten, Tagesjournal, .md-Export und Nextcloud-Notes-Abgleich (standardmäßig aus).",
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
            (
                "weather",
                "Wetter & Vorhersage",
                "Aktuelles Wetter, 24h- & 7-Tage-Prognose (Open-Meteo DWD ICON), Unwetterwarnungen, UV, Luftqualität & Pollenflug.",
            ),
        ]

        def on_module_switched(sw: Gtk.Switch, _pspec: Any, mod_key: str) -> None:
            if self._updating:
                return
            store = self._get_store()
            store["settings"].setdefault("modules", {})[mod_key] = sw.get_active()
            self._sync_weather_tab_visibility()
            self._on_settings_changed()

        cur_modules = self._get_store()["settings"].get("modules", {})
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
            sw.set_active(bool(cur_modules.get(mod_key, mod_key not in ("weather", "contacts", "notes"))))
            sw.connect("notify::active", on_module_switched, mod_key)
            self._mod_switches[mod_key] = sw
            row.pack_end(sw, False, False, 0)
            mod_list.add(row)

        mod_panel.pack_start(mod_list, False, False, 0)
        mod_page.pack_start(mod_panel, False, False, 0)
        self._stack.add_named(self._wrap_scrollable_page(mod_page), "modules")

    # ------------------------------------------------------------------
    # REITER 2: THEME & DARSTELLUNG
    # ------------------------------------------------------------------
    def _build_appearance_tab(self) -> None:
        theme_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        page_hdr = Gtk.Label()
        page_hdr.set_markup("<big><b>Theme &amp; Darstellung</b></big>")
        page_hdr.set_xalign(0.0)
        page_sub = Gtk.Label(
            label="Farbschema mit GTK3-Vorrang, Seitenleiste, Arbeitszeiten und Terminbeschreibungen konfigurieren."
        )
        page_sub.set_xalign(0.0)
        page_sub.set_line_wrap(True)
        page_sub.get_style_context().add_class("dim-label")
        theme_page.pack_start(page_hdr, False, False, 0)
        theme_page.pack_start(page_sub, False, False, 0)

        th_hdr = Gtk.Label()
        th_hdr.set_markup("<b>Farbschema / Theme</b>")
        th_hdr.set_xalign(0.0)
        theme_page.pack_start(th_hdr, False, False, 0)

        theme_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        theme_row.pack_start(Gtk.Label(label="Bevorzugtes Theme:"), False, False, 0)
        self._theme_combo = Gtk.ComboBoxText()
        self._theme_combo.append("system", "GTK3 / System")
        self._theme_combo.append("light", "Hell")
        self._theme_combo.append("dark", "Dunkel")
        theme_row.pack_start(self._theme_combo, False, False, 0)
        theme_page.pack_start(theme_row, False, False, 0)

        gtk3_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        gtk3_panel.get_style_context().add_class("cn-panel")
        gtk3_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        gtk3_row.set_border_width(8)
        gtk3_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        gtk3_t = Gtk.Label()
        gtk3_t.set_markup("<b>GTK3-Systemtheme priorisieren</b>")
        gtk3_t.set_xalign(0.0)
        gtk3_s = Gtk.Label(label="GTK3-Systemtheme vor Desktop-Portalen priorisieren")
        gtk3_s.set_xalign(0.0)
        gtk3_s.set_line_wrap(True)
        gtk3_s.get_style_context().add_class("dim-label")
        gtk3_txt.pack_start(gtk3_t, False, False, 0)
        gtk3_txt.pack_start(gtk3_s, False, False, 0)
        gtk3_row.pack_start(gtk3_txt, True, True, 0)
        self._gtk3_prio_switch = Gtk.Switch()
        self._gtk3_prio_switch.set_valign(Gtk.Align.CENTER)
        gtk3_row.pack_end(self._gtk3_prio_switch, False, False, 0)
        gtk3_panel.pack_start(gtk3_row, False, False, 0)
        theme_page.pack_start(gtk3_panel, False, False, 0)

        theme_page.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 4)

        sb_hdr = Gtk.Label()
        sb_hdr.set_markup("<b>Linke Seitenleiste</b>")
        sb_hdr.set_xalign(0.0)
        theme_page.pack_start(sb_hdr, False, False, 0)

        cal_count_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        cal_count_row.pack_start(Gtk.Label(label="Mini-Kalender:"), False, False, 0)
        self._cal_count_combo = Gtk.ComboBoxText()
        self._cal_count_combo.append("1", "1 Kalender (nur aktueller Monat)")
        self._cal_count_combo.append("3", "3 Kalender (Vor-, aktueller & Folgemonat)")
        cal_count_row.pack_start(self._cal_count_combo, False, False, 0)
        theme_page.pack_start(cal_count_row, False, False, 0)

        width_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        width_row.pack_start(Gtk.Label(label="Spaltenbreite:"), False, False, 0)
        self._sidebar_width_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 220, 420, 8)
        self._sidebar_width_scale.set_draw_value(False)
        self._sidebar_width_scale.set_hexpand(True)
        self._width_val_lbl = Gtk.Label(label="272 px")
        self._width_val_lbl.get_style_context().add_class("cn-mono")
        self._width_val_lbl.set_width_chars(7)
        width_reset_btn = Gtk.Button.new_with_label("Standard")
        width_row.pack_start(self._sidebar_width_scale, True, True, 0)
        width_row.pack_start(self._width_val_lbl, False, False, 0)
        width_row.pack_end(width_reset_btn, False, False, 0)
        theme_page.pack_start(width_row, False, False, 0)

        theme_page.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 4)

        wh_hdr = Gtk.Label()
        wh_hdr.set_markup("<b>Kernarbeitszeit &amp; Kalender-Optionen</b>")
        wh_hdr.set_xalign(0.0)
        theme_page.pack_start(wh_hdr, False, False, 0)

        work_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        work_row.pack_start(Gtk.Label(label="Arbeitszeiten:"), False, False, 0)
        self._ws_spin = Gtk.SpinButton.new_with_range(5, 12, 1)
        self._we_spin = Gtk.SpinButton.new_with_range(14, 22, 1)
        work_row.pack_start(self._ws_spin, False, False, 0)
        work_row.pack_start(Gtk.Label(label="bis"), False, False, 0)
        work_row.pack_start(self._we_spin, False, False, 0)
        work_row.pack_start(Gtk.Label(label="Uhr"), False, False, 0)
        theme_page.pack_start(work_row, False, False, 0)

        opts_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        opts_panel.get_style_context().add_class("cn-panel")
        opts_list = Gtk.ListBox()
        opts_list.set_selection_mode(Gtk.SelectionMode.NONE)

        def _make_switch_row(title: str, subtitle: str) -> tuple[Gtk.Box, Gtk.Switch]:
            r_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            r_box.set_border_width(8)
            txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            tl = Gtk.Label()
            tl.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>")
            tl.set_xalign(0.0)
            sl = Gtk.Label(label=subtitle)
            sl.set_xalign(0.0)
            sl.set_line_wrap(True)
            sl.get_style_context().add_class("dim-label")
            txt.pack_start(tl, False, False, 0)
            txt.pack_start(sl, False, False, 0)
            r_box.pack_start(txt, True, True, 0)
            sw_ctrl = Gtk.Switch()
            sw_ctrl.set_valign(Gtk.Align.CENTER)
            r_box.pack_end(sw_ctrl, False, False, 0)
            return r_box, sw_ctrl

        wk_row, self._collapse_weekend_switch = _make_switch_row(
            "Wochenende in der Wochenansicht einklappen",
            "Samstag und Sonntag in der Wochenansicht standardmäßig einklappen (auf Klick aufklappbar)",
        )
        off_row, self._collapse_off_switch = _make_switch_row(
            "Randzeiten einklappen",
            "Zeiten außerhalb der Kernzeiten in Tages- und Wochenansicht standardmäßig einklappen",
        )
        kw_row, self._show_kw_switch = _make_switch_row(
            "Kalenderwochen (KW) anzeigen",
            "Kalenderwochen in Monats-, Jahres- und 3-Monats-Ansicht anzeigen",
        )
        moon_row, self._show_moon_month_switch = _make_switch_row(
            "Mondphasen im Monatskalender anzeigen",
            "Tägliche Mondphase als Symbol in jeder Tageszelle der Monatsansicht einblenden",
        )
        leap_row, self._show_leap_year_switch = _make_switch_row(
            "Schaltjahr-Hinweis im Jahreskalender anzeigen",
            "Zeile über dem Jahreskalender einblenden, wenn das angezeigte Jahr ein Schaltjahr ist",
        )
        dst_row, self._show_dst_switch = _make_switch_row(
            "Zeitumstellungen im Kalender anzeigen",
            "Hinweis für Sommer- und Winterzeit in allen Kalenderansichten einblenden",
        )
        seasons_row, self._show_seasons_switch = _make_switch_row(
            "Jahreszeiten im Kalender anzeigen",
            "Frühlings-, Sommer-, Herbst- und Winteranfang in allen Kalenderansichten einblenden",
        )
        snd_row, self._sound_switch = _make_switch_row(
            "Hinweistöne aktivieren",
            "Hinweistöne für Erinnerungen, Wecker und Timer abspielen",
        )
        for opt_row in (
            wk_row,
            off_row,
            kw_row,
            moon_row,
            leap_row,
            dst_row,
            seasons_row,
            snd_row,
        ):
            opts_list.add(opt_row)
        opts_panel.pack_start(opts_list, False, False, 0)
        theme_page.pack_start(opts_panel, False, False, 0)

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

        desc_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        desc_panel.get_style_context().add_class("cn-panel")
        desc_list = Gtk.ListBox()
        desc_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._desc_switches: dict[str, Gtk.Switch] = {}
        self._desc_defs = [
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
            if self._updating:
                return
            self._get_store()["settings"][setting_key] = sw.get_active()
            self._on_settings_changed()

        for s_key, _default_val, title, sub_txt in self._desc_defs:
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
            d_sw.connect("notify::active", on_desc_switched, s_key)
            self._desc_switches[s_key] = d_sw
            d_row.pack_end(d_sw, False, False, 0)
            desc_list.add(d_row)

        desc_panel.pack_start(desc_list, False, False, 0)
        theme_page.pack_start(desc_panel, False, False, 0)

        def on_theme_combo_changed(_combo: Gtk.ComboBoxText) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["theme"] = self._theme_combo.get_active_id() or "system"
            self._on_theme_changed()

        def on_gtk3_prio_switched(sw: Gtk.Switch, _pspec: Any) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["prefer_gtk3_theme"] = sw.get_active()
            self._on_theme_changed()

        def on_cal_count_changed(_combo: Gtk.ComboBoxText) -> None:
            if self._updating:
                return
            val = 1 if self._cal_count_combo.get_active_id() == "1" else 3
            self._get_store()["settings"]["sidebar_calendar_count"] = val
            self._on_settings_changed()

        def on_sidebar_width_changed(_scale: Gtk.Scale) -> None:
            w = max(220, min(420, int(round(self._sidebar_width_scale.get_value()))))
            self._width_val_lbl.set_text(f"{w} px")
            if self._updating:
                return
            self._get_store()["settings"]["sidebar_width"] = w
            self._on_settings_changed()

        def on_sidebar_width_reset(*_args: Any) -> None:
            self._sidebar_width_scale.set_value(272)

        def on_workhours_changed(*_args: Any) -> None:
            if self._updating:
                return
            settings = self._get_store()["settings"]
            settings["workday_start_hour"] = int(self._ws_spin.get_value())
            settings["workday_end_hour"] = int(self._we_spin.get_value())
            self._on_settings_changed()

        def on_collapse_weekend_switched(sw: Gtk.Switch, _pspec: Any) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["collapse_weekend"] = sw.get_active()
            self._on_settings_changed()

        def on_collapse_off_switched(sw: Gtk.Switch, _pspec: Any) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["collapse_off_hours"] = sw.get_active()
            self._on_settings_changed()

        def on_show_kw_switched(sw: Gtk.Switch, _pspec: Any) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["show_week_numbers"] = sw.get_active()
            self._on_settings_changed()

        def on_show_moon_month_switched(sw: Gtk.Switch, _pspec: Any) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["show_moon_phases_in_month"] = sw.get_active()
            self._on_settings_changed()

        def on_show_leap_year_switched(sw: Gtk.Switch, _pspec: Any) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["show_leap_year_in_year"] = sw.get_active()
            self._on_settings_changed()

        def on_show_dst_switched(sw: Gtk.Switch, _pspec: Any) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["show_dst_changes"] = sw.get_active()
            self._on_settings_changed()

        def on_show_seasons_switched(sw: Gtk.Switch, _pspec: Any) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["show_seasons"] = sw.get_active()
            self._on_settings_changed()

        def on_sound_switched(sw: Gtk.Switch, _pspec: Any) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["sound_enabled"] = sw.get_active()
            self._on_settings_changed()

        self._theme_combo.connect("changed", on_theme_combo_changed)
        self._gtk3_prio_switch.connect("notify::active", on_gtk3_prio_switched)
        self._cal_count_combo.connect("changed", on_cal_count_changed)
        self._sidebar_width_scale.connect("value-changed", on_sidebar_width_changed)
        width_reset_btn.connect("clicked", on_sidebar_width_reset)
        self._ws_spin.connect("value-changed", on_workhours_changed)
        self._we_spin.connect("value-changed", on_workhours_changed)
        self._collapse_weekend_switch.connect("notify::active", on_collapse_weekend_switched)
        self._collapse_off_switch.connect("notify::active", on_collapse_off_switched)
        self._show_kw_switch.connect("notify::active", on_show_kw_switched)
        self._show_moon_month_switch.connect("notify::active", on_show_moon_month_switched)
        self._show_leap_year_switch.connect("notify::active", on_show_leap_year_switched)
        self._show_dst_switch.connect("notify::active", on_show_dst_switched)
        self._show_seasons_switch.connect("notify::active", on_show_seasons_switched)
        self._sound_switch.connect("notify::active", on_sound_switched)

        self._stack.add_named(self._wrap_scrollable_page(theme_page), "appearance")

    # ------------------------------------------------------------------
    # REITER 3: KALENDERAUSWAHL, NEXTCLOUD / CALDAV, GOA & MINT-27-BRIDGE
    # ------------------------------------------------------------------
    def _build_calendars_tab(self) -> None:
        cal_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        cal_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cal_hdr_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        cal_hdr = Gtk.Label()
        cal_hdr.set_markup("<big><b>Kalenderauswahl &amp; Quellen</b></big>")
        cal_hdr.set_xalign(0.0)
        cal_sub = Gtk.Label(
            label="Kalender ein- oder ausblenden, Nextcloud-/CalDAV-Konten verbinden und Daten per .ics austauschen."
        )
        cal_sub.set_xalign(0.0)
        cal_sub.set_line_wrap(True)
        cal_sub.get_style_context().add_class("dim-label")
        cal_hdr_box.pack_start(cal_hdr, False, False, 0)
        cal_hdr_box.pack_start(cal_sub, False, False, 0)
        cal_top.pack_start(cal_hdr_box, True, True, 0)

        self._sync_btn = Gtk.Button.new_with_label("Synchronisieren")
        self._sync_btn.set_valign(Gtk.Align.START)
        cal_top.pack_end(self._sync_btn, False, False, 0)
        cal_page.pack_start(cal_top, False, False, 0)

        self._sync_status_lbl = Gtk.Label()
        self._sync_status_lbl.set_xalign(0.0)
        self._sync_status_lbl.set_line_wrap(True)
        self._sync_status_lbl.set_no_show_all(True)
        cal_page.pack_start(self._sync_status_lbl, False, False, 0)

        src_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        src_panel.get_style_context().add_class("cn-panel")
        self._sources_list = Gtk.ListBox()
        self._sources_list.set_selection_mode(Gtk.SelectionMode.NONE)
        src_panel.pack_start(self._sources_list, False, False, 0)
        cal_page.pack_start(src_panel, False, False, 0)

        # System-Schnittstellen
        sys_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sys_panel.get_style_context().add_class("cn-panel")
        sys_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sys_hdr = Gtk.Label()
        sys_hdr.set_markup(
            "<small><b>System-Schnittstellen (Mint 27 Clockenstein &amp; GNOME Online Accounts)</b></small>"
        )
        sys_hdr.set_xalign(0.0)
        sys_top.pack_start(sys_hdr, True, True, 0)

        self._scan_sys_btn = Gtk.Button.new_with_label("Systemkonten erkennen")
        sys_top.pack_end(self._scan_sys_btn, False, False, 0)
        sys_panel.pack_start(sys_top, False, False, 0)

        self._sys_info_lbl = Gtk.Label()
        self._sys_info_lbl.set_xalign(0.0)
        self._sys_info_lbl.set_line_wrap(True)
        self._sys_info_lbl.set_markup(
            "<small>Erkennt automatisch Nextcloud-Konten aus <i>Online-Konten</i> (Linux Mint 22.x / älter) "
            "sowie die native <i>Clockenstein</i>-Schnittstelle unter Linux Mint 27.</small>"
        )
        sys_panel.pack_start(self._sys_info_lbl, False, False, 0)

        self._sys_results_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sys_panel.pack_start(self._sys_results_box, False, False, 0)
        cal_page.pack_start(sys_panel, False, False, 0)

        # Direkte Kalenderquelle hinzufuegen
        add_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_panel.get_style_context().add_class("cn-panel")
        ah = Gtk.Label()
        ah.set_markup(
            "<small><b>Neue Kalenderquelle hinzufügen (Nextcloud / CalDAV / WebCal / Lokal)</b></small>"
        )
        ah.set_xalign(0.0)
        add_panel.pack_start(ah, False, False, 0)

        add_row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._src_name_entry = Gtk.Entry(placeholder_text="Kalendername (z. B. Nextcloud Privat)")
        self._src_provider = Gtk.ComboBoxText()
        self._src_provider.append("caldav", "CalDAV / Nextcloud")
        self._src_provider.append("local", "Lokal (Offline)")
        self._src_provider.append("webcal", "WebCal-Abo (Nur-Lesen)")
        self._src_provider.append("google", "Google Kalender")
        self._src_provider.set_active_id("caldav")
        add_row1.pack_start(self._src_name_entry, True, True, 0)
        add_row1.pack_start(self._src_provider, False, False, 0)
        add_panel.pack_start(add_row1, False, False, 0)

        self._url_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._src_url_entry = Gtk.Entry(
            placeholder_text="Nextcloud-Server-URL (z. B. https://cloud.beispiel.de) oder direkte CalDAV-URL"
        )
        self._url_row.pack_start(self._src_url_entry, True, True, 0)
        add_panel.pack_start(self._url_row, False, False, 0)

        self._cred_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._src_user_entry = Gtk.Entry(placeholder_text="Nextcloud-Benutzername")
        self._src_pass_entry = Gtk.Entry(placeholder_text="Nextcloud-App-Passwort")
        self._src_pass_entry.set_visibility(False)
        self._src_pass_entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self._discover_btn = Gtk.Button.new_with_label("Kalender laden")
        self._discover_btn.set_tooltip_text(
            "Verfügbare Kalender automatisch vom Nextcloud-/CalDAV-Server abrufen"
        )
        self._cred_row.pack_start(self._src_user_entry, True, True, 0)
        self._cred_row.pack_start(self._src_pass_entry, True, True, 0)
        self._cred_row.pack_end(self._discover_btn, False, False, 0)
        add_panel.pack_start(self._cred_row, False, False, 0)

        self._keyring_hint_lbl = Gtk.Label()
        self._keyring_hint_lbl.set_xalign(0.0)
        self._keyring_hint_lbl.set_line_wrap(True)
        self._keyring_hint_lbl.set_markup(
            f"<small>Passwortschutz: {GLib.markup_escape_text(get_secret_backend_label())} "
            "(niemals im Klartext in store.json).</small>"
        )
        add_panel.pack_start(self._keyring_hint_lbl, False, False, 0)

        self._discovered_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        add_panel.pack_start(self._discovered_box, False, False, 0)

        add_row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._src_color = Gtk.ComboBoxText()
        for cname, chex in CALENDAR_PALETTE:
            self._src_color.append(chex, f"{cname} ({chex})")
        self._src_color.set_active(0)
        add_src_btn = Gtk.Button.new_with_label("+ Einzeln anlegen")
        add_src_btn.get_style_context().add_class("cn-primary-btn")
        add_row2.pack_start(self._src_color, False, False, 0)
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

        self._src_provider.connect("changed", self.sync_form_visibility)
        self._discover_btn.connect("clicked", self._on_discover_direct_clicked)
        self._scan_sys_btn.connect("clicked", self._on_scan_system_clicked)
        self._sync_btn.connect("clicked", lambda *_: self._trigger_sync_and_refresh())
        add_src_btn.connect("clicked", self._on_add_source)
        exp_btn.connect("clicked", self._on_export_ics)
        imp_btn.connect("clicked", self._on_import_ics)
        gen_test_btn.connect("clicked", self._on_generate_test_events)
        reset_btn.connect("clicked", self._on_reset_clicked)

        self._stack.add_named(self._wrap_scrollable_page(cal_page), "calendars")

    def _set_sync_status(self, message: str, is_error: bool = False) -> None:
        if not self._alive:
            return
        if not message:
            self._sync_status_lbl.hide()
            return
        color = "#DC2626" if is_error else "#1E8E5A"
        self._sync_status_lbl.set_markup(
            f"<small><span foreground='{color}'><b>{GLib.markup_escape_text(message)}</b></span></small>"
        )
        self._sync_status_lbl.show()

    def sync_form_visibility(self, *_args: Any) -> None:
        prov = self._src_provider.get_active_id() or "caldav"
        is_caldav = prov == "caldav"
        is_webcal = prov == "webcal"
        self._url_row.set_visible(is_caldav or is_webcal)
        self._cred_row.set_visible(is_caldav)
        self._keyring_hint_lbl.set_visible(is_caldav)
        if is_webcal:
            self._src_url_entry.set_placeholder_text(
                "WebCal- / .ics-Feed-URL (z. B. https://…/kalender.ics)"
            )
        else:
            self._src_url_entry.set_placeholder_text(
                "Nextcloud-Server-URL (z. B. https://cloud.beispiel.de) oder direkte CalDAV-URL"
            )

    @staticmethod
    def _clear_box(box: Gtk.Box) -> None:
        for child in box.get_children():
            box.remove(child)

    def _source_already_exists(self, remote_url: str, mint_cal_id: str = "") -> bool:
        norm_url = remote_url.strip().rstrip("/")
        for s in self._get_store().get("sources", []):
            if norm_url and str(s.get("remote_url") or "").strip().rstrip("/") == norm_url:
                return True
            if mint_cal_id and str(s.get("mint_calendar_id") or "") == mint_cal_id:
                return True
        return False

    def _trigger_sync_and_refresh(self, source_ids: set[str] | None = None) -> None:
        self._sync_btn.set_sensitive(False)
        self._set_sync_status("Synchronisiere Kalender…")

        def _done(summary: str) -> None:
            if not self._alive:
                return
            self._sync_btn.set_sensitive(True)
            is_err = "fehlgeschlagen" in summary.lower()
            self._set_sync_status(summary, is_error=is_err)
            self.refresh()

        self._on_sync_calendars(on_done=_done, silent=False, source_ids=source_ids)

    def _add_discovered_caldav_source(
        self,
        cal_item: dict[str, Any],
        *,
        username: str,
        password: str,
        sync_backend: str,
        goa_object_path: str = "",
    ) -> None:
        cal_url = str(cal_item.get("url") or "").strip()
        if not cal_url:
            return
        if self._source_already_exists(cal_url):
            self._set_sync_status(
                f"Kalender „{cal_item.get('name', cal_url)}“ ist bereits eingebunden."
            )
            return

        new_id = f"cal_{uuid.uuid4().hex[:8]}"
        new_src: dict[str, Any] = {
            "id": new_id,
            "name": str(cal_item.get("name") or "Nextcloud"),
            "provider": "caldav",
            "color": normalize_hex_color(cal_item.get("color")),
            "visible": True,
            "read_only": bool(cal_item.get("read_only", False)),
            "sync_status": "syncing",
            "remote_url": cal_url,
            "username": username,
            "sync_backend": sync_backend,
            "supported_components": list(cal_item.get("supported_components") or ["VEVENT", "VTODO"]),
        }
        if goa_object_path:
            new_src["goa_object_path"] = goa_object_path
        elif password:
            store_source_password(new_id, password, label=new_src["name"])

        self._get_store()["sources"].append(new_src)
        self._on_settings_changed()
        self.refresh()
        self._trigger_sync_and_refresh(source_ids={new_id})

    def _render_discovered_caldav_list(
        self,
        target_box: Gtk.Box,
        calendars: list[dict[str, Any]],
        *,
        username: str,
        password: str,
        sync_backend: str,
        goa_object_path: str = "",
    ) -> None:
        self._clear_box(target_box)
        for cal in calendars:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            dot_col = normalize_hex_color(cal.get("color"))
            comps = {
                str(c).upper() for c in (cal.get("supported_components") or ["VEVENT", "VTODO"])
            }
            if "VEVENT" in comps and "VTODO" in comps:
                comp_badge = " · Termine & Aufgaben"
            elif "VTODO" in comps:
                comp_badge = " · Aufgaben"
            else:
                comp_badge = " · Termine"
            ro_badge = " · Nur-Lesen" if cal.get("read_only") else " · Voller Sync"
            lbl = Gtk.Label()
            lbl.set_xalign(0.0)
            lbl.set_markup(
                f"<span foreground='{dot_col}'>●</span> <b>{GLib.markup_escape_text(str(cal.get('name', 'Kalender')))}</b>"
                f"<small>{comp_badge}{ro_badge}</small>"
            )
            row.pack_start(lbl, True, True, 0)

            already = self._source_already_exists(str(cal.get("url") or ""))
            btn = Gtk.Button.new_with_label("Eingebunden" if already else "+ Einbinden")
            btn.set_sensitive(not already)
            if not already:
                btn.get_style_context().add_class("cn-primary-btn")

                def _on_bind(b: Gtk.Button, item: dict[str, Any] = cal) -> None:
                    self._add_discovered_caldav_source(
                        item,
                        username=username,
                        password=password,
                        sync_backend=sync_backend,
                        goa_object_path=goa_object_path,
                    )
                    b.set_label("Eingebunden")
                    b.set_sensitive(False)

                btn.connect("clicked", _on_bind)
            row.pack_end(btn, False, False, 0)
            target_box.pack_start(row, False, False, 0)
        target_box.show_all()

    def _on_discover_direct_clicked(self, *_args: Any) -> None:
        raw_url = self._src_url_entry.get_text().strip()
        username = self._src_user_entry.get_text().strip()
        password = self._src_pass_entry.get_text()
        try:
            clean_url = validate_remote_url(raw_url)
        except SyncError as exc:
            self._set_sync_status(str(exc), is_error=True)
            return

        self._discover_btn.set_sensitive(False)
        self._set_sync_status("Suche Nextcloud-/CalDAV-Kalender…")

        def _worker() -> None:
            try:
                found = discover_caldav_calendars(clean_url, username, password)

                def _ok() -> bool:
                    if not self._alive:
                        return False
                    self._discover_btn.set_sensitive(True)
                    self._render_discovered_caldav_list(
                        self._discovered_box,
                        found,
                        username=username,
                        password=password,
                        sync_backend="direct",
                    )
                    self._set_sync_status(f"{len(found)} Kalender auf dem Server gefunden.")
                    return False

                GLib.idle_add(_ok)
            except SyncError as exc:
                err_msg = str(exc)

                def _err() -> bool:
                    if not self._alive:
                        return False
                    self._discover_btn.set_sensitive(True)
                    self._set_sync_status(err_msg, is_error=True)
                    return False

                GLib.idle_add(_err)

        threading.Thread(target=_worker, daemon=True, name="clockenstein-caldav-discover").start()

    def _on_scan_system_clicked(self, *_args: Any) -> None:
        self._scan_sys_btn.set_sensitive(False)
        self._set_sync_status("Prüfe Mint-27-Clockenstein-Schnittstelle & GNOME Online Accounts…")

        def _worker() -> None:
            mint_info = detect_mint_clockenstein_service()
            mint_cals = discover_mint_clockenstein_calendars() if mint_info.get("available") else []
            goa_accounts = discover_goa_accounts()

            def _render_sys() -> bool:
                if not self._alive:
                    return False
                self._scan_sys_btn.set_sensitive(True)
                self._clear_box(self._sys_results_box)

                status_parts: list[str] = []
                if mint_info.get("available"):
                    bus_txt = ", ".join(mint_info.get("bus_names") or []) or "Lokaler Speicher"
                    status_parts.append(f"Mint 27 Clockenstein erkannt ({bus_txt})")
                else:
                    status_parts.append("Mint 27 Clockenstein: nicht auf diesem System aktiv")

                if goa_accounts:
                    status_parts.append(
                        f"GNOME Online Accounts: {len(goa_accounts)} Konto/Konten gefunden"
                    )
                else:
                    status_parts.append("GNOME Online Accounts: kein Nextcloud-/CalDAV-Konto gefunden")

                self._sys_info_lbl.set_markup(
                    f"<small>{GLib.markup_escape_text(' · '.join(status_parts))}</small>"
                )

                for mcal in mint_cals:
                    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    dot_col = normalize_hex_color(mcal.get("color"))
                    lbl = Gtk.Label()
                    lbl.set_xalign(0.0)
                    lbl.set_markup(
                        f"<span foreground='{dot_col}'>●</span> <b>{GLib.markup_escape_text(mcal['name'])}</b> "
                        "<small>(Mint 27 Clockenstein)</small>"
                    )
                    row.pack_start(lbl, True, True, 0)
                    already = self._source_already_exists(
                        mcal.get("url", ""), mcal.get("remote_calendar_id", "")
                    )
                    btn = Gtk.Button.new_with_label("Eingebunden" if already else "+ Übernehmen")
                    btn.set_sensitive(not already)
                    if not already:
                        btn.get_style_context().add_class("cn-primary-btn")

                        def _bind_mint(b: Gtk.Button, mc: dict[str, Any] = mcal) -> None:
                            new_id = f"cal_{uuid.uuid4().hex[:8]}"
                            has_url = bool(mc.get("url"))
                            new_src: dict[str, Any] = {
                                "id": new_id,
                                "name": mc["name"],
                                "provider": "caldav" if has_url else mc.get("provider", "caldav"),
                                "color": normalize_hex_color(mc.get("color")),
                                "visible": True,
                                "read_only": not has_url,
                                "sync_status": "syncing",
                                "remote_url": mc.get("url", ""),
                                "username": mc.get("username", ""),
                                "sync_backend": "mint_clockenstein",
                                "mint_db_path": mc.get("db_path", ""),
                                "mint_calendar_id": mc.get("remote_calendar_id", ""),
                            }
                            self._get_store()["sources"].append(new_src)
                            self._on_settings_changed()
                            self.refresh()
                            b.set_label("Eingebunden")
                            b.set_sensitive(False)
                            self._trigger_sync_and_refresh(source_ids={new_id})

                        btn.connect("clicked", _bind_mint)
                    row.pack_end(btn, False, False, 0)
                    self._sys_results_box.pack_start(row, False, False, 0)

                for acc in goa_accounts:
                    acc_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                    acc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    acc_lbl = Gtk.Label()
                    acc_lbl.set_xalign(0.0)
                    acc_lbl.set_markup(
                        f"<b>{GLib.markup_escape_text(acc['provider_name'])}</b> · "
                        f"<small>{GLib.markup_escape_text(acc['presentation_identity'])} (GOA)</small>"
                    )
                    acc_row.pack_start(acc_lbl, True, True, 0)

                    load_goa_btn = Gtk.Button.new_with_label("Kalender laden")
                    goa_cals_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                    goa_cals_box.set_margin_start(14)

                    def _on_load_goa(
                        btn_ref: Gtk.Button,
                        account: dict[str, Any] = acc,
                        target_box: Gtk.Box = goa_cals_box,
                    ) -> None:
                        uri = account.get("caldav_uri", "")
                        if not uri:
                            self._set_sync_status(
                                "Dieses GOA-Konto stellt keine CalDAV-Adresse bereit.",
                                is_error=True,
                            )
                            return
                        btn_ref.set_sensitive(False)
                        self._set_sync_status(
                            f"Lade Kalender aus GOA-Konto {account['presentation_identity']}…"
                        )

                        def _goa_worker() -> None:
                            try:
                                pwd = get_goa_password(account["goa_object_path"])
                                cals = discover_caldav_calendars(uri, account["username"], pwd)

                                def _goa_ok() -> bool:
                                    if not self._alive:
                                        return False
                                    btn_ref.set_sensitive(True)
                                    self._render_discovered_caldav_list(
                                        target_box,
                                        cals,
                                        username=account["username"],
                                        password="",
                                        sync_backend="goa",
                                        goa_object_path=account["goa_object_path"],
                                    )
                                    self._set_sync_status(
                                        f"{len(cals)} Nextcloud-Kalender über GNOME Online Accounts geladen."
                                    )
                                    return False

                                GLib.idle_add(_goa_ok)
                            except SyncError as exc:
                                err_txt = str(exc)

                                def _goa_err() -> bool:
                                    if not self._alive:
                                        return False
                                    btn_ref.set_sensitive(True)
                                    self._set_sync_status(err_txt, is_error=True)
                                    return False

                                GLib.idle_add(_goa_err)

                        threading.Thread(
                            target=_goa_worker, daemon=True, name="clockenstein-goa-discover"
                        ).start()

                    load_goa_btn.connect("clicked", _on_load_goa)
                    acc_row.pack_end(load_goa_btn, False, False, 0)
                    acc_box.pack_start(acc_row, False, False, 0)
                    acc_box.pack_start(goa_cals_box, False, False, 0)
                    self._sys_results_box.pack_start(acc_box, False, False, 0)

                self._sys_results_box.show_all()
                self._set_sync_status("System-Schnittstellen geprüft.")
                return False

            GLib.idle_add(_render_sys)

        threading.Thread(target=_worker, daemon=True, name="clockenstein-sys-scan").start()

    # ------------------------------------------------------------------
    # REITER 4: WETTER (nur sichtbar, wenn Modul Wetter aktiviert ist)
    # ------------------------------------------------------------------
    def _build_weather_tab(self) -> None:
        w_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        w_hdr = Gtk.Label()
        w_hdr.set_markup("<big><b>Wetter-Einstellungen</b></big>")
        w_hdr.set_xalign(0.0)
        w_sub = Gtk.Label(
            label="Kalender-Vorschau, DWD-Unwetterwarnungen (Open-Meteo / Bright Sky), Temperatureinheit und gespeicherte Standorte verwalten."
        )
        w_sub.set_xalign(0.0)
        w_sub.set_line_wrap(True)
        w_sub.get_style_context().add_class("dim-label")
        w_page.pack_start(w_hdr, False, False, 0)
        w_page.pack_start(w_sub, False, False, 0)

        w_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        w_panel.get_style_context().add_class("cn-panel")
        w_list = Gtk.ListBox()
        w_list.set_selection_mode(Gtk.SelectionMode.NONE)

        def _make_w_row(title: str, sub: str) -> tuple[Gtk.Box, Gtk.Switch]:
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            r.set_border_width(8)
            tb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            tl = Gtk.Label()
            tl.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>")
            tl.set_xalign(0.0)
            sl = Gtk.Label(label=sub)
            sl.set_xalign(0.0)
            sl.set_line_wrap(True)
            sl.get_style_context().add_class("dim-label")
            tb.pack_start(tl, False, False, 0)
            tb.pack_start(sl, False, False, 0)
            r.pack_start(tb, True, True, 0)
            sw = Gtk.Switch()
            sw.set_valign(Gtk.Align.CENTER)
            r.pack_end(sw, False, False, 0)
            return r, sw

        cal_row, self._weather_cal_switch = _make_w_row(
            "Kompakte Wetter-Vorschau im Kalender",
            "Zeigt die 7-Tage-Vorhersage des Standard-Standorts in Tages-, Wochen- und Monatsansicht an.",
        )
        al_row, self._weather_alerts_switch = _make_w_row(
            "Unwetterwarnungen als Desktop-Benachrichtigung",
            "Informiert automatisch über neue DWD- oder Unwetterwarnungen am Standard-Standort.",
        )
        w_list.add(cal_row)
        w_list.add(al_row)
        w_panel.pack_start(w_list, False, False, 0)
        w_page.pack_start(w_panel, False, False, 0)

        combo_grid = Gtk.Grid(column_spacing=16, row_spacing=10)
        combo_grid.attach(Gtk.Label(label="Mindest-Warnstufe:", xalign=0.0), 0, 0, 1, 1)
        self._weather_sev_combo = Gtk.ComboBoxText()
        self._weather_sev_combo.append("minor", "Alle Hinweise (ab Stufe 1)")
        self._weather_sev_combo.append("moderate", "Markante Warnungen (ab Stufe 2)")
        self._weather_sev_combo.append("severe", "Unwetterwarnungen (ab Stufe 3)")
        self._weather_sev_combo.append("extreme", "Extreme Unwetter (nur Stufe 4)")
        combo_grid.attach(self._weather_sev_combo, 1, 0, 1, 1)

        combo_grid.attach(Gtk.Label(label="Temperatureinheit:", xalign=0.0), 0, 1, 1, 1)
        self._weather_unit_combo = Gtk.ComboBoxText()
        self._weather_unit_combo.append("celsius", "Grad Celsius (°C)")
        self._weather_unit_combo.append("fahrenheit", "Grad Fahrenheit (°F)")
        combo_grid.attach(self._weather_unit_combo, 1, 1, 1, 1)
        w_page.pack_start(combo_grid, False, False, 0)

        w_page.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 4)

        loc_hdr = Gtk.Label()
        loc_hdr.set_markup("<b>Gespeicherte Standorte</b>")
        loc_hdr.set_xalign(0.0)
        w_page.pack_start(loc_hdr, False, False, 0)

        loc_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        loc_panel.get_style_context().add_class("cn-panel")
        self._weather_locs_list = Gtk.ListBox()
        self._weather_locs_list.set_selection_mode(Gtk.SelectionMode.NONE)
        loc_panel.pack_start(self._weather_locs_list, False, False, 0)
        w_page.pack_start(loc_panel, False, False, 0)

        add_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._w_search_entry = Gtk.Entry()
        self._w_search_entry.set_placeholder_text("Neuen Standort suchen (z. B. Hamburg, Köln, Zürich)…")
        self._w_search_entry.connect("activate", self._on_settings_weather_search)
        w_go_btn = Gtk.Button.new_with_label("Suchen")
        w_go_btn.get_style_context().add_class("cn-primary-btn")
        w_go_btn.connect("clicked", self._on_settings_weather_search)
        add_box.pack_start(self._w_search_entry, True, True, 0)
        add_box.pack_end(w_go_btn, False, False, 0)
        w_page.pack_start(add_box, False, False, 0)

        self._w_search_status = Gtk.Label()
        self._w_search_status.set_xalign(0.0)
        self._w_search_status.get_style_context().add_class("dim-label")
        w_page.pack_start(self._w_search_status, False, False, 0)

        self._w_search_results = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        w_page.pack_start(self._w_search_results, False, False, 0)

        def on_w_cal_switched(sw: Gtk.Switch, _pspec: Any) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["weather_show_in_calendar"] = sw.get_active()
            self._on_settings_changed()

        def on_w_alerts_switched(sw: Gtk.Switch, _pspec: Any) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["weather_alerts_enabled"] = sw.get_active()
            self._on_settings_changed()

        def on_w_sev_changed(_combo: Gtk.ComboBoxText) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["weather_alert_min_severity"] = (
                self._weather_sev_combo.get_active_id() or "moderate"
            )
            self._on_settings_changed()

        def on_w_unit_changed(_combo: Gtk.ComboBoxText) -> None:
            if self._updating:
                return
            self._get_store()["settings"]["weather_unit"] = (
                self._weather_unit_combo.get_active_id() or "celsius"
            )
            self._on_settings_changed()

        self._weather_cal_switch.connect("notify::active", on_w_cal_switched)
        self._weather_alerts_switch.connect("notify::active", on_w_alerts_switched)
        self._weather_sev_combo.connect("changed", on_w_sev_changed)
        self._weather_unit_combo.connect("changed", on_w_unit_changed)

        self._stack.add_named(self._wrap_scrollable_page(w_page), "weather")

    def _on_settings_weather_search(self, *_args: Any) -> None:
        q = self._w_search_entry.get_text().strip()
        if len(q) < 2:
            self._w_search_status.set_text("Bitte mindestens 2 Zeichen eingeben.")
            return
        self._w_search_status.set_text(f"Suche nach „{q}“…")

        def _worker() -> None:
            try:
                hits = search_weather_locations(q)
                err = ""
            except Exception as exc:
                hits = []
                err = f"Suche fehlgeschlagen: {exc}"

            def _render() -> bool:
                if not self._alive:
                    return False
                self._clear_box(self._w_search_results)
                if err:
                    self._w_search_status.set_text(err)
                    return False
                if not hits:
                    self._w_search_status.set_text("Keine Orte gefunden.")
                    return False
                self._w_search_status.set_text(f"{len(hits)} Orte gefunden:")
                for item in hits[:6]:
                    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    sub = ", ".join(p for p in [item.get("admin1"), item.get("country")] if p)
                    lbl = Gtk.Label()
                    lbl.set_markup(
                        f"<b>{GLib.markup_escape_text(item['name'])}</b>"
                        + (f" <small>({GLib.markup_escape_text(sub)})</small>" if sub else "")
                    )
                    lbl.set_xalign(0.0)
                    btn = Gtk.Button.new_with_label("+ Hinzufügen")
                    btn.connect("clicked", self._on_settings_add_weather_loc, item)
                    row.pack_start(lbl, True, True, 0)
                    row.pack_end(btn, False, False, 0)
                    self._w_search_results.pack_start(row, False, False, 0)
                self._w_search_results.show_all()
                return False

            GLib.idle_add(_render)

        threading.Thread(target=_worker, daemon=True, name="clockenstein-settings-geo").start()

    def _on_settings_add_weather_loc(self, _btn: Gtk.Button, loc: dict[str, Any]) -> None:
        store = self._get_store()
        locs = store.setdefault("weather_locations", [])
        if not any(existing.get("id") == loc["id"] for existing in locs):
            new_loc = dict(loc)
            new_loc["is_default"] = len(locs) == 0
            locs.append(new_loc)
        self._w_search_entry.set_text("")
        self._w_search_status.set_text(f"Standort „{loc['name']}“ hinzugefügt.")
        self._clear_box(self._w_search_results)
        self._on_settings_changed()
        self.refresh()

    def _on_settings_set_default_weather_loc(self, _btn: Gtk.Button, loc_id: str) -> None:
        locs = self._get_store().setdefault("weather_locations", [])
        for loc in locs:
            loc["is_default"] = loc.get("id") == loc_id
        self._on_settings_changed()
        self.refresh()

    def _on_settings_remove_weather_loc(self, _btn: Gtk.Button, loc_id: str) -> None:
        store = self._get_store()
        locs = store.setdefault("weather_locations", [])
        if len(locs) <= 1:
            return
        remaining = [loc for loc in locs if loc.get("id") != loc_id]
        if remaining and not any(loc.get("is_default") for loc in remaining):
            remaining[0]["is_default"] = True
        store["weather_locations"] = remaining
        self._on_settings_changed()
        self.refresh()

    def _on_toggle_visible(self, sw: Gtk.Switch, _pspec: Any, source_id: str) -> None:
        if self._updating:
            return
        for src in self._get_store()["sources"]:
            if src["id"] == source_id:
                src["visible"] = sw.get_active()
        self._on_settings_changed()

    def _on_toggle_offline(self, _btn: Gtk.Button, source_id: str) -> None:
        going_online = False
        for src in self._get_store()["sources"]:
            if src["id"] == source_id:
                if src.get("sync_status") in ("offline_readonly", "error"):
                    src["sync_status"] = "syncing"
                    src.pop("error_message", None)
                    going_online = True
                else:
                    src["sync_status"] = "offline_readonly"
        self._on_settings_changed()
        self.refresh()
        if going_online:
            self._trigger_sync_and_refresh(source_ids={source_id})

    def _on_delete_source(self, _btn: Gtk.Button, source_id: str) -> None:
        store = self._get_store()
        delete_source_password(source_id)
        store["sources"] = [s for s in store["sources"] if s["id"] != source_id]
        store["events"] = [e for e in store["events"] if e.get("calendar_id") != source_id]
        store["tasks"] = [t for t in store.get("tasks", []) if t.get("calendar_id") != source_id]
        self._on_settings_changed()
        self.refresh()

    def _on_add_source(self, *_args: Any) -> None:
        name = self._src_name_entry.get_text().strip()
        if not name:
            self._set_sync_status("Bitte einen Kalendernamen eingeben.", is_error=True)
            return
        prov = self._src_provider.get_active_id() or "local"
        raw_url = self._src_url_entry.get_text().strip()
        username = self._src_user_entry.get_text().strip()
        password = self._src_pass_entry.get_text()

        clean_url = ""
        if prov in ("caldav", "webcal"):
            try:
                clean_url = validate_remote_url(raw_url)
            except SyncError as exc:
                self._set_sync_status(str(exc), is_error=True)
                return

        new_id = f"cal_{uuid.uuid4().hex[:8]}"
        new_src: dict[str, Any] = {
            "id": new_id,
            "name": name,
            "provider": prov,
            "color": normalize_hex_color(self._src_color.get_active_id()),
            "visible": True,
            "read_only": prov == "webcal",
            "sync_status": "local" if prov == "local" else "syncing",
            "remote_url": clean_url,
        }
        if prov == "caldav":
            new_src["username"] = username
            new_src["sync_backend"] = "direct"
            if password:
                store_source_password(new_id, password, label=name)

        self._get_store()["sources"].append(new_src)
        self._src_name_entry.set_text("")
        self._src_url_entry.set_text("")
        self._src_user_entry.set_text("")
        self._src_pass_entry.set_text("")
        self._on_settings_changed()
        self.refresh()
        if prov in ("caldav", "webcal"):
            self._trigger_sync_and_refresh(source_ids={new_id})
        else:
            self._set_sync_status(f"Kalender „{name}“ angelegt.")

    def _on_export_ics(self, *_args: Any) -> None:
        fc = Gtk.FileChooserDialog(
            title="Kalender als .ics exportieren",
            parent=self._parent_window,
            action=Gtk.FileChooserAction.SAVE,
        )
        fc.add_buttons("Abbrechen", Gtk.ResponseType.CANCEL, "Speichern", Gtk.ResponseType.OK)
        fc.set_current_name("clockenstein-ng.ics")
        if fc.run() == Gtk.ResponseType.OK:
            filename = fc.get_filename()
            if filename:
                try:
                    store = self._get_store()
                    with open(filename, "w", encoding="utf-8") as fh:
                        fh.write(export_ics(store["events"], tasks=store.get("tasks", [])))
                    self._set_sync_status("Kalender und Aufgaben erfolgreich als .ics exportiert.")
                except OSError as exc:
                    self._set_sync_status(f"Export fehlgeschlagen: {exc}", is_error=True)
        fc.destroy()

    def _on_import_ics(self, *_args: Any) -> None:
        fc = Gtk.FileChooserDialog(
            title=".ics-Datei importieren",
            parent=self._parent_window,
            action=Gtk.FileChooserAction.OPEN,
        )
        fc.add_buttons("Abbrechen", Gtk.ResponseType.CANCEL, "Öffnen", Gtk.ResponseType.OK)
        if fc.run() == Gtk.ResponseType.OK:
            filename = fc.get_filename()
            if filename:
                try:
                    store = self._get_store()
                    target = next(
                        (s["id"] for s in store["sources"] if not s.get("read_only")),
                        store["sources"][0]["id"],
                    )
                    with open(filename, "r", encoding="utf-8", errors="ignore") as fh:
                        raw_ics = fh.read(10 * 1024 * 1024)
                    imported_events, imported_tasks = import_ics_components(raw_ics, target)
                    store["events"].extend(imported_events)
                    store.setdefault("tasks", []).extend(imported_tasks)
                    self._on_settings_changed()
                    self.refresh()
                    self._set_sync_status(
                        f"{len(imported_events)} Termine und {len(imported_tasks)} Aufgaben importiert."
                    )
                except OSError as exc:
                    self._set_sync_status(f"Import fehlgeschlagen: {exc}", is_error=True)
        fc.destroy()

    def _on_generate_test_events(self, *_args: Any) -> None:
        store = self._get_store()
        extra = generate_random_test_events(store.get("sources", []), count=12)
        store["events"].extend(extra)
        self._on_settings_changed()
        self.refresh()
        self._set_sync_status(f"{len(extra)} zufällige Testtermine hinzugefügt.")

    def _on_reset_clicked(self, *_args: Any) -> None:
        self._on_reset_demo()
        self.refresh()
        self._set_sync_status("Beispieldaten wurden zurückgesetzt.")

    def refresh(self) -> None:
        if not self._alive:
            return
        self._updating = True
        try:
            store = self._get_store()
            settings = store["settings"]
            mods = settings.get("modules", {})
            for mk, sw in self._mod_switches.items():
                sw.set_active(bool(mods.get(mk, mk not in ("weather", "contacts", "notes"))))
            self._theme_combo.set_active_id(settings.get("theme", "system"))
            self._gtk3_prio_switch.set_active(bool(settings.get("prefer_gtk3_theme", True)))
            cnt = 1 if int(settings.get("sidebar_calendar_count", 3)) == 1 else 3
            self._cal_count_combo.set_active_id(str(cnt))
            sb_w = max(220, min(420, int(settings.get("sidebar_width", 272))))
            self._sidebar_width_scale.set_value(sb_w)
            self._width_val_lbl.set_text(f"{sb_w} px")
            self._ws_spin.set_value(int(settings.get("workday_start_hour", 8)))
            self._we_spin.set_value(int(settings.get("workday_end_hour", 18)))
            self._collapse_weekend_switch.set_active(bool(settings.get("collapse_weekend", False)))
            self._collapse_off_switch.set_active(bool(settings.get("collapse_off_hours", False)))
            self._show_kw_switch.set_active(bool(settings.get("show_week_numbers", True)))
            self._show_moon_month_switch.set_active(
                bool(settings.get("show_moon_phases_in_month", False))
            )
            self._show_leap_year_switch.set_active(
                bool(settings.get("show_leap_year_in_year", False))
            )
            self._show_dst_switch.set_active(bool(settings.get("show_dst_changes", False)))
            self._show_seasons_switch.set_active(bool(settings.get("show_seasons", False)))
            self._sound_switch.set_active(bool(settings.get("sound_enabled", True)))
            for s_key, default_val, _title, _sub in self._desc_defs:
                self._desc_switches[s_key].set_active(bool(settings.get(s_key, default_val)))

            # Wetter-Einstellungen synchronisieren
            self._weather_cal_switch.set_active(bool(settings.get("weather_show_in_calendar", True)))
            self._weather_alerts_switch.set_active(bool(settings.get("weather_alerts_enabled", True)))
            self._weather_sev_combo.set_active_id(str(settings.get("weather_alert_min_severity", "moderate")))
            self._weather_unit_combo.set_active_id(str(settings.get("weather_unit", "celsius")))
            self._sync_weather_tab_visibility()

            for child in self._weather_locs_list.get_children():
                self._weather_locs_list.remove(child)
            w_locs = store.get("weather_locations") or []
            for loc in w_locs:
                w_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                w_row.set_border_width(8)
                sub = ", ".join(p for p in [loc.get("admin1"), loc.get("country")] if p)
                star = "★ " if loc.get("is_default") else ""
                wl = Gtk.Label()
                wl.set_markup(
                    f"<b>{star}{GLib.markup_escape_text(str(loc.get('name', 'Ort')))}</b>"
                    + (f"  <small>{GLib.markup_escape_text(sub)}</small>" if sub else "")
                )
                wl.set_xalign(0.0)
                w_row.pack_start(wl, True, True, 0)
                if not loc.get("is_default"):
                    def_b = Gtk.Button.new_with_label("Als Standard")
                    def_b.connect("clicked", self._on_settings_set_default_weather_loc, loc["id"])
                    w_row.pack_start(def_b, False, False, 0)
                else:
                    def_lbl = Gtk.Label()
                    def_lbl.set_markup("<small><b>Standard</b></small>")
                    def_lbl.get_style_context().add_class("dim-label")
                    w_row.pack_start(def_lbl, False, False, 0)
                if len(w_locs) > 1:
                    rm_b = Gtk.Button.new_with_label("Entfernen")
                    rm_b.connect("clicked", self._on_settings_remove_weather_loc, loc["id"])
                    w_row.pack_end(rm_b, False, False, 0)
                self._weather_locs_list.add(w_row)
            self._weather_locs_list.show_all()

            for child in self._sources_list.get_children():
                self._sources_list.remove(child)

            events = store.get("events", [])
            sources = store.get("sources", [])
            backend_labels = {
                "goa": "GOA",
                "mint_clockenstein": "Mint 27",
                "direct": "CalDAV",
            }
            for src in sources:
                count = sum(1 for e in events if e.get("calendar_id") == src["id"])
                status = str(src.get("sync_status", "local"))
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                row.set_border_width(8)

                info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                dot_col = normalize_hex_color(src.get("color"))
                n_lbl = Gtk.Label()
                n_lbl.set_markup(
                    f"<span foreground='{dot_col}'>●</span> <b>{GLib.markup_escape_text(str(src.get('name', 'Kalender')))}</b>"
                )
                n_lbl.set_xalign(0.0)
                if status == "offline_readonly":
                    status_txt = "<span foreground='#D97706'>Offline · Nur-Lesen-Cache</span>"
                elif status == "error":
                    status_txt = "<span foreground='#DC2626'>Fehler / Anmeldung prüfen</span>"
                elif status == "syncing":
                    status_txt = "<span foreground='#2563EB'>Synchronisiere…</span>"
                elif status == "local":
                    status_txt = "Lokal"
                else:
                    status_txt = "<span foreground='#1E8E5A'>Verbunden</span>"

                prov_txt = GLib.markup_escape_text(str(src.get("provider", "local")))
                b_tag = backend_labels.get(str(src.get("sync_backend") or ""), "")
                via_txt = f" ({b_tag})" if b_tag else ""
                m_lbl = Gtk.Label()
                m_lbl.set_markup(
                    f"<small>{prov_txt}{via_txt} · <tt>{count} Termine</tt> · {status_txt}</small>"
                )
                m_lbl.set_xalign(0.0)
                info.pack_start(n_lbl, False, False, 0)
                info.pack_start(m_lbl, False, False, 0)

                err_detail = str(src.get("error_message") or "").strip()
                if err_detail:
                    err_lbl = Gtk.Label()
                    err_lbl.set_xalign(0.0)
                    err_lbl.set_line_wrap(True)
                    err_lbl.set_markup(
                        f"<small><span foreground='#DC2626'>{GLib.markup_escape_text(err_detail)}</span></small>"
                    )
                    info.pack_start(err_lbl, False, False, 0)

                row.pack_start(info, True, True, 0)

                vis_sw = Gtk.Switch()
                vis_sw.set_valign(Gtk.Align.CENTER)
                vis_sw.set_tooltip_text("Kalender ein- oder ausblenden")
                vis_sw.set_active(bool(src.get("visible", True)))
                vis_sw.connect("notify::active", self._on_toggle_visible, src["id"])
                row.pack_start(vis_sw, False, False, 0)

                if src.get("provider") != "local":
                    off_btn = Gtk.Button.new_with_label(
                        "Verbinden" if status in ("offline_readonly", "error") else "Offline-Cache"
                    )
                    off_btn.connect("clicked", self._on_toggle_offline, src["id"])
                    row.pack_start(off_btn, False, False, 0)

                if len(sources) > 1:
                    del_btn = Gtk.Button.new_with_label("Entfernen")
                    del_btn.connect("clicked", self._on_delete_source, src["id"])
                    row.pack_end(del_btn, False, False, 0)

                self._sources_list.add(row)
            self._sources_list.show_all()
            self._refresh_contacts_sources_list()
            self._refresh_notes_sources_list()
            self.sync_form_visibility()
        finally:
            self._updating = False

    # ------------------------------------------------------------------
    # REITER: ADRESSBUCH & CARDDAV
    # ------------------------------------------------------------------
    def _build_contacts_sync_tab(self) -> None:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        hdr = Gtk.Label()
        hdr.set_markup("<big><b>Adressbuch &amp; CardDAV</b></big>")
        hdr.set_xalign(0.0)
        sub = Gtk.Label(
            label=f"Verbinden Sie Nextcloud- oder Standard-CardDAV-Adressbücher für Zwei-Wege-Synchronisation. Passwörter werden sicher gespeichert ({get_secret_backend_label()})."
        )
        sub.set_xalign(0.0)
        sub.set_line_wrap(True)
        sub.get_style_context().add_class("dim-label")
        page.pack_start(hdr, False, False, 0)
        page.pack_start(sub, False, False, 0)

        self._contacts_sync_status = Gtk.Label(label="")
        self._contacts_sync_status.set_xalign(0.0)
        self._contacts_sync_status.set_line_wrap(True)
        page.pack_start(self._contacts_sync_status, False, False, 0)

        src_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        src_panel.get_style_context().add_class("cn-panel")
        slbl = Gtk.Label()
        slbl.set_markup("<b>Konfigurierte Adressbücher</b>")
        slbl.set_xalign(0.0)
        src_panel.pack_start(slbl, False, False, 0)
        self._contact_sources_list = Gtk.ListBox()
        self._contact_sources_list.set_selection_mode(Gtk.SelectionMode.NONE)
        src_panel.pack_start(self._contact_sources_list, False, False, 0)
        page.pack_start(src_panel, False, False, 0)

        form_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        form_panel.get_style_context().add_class("cn-panel")
        flbl = Gtk.Label()
        flbl.set_markup("<b>CardDAV-Konto hinzufügen (z. B. Nextcloud)</b>")
        flbl.set_xalign(0.0)
        form_panel.pack_start(flbl, False, False, 0)

        grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        self._cdav_url_entry = Gtk.Entry()
        self._cdav_url_entry.set_placeholder_text("https://cloud.beispiel.de")
        self._cdav_url_entry.set_hexpand(True)
        self._cdav_user_entry = Gtk.Entry()
        self._cdav_user_entry.set_placeholder_text("Benutzername")
        self._cdav_user_entry.set_hexpand(True)
        self._cdav_pass_entry = Gtk.Entry()
        self._cdav_pass_entry.set_visibility(False)
        self._cdav_pass_entry.set_placeholder_text("App-Passwort")
        self._cdav_pass_entry.set_hexpand(True)

        for idx, (label_txt, widget) in enumerate(
            [
                ("Server-URL", self._cdav_url_entry),
                ("Benutzername", self._cdav_user_entry),
                ("App-Passwort", self._cdav_pass_entry),
            ]
        ):
            l = Gtk.Label(label=label_txt)
            l.set_xalign(0.0)
            grid.attach(l, 0, idx, 1, 1)
            grid.attach(widget, 1, idx, 1, 1)
        form_panel.pack_start(grid, False, False, 0)

        self._cdav_add_btn = Gtk.Button.new_with_label("Adressbücher suchen & verbinden")
        self._cdav_add_btn.get_style_context().add_class("cn-primary-btn")
        self._cdav_add_btn.set_halign(Gtk.Align.START)
        self._cdav_add_btn.connect("clicked", self._on_add_carddav_clicked)
        form_panel.pack_start(self._cdav_add_btn, False, False, 0)

        page.pack_start(form_panel, False, False, 0)
        self._stack.add_named(self._wrap_scrollable_page(page), "contacts_sync")

    def _refresh_contacts_sources_list(self) -> None:
        if not hasattr(self, "_contact_sources_list"):
            return
        for child in self._contact_sources_list.get_children():
            self._contact_sources_list.remove(child)
        store = self._get_store()
        sources = store.get("contact_sources") or []
        contacts = store.get("contacts") or []
        for src in sources:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.set_border_width(8)
            cnt = sum(1 for c in contacts if c.get("source_id") == src.get("id"))
            prov = "CardDAV" if src.get("provider") == "carddav" else "Lokal"
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            tl = Gtk.Label()
            tl.set_markup(f"<b>{GLib.markup_escape_text(str(src.get('name', 'Adressbuch')))}</b>")
            tl.set_xalign(0.0)
            ml = Gtk.Label(label=f"{prov} · {cnt} Kontakte" + (f" · {src.get('remote_url')}" if src.get("remote_url") else ""))
            ml.set_xalign(0.0)
            ml.set_ellipsize(Pango.EllipsizeMode.END)
            ml.get_style_context().add_class("dim-label")
            info.pack_start(tl, False, False, 0)
            info.pack_start(ml, False, False, 0)
            row.pack_start(info, True, True, 0)
            if src.get("provider") == "carddav":
                sync_b = Gtk.Button.new_with_label("Abgleichen")
                sync_b.connect("clicked", self._on_sync_single_carddav, str(src["id"]))
                rm_b = Gtk.Button.new_with_label("Entfernen")
                rm_b.connect("clicked", self._on_remove_contact_source, str(src["id"]))
                row.pack_end(rm_b, False, False, 0)
                row.pack_end(sync_b, False, False, 0)
            self._contact_sources_list.add(row)
        self._contact_sources_list.show_all()

    def _on_add_carddav_clicked(self, *_args: Any) -> None:
        raw_url = self._cdav_url_entry.get_text().strip()
        username = self._cdav_user_entry.get_text().strip()
        password = self._cdav_pass_entry.get_text()
        try:
            clean_url = validate_remote_url(raw_url)
        except SyncError as exc:
            self._contacts_sync_status.set_text(str(exc))
            return
        self._cdav_add_btn.set_sensitive(False)
        self._contacts_sync_status.set_text("Suche CardDAV-Adressbücher…")

        def worker() -> None:
            try:
                found = discover_carddav_addressbooks(clean_url, username, password)

                def finish() -> bool:
                    if not self._alive:
                        return False
                    self._cdav_add_btn.set_sensitive(True)
                    store = self._get_store()
                    sources = store.setdefault("contact_sources", [])
                    existing_urls = {str(s.get("remote_url") or "").rstrip("/") for s in sources}
                    added = 0
                    for book in found:
                        b_url = str(book["remote_url"]).rstrip("/")
                        if b_url in existing_urls:
                            continue
                        sid = f"csrc_{uuid.uuid4().hex[:8]}"
                        sources.append(
                            {
                                "id": sid,
                                "name": str(book.get("name") or "CardDAV-Kontakte"),
                                "provider": "carddav",
                                "remote_url": book["remote_url"],
                                "username": username,
                                "read_only": False,
                                "sync_status": "synced",
                                "ctag": str(book.get("ctag") or ""),
                            }
                        )
                        store_source_password(sid, password, str(book.get("name") or sid))
                        existing_urls.add(b_url)
                        added += 1
                    self._cdav_pass_entry.set_text("")
                    self._on_settings_changed()
                    self._refresh_contacts_sources_list()
                    self._contacts_sync_status.set_text(f"{added} CardDAV-Adressbuch(er) verbunden.")
                    return False

                GLib.idle_add(finish)
            except Exception as exc:
                err = str(exc)

                def fail() -> bool:
                    if not self._alive:
                        return False
                    self._cdav_add_btn.set_sensitive(True)
                    self._contacts_sync_status.set_text(f"Fehler: {err}")
                    return False

                GLib.idle_add(fail)

        threading.Thread(target=worker, daemon=True).start()

    def _on_sync_single_carddav(self, _btn: Gtk.Button, source_id: str) -> None:
        self._contacts_sync_status.set_text("Synchronisiere CardDAV…")

        def worker() -> None:
            try:
                res = sync_carddav_source(self._get_store(), source_id)
                msg = f"Abgeglichen: {res['pulled']} empfangen, {res['pushed']} gesendet."
            except Exception as exc:
                msg = f"Fehler: {exc}"

            def done() -> bool:
                if not self._alive:
                    return False
                self._on_settings_changed()
                self._refresh_contacts_sources_list()
                self._contacts_sync_status.set_text(msg)
                return False

            GLib.idle_add(done)

        threading.Thread(target=worker, daemon=True).start()

    def _on_remove_contact_source(self, _btn: Gtk.Button, source_id: str) -> None:
        store = self._get_store()
        store["contact_sources"] = [s for s in store.get("contact_sources", []) if s.get("id") != source_id]
        store["contacts"] = [c for c in store.get("contacts", []) if c.get("source_id") != source_id]
        delete_source_password(source_id)
        self._on_settings_changed()
        self._refresh_contacts_sources_list()
        self._contacts_sync_status.set_text("CardDAV-Adressbuch entfernt.")

    # ------------------------------------------------------------------
    # REITER: NOTIZEN & NEXTCLOUD NOTES
    # ------------------------------------------------------------------
    def _build_notes_sync_tab(self) -> None:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        hdr = Gtk.Label()
        hdr.set_markup("<big><b>Notizen &amp; Nextcloud Notes</b></big>")
        hdr.set_xalign(0.0)
        sub = Gtk.Label(
            label=f"Synchronisieren Sie Markdown-Notizen direkt mit der Nextcloud-Notes-App (REST API v1). Passwörter werden sicher gespeichert ({get_secret_backend_label()})."
        )
        sub.set_xalign(0.0)
        sub.set_line_wrap(True)
        sub.get_style_context().add_class("dim-label")
        page.pack_start(hdr, False, False, 0)
        page.pack_start(sub, False, False, 0)

        self._notes_sync_status = Gtk.Label(label="")
        self._notes_sync_status.set_xalign(0.0)
        self._notes_sync_status.set_line_wrap(True)
        page.pack_start(self._notes_sync_status, False, False, 0)

        src_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        src_panel.get_style_context().add_class("cn-panel")
        slbl = Gtk.Label()
        slbl.set_markup("<b>Konfigurierte Notizquellen</b>")
        slbl.set_xalign(0.0)
        src_panel.pack_start(slbl, False, False, 0)
        self._note_sources_list = Gtk.ListBox()
        self._note_sources_list.set_selection_mode(Gtk.SelectionMode.NONE)
        src_panel.pack_start(self._note_sources_list, False, False, 0)
        page.pack_start(src_panel, False, False, 0)

        form_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        form_panel.get_style_context().add_class("cn-panel")
        flbl = Gtk.Label()
        flbl.set_markup("<b>Nextcloud-Notes-Konto hinzufügen</b>")
        flbl.set_xalign(0.0)
        form_panel.pack_start(flbl, False, False, 0)

        grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        self._ncn_name_entry = Gtk.Entry()
        self._ncn_name_entry.set_placeholder_text("Nextcloud Notizen")
        self._ncn_name_entry.set_hexpand(True)
        self._ncn_url_entry = Gtk.Entry()
        self._ncn_url_entry.set_placeholder_text("https://cloud.beispiel.de")
        self._ncn_url_entry.set_hexpand(True)
        self._ncn_user_entry = Gtk.Entry()
        self._ncn_user_entry.set_placeholder_text("Benutzername")
        self._ncn_user_entry.set_hexpand(True)
        self._ncn_pass_entry = Gtk.Entry()
        self._ncn_pass_entry.set_visibility(False)
        self._ncn_pass_entry.set_placeholder_text("App-Passwort")
        self._ncn_pass_entry.set_hexpand(True)

        for idx, (label_txt, widget) in enumerate(
            [
                ("Bezeichnung", self._ncn_name_entry),
                ("Nextcloud-URL", self._ncn_url_entry),
                ("Benutzername", self._ncn_user_entry),
                ("App-Passwort", self._ncn_pass_entry),
            ]
        ):
            l = Gtk.Label(label=label_txt)
            l.set_xalign(0.0)
            grid.attach(l, 0, idx, 1, 1)
            grid.attach(widget, 1, idx, 1, 1)
        form_panel.pack_start(grid, False, False, 0)

        self._ncn_add_btn = Gtk.Button.new_with_label("Verbindung prüfen & hinzufügen")
        self._ncn_add_btn.get_style_context().add_class("cn-primary-btn")
        self._ncn_add_btn.set_halign(Gtk.Align.START)
        self._ncn_add_btn.connect("clicked", self._on_add_nextcloud_notes_clicked)
        form_panel.pack_start(self._ncn_add_btn, False, False, 0)

        page.pack_start(form_panel, False, False, 0)
        self._stack.add_named(self._wrap_scrollable_page(page), "notes_sync")

    def _refresh_notes_sources_list(self) -> None:
        if not hasattr(self, "_note_sources_list"):
            return
        for child in self._note_sources_list.get_children():
            self._note_sources_list.remove(child)
        store = self._get_store()
        sources = store.get("note_sources") or []
        notes = store.get("notes") or []
        for src in sources:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.set_border_width(8)
            cnt = sum(1 for n in notes if n.get("source_id") == src.get("id"))
            prov = "Nextcloud Notes" if src.get("provider") == "nextcloud_notes" else "Lokal"
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            tl = Gtk.Label()
            tl.set_markup(f"<b>{GLib.markup_escape_text(str(src.get('name', 'Notizen')))}</b>")
            tl.set_xalign(0.0)
            ml = Gtk.Label(label=f"{prov} · {cnt} Notizen" + (f" · {src.get('server_url')}" if src.get("server_url") else ""))
            ml.set_xalign(0.0)
            ml.get_style_context().add_class("dim-label")
            info.pack_start(tl, False, False, 0)
            info.pack_start(ml, False, False, 0)
            row.pack_start(info, True, True, 0)
            if src.get("provider") == "nextcloud_notes":
                sync_b = Gtk.Button.new_with_label("Abgleichen")
                sync_b.connect("clicked", self._on_sync_single_notes, str(src["id"]))
                rm_b = Gtk.Button.new_with_label("Entfernen")
                rm_b.connect("clicked", self._on_remove_note_source, str(src["id"]))
                row.pack_end(rm_b, False, False, 0)
                row.pack_end(sync_b, False, False, 0)
            self._note_sources_list.add(row)
        self._note_sources_list.show_all()

    def _on_add_nextcloud_notes_clicked(self, *_args: Any) -> None:
        name = self._ncn_name_entry.get_text().strip() or "Nextcloud Notizen"
        raw_url = self._ncn_url_entry.get_text().strip()
        username = self._ncn_user_entry.get_text().strip()
        password = self._ncn_pass_entry.get_text()
        try:
            clean_url = validate_remote_url(raw_url)
        except SyncError as exc:
            self._notes_sync_status.set_text(str(exc))
            return
        self._ncn_add_btn.set_sensitive(False)
        self._notes_sync_status.set_text("Prüfe Nextcloud Notes API v1…")

        def worker() -> None:
            try:
                info = test_nextcloud_notes_connection(clean_url, username, password)

                def finish() -> bool:
                    if not self._alive:
                        return False
                    self._ncn_add_btn.set_sensitive(True)
                    store = self._get_store()
                    sid = f"nsrc_{uuid.uuid4().hex[:8]}"
                    store.setdefault("note_sources", []).append(
                        {
                            "id": sid,
                            "name": name,
                            "provider": "nextcloud_notes",
                            "server_url": clean_url,
                            "username": username,
                            "sync_status": "synced",
                        }
                    )
                    store_source_password(sid, password, name)
                    self._ncn_pass_entry.set_text("")
                    self._on_settings_changed()
                    self._refresh_notes_sources_list()
                    self._notes_sync_status.set_text(
                        f"Verbunden ({info['count']} Notizen auf dem Server gefunden). Klicken Sie auf „Abgleichen“ zum Laden."
                    )
                    return False

                GLib.idle_add(finish)
            except Exception as exc:
                err = str(exc)

                def fail() -> bool:
                    if not self._alive:
                        return False
                    self._ncn_add_btn.set_sensitive(True)
                    self._notes_sync_status.set_text(f"Fehler: {err}")
                    return False

                GLib.idle_add(fail)

        threading.Thread(target=worker, daemon=True).start()

    def _on_sync_single_notes(self, _btn: Gtk.Button, source_id: str) -> None:
        self._notes_sync_status.set_text("Synchronisiere Nextcloud Notes…")

        def worker() -> None:
            try:
                res = sync_nextcloud_notes_source(self._get_store(), source_id)
                msg = f"Abgeglichen: {res['pulled']} empfangen, {res['pushed']} gesendet."
            except Exception as exc:
                msg = f"Fehler: {exc}"

            def done() -> bool:
                if not self._alive:
                    return False
                self._on_settings_changed()
                self._refresh_notes_sources_list()
                self._notes_sync_status.set_text(msg)
                return False

            GLib.idle_add(done)

        threading.Thread(target=worker, daemon=True).start()

    def _on_remove_note_source(self, _btn: Gtk.Button, source_id: str) -> None:
        store = self._get_store()
        store["note_sources"] = [s for s in store.get("note_sources", []) if s.get("id") != source_id]
        store["notes"] = [n for n in store.get("notes", []) if n.get("source_id") != source_id]
        delete_source_password(source_id)
        self._on_settings_changed()
        self._refresh_notes_sources_list()
        self._notes_sync_status.set_text("Nextcloud-Notes-Konto entfernt.")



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
    dialog.set_default_size(530, 620)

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

    start_picker = DatePickerButton(
        initial_iso=str(task.get("start_date") or ""),
        allow_clear=True,
        placeholder="Kein Startdatum",
    )
    add_row(3, "Startdatum", start_picker)

    due_picker = DatePickerButton(
        initial_iso=str(task.get("due_date") or ""),
        allow_clear=True,
        placeholder="Kein Fälligkeitsdatum",
    )
    add_row(4, "Fällig am", due_picker)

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
    add_row(5, "Kalender", cal_combo)

    status_combo = Gtk.ComboBoxText()
    status_combo.append("NEEDS-ACTION", "Offen")
    status_combo.append("IN-PROCESS", "In Bearbeitung")
    status_combo.append("COMPLETED", "Erledigt")
    init_status = (
        "COMPLETED"
        if task.get("completed")
        else (
            "IN-PROCESS"
            if str(task.get("status") or "").upper() == "IN-PROCESS"
            else "NEEDS-ACTION"
        )
    )
    status_combo.set_active_id(init_status)
    add_row(6, "Status", status_combo)

    # Uebergeordnete Aufgabe (RELATED-TO;RELTYPE=PARENT) innerhalb desselben Kalenders, zyklusfrei
    def _task_uid(t: dict[str, Any]) -> str:
        return str(t.get("remote_uid") or f"{t['id']}@clockenstein-ng.local").strip()

    all_tasks = store.get("tasks", [])
    self_uid = _task_uid(task)
    descendant_uids: set[str] = {self_uid}
    changed = True
    while changed:
        changed = False
        for cand in all_tasks:
            c_uid = _task_uid(cand)
            c_parent = str(cand.get("parent_uid") or "").strip()
            if c_parent in descendant_uids and c_uid not in descendant_uids:
                descendant_uids.add(c_uid)
                changed = True

    parent_combo = Gtk.ComboBoxText()
    initial_parent_uid = str(task.get("parent_uid") or "").strip()

    def _populate_parents(*_args: Any) -> None:
        prev_sel = parent_combo.get_active_id() or initial_parent_uid
        selected_cal = cal_combo.get_active_id() or current_cal_id
        parent_combo.remove_all()
        parent_combo.append("", "Keine (Hauptaufgabe)")
        seen_uids: set[str] = {""}
        for cand in all_tasks:
            if cand.get("id") == task.get("id"):
                continue
            if cand.get("calendar_id") != selected_cal:
                continue
            c_uid = _task_uid(cand)
            if c_uid in descendant_uids or c_uid in seen_uids:
                continue
            seen_uids.add(c_uid)
            parent_combo.append(c_uid, str(cand.get("title") or "Aufgabe"))
        if prev_sel and prev_sel in seen_uids:
            parent_combo.set_active_id(prev_sel)
        elif prev_sel and prev_sel == initial_parent_uid and selected_cal == current_cal_id:
            parent_combo.append(prev_sel, f"Verknüpfte Aufgabe ({prev_sel[:18]}…)")
            parent_combo.set_active_id(prev_sel)
        else:
            parent_combo.set_active_id("")

    _populate_parents()
    cal_combo.connect("changed", _populate_parents)
    add_row(7, "Übergeordnet", parent_combo)

    rec_combo = Gtk.ComboBoxText()
    rec_combo.append("none", "Keine")
    rec_combo.append("daily", "Täglich")
    rec_combo.append("weekdays", "Werktags (Mo–Fr)")
    rec_combo.append("weekly", "Wöchentlich")
    rec_combo.append("monthly", "Monatlich")
    rec_combo.append("yearly", "Jährlich")
    orig_rrule = str(task.get("rrule") or "").strip()
    orig_rec = str(task.get("recurrence") or "none").strip().lower()
    has_custom_rrule = is_custom_rrule(orig_rrule)
    if has_custom_rrule:
        custom_lbl = format_task_recurrence_label(task) or "Benutzerdefiniert"
        rec_combo.append("custom", f"Benutzerdefiniert ({custom_lbl})")
        rec_combo.set_active_id("custom")
    else:
        rec_combo.set_active_id(orig_rec if orig_rec in ("none", "daily", "weekdays", "weekly", "monthly", "yearly") else "none")
        if rec_combo.get_active_id() is None:
            rec_combo.set_active_id("none")
    add_row(8, "Wiederholung", rec_combo)

    task_alarms_editor = _AlarmsEditorBox(
        get_effective_alarms(task, is_task=True),
        is_task=True,
        default_date_iso=str(task.get("due_date") or task.get("start_date") or date.today().isoformat()),
        default_time_hm="09:00",
    )
    add_row(9, "Erinnerungen", task_alarms_editor)

    task_meta = get_effective_metadata(task, is_task=True)
    task_class_combo = Gtk.ComboBoxText()
    task_class_combo.append("", "Standard")
    task_class_combo.append("PUBLIC", "Öffentlich")
    task_class_combo.append("PRIVATE", "Privat")
    task_class_combo.append("CONFIDENTIAL", "Vertraulich")
    init_t_cls = str(task_meta.get("classification") or "").upper()
    if init_t_cls and init_t_cls not in ("PUBLIC", "PRIVATE", "CONFIDENTIAL"):
        task_class_combo.append(init_t_cls, init_t_cls)
    task_class_combo.set_active_id(init_t_cls)
    add_row(10, "Sichtbarkeit", task_class_combo)

    task_cat_entry = Gtk.Entry(placeholder_text="z. B. Arbeit, Einkauf (kommagetrennt)")
    task_cat_entry.set_text(", ".join(task_meta.get("categories") or []))
    add_row(11, "Kategorien", task_cat_entry)

    task_url_entry = Gtk.Entry(placeholder_text="https://…")
    task_url_entry.set_text(str(task_meta.get("url") or ""))
    task_open_url_btn = Gtk.Button.new_with_label("Öffnen")
    task_open_url_btn.set_tooltip_text("URL im Standardbrowser öffnen")
    task_open_url_btn.set_sensitive(is_safe_http_url(task_url_entry.get_text()))

    def _on_task_url_changed(*_args: Any) -> None:
        task_open_url_btn.set_sensitive(is_safe_http_url(task_url_entry.get_text()))

    def _on_open_task_url(_btn: Gtk.Button) -> None:
        raw_u = task_url_entry.get_text().strip()
        if is_safe_http_url(raw_u):
            try:
                Gtk.show_uri_on_window(dialog, raw_u, Gdk.CURRENT_TIME)
            except GLib.Error:
                pass

    task_url_entry.connect("changed", _on_task_url_changed)
    task_open_url_btn.connect("clicked", _on_open_task_url)
    task_url_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    task_url_row.pack_start(task_url_entry, True, True, 0)
    task_url_row.pack_end(task_open_url_btn, False, False, 0)
    add_row(12, "URL", task_url_row)

    task_res_entry = Gtk.Entry(placeholder_text="z. B. Labor, Laptop (kommagetrennt)")
    task_res_entry.set_text(", ".join(task_meta.get("resources") or []))
    add_row(13, "Ressourcen", task_res_entry)

    task_attachments_editor = _AttachmentsEditorBox(
        get_effective_attachments(task),
        parent_window=dialog,
    )
    add_row(14, "Anhänge", task_attachments_editor)

    notes_view = Gtk.TextView()
    notes_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    notes_view.set_top_margin(8)
    notes_view.set_bottom_margin(8)
    notes_view.set_left_margin(10)
    notes_view.set_right_margin(10)
    notes_buf = notes_view.get_buffer()
    notes_buf.set_text(str(task.get("notes") or ""))
    notes_scroll = Gtk.ScrolledWindow()
    notes_scroll.set_min_content_height(84)
    notes_scroll.set_shadow_type(Gtk.ShadowType.NONE)
    notes_scroll.set_overlay_scrolling(False)
    notes_scroll.get_style_context().add_class("cn-textview-frame")
    notes_scroll.set_vexpand(True)
    notes_scroll.add(notes_view)
    add_row(15, "Notizen", notes_scroll)

    grid.set_margin_end(12)
    task_grid_scroll = Gtk.ScrolledWindow()
    task_grid_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    task_grid_scroll.set_shadow_type(Gtk.ShadowType.NONE)
    task_grid_scroll.set_overlay_scrolling(False)
    task_grid_scroll.add(grid)
    body.pack_start(task_grid_scroll, True, True, 0)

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
    task_alarms_editor.sync_visibility()
    task_attachments_editor.sync_visibility()

    if dialog.run() == Gtk.ResponseType.OK:
        new_title = title_entry.get_text().strip()
        if new_title:
            start_it, end_it = notes_buf.get_bounds()
            new_notes = notes_buf.get_text(start_it, end_it, True).strip()
            chosen_status = status_combo.get_active_id() or "NEEDS-ACTION"
            chosen_parent = (parent_combo.get_active_id() or "").strip()
            chosen_rec = rec_combo.get_active_id() or "none"
            new_start = start_picker.get_iso_date()
            new_due = due_picker.get_iso_date()

            if chosen_rec == "custom":
                final_rec = orig_rec if orig_rec else "weekly"
                final_rrule = orig_rrule
            elif chosen_rec == "none":
                final_rec = "none"
                final_rrule = ""
            else:
                final_rec = chosen_rec
                final_rrule = ""

            if (final_rec != "none" or final_rrule) and not new_start and not new_due:
                new_due = date.today().isoformat()

            on_save(
                {
                    "title": new_title,
                    "notes": new_notes,
                    "priority": prio_combo.get_active_id() or "medium",
                    "duration_minutes": int(dur_combo.get_active_id() or str(current_dur)),
                    "start_date": new_start,
                    "due_date": new_due,
                    "calendar_id": cal_combo.get_active_id() or current_cal_id,
                    "completed": chosen_status == "COMPLETED",
                    "status": chosen_status,
                    "parent_uid": chosen_parent,
                    "recurrence": final_rec,
                    "rrule": final_rrule,
                    "alarms": task_alarms_editor.get_alarms(),
                    "categories": parse_tag_list_input(task_cat_entry.get_text()),
                    "classification": (task_class_combo.get_active_id() or "").strip().upper(),
                    "url": task_url_entry.get_text().strip(),
                    "resources": parse_tag_list_input(task_res_entry.get_text()),
                    "attachments": task_attachments_editor.get_attachments(),
                }
            )
    dialog.destroy()


