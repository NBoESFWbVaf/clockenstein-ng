"""Vollstaendige GTK3-Dialoge: Termin-Editor (mit Konflikt- & Nur-Lesen-Warnung) und Schnelleingabe."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from .storage import (
    find_conflicts,
    format_german_date,
    parse_dt,
    parse_german_quick_add,
)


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
    dialog.set_default_size(520, 480)

    content = dialog.get_content_area()
    content.set_border_width(16)
    content.set_spacing(10)

    warn_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    warn_box.get_style_context().add_class("cn-warn-banner")
    warn_lbl = Gtk.Label()
    warn_lbl.set_xalign(0.0)
    warn_lbl.set_line_wrap(True)
    warn_box.pack_start(warn_lbl, False, False, 0)
    content.pack_start(warn_box, False, False, 0)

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

    date_entry = Gtk.Entry(text=s_dt.strftime("%Y-%m-%d"))
    start_entry = Gtk.Entry(text=s_dt.strftime("%H:%M"))
    end_entry = Gtk.Entry(text=e_dt.strftime("%H:%M"))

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
        ("Datum (JJJJ-MM-TT):", date_entry),
        ("Beginn (HH:MM):", start_entry),
        ("Ende (HH:MM):", end_entry),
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

    content.pack_start(grid, True, True, 0)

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
    content.pack_start(action_row, False, False, 0)

    source_map = {s["id"]: s for s in sources}

    def refresh_warnings(*_args: Any) -> None:
        cal_id = cal_combo.get_active_id() or default_cal
        src = source_map.get(cal_id, {})
        locked = bool(src.get("read_only")) or src.get("sync_status") == "offline_readonly"
        save_btn.set_sensitive(not locked)
        del_btn.set_sensitive(not locked)
        dup_btn.set_sensitive(not locked)

        messages: list[str] = []
        if locked:
            if src.get("sync_status") == "offline_readonly":
                messages.append(
                    f"Offline-Nur-Lesen-Cache ({src.get('name')}): Zwischengespeicherte Termine sind lesbar, Änderungen gesperrt."
                )
            else:
                messages.append(f"Schreibgeschützter Kalender ({src.get('name')}).")

        if not all_day_check.get_active():
            try:
                cur_s = parse_dt(f"{date_entry.get_text().strip()}T{start_entry.get_text().strip()}")
                cur_e = parse_dt(f"{date_entry.get_text().strip()}T{end_entry.get_text().strip()}")
                if cur_e > cur_s:
                    confs = find_conflicts(store, cur_s, cur_e, exclude_event_id=event["id"] if event else None)
                    if confs:
                        summary = " · ".join(
                            f"{c[2]['title']} ({c[0].strftime('%H:%M')}–{c[1].strftime('%H:%M')})"
                            for c in confs[:2]
                        )
                        messages.append(f"Zeitliche Überschneidung: {summary}")
            except ValueError:
                pass

        if messages:
            warn_lbl.set_text("\n".join(messages))
            warn_box.show_all()
        else:
            warn_box.hide()

    cal_combo.connect("changed", refresh_warnings)
    all_day_check.connect("toggled", refresh_warnings)
    date_entry.connect("changed", refresh_warnings)
    start_entry.connect("changed", refresh_warnings)
    end_entry.connect("changed", refresh_warnings)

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
            day_str = date_entry.get_text().strip() or s_dt.strftime("%Y-%m-%d")
            is_all_day = all_day_check.get_active()
            start_str = f"{day_str}T00:00" if is_all_day else f"{day_str}T{start_entry.get_text().strip() or '10:00'}"
            end_str = f"{day_str}T23:59" if is_all_day else f"{day_str}T{end_entry.get_text().strip() or '11:00'}"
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
    content = dialog.get_content_area()
    content.set_border_width(16)
    content.set_spacing(10)

    entry = Gtk.Entry(placeholder_text='z. B. "Team-Sync morgen 10:00 1h @Büro" oder "Zahnarzt 24.12. 14:30"')
    content.pack_start(entry, False, False, 0)

    preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    preview_box.get_style_context().add_class("cn-panel")
    preview_lbl = Gtk.Label(
        label="Tippen Sie Titel, Datum (heute, morgen, 24.12.), Uhrzeit (14:30), Dauer (45m, 1.5h) und optional @Ort."
    )
    preview_lbl.set_xalign(0.0)
    preview_lbl.set_line_wrap(True)
    preview_box.pack_start(preview_lbl, False, False, 0)
    content.pack_start(preview_box, True, True, 0)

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
    content.pack_start(footer, False, False, 0)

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
