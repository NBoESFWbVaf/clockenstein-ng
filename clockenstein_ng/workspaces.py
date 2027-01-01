"""Native GTK3-Arbeitsbereiche: Aufgaben & Zeitblockung, Wecker & Fokus-Timer, Weltzeit, Quellen & ICS."""

from __future__ import annotations

import copy
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from .daemon import send_desktop_notification
from .dialogs import open_task_editor_dialog
from .theme import theme_accent_hex
from .ics import (
    advance_recurring_task,
    export_ics,
    format_task_recurrence_label,
    get_effective_alarms,
    get_effective_attachments,
    get_effective_invitations,
    get_effective_metadata,
    import_ics_components,
    is_safe_http_url,
    touch_sync_metadata,
)
from .storage import (
    CALENDAR_PALETTE,
    GERMAN_WEEKDAYS_SHORT,
    WORLD_CLOCK_DIRECTORY,
    default_store,
    find_next_free_slot,
)


class TasksPage(Gtk.Box):
    def __init__(
        self,
        get_store: Callable[[], dict[str, Any]],
        on_mutate: Callable[[], None],
        on_task_upsert: Callable[[str], None] | None = None,
        on_task_delete: Callable[[dict[str, Any], dict[str, Any]], None] | None = None,
        on_event_upsert: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.set_border_width(20)
        self.get_store = get_store
        self.on_mutate = on_mutate
        self.on_task_upsert = on_task_upsert
        self.on_task_delete = on_task_delete
        self.on_event_upsert = on_event_upsert
        self.filter_mode = "open"
        self._updating_filter = False

        # Kompakte Unterzeile + Filter-Tabs (Modultitel steht bereits in der Topbar)
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        s_lbl = Gtk.Label(label="Planen Sie offene Aufgaben per Klick direkt in den nächsten freien Kalenderslot.")
        s_lbl.set_xalign(0.0)
        s_lbl.set_valign(Gtk.Align.CENTER)
        s_lbl.get_style_context().add_class("dim-label")
        hdr.pack_start(s_lbl, True, True, 0)

        self.filter_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.filter_box.get_style_context().add_class("linked")
        self.filter_box.get_style_context().add_class("cn-segmented")
        self.filter_btns: dict[str, Gtk.ToggleButton] = {}
        for key, lbl in [("open", "Offen"), ("done", "Erledigt"), ("all", "Alle")]:
            b = Gtk.ToggleButton(label=lbl)
            b.set_active(key == "open")
            b.connect("toggled", self._on_filter_toggled, key)
            self.filter_btns[key] = b
            self.filter_box.pack_start(b, False, False, 0)
        hdr.pack_end(self.filter_box, False, False, 0)
        self.pack_start(hdr, False, False, 0)

        # Formular-Panel
        form_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        form_panel.get_style_context().add_class("cn-panel")

        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.title_entry = Gtk.Entry(placeholder_text="Neue Aufgabe hinzufügen…")
        self.title_entry.set_hexpand(True)
        self.title_entry.connect("activate", self.on_add_task)
        self.title_entry.connect("changed", self._sync_add_button_state)
        self.add_btn = Gtk.Button.new_with_label("+ Aufgabe erstellen")
        self.add_btn.get_style_context().add_class("cn-primary-btn")
        self.add_btn.set_sensitive(False)
        self.add_btn.connect("clicked", self.on_add_task)
        row1.pack_start(self.title_entry, True, True, 0)
        row1.pack_start(self.add_btn, False, False, 0)
        form_panel.pack_start(row1, False, False, 0)

        # Ausgewogenes 4-Spalten-Grid (Priorität, Zeitblock, Fälligkeitsdatum mit Popover, Kalender)
        row2 = Gtk.Grid(column_spacing=8, row_spacing=4)
        row2.set_column_homogeneous(True)
        row2.set_hexpand(True)

        self.prio_combo = Gtk.ComboBoxText()
        self.prio_combo.set_hexpand(True)
        self.prio_combo.append("high", "Priorität: Hoch")
        self.prio_combo.append("medium", "Priorität: Mittel")
        self.prio_combo.append("low", "Priorität: Niedrig")
        self.prio_combo.set_active_id("medium")

        self.dur_combo = Gtk.ComboBoxText()
        self.dur_combo.set_hexpand(True)
        for mins in (15, 30, 45, 60, 90, 120):
            self.dur_combo.append(str(mins), f"{mins} Min. Zeitblock")
        self.dur_combo.set_active_id("45")

        due_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        due_box.get_style_context().add_class("linked")
        due_box.set_hexpand(True)
        self.due_entry = Gtk.Entry(text=date.today().isoformat())
        self.due_entry.set_width_chars(10)
        self.due_entry.set_hexpand(True)
        self.due_entry.set_tooltip_text("Fälligkeitsdatum (JJJJ-MM-TT)")
        self.due_picker_btn = Gtk.Button.new_from_icon_name("x-office-calendar-symbolic", Gtk.IconSize.BUTTON)
        self.due_picker_btn.set_tooltip_text("Datum im Kalender wählen")
        self.due_picker_btn.connect("clicked", self._open_due_popover)
        due_box.pack_start(self.due_entry, True, True, 0)
        due_box.pack_start(self.due_picker_btn, False, False, 0)

        self.cal_combo = Gtk.ComboBoxText()
        self.cal_combo.set_hexpand(True)

        row2.attach(self.prio_combo, 0, 0, 1, 1)
        row2.attach(self.dur_combo, 1, 0, 1, 1)
        row2.attach(due_box, 2, 0, 1, 1)
        row2.attach(self.cal_combo, 3, 0, 1, 1)
        form_panel.pack_start(row2, False, False, 0)

        self.notes_entry = Gtk.Entry(placeholder_text="Optionale Notiz zur Aufgabe…")
        form_panel.pack_start(self.notes_entry, False, False, 0)
        self.pack_start(form_panel, False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.list_box = Gtk.ListBox()
        self.list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.list_box.get_style_context().add_class("cn-list-divider")
        scrolled.add(self.list_box)
        self.pack_start(scrolled, True, True, 0)

    def _sync_add_button_state(self, *_args: Any) -> None:
        self.add_btn.set_sensitive(bool(self.title_entry.get_text().strip()))

    def _open_due_popover(self, btn: Gtk.Button) -> None:
        pop = Gtk.Popover.new(btn)
        cal = Gtk.Calendar()
        try:
            d = date.fromisoformat(self.due_entry.get_text().strip())
            cal.select_month(d.month - 1, d.year)
            cal.select_day(d.day)
        except ValueError:
            pass

        def _on_pick(c: Gtk.Calendar) -> None:
            y, m, day_num = c.get_date()
            self.due_entry.set_text(f"{y:04d}-{m + 1:02d}-{day_num:02d}")
            pop.popdown()

        cal.connect("day-selected-double-click", _on_pick)
        cal.connect("day-selected", lambda c: self.due_entry.set_text(f"{c.get_date()[0]:04d}-{c.get_date()[1] + 1:02d}-{c.get_date()[2]:02d}"))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_border_width(8)
        box.pack_start(cal, False, False, 0)
        today_btn = Gtk.Button(label="Heute")
        today_btn.connect("clicked", lambda _b: (self.due_entry.set_text(date.today().isoformat()), pop.popdown()))
        box.pack_start(today_btn, False, False, 0)
        pop.add(box)
        pop.show_all()
        pop.popup()

    def _on_filter_toggled(self, btn: Gtk.ToggleButton, key: str) -> None:
        if self._updating_filter:
            return
        self._updating_filter = True
        try:
            if not btn.get_active():
                if key == self.filter_mode:
                    btn.set_active(True)
                return
            self.filter_mode = key
            for k, other in self.filter_btns.items():
                if k != key and other.get_active():
                    other.set_active(False)
        finally:
            self._updating_filter = False
        self.refresh()

    def on_add_task(self, *_args: Any) -> None:
        title = self.title_entry.get_text().strip()
        if not title:
            return
        store = self.get_store()
        new_id = f"task_{uuid.uuid4().hex[:8]}"
        new_task: dict[str, Any] = {
            "id": new_id,
            "title": title,
            "notes": self.notes_entry.get_text().strip(),
            "priority": self.prio_combo.get_active_id() or "medium",
            "duration_minutes": int(self.dur_combo.get_active_id() or "45"),
            "due_date": self.due_entry.get_text().strip() or date.today().isoformat(),
            "calendar_id": self.cal_combo.get_active_id() or store["sources"][0]["id"],
            "completed": False,
        }
        touch_sync_metadata(new_task, is_new=True, is_task=True)
        store["tasks"].insert(0, new_task)
        self.title_entry.set_text("")
        self.notes_entry.set_text("")
        self.on_mutate()
        if self.on_task_upsert is not None:
            self.on_task_upsert(new_id)

    def refresh(self) -> None:
        store = self.get_store()
        prev_cal = self.cal_combo.get_active_id()
        self.cal_combo.remove_all()
        for src in store.get("sources", []):
            if not src.get("read_only"):
                self.cal_combo.append(src["id"], src["name"])
        if prev_cal:
            self.cal_combo.set_active_id(prev_cal)
        if self.cal_combo.get_active_id() is None:
            self.cal_combo.set_active(0)

        tasks = store.get("tasks", [])
        open_c = sum(1 for t in tasks if not t.get("completed"))
        done_c = sum(1 for t in tasks if t.get("completed"))
        self.filter_btns["open"].set_label(f"Offen ({open_c})")
        self.filter_btns["done"].set_label(f"Erledigt ({done_c})")
        self.filter_btns["all"].set_label(f"Alle ({len(tasks)})")

        for row in self.list_box.get_children():
            self.list_box.remove(row)

        source_map = {s["id"]: s for s in store.get("sources", [])}
        prio_labels = {
            "high": ("Hoch", theme_accent_hex("red", self)),
            "medium": ("Mittel", theme_accent_hex("amber", self)),
            "low": ("Niedrig", theme_accent_hex("muted", self)),
        }
        prio_order = {"high": 0, "medium": 1, "low": 2}

        filtered = [
            t
            for t in tasks
            if (self.filter_mode == "all")
            or (self.filter_mode == "open" and not t.get("completed"))
            or (self.filter_mode == "done" and t.get("completed"))
        ]
        filtered.sort(key=lambda t: (1 if t.get("completed") else 0, prio_order.get(t.get("priority", "medium"), 1)))

        def _task_uid(t: dict[str, Any]) -> str:
            return str(t.get("remote_uid") or f"{t['id']}@clockenstein-ng.local").strip()

        all_by_uid = {_task_uid(t): t for t in tasks}
        filtered_by_uid = {_task_uid(t): t for t in filtered}
        children_map: dict[str, list[dict[str, Any]]] = {}
        roots: list[dict[str, Any]] = []
        for t in filtered:
            p_uid = str(t.get("parent_uid") or "").strip()
            if p_uid and p_uid in filtered_by_uid and p_uid != _task_uid(t):
                children_map.setdefault(p_uid, []).append(t)
            else:
                roots.append(t)

        ordered_rows: list[tuple[dict[str, Any], int]] = []
        visited_ids: set[str] = set()

        def _visit(node: dict[str, Any], depth: int) -> None:
            nid = str(node.get("id") or "")
            if nid in visited_ids:
                return
            visited_ids.add(nid)
            ordered_rows.append((node, min(depth, 4)))
            for child in children_map.get(_task_uid(node), []):
                _visit(child, depth + 1)

        for root in roots:
            _visit(root, 0)
        for leftover in filtered:
            if str(leftover.get("id") or "") not in visited_ids:
                _visit(leftover, 0)

        if not ordered_rows:
            empty = Gtk.Label(label="Keine Aufgaben in dieser Ansicht.")
            empty.set_margin_top(28)
            empty.get_style_context().add_class("dim-label")
            self.list_box.add(empty)
        else:
            for task, depth in ordered_rows:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                row.set_border_width(10)
                if depth > 0:
                    row.set_margin_start(depth * 24)

                cb = Gtk.CheckButton()
                cb.set_active(bool(task.get("completed")))
                cb.connect("toggled", self._on_toggle, task["id"])
                row.pack_start(cb, False, False, 0)

                info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                prefix = "↳ " if depth > 0 else ""
                title_esc = GLib.markup_escape_text(f"{prefix}{task['title']}")
                t_lbl = Gtk.Label()
                if task.get("completed"):
                    t_lbl.set_markup(f"<s>{title_esc}</s>")
                else:
                    t_lbl.set_markup(f"<b>{title_esc}</b>")
                t_lbl.set_xalign(0.0)
                info.pack_start(t_lbl, False, False, 0)

                notes_txt = str(task.get("notes") or "").strip()
                if notes_txt:
                    n_lbl = Gtk.Label(label=notes_txt)
                    n_lbl.set_xalign(0.0)
                    n_lbl.set_line_wrap(True)
                    n_lbl.get_style_context().add_class("dim-label")
                    info.pack_start(n_lbl, False, False, 0)

                p_txt, p_col = prio_labels.get(
                    task.get("priority", "medium"), ("Mittel", theme_accent_hex("amber", self))
                )
                src = source_map.get(task.get("calendar_id"), {})
                c_sky = theme_accent_hex("sky", self)
                c_em = theme_accent_hex("emerald", self)
                c_amber = theme_accent_hex("amber", self)
                c_muted = theme_accent_hex("muted", self)
                c_red = theme_accent_hex("red", self)
                meta = f"<span foreground='{p_col}'><b>{p_txt}</b></span>"
                if not task.get("completed") and str(task.get("status") or "").upper() == "IN-PROCESS":
                    meta += f" · <span foreground='{c_sky}'><b>In Bearbeitung</b></span>"
                meta += f" · <tt>{task.get('duration_minutes', 30)} Min.</tt>"
                if task.get("start_date"):
                    meta += f" · Start <tt>{GLib.markup_escape_text(str(task['start_date']))}</tt>"
                if task.get("due_date"):
                    meta += f" · Fällig <tt>{GLib.markup_escape_text(str(task['due_date']))}</tt>"
                rec_lbl = format_task_recurrence_label(task)
                if rec_lbl:
                    meta += f" · <span foreground='{c_em}'>↻ {GLib.markup_escape_text(rec_lbl)}</span>"
                task_alarms = get_effective_alarms(task, is_task=True)
                if task_alarms:
                    al_lbl = "1 Erinnerung" if len(task_alarms) == 1 else f"{len(task_alarms)} Erinnerungen"
                    meta += f" · <span foreground='{c_amber}'>🔔 {al_lbl}</span>"
                task_meta = get_effective_metadata(task, is_task=True)
                cls_val = str(task_meta.get("classification") or "").upper()
                if cls_val == "PRIVATE":
                    meta += f" · <span foreground='{c_muted}'>🔒 Privat</span>"
                elif cls_val == "CONFIDENTIAL":
                    meta += f" · <span foreground='{c_red}'>🔒 Vertraulich</span>"
                elif cls_val and cls_val != "PUBLIC":
                    meta += f" · <span foreground='{c_muted}'>🔒 {GLib.markup_escape_text(cls_val)}</span>"
                cats = task_meta.get("categories") or []
                if cats:
                    shown_cats = " ".join(f"#{GLib.markup_escape_text(str(c))}" for c in cats[:3])
                    extra_cats = f" +{len(cats) - 3}" if len(cats) > 3 else ""
                    meta += f" · <span foreground='{c_em}'>{shown_cats}{extra_cats}</span>"
                res_list = task_meta.get("resources") or []
                if res_list:
                    shown_res = ", ".join(GLib.markup_escape_text(str(r)) for r in res_list[:2])
                    meta += f" · {shown_res}"
                task_attachments = get_effective_attachments(task)
                if task_attachments:
                    att_lbl = "1 Anhang" if len(task_attachments) == 1 else f"{len(task_attachments)} Anhänge"
                    meta += f" · 📎 {att_lbl}"
                p_uid = str(task.get("parent_uid") or "").strip()
                if p_uid and depth == 0 and p_uid in all_by_uid:
                    p_title = GLib.markup_escape_text(str(all_by_uid[p_uid].get("title") or ""))
                    meta += f" · Unteraufgabe von „{p_title}“"
                if src:
                    meta += f" · <span foreground='{src.get('color', c_em)}'>●</span> {GLib.markup_escape_text(src['name'])}"
                if task.get("scheduled_event_id"):
                    meta += f" · <span foreground='{c_em}'>Im Kalender eingeplant</span>"
                m_lbl = Gtk.Label()
                m_lbl.set_markup(f"<small>{meta}</small>")
                m_lbl.set_xalign(0.0)
                m_lbl.set_line_wrap(True)
                info.pack_start(m_lbl, False, False, 0)
                row.pack_start(info, True, True, 0)

                task_url = str(task_meta.get("url") or "").strip()
                if is_safe_http_url(task_url):
                    link_btn = Gtk.LinkButton.new_with_label(task_url, "Link")
                    link_btn.set_tooltip_text(task_url)
                    row.pack_start(link_btn, False, False, 0)

                if not task.get("completed"):
                    tb_btn = Gtk.Button.new_with_label("Zeitblock planen")
                    tb_btn.connect("clicked", self._on_timebox, task["id"])
                    row.pack_start(tb_btn, False, False, 0)

                edit_btn = Gtk.Button.new_with_label("Bearbeiten")
                edit_btn.connect("clicked", self._on_edit, task["id"])
                row.pack_start(edit_btn, False, False, 0)

                del_btn = Gtk.Button.new_with_label("Löschen")
                del_btn.connect("clicked", self._on_delete, task["id"])
                row.pack_end(del_btn, False, False, 0)

                self.list_box.add(row)
        self.list_box.show_all()

    def _on_toggle(self, btn: Gtk.CheckButton, task_id: str) -> None:
        done = btn.get_active()
        for t in self.get_store()["tasks"]:
            if t["id"] == task_id:
                if done:
                    advanced, _next_iso = advance_recurring_task(t)
                    if not advanced:
                        t["completed"] = True
                        t["status"] = "COMPLETED"
                        t["percent_complete"] = 100
                        t["completed_at"] = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                else:
                    t["completed"] = False
                    t["status"] = "NEEDS-ACTION"
                    t["percent_complete"] = 0
                    t.pop("completed_at", None)
                touch_sync_metadata(t, is_new=False, prev=t, is_task=True)
        self.on_mutate()
        if self.on_task_upsert is not None:
            self.on_task_upsert(task_id)

    def _on_edit(self, _btn: Gtk.Button, task_id: str) -> None:
        store = self.get_store()
        task = next((t for t in store["tasks"] if t["id"] == task_id), None)
        if not task:
            return
        old_task = copy.deepcopy(task)
        toplevel = self.get_toplevel()
        parent = toplevel if isinstance(toplevel, Gtk.Window) else None

        def on_save(updated: dict[str, Any]) -> None:
            old_cal_id = old_task.get("calendar_id")
            new_cal_id = updated.get("calendar_id", old_cal_id)
            if new_cal_id != old_cal_id:
                old_src = next((s for s in store.get("sources", []) if s.get("id") == old_cal_id), None)
                if old_src is not None and self.on_task_delete is not None:
                    self.on_task_delete(copy.deepcopy(old_src), old_task)
                for meta_key in ("remote_uid", "remote_href", "remote_etag", "sync_pending"):
                    task.pop(meta_key, None)
            if not updated.get("start_date"):
                task.pop("start_date", None)
                task.pop("start_time", None)
                task.pop("start_all_day", None)
            if not updated.get("due_date"):
                task.pop("due_time", None)
                task.pop("due_all_day", None)
            if not updated.get("parent_uid"):
                task.pop("parent_uid", None)
            else:
                # Sicherstellen, dass die verknuepfte Elternaufgabe dieselbe UID beim CalDAV-Push nutzt
                p_uid = str(updated["parent_uid"]).strip()
                for cand in store.get("tasks", []):
                    cand_uid = str(cand.get("remote_uid") or f"{cand['id']}@clockenstein-ng.local").strip()
                    if cand_uid == p_uid and not cand.get("remote_uid"):
                        cand["remote_uid"] = p_uid
                        break
            task.update(updated)
            if not task.get("start_date"):
                task.pop("start_date", None)
            if not task.get("parent_uid"):
                task.pop("parent_uid", None)
            if not task.get("rrule"):
                task.pop("rrule", None)
            if str(task.get("recurrence") or "none").lower() == "none" and not task.get("rrule"):
                task.pop("recurrence", None)
                task.pop("exdates", None)
                task.pop("rdates", None)
            if "alarms" in task and isinstance(task.get("extra_ics_subcomponents"), list):
                cleaned_subs = [
                    blk
                    for blk in task["extra_ics_subcomponents"]
                    if not (isinstance(blk, list) and blk and str(blk[0]).strip().upper() == "BEGIN:VALARM")
                ]
                if cleaned_subs:
                    task["extra_ics_subcomponents"] = cleaned_subs
                else:
                    task.pop("extra_ics_subcomponents", None)
            st = str(task.get("status") or ("COMPLETED" if task.get("completed") else "NEEDS-ACTION")).upper()
            task["status"] = st
            task["completed"] = st == "COMPLETED"
            if task["completed"]:
                task["percent_complete"] = 100
                if not task.get("completed_at"):
                    task["completed_at"] = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            elif st == "IN-PROCESS":
                pct = task.get("percent_complete")
                if not isinstance(pct, int) or not (1 <= pct <= 99):
                    task["percent_complete"] = 50
                task.pop("completed_at", None)
            else:
                task["percent_complete"] = 0
                task.pop("completed_at", None)
            if not task.get("categories"):
                task.pop("categories", None)
            if not str(task.get("classification") or "").strip():
                task.pop("classification", None)
            if not str(task.get("url") or "").strip():
                task.pop("url", None)
            if not task.get("resources"):
                task.pop("resources", None)
            if not task.get("attachments"):
                task.pop("attachments", None)
            if "organizer" not in task or "attendees" not in task:
                orig_t_org, orig_t_atts = get_effective_invitations(old_task)
                if "organizer" not in task and orig_t_org is not None:
                    task["organizer"] = orig_t_org
                if "attendees" not in task and orig_t_atts:
                    task["attendees"] = orig_t_atts
            touch_sync_metadata(task, is_new=False, prev=old_task, is_task=True)
            self.on_mutate()
            if self.on_task_upsert is not None:
                self.on_task_upsert(task_id)

        open_task_editor_dialog(parent, store, task, on_save)

    def _on_delete(self, _btn: Gtk.Button, task_id: str) -> None:
        store = self.get_store()
        deleted = next((t for t in store["tasks"] if t["id"] == task_id), None)
        old_src = (
            next((s for s in store.get("sources", []) if s.get("id") == deleted.get("calendar_id")), None)
            if deleted is not None
            else None
        )
        store["tasks"] = [t for t in store["tasks"] if t["id"] != task_id]
        self.on_mutate()
        if deleted is not None and old_src is not None and self.on_task_delete is not None:
            self.on_task_delete(copy.deepcopy(old_src), copy.deepcopy(deleted))

    def _on_timebox(self, _btn: Gtk.Button, task_id: str) -> None:
        store = self.get_store()
        task = next((t for t in store["tasks"] if t["id"] == task_id), None)
        if not task:
            return
        start_dt, end_dt = find_next_free_slot(store, int(task.get("duration_minutes", 45)))
        ev_id = f"ev_tb_{uuid.uuid4().hex[:8]}"
        tb_event: dict[str, Any] = {
            "id": ev_id,
            "calendar_id": task.get("calendar_id", store["sources"][0]["id"]),
            "title": f"Zeitblock: {task['title']}",
            "location": "",
            "description": task.get("notes", ""),
            "start": start_dt.strftime("%Y-%m-%dT%H:%M"),
            "end": end_dt.strftime("%Y-%m-%dT%H:%M"),
            "all_day": False,
            "reminder_minutes": 10,
            "recurrence": "none",
        }
        touch_sync_metadata(tb_event, is_new=True, is_task=False)
        store["events"].append(tb_event)
        task["scheduled_event_id"] = ev_id
        send_desktop_notification(
            "Zeitblock eingeplant",
            f"{task['title']} am {start_dt.strftime('%d.%m. %H:%M')}–{end_dt.strftime('%H:%M')}",
        )
        self.on_mutate()
        if self.on_event_upsert is not None:
            self.on_event_upsert(ev_id)


class ClocksPage(Gtk.Box):
    def __init__(
        self,
        get_store: Callable[[], dict[str, Any]],
        on_mutate: Callable[[], None],
        on_timer_state_changed: Callable[[bool, int], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self.set_border_width(20)
        self.get_store = get_store
        self.on_mutate = on_mutate
        self.on_timer_state_changed = on_timer_state_changed

        self.timer_total = 25 * 60
        self.timer_left = 25 * 60
        self.timer_running = False
        self.timer_label_text = "Fokus (25 Min.)"
        self.timer_source_id: int | None = None
        self._alive: bool = True
        self.connect("destroy", self._on_destroy)

        # Kompakte Unterzeile (Modultitel 'Wecker & Fokus-Timer' steht bereits in der Topbar)
        s_lbl = Gtk.Label(label="Wiederkehrende Desktop-Wecker (Mo–So) kombiniert mit einem Hintergrund-Fokustimer.")
        s_lbl.set_xalign(0.0)
        s_lbl.get_style_context().add_class("dim-label")
        self.pack_start(s_lbl, False, False, 0)
        self.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        columns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)

        # Links: Wiederkehrende Wecker
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        left.set_hexpand(True)

        form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        form.get_style_context().add_class("cn-panel")

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        def _labeled_field(caption: str, widget: Gtk.Widget, *, expand: bool = False) -> Gtk.Box:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            cap = Gtk.Label()
            cap.set_markup(f"<small>{GLib.markup_escape_text(caption)}</small>")
            cap.set_xalign(0.0)
            cap.get_style_context().add_class("dim-label")
            col.pack_start(cap, False, False, 0)
            col.pack_start(widget, False, False, 0)
            if expand:
                col.set_hexpand(True)
            return col

        self.time_entry = Gtk.Entry(text="07:30")
        self.time_entry.set_width_chars(6)
        self.time_entry.get_style_context().add_class("cn-mono")
        self.label_entry = Gtk.Entry(placeholder_text="Beschriftung (z. B. Morgenroutine)")
        self.label_entry.set_hexpand(True)
        self.label_entry.connect("activate", self.on_add_alarm)

        self.sound_combo = Gtk.ComboBoxText()
        self.sound_combo.append("chime", "Sanfter Dreiklang")
        self.sound_combo.append("bell", "Helle Glocke")
        self.sound_combo.append("pulse", "Digital-Puls")
        self.sound_combo.set_active_id("chime")

        self.snooze_combo = Gtk.ComboBoxText()
        for m in (5, 10, 15):
            self.snooze_combo.append(str(m), f"{m} Min.")
        self.snooze_combo.set_active_id("10")

        top_row.pack_start(_labeled_field("Uhrzeit", self.time_entry), False, False, 0)
        top_row.pack_start(_labeled_field("Beschriftung", self.label_entry, expand=True), True, True, 0)
        top_row.pack_start(_labeled_field("Signalton", self.sound_combo), False, False, 0)
        top_row.pack_start(_labeled_field("Schlummern", self.snooze_combo), False, False, 0)
        form.pack_start(top_row, False, False, 0)

        days_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.day_toggles: list[Gtk.ToggleButton] = []
        for idx, wd in enumerate(GERMAN_WEEKDAYS_SHORT):
            tb = Gtk.ToggleButton(label=wd)
            tb.set_active(idx < 5)
            tb.connect("toggled", self._style_day_toggle)
            self._style_day_toggle(tb)
            self.day_toggles.append(tb)
            days_row.pack_start(tb, False, False, 0)

        preview_sound_btn = Gtk.Button.new_with_label("🔊 Ton vorhören")
        preview_sound_btn.set_tooltip_text("Gewählten Signalton kurz anhören")
        preview_sound_btn.connect("clicked", lambda _b: self._preview_alarm_sound(self.sound_combo.get_active_id() or "chime"))

        add_btn = Gtk.Button.new_with_label("+ Wecker")
        add_btn.get_style_context().add_class("cn-primary-btn")
        add_btn.connect("clicked", self.on_add_alarm)
        days_row.pack_end(add_btn, False, False, 0)
        days_row.pack_end(preview_sound_btn, False, False, 4)
        form.pack_start(days_row, False, False, 0)
        left.pack_start(form, False, False, 0)

        # Abschnittsüberschrift & Zähler über der Wecker-Liste
        alarms_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        alarms_title = Gtk.Label()
        alarms_title.set_markup("<b>Wiederkehrende Wecker</b>")
        alarms_title.set_xalign(0.0)
        self.alarms_count_lbl = Gtk.Label(label="0 von 0 aktiv")
        self.alarms_count_lbl.set_xalign(1.0)
        self.alarms_count_lbl.get_style_context().add_class("dim-label")
        self.alarms_count_lbl.get_style_context().add_class("cn-mono")
        alarms_hdr.pack_start(alarms_title, True, True, 0)
        alarms_hdr.pack_end(self.alarms_count_lbl, False, False, 0)
        left.pack_start(alarms_hdr, False, False, 0)

        list_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        list_panel.get_style_context().add_class("cn-panel")
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.alarms_list = Gtk.ListBox()
        self.alarms_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.alarms_list.get_style_context().add_class("cn-list-divider")
        scrolled.add(self.alarms_list)
        list_panel.pack_start(scrolled, True, True, 0)
        left.pack_start(list_panel, True, True, 0)
        columns.pack_start(left, True, True, 0)

        # Rechts: Fokus- & Pomodoro-Timer
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        right.set_size_request(330, -1)
        right.get_style_context().add_class("cn-panel")

        rt = Gtk.Label()
        rt.set_markup("<b>Fokus- &amp; Pomodoro-Timer</b>")
        rt.set_xalign(0.0)
        right.pack_start(rt, False, False, 0)

        self.timer_mode_lbl = Gtk.Label(label=self.timer_label_text)
        self.timer_mode_lbl.get_style_context().add_class("dim-label")
        right.pack_start(self.timer_mode_lbl, False, False, 2)

        self.timer_digits = Gtk.Label(label="25:00")
        self.timer_digits.get_style_context().add_class("cn-timer-big")
        right.pack_start(self.timer_digits, False, False, 8)

        self.timer_progress = Gtk.ProgressBar()
        self.timer_progress.get_style_context().add_class("cn-timer-progress")
        self.timer_progress.set_fraction(0.0)
        right.pack_start(self.timer_progress, False, False, 4)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.toggle_btn = Gtk.Button.new_with_label("Starten")
        self.toggle_btn.get_style_context().add_class("cn-primary-btn")
        self.toggle_btn.connect("clicked", self.on_toggle_timer)
        reset_btn = Gtk.Button.new_with_label("Zurücksetzen")
        reset_btn.connect("clicked", self.on_reset_timer)
        btn_row.pack_start(self.toggle_btn, True, True, 0)
        btn_row.pack_start(reset_btn, True, True, 0)
        right.pack_start(btn_row, False, False, 6)

        preset_grid = Gtk.Grid(column_spacing=6, row_spacing=6)
        presets = [
            ("Fokus (25 Min.)", 25),
            ("Kurzpause (5 Min.)", 5),
            ("Lange Pause (15 Min.)", 15),
            ("Deep Work (50 Min.)", 50),
        ]
        for idx, (label, mins) in enumerate(presets):
            pb = Gtk.Button.new_with_label(label)
            pb.set_hexpand(True)
            pb.connect("clicked", lambda _b, m=mins, l=label: self.select_preset(m, l))
            preset_grid.attach(pb, idx % 2, idx // 2, 1, 1)
        right.pack_start(preset_grid, False, False, 4)

        custom_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_spin = Gtk.SpinButton.new_with_range(1, 180, 1)
        self.custom_spin.set_value(10)
        apply_btn = Gtk.Button.new_with_label("Übernehmen")
        apply_btn.connect(
            "clicked",
            lambda *_: self.select_preset(
                int(self.custom_spin.get_value()),
                f"Countdown ({int(self.custom_spin.get_value())} Min.)",
            ),
        )
        custom_row.pack_start(self.custom_spin, False, False, 0)
        custom_row.pack_start(Gtk.Label(label="Minuten"), False, False, 0)
        custom_row.pack_end(apply_btn, False, False, 0)
        right.pack_start(custom_row, False, False, 4)

        columns.pack_start(right, False, False, 0)
        self.pack_start(columns, True, True, 0)

    def _style_day_toggle(self, tb: Gtk.ToggleButton) -> None:
        ctx = tb.get_style_context()
        if tb.get_active():
            ctx.add_class("cn-day-toggle-active")
        else:
            ctx.remove_class("cn-day-toggle-active")

    _ALARM_SOUND_LABELS: dict[str, str] = {
        "chime": "Sanfter Dreiklang",
        "bell": "Helle Glocke",
        "pulse": "Digital-Puls",
    }

    def _preview_alarm_sound(self, sound_id: str) -> None:
        try:
            Gdk.beep()
        except Exception:
            pass
        label = self._ALARM_SOUND_LABELS.get(sound_id, "Sanfter Dreiklang")
        send_desktop_notification("Signalton-Vorschau", f"Gewählter Weckton: {label}")

    def on_add_alarm(self, *_args: Any) -> None:
        days = [i + 1 for i, tb in enumerate(self.day_toggles) if tb.get_active()]
        if not days:
            days = [1, 2, 3, 4, 5, 6, 7]
        self.get_store()["alarms"].append(
            {
                "id": f"alarm_{uuid.uuid4().hex[:8]}",
                "label": self.label_entry.get_text().strip() or "Wecker",
                "time": self.time_entry.get_text().strip() or "07:30",
                "days": days,
                "enabled": True,
                "sound": self.sound_combo.get_active_id() or "chime",
                "snooze_minutes": int(self.snooze_combo.get_active_id() or "10"),
            }
        )
        self.label_entry.set_text("")
        self.on_mutate()

    def refresh(self) -> None:
        for row in self.alarms_list.get_children():
            self.alarms_list.remove(row)

        alarms = self.get_store().get("alarms", [])
        active_count = sum(1 for a in alarms if a.get("enabled"))
        self.alarms_count_lbl.set_text(f"{active_count} von {len(alarms)} aktiv")

        if not alarms:
            empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            empty_box.set_margin_top(36)
            empty_box.set_margin_bottom(36)
            empty_title = Gtk.Label()
            empty_title.set_markup("<b>Noch keine Wecker angelegt</b>")
            empty_sub = Gtk.Label(
                label="Erstellen Sie oben Ihren ersten wiederkehrenden Wecker mit Wochentagen und Signalton."
            )
            empty_sub.set_line_wrap(True)
            empty_sub.get_style_context().add_class("dim-label")
            empty_box.pack_start(empty_title, False, False, 0)
            empty_box.pack_start(empty_sub, False, False, 0)
            self.alarms_list.add(empty_box)
            self.alarms_list.show_all()
            return

        for alarm in alarms:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.set_border_width(10)

            t_lbl = Gtk.Label(label=alarm["time"])
            t_lbl.get_style_context().add_class("cn-clock-big")
            row.pack_start(t_lbl, False, False, 0)

            days = alarm.get("days", [1, 2, 3, 4, 5])
            if len(days) == 7:
                day_txt = "Täglich"
            elif days == [1, 2, 3, 4, 5]:
                day_txt = "Mo–Fr"
            elif days == [6, 7]:
                day_txt = "Wochenende"
            else:
                day_txt = ", ".join(GERMAN_WEEKDAYS_SHORT[d - 1] for d in days if 1 <= d <= 7)

            sound_name = self._ALARM_SOUND_LABELS.get(str(alarm.get("sound") or "chime"), "Sanfter Dreiklang")
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            n_lbl = Gtk.Label()
            n_lbl.set_markup(f"<b>{GLib.markup_escape_text(alarm['label'])}</b>")
            n_lbl.set_xalign(0.0)
            m_lbl = Gtk.Label(
                label=f"{day_txt} · {sound_name} · Schlummern {alarm.get('snooze_minutes', 10)} Min."
            )
            m_lbl.set_xalign(0.0)
            m_lbl.get_style_context().add_class("dim-label")
            info.pack_start(n_lbl, False, False, 0)
            info.pack_start(m_lbl, False, False, 0)
            row.pack_start(info, True, True, 0)

            test_btn = Gtk.Button.new_with_label("Testen")
            test_btn.connect(
                "clicked",
                lambda _b, a=alarm: (
                    self._preview_alarm_sound(str(a.get("sound") or "chime")),
                    send_desktop_notification(f"Wecker-Test: {a['label']}", f"{a['time']} Uhr"),
                ),
            )
            row.pack_start(test_btn, False, False, 0)

            sw = Gtk.Switch()
            sw.set_valign(Gtk.Align.CENTER)
            sw.set_active(bool(alarm.get("enabled")))
            sw.connect("notify::active", self._on_toggle_alarm, alarm["id"])
            row.pack_start(sw, False, False, 0)

            del_btn = Gtk.Button.new_with_label("Löschen")
            del_btn.connect("clicked", self._on_delete_alarm, alarm["id"])
            row.pack_end(del_btn, False, False, 0)

            self.alarms_list.add(row)
        self.alarms_list.show_all()

    def _on_toggle_alarm(self, sw: Gtk.Switch, _pspec: Any, alarm_id: str) -> None:
        for a in self.get_store()["alarms"]:
            if a["id"] == alarm_id:
                a["enabled"] = sw.get_active()
        self.on_mutate()

    def _on_delete_alarm(self, _btn: Gtk.Button, alarm_id: str) -> None:
        store = self.get_store()
        store["alarms"] = [a for a in store["alarms"] if a["id"] != alarm_id]
        self.on_mutate()

    def _update_timer_ui(self) -> None:
        mins, secs = divmod(self.timer_left, 60)
        self.timer_digits.set_text(f"{mins:02d}:{secs:02d}")
        frac = 0.0 if self.timer_total <= 0 else (self.timer_total - self.timer_left) / self.timer_total
        self.timer_progress.set_fraction(max(0.0, min(1.0, frac)))
        self.on_timer_state_changed(self.timer_running, self.timer_left)

    def select_preset(self, mins: int, label: str) -> None:
        self.timer_running = False
        self.toggle_btn.set_label("Starten")
        self.timer_total = mins * 60
        self.timer_left = mins * 60
        self.timer_label_text = label
        self.timer_mode_lbl.set_text(label)
        self._update_timer_ui()

    def on_toggle_timer(self, *_args: Any) -> None:
        if self.timer_left <= 0:
            self.timer_left = self.timer_total
        self.timer_running = not self.timer_running
        self.toggle_btn.set_label("Pausieren" if self.timer_running else "Starten")
        if self.timer_running and self.timer_source_id is None:
            self.timer_source_id = GLib.timeout_add_seconds(1, self._tick_timer)
        self._update_timer_ui()

    def on_reset_timer(self, *_args: Any) -> None:
        self.timer_running = False
        self.toggle_btn.set_label("Starten")
        self.timer_left = self.timer_total
        self._update_timer_ui()

    def _on_destroy(self, *_args: Any) -> None:
        self._alive = False
        self.timer_running = False
        if self.timer_source_id is not None:
            try:
                GLib.source_remove(self.timer_source_id)
            except Exception:
                pass
            self.timer_source_id = None

    def _tick_timer(self) -> bool:
        if not self._alive or not self.timer_running:
            self.timer_source_id = None
            return False
        if self.timer_left <= 1:
            self.timer_left = 0
            self.timer_running = False
            self.timer_source_id = None
            self.toggle_btn.set_label("Starten")
            self._update_timer_ui()
            send_desktop_notification("Timer abgelaufen", f"{self.timer_label_text} wurde abgeschlossen.")
            return False
        self.timer_left -= 1
        self._update_timer_ui()
        return True


class WorldClockPage(Gtk.Box):
    def __init__(
        self,
        get_store: Callable[[], dict[str, Any]],
        on_mutate: Callable[[], None],
        on_schedule_meeting: Callable[[datetime], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.set_border_width(20)
        self.get_store = get_store
        self.on_mutate = on_mutate
        self.on_schedule_meeting = on_schedule_meeting
        self.offset_hours = 0

        # Kompakte Unterzeile + Stadt hinzufuegen (Modultitel steht bereits in der Topbar)
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        s_lbl = Gtk.Label(label="Vergleichen Sie internationale Arbeitszeiten und planen Sie globale Meetings.")
        s_lbl.set_xalign(0.0)
        s_lbl.set_valign(Gtk.Align.CENTER)
        s_lbl.get_style_context().add_class("dim-label")
        hdr.pack_start(s_lbl, True, True, 0)

        self.city_combo = Gtk.ComboBoxText()
        add_city_btn = Gtk.Button.new_with_label("+ Stadt")
        add_city_btn.get_style_context().add_class("cn-primary-btn")
        add_city_btn.connect("clicked", self.on_add_city)
        hdr.pack_end(add_city_btn, False, False, 0)
        hdr.pack_end(self.city_combo, False, False, 0)
        self.pack_start(hdr, False, False, 0)

        # Interaktiver Meeting-Zeitversatz-Regler
        sim_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sim_panel.get_style_context().add_class("cn-panel")
        sim_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        sim_hdr_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        sim_title = Gtk.Label()
        sim_title.set_markup("<b>Meeting-Zeit simulieren</b>")
        sim_title.set_xalign(0.0)
        self.sim_label = Gtk.Label(label="Aktuelle Echtzeit in allen Zeitzonen")
        self.sim_label.set_xalign(0.0)
        self.sim_label.get_style_context().add_class("dim-label")
        sim_hdr_col.pack_start(sim_title, False, False, 0)
        sim_hdr_col.pack_start(self.sim_label, False, False, 0)
        sim_top.pack_start(sim_hdr_col, True, True, 0)

        self.now_btn = Gtk.Button.new_with_label("Jetzt")
        self.now_btn.set_valign(Gtk.Align.CENTER)
        self.now_btn.set_no_show_all(True)
        self.now_btn.hide()
        self.now_btn.connect("clicked", lambda *_: self.scale.set_value(0))
        book_btn = Gtk.Button.new_with_label("Meeting zu dieser Zeit anlegen")
        book_btn.set_valign(Gtk.Align.CENTER)
        book_btn.get_style_context().add_class("cn-primary-btn")
        book_btn.connect("clicked", lambda *_: self.on_schedule_meeting(self._preview_dt()))
        sim_top.pack_end(book_btn, False, False, 0)
        sim_top.pack_end(self.now_btn, False, False, 0)
        sim_panel.pack_start(sim_top, False, False, 0)

        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -12, 24, 1)
        self.scale.set_value(0)
        self.scale.set_draw_value(True)
        self.scale.get_style_context().add_class("cn-scale")
        self.scale.connect("value-changed", self._on_scale_changed)
        sim_panel.pack_start(self.scale, False, False, 0)

        ticks_grid = Gtk.Grid()
        ticks_grid.set_column_homogeneous(True)
        for idx, (txt, align) in enumerate(
            [("-12 Std.", 0.0), ("Jetzt (0)", 0.33), ("+12 Std.", 0.67), ("+24 Std.", 1.0)]
        ):
            tl = Gtk.Label()
            tl.set_markup(f"<small>{txt}</small>")
            tl.set_xalign(align)
            tl.get_style_context().add_class("dim-label")
            tl.get_style_context().add_class("cn-mono")
            ticks_grid.attach(tl, idx, 0, 1, 1)
        sim_panel.pack_start(ticks_grid, False, False, 0)
        self.pack_start(sim_panel, False, False, 0)

        list_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        list_panel.get_style_context().add_class("cn-panel")
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.list_box = Gtk.ListBox()
        self.list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.list_box.get_style_context().add_class("cn-list-divider")
        scrolled.add(self.list_box)
        list_panel.pack_start(scrolled, True, True, 0)
        self.pack_start(list_panel, True, True, 0)

    def _preview_dt(self) -> datetime:
        dt = datetime.now() + timedelta(hours=self.offset_hours)
        if self.offset_hours != 0:
            dt = dt.replace(minute=0, second=0, microsecond=0)
        return dt

    def _on_scale_changed(self, scale: Gtk.Scale) -> None:
        self.offset_hours = int(round(scale.get_value()))
        if self.offset_hours == 0:
            self.sim_label.set_text("Aktuelle Echtzeit in allen Zeitzonen")
            self.now_btn.hide()
        else:
            sign = "+" if self.offset_hours > 0 else ""
            self.sim_label.set_text(
                f"Vorschau: {sign}{self.offset_hours} Std. ({self._preview_dt().strftime('%H:%M')} Uhr lokal)"
            )
            self.now_btn.show()
        self.refresh()

    def on_add_city(self, *_args: Any) -> None:
        tz = self.city_combo.get_active_id()
        if not tz:
            return
        match = next((c for c in WORLD_CLOCK_DIRECTORY if c[2] == tz), None)
        if not match:
            return
        store = self.get_store()
        if not any(c["time_zone"] == tz for c in store["world_clocks"]):
            store["world_clocks"].append({"city": match[0], "country": match[1], "time_zone": match[2]})
            self.on_mutate()

    def refresh(self) -> None:
        store = self.get_store()
        existing = {c["time_zone"] for c in store.get("world_clocks", [])}
        self.city_combo.remove_all()
        for city, country, tz in WORLD_CLOCK_DIRECTORY:
            if tz not in existing:
                self.city_combo.append(tz, f"{city} ({country})")
        self.city_combo.set_active(0)

        for row in self.list_box.get_children():
            self.list_box.remove(row)

        ref_utc = self._preview_dt().astimezone(ZoneInfo("UTC"))
        clocks = store.get("world_clocks", [])
        c_em = theme_accent_hex("emerald", self)
        c_amber = theme_accent_hex("amber", self)
        for entry in clocks:
            local_dt = ref_utc.astimezone(ZoneInfo(entry["time_zone"]))
            h = local_dt.hour
            if 8 <= h < 18:
                phase_markup = f"<span foreground='{c_em}'><b>Geschäftszeit</b></span>"
            elif 18 <= h < 22:
                phase_markup = f"<span foreground='{c_amber}'><b>Abendzeit</b></span>"
            else:
                phase_markup = "Nachtzeit"

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.set_border_width(10)

            left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            c_lbl = Gtk.Label()
            c_lbl.set_markup(f"<b>{GLib.markup_escape_text(entry['city'])}</b>")
            c_lbl.set_xalign(0.0)
            m_lbl = Gtk.Label()
            country = entry.get("country", "")
            prefix = f"{GLib.markup_escape_text(country)} · " if country else ""
            m_lbl.set_markup(f"<small>{prefix}<tt>{entry['time_zone']}</tt> · {phase_markup}</small>")
            m_lbl.set_xalign(0.0)
            left.pack_start(c_lbl, False, False, 0)
            left.pack_start(m_lbl, False, False, 0)
            row.pack_start(left, True, True, 0)

            t_lbl = Gtk.Label(label=local_dt.strftime("%H:%M"))
            t_lbl.get_style_context().add_class("cn-clock-big")
            d_lbl = Gtk.Label(label=local_dt.strftime("%a, %d.%m."))
            d_lbl.get_style_context().add_class("dim-label")
            row.pack_start(t_lbl, False, False, 6)
            row.pack_start(d_lbl, False, False, 0)

            if len(clocks) > 1:
                rm_btn = Gtk.Button.new_with_label("Entfernen")
                rm_btn.connect("clicked", self._on_remove, entry["time_zone"])
                row.pack_end(rm_btn, False, False, 0)

            self.list_box.add(row)
        self.list_box.show_all()

    def _on_remove(self, _btn: Gtk.Button, tz: str) -> None:
        store = self.get_store()
        store["world_clocks"] = [c for c in store["world_clocks"] if c["time_zone"] != tz]
        self.on_mutate()


class SourcesPage(Gtk.Box):
    def __init__(
        self,
        parent_win: Gtk.Window,
        get_store: Callable[[], dict[str, Any]],
        on_mutate: Callable[[], None],
        on_theme_setting_changed: Callable[[], None],
        on_reset_demo: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self.set_border_width(20)
        self.parent_win = parent_win
        self.get_store = get_store
        self.on_mutate = on_mutate
        self.on_theme_setting_changed = on_theme_setting_changed
        self.on_reset_demo = on_reset_demo
        self._updating_ui = False

        t_lbl = Gtk.Label(label="Kalenderquellen, Synchronisation & ICS")
        t_lbl.set_xalign(0.0)
        t_lbl.get_style_context().add_class("cn-section-title")
        s_lbl = Gtk.Label(
            label="Verwalten Sie lokale und Remote-Kalender inklusive Offline-Nur-Lesen-Cache sowie RFC-5545-ICS-Import/Export."
        )
        s_lbl.set_xalign(0.0)
        s_lbl.get_style_context().add_class("dim-label")
        self.pack_start(t_lbl, False, False, 0)
        self.pack_start(s_lbl, False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        self.sources_list = Gtk.ListBox()
        self.sources_list.set_selection_mode(Gtk.SelectionMode.NONE)
        body.pack_start(self.sources_list, False, False, 0)

        # 2-spaltig: Neue Kalenderquelle | ICS & Einstellungen
        bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        bottom.set_homogeneous(True)

        # Links: Neue Quelle
        add_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        add_panel.get_style_context().add_class("cn-panel")
        ah = Gtk.Label()
        ah.set_markup("<b>Neue Kalenderquelle hinzufügen</b>")
        ah.set_xalign(0.0)
        add_panel.pack_start(ah, False, False, 0)

        self.src_name_entry = Gtk.Entry(placeholder_text="Kalendername (z. B. Verein, Nextcloud)")
        add_panel.pack_start(self.src_name_entry, False, False, 0)

        self.src_provider = Gtk.ComboBoxText()
        self.src_provider.append("local", "Lokal (Offline)")
        self.src_provider.append("caldav", "CalDAV / Nextcloud")
        self.src_provider.append("google", "Google Kalender")
        self.src_provider.append("webcal", "WebCal-Abo (Nur-Lesen)")
        self.src_provider.set_active_id("local")
        add_panel.pack_start(self.src_provider, False, False, 0)

        self.src_color = Gtk.ComboBoxText()
        for cname, chex in CALENDAR_PALETTE:
            self.src_color.append(chex, f"{cname} ({chex})")
        self.src_color.set_active(0)
        add_panel.pack_start(self.src_color, False, False, 0)

        self.src_url_entry = Gtk.Entry(placeholder_text="Optionale Server- / Feed-URL")
        add_panel.pack_start(self.src_url_entry, False, False, 0)

        add_src_btn = Gtk.Button.new_with_label("+ Kalenderquelle anlegen")
        add_src_btn.get_style_context().add_class("cn-primary-btn")
        add_src_btn.connect("clicked", self.on_add_source)
        add_panel.pack_start(add_src_btn, False, False, 0)
        bottom.pack_start(add_panel, True, True, 0)

        # Rechts: ICS + Einstellungen
        ics_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        ics_panel.get_style_context().add_class("cn-panel")
        ih = Gtk.Label()
        ih.set_markup("<b>iCalendar (.ics) &amp; GTK3-Einstellungen</b>")
        ih.set_xalign(0.0)
        ics_panel.pack_start(ih, False, False, 0)

        ics_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        exp_btn = Gtk.Button.new_with_label("Als .ics exportieren")
        exp_btn.connect("clicked", self.on_export_ics)
        imp_btn = Gtk.Button.new_with_label(".ics importieren")
        imp_btn.connect("clicked", self.on_import_ics)
        ics_btns.pack_start(exp_btn, True, True, 0)
        ics_btns.pack_start(imp_btn, True, True, 0)
        ics_panel.pack_start(ics_btns, False, False, 0)

        ics_panel.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 4)

        self.gtk3_prio_check = Gtk.CheckButton.new_with_label("GTK3-Systemtheme vor Portalen priorisieren")
        self.gtk3_prio_check.connect("toggled", self._on_gtk3_prio_toggled)
        ics_panel.pack_start(self.gtk3_prio_check, False, False, 0)

        work_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        work_row.pack_start(Gtk.Label(label="Arbeitszeiten:"), False, False, 0)
        self.ws_spin = Gtk.SpinButton.new_with_range(5, 12, 1)
        self.we_spin = Gtk.SpinButton.new_with_range(14, 22, 1)
        self.ws_spin.connect("value-changed", self._on_workhours_changed)
        self.we_spin.connect("value-changed", self._on_workhours_changed)
        work_row.pack_start(self.ws_spin, False, False, 0)
        work_row.pack_start(Gtk.Label(label="bis"), False, False, 0)
        work_row.pack_start(self.we_spin, False, False, 0)
        work_row.pack_start(Gtk.Label(label="Uhr"), False, False, 0)
        ics_panel.pack_start(work_row, False, False, 0)

        reset_btn = Gtk.Button.new_with_label("Beispieldaten zurücksetzen")
        reset_btn.connect("clicked", lambda *_: self.on_reset_demo())
        ics_panel.pack_end(reset_btn, False, False, 0)
        bottom.pack_start(ics_panel, True, True, 0)

        body.pack_start(bottom, False, False, 0)
        scrolled.add(body)
        self.pack_start(scrolled, True, True, 0)

    def _on_gtk3_prio_toggled(self, cb: Gtk.CheckButton) -> None:
        if self._updating_ui:
            return
        self.get_store()["settings"]["prefer_gtk3_theme"] = cb.get_active()
        self.on_theme_setting_changed()

    def _on_workhours_changed(self, *_args: Any) -> None:
        if self._updating_ui:
            return
        settings = self.get_store()["settings"]
        settings["workday_start_hour"] = int(self.ws_spin.get_value())
        settings["workday_end_hour"] = int(self.we_spin.get_value())
        self.on_mutate()

    def on_add_source(self, *_args: Any) -> None:
        name = self.src_name_entry.get_text().strip()
        if not name:
            return
        prov = self.src_provider.get_active_id() or "local"
        self.get_store()["sources"].append(
            {
                "id": f"cal_{uuid.uuid4().hex[:8]}",
                "name": name,
                "provider": prov,
                "color": self.src_color.get_active_id() or "#1E8E5A",
                "visible": True,
                "read_only": prov == "webcal",
                "sync_status": "local" if prov == "local" else "synced",
                "remote_url": self.src_url_entry.get_text().strip(),
            }
        )
        self.src_name_entry.set_text("")
        self.src_url_entry.set_text("")
        self.on_mutate()

    def refresh(self) -> None:
        store = self.get_store()
        self._updating_ui = True
        try:
            self.gtk3_prio_check.set_active(bool(store["settings"].get("prefer_gtk3_theme", True)))
            self.ws_spin.set_value(int(store["settings"].get("workday_start_hour", 8)))
            self.we_spin.set_value(int(store["settings"].get("workday_end_hour", 18)))
        finally:
            self._updating_ui = False

        for row in self.sources_list.get_children():
            self.sources_list.remove(row)

        events = store.get("events", [])
        sources = store.get("sources", [])
        for src in sources:
            count = sum(1 for e in events if e.get("calendar_id") == src["id"])
            status = src.get("sync_status", "local")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.set_border_width(10)

            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            n_lbl = Gtk.Label()
            n_lbl.set_markup(
                f"<span foreground='{src.get('color', '#1E8E5A')}'>●</span> <b>{GLib.markup_escape_text(src['name'])}</b>"
            )
            n_lbl.set_xalign(0.0)
            status_txt = (
                "<span foreground='#D97706'>Offline · Nur-Lesen-Cache aktiv</span>"
                if status == "offline_readonly"
                else ("Lokal gespeichert" if status == "local" else "<span foreground='#1E8E5A'>Verbunden</span>")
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
                    "Wieder verbinden" if status == "offline_readonly" else "Offline-Cache testen"
                )
                off_btn.connect("clicked", self._on_toggle_offline, src["id"])
                row.pack_start(off_btn, False, False, 0)

            if len(sources) > 1:
                del_btn = Gtk.Button.new_with_label("Entfernen")
                del_btn.connect("clicked", self._on_delete_source, src["id"])
                row.pack_end(del_btn, False, False, 0)

            self.sources_list.add(row)
        self.sources_list.show_all()

    def _on_toggle_offline(self, _btn: Gtk.Button, source_id: str) -> None:
        for src in self.get_store()["sources"]:
            if src["id"] == source_id:
                src["sync_status"] = (
                    "synced" if src.get("sync_status") == "offline_readonly" else "offline_readonly"
                )
        self.on_mutate()

    def _on_delete_source(self, _btn: Gtk.Button, source_id: str) -> None:
        store = self.get_store()
        store["sources"] = [s for s in store["sources"] if s["id"] != source_id]
        store["events"] = [e for e in store["events"] if e.get("calendar_id") != source_id]
        store["tasks"] = [t for t in store.get("tasks", []) if t.get("calendar_id") != source_id]
        self.on_mutate()

    def on_export_ics(self, *_args: Any) -> None:
        dialog = Gtk.FileChooserDialog(
            title="Kalender als .ics exportieren",
            parent=self.parent_win,
            action=Gtk.FileChooserAction.SAVE,
        )
        dialog.add_buttons("Abbrechen", Gtk.ResponseType.CANCEL, "Speichern", Gtk.ResponseType.OK)
        dialog.set_current_name("clockenstein-ng.ics")
        if dialog.run() == Gtk.ResponseType.OK:
            filename = dialog.get_filename()
            if filename:
                store = self.get_store()
                with open(filename, "w", encoding="utf-8") as fh:
                    fh.write(export_ics(store["events"], tasks=store.get("tasks", [])))
        dialog.destroy()

    def on_import_ics(self, *_args: Any) -> None:
        dialog = Gtk.FileChooserDialog(
            title=".ics-Datei importieren",
            parent=self.parent_win,
            action=Gtk.FileChooserAction.OPEN,
        )
        dialog.add_buttons("Abbrechen", Gtk.ResponseType.CANCEL, "Öffnen", Gtk.ResponseType.OK)
        if dialog.run() == Gtk.ResponseType.OK:
            filename = dialog.get_filename()
            if filename:
                store = self.get_store()
                target = next((s["id"] for s in store["sources"] if not s.get("read_only")), store["sources"][0]["id"])
                with open(filename, "r", encoding="utf-8", errors="ignore") as fh:
                    imported_events, imported_tasks = import_ics_components(fh.read(), target)
                store["events"].extend(imported_events)
                store.setdefault("tasks", []).extend(imported_tasks)
                self.on_mutate()
        dialog.destroy()
