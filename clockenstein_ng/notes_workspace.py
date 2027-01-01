"""Nativer GTK3-Arbeitsbereich für Notizen & Tagesjournal (Markdown, Checklisten, Nextcloud Notes)."""

from __future__ import annotations

import re
import threading
import uuid
from datetime import date, datetime, timezone
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from .contacts_notes_io import (
    count_markdown_checklist,
    export_markdown_file,
    import_markdown_file,
    sync_nextcloud_notes_source,
    toggle_markdown_checkbox,
)

_CHECKBOX_RE = re.compile(r"^(\s*[-*+]\s+)\[([ xX])\](\s*.*)$")
_ORDERED_RE = re.compile(r"^\s*(\d+)\.\s+(.*)$")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _format_journal_label(iso_date: str) -> str:
    if not iso_date:
        return ""
    today_iso = date.today().isoformat()
    try:
        d = date.fromisoformat(iso_date)
        formatted = d.strftime("%d.%m.%Y")
        if iso_date == today_iso:
            return f"Heute · {formatted}"
        return formatted
    except ValueError:
        return iso_date


def _inline_markdown_to_pango(text: str) -> str:
    """Wandelt Inline-Markdown sicher (mit GLib.markup_escape_text) in Pango-Markup um."""
    escaped = GLib.markup_escape_text(text)
    escaped = re.sub(r"`([^`]+)`", r"<tt>\1</tt>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"~~([^~]+)~~", r"<s>\1</s>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", escaped)
    return escaped


class NotesPage(Gtk.Box):
    def __init__(
        self,
        get_store: Callable[[], dict[str, Any]],
        on_mutate: Callable[[], None],
        on_open_settings: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.set_border_width(18)
        self.get_store = get_store
        self.on_mutate = on_mutate
        self.on_open_settings = on_open_settings

        self.view_tab: str = "notes"  # "notes" | "journal"
        self.editor_mode: str = "split"  # "write" | "split" | "preview"
        self.selected_note_id: str | None = None
        self.search_query: str = ""
        self.selected_category: str = ""
        self.selected_tag: str = ""
        self._syncing: bool = False
        self._loading_note: bool = False
        self._updating_filters: bool = False
        self._save_timeout_id: int | None = None

        self._build_ui()

    def _build_ui(self) -> None:
        # Kopfzeile
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        left_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        tab_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        tab_box.get_style_context().add_class("linked")
        self.tab_notes_btn = Gtk.ToggleButton(label="Notizen")
        self.tab_notes_btn.set_active(True)
        self.tab_notes_btn.connect("toggled", self._on_tab_toggled, "notes")
        self.tab_journal_btn = Gtk.ToggleButton(label="Tagesjournal")
        self.tab_journal_btn.connect("toggled", self._on_tab_toggled, "journal")
        tab_box.pack_start(self.tab_notes_btn, False, False, 0)
        tab_box.pack_start(self.tab_journal_btn, False, False, 0)

        today_journal_btn = Gtk.Button(label="Heutige Tagesnotiz")
        today_journal_btn.connect("clicked", self._on_open_today_journal)

        self.subtitle_lbl = Gtk.Label(label="")
        self.subtitle_lbl.get_style_context().add_class("dim-label")

        left_hdr.pack_start(tab_box, False, False, 0)
        left_hdr.pack_start(today_journal_btn, False, False, 0)
        left_hdr.pack_start(self.subtitle_lbl, False, False, 6)
        header.pack_start(left_hdr, True, True, 0)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.sync_btn = Gtk.Button(label="Nextcloud Sync")
        self.sync_btn.connect("clicked", self._on_sync_clicked)
        import_btn = Gtk.Button(label=".md importieren")
        import_btn.connect("clicked", self._on_import_md)
        export_btn = Gtk.Button(label=".md exportieren")
        export_btn.connect("clicked", self._on_export_md)
        new_btn = Gtk.Button(label="+ Neue Notiz")
        new_btn.get_style_context().add_class("cn-primary-btn")
        new_btn.connect("clicked", self._on_new_note)

        actions.pack_start(self.sync_btn, False, False, 0)
        actions.pack_start(import_btn, False, False, 0)
        actions.pack_start(export_btn, False, False, 0)
        actions.pack_start(new_btn, False, False, 0)
        header.pack_end(actions, False, False, 0)
        self.pack_start(header, False, False, 0)

        # Statusbanner
        self.status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.status_bar.get_style_context().add_class("cn-cn-status-bar")
        self.status_lbl = Gtk.Label(label="")
        self.status_lbl.set_xalign(0.0)
        self.status_lbl.set_line_wrap(True)
        close_btn = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        close_btn.set_relief(Gtk.ReliefStyle.NONE)
        close_btn.connect("clicked", lambda _b: self.status_bar.hide())
        self.status_bar.pack_start(self.status_lbl, True, True, 0)
        self.status_bar.pack_end(close_btn, False, False, 0)
        self.pack_start(self.status_bar, False, False, 0)
        self.status_bar.set_no_show_all(True)
        self.status_bar.hide()

        # Haupt-Paned
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(320)

        # Linke Spalte: Suche, Kategorie, Tag, Liste
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_size_request(270, -1)
        left.get_style_context().add_class("cn-panel")

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Notizen durchsuchen…")
        self.search_entry.connect("search-changed", self._on_search_changed)
        left.pack_start(self.search_entry, False, False, 0)

        filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.cat_combo = Gtk.ComboBoxText()
        self.cat_combo.connect("changed", self._on_cat_changed)
        self.tag_combo = Gtk.ComboBoxText()
        self.tag_combo.connect("changed", self._on_tag_changed)
        filter_row.pack_start(self.cat_combo, True, True, 0)
        filter_row.pack_start(self.tag_combo, True, True, 0)
        left.pack_start(filter_row, False, False, 0)

        list_scroll = Gtk.ScrolledWindow()
        list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.note_listbox = Gtk.ListBox()
        self.note_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.note_listbox.get_style_context().add_class("cn-cn-listbox")
        self.note_listbox.connect("row-selected", self._on_row_selected)
        list_scroll.add(self.note_listbox)
        left.pack_start(list_scroll, True, True, 0)

        # Rechte Spalte: Editor + Live-Vorschau
        self.right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.right_box.get_style_context().add_class("cn-panel")

        # Notiz-Metadaten-Zeile 1: Titel + Pin/Fav/Löschen
        meta1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.title_entry = Gtk.Entry()
        self.title_entry.set_placeholder_text("Titel der Notiz…")
        self.title_entry.get_style_context().add_class("cn-cn-note-title-entry")
        self.title_entry.connect("changed", self._on_meta_changed)

        self.pin_btn = Gtk.ToggleButton(label="Anheften")
        self.pin_btn.connect("toggled", self._on_meta_changed)
        self.fav_btn = Gtk.ToggleButton(label="★")
        self.fav_btn.set_tooltip_text("Favorit")
        self.fav_btn.connect("toggled", self._on_meta_changed)
        self.del_btn = Gtk.Button(label="Löschen")
        self.del_btn.connect("clicked", self._on_delete_note)

        meta1.pack_start(self.title_entry, True, True, 0)
        meta1.pack_start(self.pin_btn, False, False, 0)
        meta1.pack_start(self.fav_btn, False, False, 0)
        meta1.pack_start(self.del_btn, False, False, 0)
        self.right_box.pack_start(meta1, False, False, 0)

        # Notiz-Metadaten-Zeile 2: Kategorie, Tags, Journaldatum, Quelle
        meta2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.cat_entry = Gtk.Entry()
        self.cat_entry.set_placeholder_text("Kategorie (z. B. Allgemein)")
        self.cat_entry.connect("changed", self._on_meta_changed)

        self.tags_entry = Gtk.Entry()
        self.tags_entry.set_placeholder_text("Tags (kommagetrennt)")
        self.tags_entry.connect("changed", self._on_meta_changed)

        self.journal_entry = Gtk.Entry()
        self.journal_entry.set_width_chars(11)
        self.journal_entry.set_placeholder_text("JJJJ-MM-TT")
        self.journal_entry.set_tooltip_text("Optionales Datum für das Tagesjournal")
        self.journal_entry.connect("changed", self._on_meta_changed)

        self.note_source_combo = Gtk.ComboBoxText()
        self.note_source_combo.connect("changed", self._on_meta_changed)
        self.note_source_combo.set_no_show_all(True)

        meta2.pack_start(self.cat_entry, True, True, 0)
        meta2.pack_start(self.tags_entry, True, True, 0)
        meta2.pack_start(self.journal_entry, False, False, 0)
        meta2.pack_start(self.note_source_combo, False, False, 0)
        self.right_box.pack_start(meta2, False, False, 0)

        # Formatierungs- & Ansichtsleiste
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        fmt_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        for lbl, snippet in [
            ("H2", "\n## Überschrift\n"),
            ("Fett", "**Text**"),
            ("Kursiv", "*Text*"),
            ("Checkliste", "\n- [ ] Aufgabe"),
            ("Liste", "\n- Punkt"),
            ("Zitat", "\n> Hinweis"),
            ("Code", "`code`"),
        ]:
            b = Gtk.Button(label=lbl)
            b.set_relief(Gtk.ReliefStyle.NONE)
            b.connect("clicked", lambda _btn, s=snippet: self._insert_snippet(s))
            fmt_box.pack_start(b, False, False, 0)

        mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        mode_box.get_style_context().add_class("linked")
        self.mode_buttons: dict[str, Gtk.ToggleButton] = {}
        for key, label in [("write", "Schreiben"), ("split", "Geteilt"), ("preview", "Vorschau")]:
            mb = Gtk.ToggleButton(label=label)
            mb.set_active(key == self.editor_mode)
            mb.connect("toggled", self._on_editor_mode_toggled, key)
            mode_box.pack_start(mb, False, False, 0)
            self.mode_buttons[key] = mb

        toolbar.pack_start(fmt_box, True, True, 0)
        toolbar.pack_end(mode_box, False, False, 0)
        self.right_box.pack_start(toolbar, False, False, 0)
        self.right_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        # Split-Bereich: Editor + Vorschau
        self.body_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.editor_scroll = Gtk.ScrolledWindow()
        self.editor_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.editor_scroll.set_shadow_type(Gtk.ShadowType.IN)
        self.text_view = Gtk.TextView()
        self.text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.text_view.set_left_margin(10)
        self.text_view.set_right_margin(10)
        self.text_view.set_top_margin(8)
        self.text_view.set_bottom_margin(8)
        self.text_view.get_style_context().add_class("cn-mono")
        self.text_view.get_buffer().connect("changed", self._on_content_changed)
        self.editor_scroll.add(self.text_view)

        self.preview_scroll = Gtk.ScrolledWindow()
        self.preview_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.preview_box.set_border_width(12)
        self.preview_scroll.add(self.preview_box)

        self.body_paned.pack1(self.editor_scroll, True, False)
        self.body_paned.pack2(self.preview_scroll, True, False)
        self.right_box.pack_start(self.body_paned, True, True, 0)

        paned.pack1(left, False, False)
        paned.pack2(self.right_box, True, False)
        self.pack_start(paned, True, True, 0)

    def _show_status(self, message: str) -> None:
        self.status_lbl.set_text(message)
        self.status_bar.show_all()

    def _get_notes(self) -> list[dict[str, Any]]:
        return list(self.get_store().get("notes") or [])

    def _get_sources(self) -> list[dict[str, Any]]:
        return list(self.get_store().get("note_sources") or [])

    def _filtered_notes(self) -> list[dict[str, Any]]:
        query = self.search_query.strip().lower()
        items: list[dict[str, Any]] = []
        for n in self._get_notes():
            if self.view_tab == "journal" and not str(n.get("journal_date") or "").strip():
                continue
            if self.selected_category and str(n.get("category") or "Allgemein") != self.selected_category:
                continue
            if self.selected_tag and self.selected_tag not in (n.get("tags") or []):
                continue
            if query:
                haystack = " ".join(
                    [
                        str(n.get("title") or ""),
                        str(n.get("content") or ""),
                        str(n.get("category") or ""),
                        str(n.get("journal_date") or ""),
                        " ".join(str(t) for t in (n.get("tags") or [])),
                    ]
                ).lower()
                if query not in haystack:
                    continue
            items.append(n)

        if self.view_tab == "journal":
            items.sort(key=lambda x: (str(x.get("journal_date") or ""), str(x.get("updated_at") or "")), reverse=True)
        else:
            items.sort(key=lambda x: (1 if x.get("pinned") else 0, str(x.get("updated_at") or "")), reverse=True)
        return items

    def refresh(self) -> None:
        all_notes = self._get_notes()
        sources = self._get_sources()
        nc_count = sum(1 for s in sources if s.get("provider") == "nextcloud_notes")
        self.subtitle_lbl.set_text(f"{len(all_notes)} Notizen" + (" · Nextcloud aktiv" if nc_count else " · Lokal"))
        self.sync_btn.set_label("Synchronisiere…" if self._syncing else ("Nextcloud Sync" if nc_count else "Nextcloud einrichten"))
        self.sync_btn.set_sensitive(not self._syncing)

        self._updating_filters = True
        try:
            cats = sorted({str(n.get("category") or "Allgemein").strip() for n in all_notes if str(n.get("category") or "").strip()})
            self.cat_combo.remove_all()
            self.cat_combo.append("", "Alle Kategorien")
            for c in cats:
                self.cat_combo.append(c, c)
            self.cat_combo.set_active_id(self.selected_category if self.selected_category in cats else "")

            tags = sorted({str(t).strip() for n in all_notes for t in (n.get("tags") or []) if str(t).strip()})
            self.tag_combo.remove_all()
            self.tag_combo.append("", "Alle Tags")
            for t in tags:
                self.tag_combo.append(t, f"#{t}")
            self.tag_combo.set_active_id(self.selected_tag if self.selected_tag in tags else "")

            self.note_source_combo.remove_all()
            for src in sources:
                self.note_source_combo.append(str(src["id"]), str(src.get("name") or "Notizen"))
            if len(sources) > 1:
                self.note_source_combo.show()
            else:
                self.note_source_combo.hide()
        finally:
            self._updating_filters = False

        self._rebuild_list()
        self._load_selected_into_editor()
        self._apply_editor_mode_visibility()

    def _rebuild_list(self) -> None:
        for child in self.note_listbox.get_children():
            self.note_listbox.remove(child)

        filtered = self._filtered_notes()
        if not filtered:
            row = Gtk.ListBoxRow()
            row.set_selectable(False)
            row.set_activatable(False)
            lbl = Gtk.Label(
                label="Keine Tagesnotizen gefunden. Klicken Sie oben auf „Heutige Tagesnotiz“."
                if self.view_tab == "journal"
                else "Noch keine passenden Notizen vorhanden."
            )
            lbl.set_margin_top(24)
            lbl.set_margin_bottom(24)
            lbl.set_line_wrap(True)
            lbl.get_style_context().add_class("dim-label")
            row.add(lbl)
            self.note_listbox.add(row)
            self.note_listbox.show_all()
            return

        if not self.selected_note_id or not any(n.get("id") == self.selected_note_id for n in filtered):
            self.selected_note_id = str(filtered[0]["id"])

        row_to_select: Gtk.ListBoxRow | None = None
        for note in filtered:
            row = Gtk.ListBoxRow()
            row.note_id = note.get("id")  # type: ignore[attr-defined]
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            box.set_border_width(8)

            top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            prefix = "📌 " if note.get("pinned") else ""
            title_lbl = Gtk.Label(label=f"{prefix}{note.get('title') or 'Ohne Titel'}")
            title_lbl.set_xalign(0.0)
            title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            title_lbl.get_style_context().add_class("cn-cn-item-title")
            top_row.pack_start(title_lbl, True, True, 0)
            if note.get("favorite"):
                star = Gtk.Label(label="★")
                star.get_style_context().add_class("cn-cn-star")
                top_row.pack_end(star, False, False, 0)
            box.pack_start(top_row, False, False, 0)

            meta_parts: list[str] = []
            if note.get("journal_date"):
                meta_parts.append(_format_journal_label(str(note["journal_date"])))
            if note.get("category"):
                meta_parts.append(str(note["category"]))
            done, total = count_markdown_checklist(str(note.get("content") or ""))
            if total > 0:
                meta_parts.append(f"{done}/{total} erledigt")
            meta_lbl = Gtk.Label(label=" · ".join(meta_parts))
            meta_lbl.set_xalign(0.0)
            meta_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            meta_lbl.get_style_context().add_class("dim-label")
            box.pack_start(meta_lbl, False, False, 0)

            snippet_line = next(
                (ln.strip().lstrip("#>-* ") for ln in str(note.get("content") or "").splitlines() if ln.strip()),
                "",
            )
            if snippet_line:
                snip = Gtk.Label(label=snippet_line)
                snip.set_xalign(0.0)
                snip.set_ellipsize(Pango.EllipsizeMode.END)
                snip.get_style_context().add_class("dim-label")
                box.pack_start(snip, False, False, 0)

            row.add(box)
            self.note_listbox.add(row)
            if note.get("id") == self.selected_note_id:
                row_to_select = row

        self.note_listbox.show_all()
        if row_to_select is not None:
            self.note_listbox.select_row(row_to_select)

    def _find_selected_note(self) -> dict[str, Any] | None:
        if not self.selected_note_id:
            return None
        for n in self._get_notes():
            if n.get("id") == self.selected_note_id:
                return n
        return None

    def _load_selected_into_editor(self) -> None:
        note = self._find_selected_note()
        self._loading_note = True
        try:
            has_note = note is not None
            for widget in (
                self.title_entry,
                self.cat_entry,
                self.tags_entry,
                self.journal_entry,
                self.pin_btn,
                self.fav_btn,
                self.del_btn,
                self.text_view,
            ):
                widget.set_sensitive(has_note)

            if note is None:
                self.title_entry.set_text("")
                self.cat_entry.set_text("")
                self.tags_entry.set_text("")
                self.journal_entry.set_text("")
                self.pin_btn.set_active(False)
                self.fav_btn.set_active(False)
                self.text_view.get_buffer().set_text("")
                self._render_preview("")
                return

            self.title_entry.set_text(str(note.get("title") or ""))
            self.cat_entry.set_text(str(note.get("category") or "Allgemein"))
            self.tags_entry.set_text(", ".join(str(t) for t in (note.get("tags") or [])))
            self.journal_entry.set_text(str(note.get("journal_date") or ""))
            self.pin_btn.set_active(bool(note.get("pinned", False)))
            self.fav_btn.set_active(bool(note.get("favorite", False)))
            self.note_source_combo.set_active_id(str(note.get("source_id") or "nsrc_local"))
            content = str(note.get("content") or "")
            self.text_view.get_buffer().set_text(content)
            self._render_preview(content)
        finally:
            self._loading_note = False

    def _apply_editor_mode_visibility(self) -> None:
        if self.editor_mode == "write":
            self.editor_scroll.show()
            self.preview_scroll.hide()
        elif self.editor_mode == "preview":
            self.editor_scroll.hide()
            self.preview_scroll.show()
        else:
            self.editor_scroll.show()
            self.preview_scroll.show()

    def _render_preview(self, content: str) -> None:
        for child in self.preview_box.get_children():
            self.preview_box.remove(child)

        if not content.strip():
            empty = Gtk.Label(label="Noch kein Inhalt – schreiben Sie links Markdown oder fügen Sie eine Checkliste ein.")
            empty.set_xalign(0.0)
            empty.set_line_wrap(True)
            empty.get_style_context().add_class("dim-label")
            self.preview_box.pack_start(empty, False, False, 0)
            self.preview_box.show_all()
            return

        lines = content.replace("\r\n", "\n").split("\n")
        in_code = False
        code_buf: list[str] = []

        for idx, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("```"):
                if not in_code:
                    in_code = True
                    code_buf = []
                else:
                    code_lbl = Gtk.Label(label="\n".join(code_buf))
                    code_lbl.set_xalign(0.0)
                    code_lbl.set_selectable(True)
                    code_lbl.get_style_context().add_class("cn-cn-md-code")
                    self.preview_box.pack_start(code_lbl, False, False, 2)
                    in_code = False
                    code_buf = []
                continue
            if in_code:
                code_buf.append(line)
                continue
            if not stripped:
                continue

            if stripped.startswith("### "):
                lbl = Gtk.Label()
                lbl.set_markup(f"<b>{_inline_markdown_to_pango(stripped[4:].strip())}</b>")
                lbl.set_xalign(0.0)
                lbl.set_line_wrap(True)
                self.preview_box.pack_start(lbl, False, False, 2)
                continue
            if stripped.startswith("## "):
                lbl = Gtk.Label()
                lbl.set_markup(f"<span size='large' weight='bold'>{_inline_markdown_to_pango(stripped[3:].strip())}</span>")
                lbl.set_xalign(0.0)
                lbl.set_line_wrap(True)
                self.preview_box.pack_start(lbl, False, False, 4)
                continue
            if stripped.startswith("# "):
                lbl = Gtk.Label()
                lbl.set_markup(f"<span size='x-large' weight='bold'>{_inline_markdown_to_pango(stripped[2:].strip())}</span>")
                lbl.set_xalign(0.0)
                lbl.set_line_wrap(True)
                self.preview_box.pack_start(lbl, False, False, 6)
                continue

            cb = _CHECKBOX_RE.match(line)
            if cb:
                checked = cb.group(2).lower() == "x"
                check_btn = Gtk.CheckButton()
                check_btn.set_active(checked)
                txt_lbl = Gtk.Label()
                body_markup = _inline_markdown_to_pango(cb.group(3).strip())
                txt_lbl.set_markup(f"<s>{body_markup}</s>" if checked else body_markup)
                txt_lbl.set_xalign(0.0)
                txt_lbl.set_line_wrap(True)
                check_btn.add(txt_lbl)
                check_btn.connect("toggled", lambda _b, line_i=idx: self._on_preview_checkbox_toggled(line_i))
                self.preview_box.pack_start(check_btn, False, False, 1)
                continue

            if stripped.startswith("> "):
                quote_lbl = Gtk.Label()
                quote_lbl.set_markup(f"<i>{_inline_markdown_to_pango(stripped[2:].strip())}</i>")
                quote_lbl.set_xalign(0.0)
                quote_lbl.set_line_wrap(True)
                quote_lbl.get_style_context().add_class("cn-cn-md-quote")
                self.preview_box.pack_start(quote_lbl, False, False, 2)
                continue

            if re.match(r"^\s*[-*+]\s+", line):
                item_text = re.sub(r"^\s*[-*+]\s+", "", line)
                lbl = Gtk.Label()
                lbl.set_markup(f"• {_inline_markdown_to_pango(item_text)}")
                lbl.set_xalign(0.0)
                lbl.set_line_wrap(True)
                self.preview_box.pack_start(lbl, False, False, 1)
                continue

            ord_m = _ORDERED_RE.match(line)
            if ord_m:
                lbl = Gtk.Label()
                lbl.set_markup(f"{GLib.markup_escape_text(ord_m.group(1))}. {_inline_markdown_to_pango(ord_m.group(2))}")
                lbl.set_xalign(0.0)
                lbl.set_line_wrap(True)
                self.preview_box.pack_start(lbl, False, False, 1)
                continue

            p_lbl = Gtk.Label()
            p_lbl.set_markup(_inline_markdown_to_pango(stripped))
            p_lbl.set_xalign(0.0)
            p_lbl.set_line_wrap(True)
            p_lbl.set_selectable(True)
            self.preview_box.pack_start(p_lbl, False, False, 1)

        self.preview_box.show_all()

    # ------------------------------------------------------------------
    # EREIGNISSE & BEARBEITUNG
    # ------------------------------------------------------------------
    def _on_tab_toggled(self, btn: Gtk.ToggleButton, tab_key: str) -> None:
        if not btn.get_active():
            return
        if tab_key == "notes":
            self.tab_journal_btn.set_active(False)
        else:
            self.tab_notes_btn.set_active(False)
        self.view_tab = tab_key
        self._rebuild_list()
        self._load_selected_into_editor()

    def _on_editor_mode_toggled(self, btn: Gtk.ToggleButton, mode_key: str) -> None:
        if not btn.get_active():
            return
        for k, other in self.mode_buttons.items():
            if k != mode_key:
                other.set_active(False)
        self.editor_mode = mode_key
        self._apply_editor_mode_visibility()

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self.search_query = entry.get_text()
        self._rebuild_list()

    def _on_cat_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._updating_filters:
            return
        self.selected_category = combo.get_active_id() or ""
        self._rebuild_list()

    def _on_tag_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._updating_filters:
            return
        self.selected_tag = combo.get_active_id() or ""
        self._rebuild_list()

    def _on_row_selected(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None or not hasattr(row, "note_id"):
            return
        nid = str(getattr(row, "note_id"))
        if nid != self.selected_note_id:
            self.selected_note_id = nid
            self._load_selected_into_editor()

    def _schedule_persist(self) -> None:
        if self._save_timeout_id is not None:
            GLib.source_remove(self._save_timeout_id)
        self._save_timeout_id = GLib.timeout_add(300, self._commit_persist)

    def _commit_persist(self) -> bool:
        self._save_timeout_id = None
        self.on_mutate()
        self._rebuild_list()
        return False

    def _mark_note_dirty(self, note: dict[str, Any]) -> None:
        note["updated_at"] = _now_iso()
        src = next((s for s in self._get_sources() if s.get("id") == note.get("source_id")), None)
        if src and src.get("provider") == "nextcloud_notes":
            note["sync_dirty"] = True

    def _on_meta_changed(self, *_args: Any) -> None:
        if self._loading_note:
            return
        note = self._find_selected_note()
        if note is None:
            return
        note["title"] = self.title_entry.get_text().strip() or "Ohne Titel"
        note["category"] = self.cat_entry.get_text().strip() or "Allgemein"
        note["tags"] = [t.strip() for t in self.tags_entry.get_text().split(",") if t.strip()]
        note["journal_date"] = self.journal_entry.get_text().strip()
        note["pinned"] = bool(self.pin_btn.get_active())
        note["favorite"] = bool(self.fav_btn.get_active())
        src_id = self.note_source_combo.get_active_id()
        if src_id:
            note["source_id"] = src_id
        self._mark_note_dirty(note)
        self._schedule_persist()

    def _on_content_changed(self, buf: Gtk.TextBuffer) -> None:
        if self._loading_note:
            return
        note = self._find_selected_note()
        if note is None:
            return
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
        note["content"] = text
        self._mark_note_dirty(note)
        self._render_preview(text)
        self._schedule_persist()

    def _on_preview_checkbox_toggled(self, line_index: int) -> None:
        note = self._find_selected_note()
        if note is None:
            return
        updated = toggle_markdown_checkbox(str(note.get("content") or ""), line_index)
        note["content"] = updated
        self._mark_note_dirty(note)
        self._loading_note = True
        try:
            self.text_view.get_buffer().set_text(updated)
        finally:
            self._loading_note = False
        self._render_preview(updated)
        self.on_mutate()
        self._rebuild_list()

    def _insert_snippet(self, snippet: str) -> None:
        if self._find_selected_note() is None:
            return
        buf = self.text_view.get_buffer()
        buf.insert_at_cursor(snippet)
        self.text_view.grab_focus()

    def _on_new_note(self, _btn: Gtk.Button) -> None:
        store = self.get_store()
        sources = self._get_sources()
        default_src = sources[0]["id"] if sources else "nsrc_local"
        is_journal = self.view_tab == "journal"
        today_iso = date.today().isoformat()
        now_iso = _now_iso()
        new_note = {
            "id": f"note_{uuid.uuid4().hex[:10]}",
            "source_id": default_src,
            "title": f"Tagesnotiz {date.today().strftime('%d.%m.%Y')}" if is_journal else "Neue Notiz",
            "content": "## Notizen\n\n- [ ] Erster Punkt\n",
            "category": "Tagesjournal" if is_journal else (self.selected_category or "Allgemein"),
            "tags": ["journal"] if is_journal else [],
            "pinned": False,
            "favorite": False,
            "journal_date": today_iso if is_journal else "",
            "linked_event_id": "",
            "created_at": now_iso,
            "updated_at": now_iso,
            "sync_dirty": any(s.get("id") == default_src and s.get("provider") == "nextcloud_notes" for s in sources),
        }
        store.setdefault("notes", []).insert(0, new_note)
        self.selected_note_id = new_note["id"]
        self.on_mutate()
        self.refresh()
        self.title_entry.grab_focus()

    def _on_open_today_journal(self, _btn: Gtk.Button) -> None:
        today_iso = date.today().isoformat()
        existing = next((n for n in self._get_notes() if n.get("journal_date") == today_iso), None)
        self.view_tab = "journal"
        self.tab_journal_btn.set_active(True)
        self.tab_notes_btn.set_active(False)

        if existing is not None:
            self.selected_note_id = str(existing["id"])
            self.refresh()
            return

        store = self.get_store()
        now_iso = _now_iso()
        new_note = {
            "id": f"note_{uuid.uuid4().hex[:10]}",
            "source_id": self._get_sources()[0]["id"] if self._get_sources() else "nsrc_local",
            "title": f"Tagesnotiz {date.today().strftime('%d.%m.%Y')}",
            "content": "## Fokus heute\n\n- [ ] Wichtigste Aufgabe festlegen\n- [ ] Offene Punkte prüfen\n\n## Gedanken\n\n",
            "category": "Tagesjournal",
            "tags": ["journal"],
            "pinned": False,
            "favorite": False,
            "journal_date": today_iso,
            "linked_event_id": "",
            "created_at": now_iso,
            "updated_at": now_iso,
            "sync_dirty": False,
        }
        store.setdefault("notes", []).insert(0, new_note)
        self.selected_note_id = new_note["id"]
        self.on_mutate()
        self.refresh()

    def _on_delete_note(self, _btn: Gtk.Button) -> None:
        note = self._find_selected_note()
        if note is None:
            return
        dlg = Gtk.MessageDialog(
            transient_for=self.get_toplevel() if isinstance(self.get_toplevel(), Gtk.Window) else None,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text=f"Notiz „{note.get('title', 'Ohne Titel')}“ löschen?",
        )
        dlg.format_secondary_text("Die Notiz wird dauerhaft entfernt.")
        resp = dlg.run()
        dlg.destroy()
        if resp != Gtk.ResponseType.OK:
            return

        store = self.get_store()
        if note.get("remote_id") is not None:
            store.setdefault("note_pending_deletes", []).append(
                {"source_id": note.get("source_id"), "remote_id": note.get("remote_id")}
            )
        store["notes"] = [n for n in store.get("notes", []) if n.get("id") != note.get("id")]
        self.selected_note_id = None
        self.on_mutate()
        self.refresh()

    def _on_import_md(self, _btn: Gtk.Button) -> None:
        parent = self.get_toplevel() if isinstance(self.get_toplevel(), Gtk.Window) else None
        dlg = Gtk.FileChooserDialog(
            title="Markdown-Notiz (.md) importieren",
            parent=parent,
            action=Gtk.FileChooserAction.OPEN,
        )
        dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "Importieren", Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name("Markdown-Dateien (*.md, *.txt)")
        flt.add_pattern("*.md")
        flt.add_pattern("*.markdown")
        flt.add_pattern("*.txt")
        dlg.add_filter(flt)

        if dlg.run() == Gtk.ResponseType.OK:
            path = dlg.get_filename()
            dlg.destroy()
            if path:
                try:
                    note = import_markdown_file(path, source_id="nsrc_local")
                    self.get_store().setdefault("notes", []).insert(0, note)
                    self.selected_note_id = note["id"]
                    self.on_mutate()
                    self.refresh()
                    self._show_status(f"Notiz „{note['title']}“ importiert.")
                except Exception as exc:
                    self._show_status(f"Import fehlgeschlagen: {exc}")
        else:
            dlg.destroy()

    def _on_export_md(self, _btn: Gtk.Button) -> None:
        note = self._find_selected_note()
        if note is None:
            self._show_status("Bitte zuerst eine Notiz zum Exportieren auswählen.")
            return
        parent = self.get_toplevel() if isinstance(self.get_toplevel(), Gtk.Window) else None
        dlg = Gtk.FileChooserDialog(
            title="Notiz als Markdown (.md) exportieren",
            parent=parent,
            action=Gtk.FileChooserAction.SAVE,
        )
        dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "Speichern", Gtk.ResponseType.OK)
        dlg.set_do_overwrite_confirmation(True)
        slug = "".join(ch if ch.isalnum() else "-" for ch in str(note.get("title") or "notiz")).strip("-").lower()
        dlg.set_current_name(f"{slug or 'notiz'}.md")
        if dlg.run() == Gtk.ResponseType.OK:
            path = dlg.get_filename()
            dlg.destroy()
            if path:
                try:
                    export_markdown_file(path, note)
                    self._show_status(f"Notiz nach {path} exportiert.")
                except Exception as exc:
                    self._show_status(f"Export fehlgeschlagen: {exc}")
        else:
            dlg.destroy()

    def _on_sync_clicked(self, _btn: Gtk.Button) -> None:
        nc_sources = [s for s in self._get_sources() if s.get("provider") == "nextcloud_notes"]
        if not nc_sources:
            if self.on_open_settings:
                self.on_open_settings("notes_sync")
            else:
                self._show_status("Noch kein Nextcloud-Notes-Konto eingerichtet. Bitte in den Einstellungen hinzufügen.")
            return
        if self._syncing:
            return
        self._syncing = True
        self.refresh()

        def worker() -> None:
            store = self.get_store()
            total_pulled = 0
            total_pushed = 0
            errors: list[str] = []
            for src in nc_sources:
                try:
                    res = sync_nextcloud_notes_source(store, str(src["id"]))
                    total_pulled += res["pulled"]
                    total_pushed += res["pushed"]
                except Exception as exc:
                    src["sync_status"] = "error"
                    src["error_message"] = str(exc)
                    errors.append(f"{src.get('name', 'Nextcloud Notes')}: {exc}")

            def finish() -> bool:
                self._syncing = False
                self.on_mutate()
                self.refresh()
                if errors:
                    self._show_status("Nextcloud-Notes-Fehler: " + " | ".join(errors))
                else:
                    self._show_status(f"Nextcloud Notes abgeglichen: {total_pulled} empfangen, {total_pushed} gesendet.")
                return False

            GLib.idle_add(finish)

        threading.Thread(target=worker, daemon=True).start()
