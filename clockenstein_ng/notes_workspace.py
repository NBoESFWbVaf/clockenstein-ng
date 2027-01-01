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
    count_markdown_words,
    export_markdown_file,
    import_markdown_file,
    sanitize_safe_url,
    sync_nextcloud_notes_source,
    toggle_markdown_checkbox,
)

_CHECKBOX_RE = re.compile(r"^(\s*[-*+]\s+)\[([ xX])\](\s*.*)$")
_ORDERED_RE = re.compile(r"^\s*(\d+)\.\s+(.*)$")
_HR_RE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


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
    # Sichere Markdown-Links vor dem Escapen in Platzhalter auslagern
    link_placeholders: list[tuple[str, str]] = []

    def _replace_link(match: re.Match[str]) -> str:
        label = match.group(1)
        safe_url = sanitize_safe_url(match.group(2))
        if not safe_url:
            return label
        token = f"\x00MDLINK{len(link_placeholders)}\x00"
        link_placeholders.append(
            (token, f'<a href="{GLib.markup_escape_text(safe_url)}">{GLib.markup_escape_text(label)}</a>')
        )
        return token

    prepared = _MD_LINK_RE.sub(_replace_link, text)
    escaped = GLib.markup_escape_text(prepared)
    escaped = re.sub(r"`([^`]+)`", r"<tt>\1</tt>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"~~([^~]+)~~", r"<s>\1</s>", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", escaped)
    for token, markup in link_placeholders:
        escaped = escaped.replace(token, markup)
    return escaped


class NotesPage(Gtk.Box):
    def __init__(
        self,
        get_store: Callable[[], dict[str, Any]],
        on_mutate: Callable[[], None],
        on_open_settings: Callable[[str], None] | None = None,
        on_persist_quiet: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.set_border_width(18)
        self.get_store = get_store
        self.on_mutate = on_mutate
        self.on_open_settings = on_open_settings
        self.on_persist_quiet = on_persist_quiet

        self.view_tab: str = "notes"  # "notes" | "journal"
        self.editor_mode: str = "split"  # "write" | "split" | "preview"
        self.selected_note_id: str | None = None
        self.search_query: str = ""
        self.selected_category: str = ""
        self.selected_tag: str = ""
        self._syncing: bool = False
        self._alive: bool = True
        self._loading_note: bool = False
        self._updating_filters: bool = False
        self._rebuilding_list: bool = False
        self._switching_toggle: bool = False
        self._save_timeout_id: int | None = None
        self._preview_timeout_id: int | None = None

        # Snapshots gegen unnoetiges Neuzeichnen / Flackern
        self._last_cat_items: list[tuple[str, str]] = []
        self._last_tag_items: list[tuple[str, str]] = []
        self._last_source_items: list[tuple[str, str]] = []
        self._last_list_sig: tuple[Any, ...] | None = None
        self._last_preview_text: str | None = None
        self._loaded_note_id: str | None = None
        self._body_paned_positioned: bool = False

        self._build_ui()

    def start_new_note(self) -> None:
        """Öffentliche Aktion für den Topbar-Button '+ Neue Notiz'."""
        self._on_new_note(None)

    def shutdown(self) -> None:
        """Beendet offene Timer sauber und schreibt ausstehende Notizänderungen auf Platte."""
        self._alive = False
        if self._preview_timeout_id is not None:
            try:
                GLib.source_remove(self._preview_timeout_id)
            except Exception:
                pass
            self._preview_timeout_id = None
        if self._save_timeout_id is not None:
            try:
                GLib.source_remove(self._save_timeout_id)
            except Exception:
                pass
            self._save_timeout_id = None
            if self.on_persist_quiet is not None:
                self.on_persist_quiet()
            else:
                self.on_mutate()

    def _build_ui(self) -> None:
        # Kopfzeile
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        left_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        tab_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        tab_box.get_style_context().add_class("linked")
        tab_box.get_style_context().add_class("cn-segmented")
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

        actions.pack_start(self.sync_btn, False, False, 0)
        actions.pack_start(import_btn, False, False, 0)
        actions.pack_start(export_btn, False, False, 0)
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

        # Haupt-Paned (konsistente 320px-Liste + 12px Spaltenabstand wie Adressbuch)
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(320)
        paned.set_wide_handle(False)

        # Linke Spalte: Suche, Kategorie, Tag, Liste
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_size_request(310, -1)
        left.set_margin_end(6)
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

        self.list_scroll = Gtk.ScrolledWindow()
        self.list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.note_listbox = Gtk.ListBox()
        self.note_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.note_listbox.get_style_context().add_class("cn-cn-listbox")
        self.note_listbox.connect("row-selected", self._on_row_selected)
        self.list_scroll.add(self.note_listbox)
        left.pack_start(self.list_scroll, True, True, 0)

        # Rechte Spalte: Editor + Live-Vorschau
        self.right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.right_box.set_margin_start(6)
        self.right_box.get_style_context().add_class("cn-panel")

        # Notiz-Metadaten-Zeile 1: Titel + Pin/Fav/Löschen
        meta1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.title_entry = Gtk.Entry()
        self.title_entry.set_placeholder_text("Titel der Notiz…")
        self.title_entry.get_style_context().add_class("cn-cn-note-title-entry")
        self.title_entry.connect("changed", self._on_meta_changed)

        self.pin_btn = Gtk.ToggleButton(label="Anheften")
        self.pin_btn.get_style_context().add_class("cn-toggle-btn")
        self.pin_btn.connect("toggled", self._on_meta_changed)
        self.fav_btn = Gtk.ToggleButton(label="★")
        self.fav_btn.set_tooltip_text("Favorit")
        self.fav_btn.get_style_context().add_class("cn-toggle-btn")
        self.fav_btn.connect("toggled", self._on_meta_changed)
        self.del_btn = Gtk.Button(label="Löschen")
        self.del_btn.connect("clicked", self._on_delete_note)

        meta1.pack_start(self.title_entry, True, True, 0)
        meta1.pack_start(self.pin_btn, False, False, 0)
        meta1.pack_start(self.fav_btn, False, False, 0)
        meta1.pack_start(self.del_btn, False, False, 0)
        self.right_box.pack_start(meta1, False, False, 0)

        # Notiz-Metadaten-Zeile 2: Kategorie, Tags, Journaldatum, Quelle
        meta2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.cat_entry = Gtk.Entry()
        self.cat_entry.set_width_chars(15)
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

        meta2.pack_start(self.cat_entry, False, False, 0)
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
        mode_box.get_style_context().add_class("cn-segmented")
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

        # Split-Bereich: Editor + Vorschau (50/50 bei Erstlayout, konsistente Rahmen & 12px Abstand)
        self.body_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.body_paned.set_wide_handle(False)
        self.body_paned.connect("size-allocate", self._on_body_paned_allocate)
        self.editor_scroll = Gtk.ScrolledWindow()
        self.editor_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.editor_scroll.set_shadow_type(Gtk.ShadowType.IN)
        self.editor_scroll.set_margin_end(6)
        self.editor_scroll.set_size_request(240, -1)
        self.text_view = Gtk.TextView()
        self.text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.text_view.set_left_margin(12)
        self.text_view.set_right_margin(12)
        self.text_view.set_top_margin(10)
        self.text_view.set_bottom_margin(10)
        self.text_view.get_style_context().add_class("cn-mono")
        self.text_view.get_buffer().connect("changed", self._on_content_changed)
        self.editor_scroll.add(self.text_view)

        self.preview_scroll = Gtk.ScrolledWindow()
        self.preview_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.preview_scroll.set_shadow_type(Gtk.ShadowType.IN)
        self.preview_scroll.set_margin_start(6)
        self.preview_scroll.set_size_request(240, -1)
        self.preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.preview_box.set_border_width(14)
        self.preview_scroll.add(self.preview_box)

        self.body_paned.pack1(self.editor_scroll, True, True)
        self.body_paned.pack2(self.preview_scroll, True, True)
        self.right_box.pack_start(self.body_paned, True, True, 0)

        # Fußzeile mit Checklisten-Fortschritt & Wortanzahl (wie Web-Vorschau)
        self.right_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)
        footer_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer_bar.get_style_context().add_class("cn-cn-note-footer")
        self.footer_checklist_lbl = Gtk.Label(label="Markdown-Notiz")
        self.footer_checklist_lbl.set_xalign(0.0)
        self.footer_checklist_lbl.get_style_context().add_class("dim-label")
        self.footer_words_lbl = Gtk.Label(label="0 Wörter")
        self.footer_words_lbl.set_xalign(1.0)
        self.footer_words_lbl.get_style_context().add_class("dim-label")
        self.footer_words_lbl.get_style_context().add_class("cn-mono")
        footer_bar.pack_start(self.footer_checklist_lbl, True, True, 0)
        footer_bar.pack_end(self.footer_words_lbl, False, False, 0)
        self.right_box.pack_start(footer_bar, False, False, 0)

        paned.pack1(left, False, False)
        paned.pack2(self.right_box, True, False)
        self.pack_start(paned, True, True, 0)

    def _on_body_paned_allocate(self, paned: Gtk.Paned, alloc: Any) -> None:
        if not self._body_paned_positioned and self.editor_mode == "split" and getattr(alloc, "width", 0) > 160:
            self._body_paned_positioned = True
            paned.set_position(alloc.width // 2)

    def _update_footer_stats(self, content: str) -> None:
        done, total = count_markdown_checklist(content)
        if total > 0:
            self.footer_checklist_lbl.set_text(f"☑ {done}/{total} Checklisten-Einträge erledigt")
        else:
            self.footer_checklist_lbl.set_text("Markdown-Notiz")
        words = count_markdown_words(content)
        self.footer_words_lbl.set_text(f"{words} Wörter")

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

    @staticmethod
    def _sync_combo_items(
        combo: Gtk.ComboBoxText,
        items: list[tuple[str, str]],
        last_items: list[tuple[str, str]],
        active_id: str | None,
    ) -> list[tuple[str, str]]:
        if items != last_items:
            combo.remove_all()
            for item_id, label in items:
                combo.append(item_id, label)
            last_items = list(items)
        if active_id is not None and combo.get_active_id() != active_id:
            combo.set_active_id(active_id)
        return last_items

    def _sync_filter_combos(self, all_notes: list[dict[str, Any]], sources: list[dict[str, Any]]) -> None:
        prev_loading = self._loading_note
        self._updating_filters = True
        self._loading_note = True
        try:
            cats = sorted({str(n.get("category") or "Allgemein").strip() for n in all_notes if str(n.get("category") or "").strip()})
            cat_items = [("", "Alle Kategorien")] + [(c, c) for c in cats]
            target_cat = self.selected_category if self.selected_category in cats else ""
            self.selected_category = target_cat
            self._last_cat_items = self._sync_combo_items(
                self.cat_combo, cat_items, self._last_cat_items, target_cat
            )

            tags = sorted({str(t).strip() for n in all_notes for t in (n.get("tags") or []) if str(t).strip()})
            tag_items = [("", "Alle Tags")] + [(t, f"#{t}") for t in tags]
            target_tag = self.selected_tag if self.selected_tag in tags else ""
            self.selected_tag = target_tag
            self._last_tag_items = self._sync_combo_items(
                self.tag_combo, tag_items, self._last_tag_items, target_tag
            )

            source_items = [(str(src["id"]), str(src.get("name") or "Notizen")) for src in sources]
            sel_note = self._find_selected_note()
            target_src = str(sel_note.get("source_id") or "nsrc_local") if sel_note is not None else (source_items[0][0] if source_items else None)
            self._last_source_items = self._sync_combo_items(
                self.note_source_combo, source_items, self._last_source_items, target_src
            )
            if len(sources) > 1:
                self.note_source_combo.show()
            else:
                self.note_source_combo.hide()
        finally:
            self._updating_filters = False
            self._loading_note = prev_loading

    def refresh(self) -> None:
        all_notes = self._get_notes()
        sources = self._get_sources()
        nc_count = sum(1 for s in sources if s.get("provider") == "nextcloud_notes")
        self.subtitle_lbl.set_text(f"{len(all_notes)} Notizen" + (" · Nextcloud aktiv" if nc_count else " · Lokal"))
        self.sync_btn.set_label("Synchronisiere…" if self._syncing else ("Nextcloud Sync" if nc_count else "Nextcloud einrichten"))
        self.sync_btn.set_sensitive(not self._syncing)

        self._sync_filter_combos(all_notes, sources)
        self._rebuild_list()
        self._load_selected_into_editor(force=False)
        self._apply_editor_mode_visibility()

    def _rebuild_list(self, *, force: bool = False) -> None:
        filtered = self._filtered_notes()
        if filtered:
            if not self.selected_note_id or not any(n.get("id") == self.selected_note_id for n in filtered):
                self.selected_note_id = str(filtered[0]["id"])
        else:
            if self.selected_note_id is not None and self._find_selected_note() is None:
                self.selected_note_id = None

        row_entries: list[tuple[dict[str, Any], str, str, str]] = []
        sig_rows: list[tuple[Any, ...]] = []
        for note in filtered:
            title_text = str(note.get("title") or "Ohne Titel")
            meta_parts: list[str] = []
            if note.get("journal_date"):
                meta_parts.append(_format_journal_label(str(note["journal_date"])))
            if note.get("category"):
                meta_parts.append(str(note["category"]))
            done, total = count_markdown_checklist(str(note.get("content") or ""))
            if total > 0:
                meta_parts.append(f"{done}/{total} erledigt")
            meta_text = " · ".join(meta_parts)
            snippet_line = next(
                (ln.strip().lstrip("#>-* ") for ln in str(note.get("content") or "").splitlines() if ln.strip()),
                "",
            )
            row_entries.append((note, title_text, meta_text, snippet_line))
            sig_rows.append(
                (note.get("id"), title_text, meta_text, snippet_line, bool(note.get("pinned")), bool(note.get("favorite")))
            )

        list_sig = (self.view_tab, tuple(sig_rows))
        if not force and list_sig == self._last_list_sig:
            self._select_row_by_id(self.selected_note_id)
            return
        self._last_list_sig = list_sig

        vadj = self.list_scroll.get_vadjustment()
        scroll_val = vadj.get_value() if vadj is not None else 0.0

        self._rebuilding_list = True
        try:
            for child in self.note_listbox.get_children():
                self.note_listbox.remove(child)

            if not row_entries:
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

            row_to_select: Gtk.ListBoxRow | None = None
            for note, title_text, meta_text, snippet_line in row_entries:
                row = Gtk.ListBoxRow()
                row.note_id = note.get("id")  # type: ignore[attr-defined]
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                box.set_border_width(8)

                top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                if note.get("pinned"):
                    pin_img = Gtk.Image.new_from_icon_name("view-pin-symbolic", Gtk.IconSize.MENU)
                    pin_img.get_style_context().add_class("cn-cn-pin-icon")
                    top_row.pack_start(pin_img, False, False, 0)
                title_lbl = Gtk.Label(label=title_text)
                title_lbl.set_xalign(0.0)
                title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                title_lbl.get_style_context().add_class("cn-cn-item-title")
                top_row.pack_start(title_lbl, True, True, 0)
                if note.get("favorite"):
                    star = Gtk.Label(label="★")
                    star.get_style_context().add_class("cn-cn-star")
                    top_row.pack_end(star, False, False, 0)
                box.pack_start(top_row, False, False, 0)

                meta_lbl = Gtk.Label(label=meta_text)
                meta_lbl.set_xalign(0.0)
                meta_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                meta_lbl.get_style_context().add_class("dim-label")
                box.pack_start(meta_lbl, False, False, 0)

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
            if vadj is not None and scroll_val > 0:
                vadj.set_value(min(scroll_val, max(0.0, vadj.get_upper() - vadj.get_page_size())))
        finally:
            self._rebuilding_list = False

    def _select_row_by_id(self, target_id: str | None) -> None:
        cur = self.note_listbox.get_selected_row()
        if cur is not None and getattr(cur, "note_id", None) == target_id:
            return
        self._rebuilding_list = True
        try:
            if target_id is None:
                self.note_listbox.unselect_all()
                return
            for row in self.note_listbox.get_children():
                if getattr(row, "note_id", None) == target_id:
                    self.note_listbox.select_row(row)
                    return
        finally:
            self._rebuilding_list = False

    def _find_selected_note(self) -> dict[str, Any] | None:
        if not self.selected_note_id:
            return None
        for n in self._get_notes():
            if n.get("id") == self.selected_note_id:
                return n
        return None

    def _load_selected_into_editor(self, *, force: bool = True) -> None:
        note = self._find_selected_note()
        note_id = str(note["id"]) if note is not None else None
        same_note = (not force) and (note_id == self._loaded_note_id)
        self._loaded_note_id = note_id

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
                if self.title_entry.get_text():
                    self.title_entry.set_text("")
                if self.cat_entry.get_text():
                    self.cat_entry.set_text("")
                if self.tags_entry.get_text():
                    self.tags_entry.set_text("")
                if self.journal_entry.get_text():
                    self.journal_entry.set_text("")
                if self.pin_btn.get_active():
                    self.pin_btn.set_active(False)
                if self.fav_btn.get_active():
                    self.fav_btn.set_active(False)
                buf = self.text_view.get_buffer()
                if buf.get_char_count() > 0:
                    buf.set_text("")
                self._update_footer_stats("")
                self._render_preview("")
                return

            title_val = str(note.get("title") or "")
            if not (same_note and self.title_entry.has_focus()) and self.title_entry.get_text() != title_val:
                self.title_entry.set_text(title_val)

            cat_val = str(note.get("category") or "Allgemein")
            if not (same_note and self.cat_entry.has_focus()) and self.cat_entry.get_text() != cat_val:
                self.cat_entry.set_text(cat_val)

            tags_val = ", ".join(str(t) for t in (note.get("tags") or []))
            if not (same_note and self.tags_entry.has_focus()) and self.tags_entry.get_text() != tags_val:
                self.tags_entry.set_text(tags_val)

            jdate_val = str(note.get("journal_date") or "")
            if not (same_note and self.journal_entry.has_focus()) and self.journal_entry.get_text() != jdate_val:
                self.journal_entry.set_text(jdate_val)

            pin_val = bool(note.get("pinned", False))
            if self.pin_btn.get_active() != pin_val:
                self.pin_btn.set_active(pin_val)

            fav_val = bool(note.get("favorite", False))
            if self.fav_btn.get_active() != fav_val:
                self.fav_btn.set_active(fav_val)
            fav_ctx = self.fav_btn.get_style_context()
            if fav_val:
                fav_ctx.add_class("cn-cn-star")
            else:
                fav_ctx.remove_class("cn-cn-star")

            src_val = str(note.get("source_id") or "nsrc_local")
            if self.note_source_combo.get_active_id() != src_val:
                self.note_source_combo.set_active_id(src_val)

            content = str(note.get("content") or "")
            buf = self.text_view.get_buffer()
            cur_text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
            if not (same_note and self.text_view.has_focus()) and cur_text != content:
                buf.set_text(content)

            self._update_footer_stats(content)
            if self.editor_mode != "write":
                self._render_preview(content)
        finally:
            self._loading_note = False

    def _apply_editor_mode_visibility(self) -> None:
        if self.editor_mode == "write":
            self.editor_scroll.set_margin_end(0)
            self.preview_scroll.set_margin_start(0)
            self.editor_scroll.show()
            self.preview_scroll.hide()
        elif self.editor_mode == "preview":
            self.editor_scroll.set_margin_end(0)
            self.preview_scroll.set_margin_start(0)
            self.editor_scroll.hide()
            self.preview_scroll.show()
            note = self._find_selected_note()
            self._render_preview(str(note.get("content") or "") if note else "")
        else:
            self.editor_scroll.set_margin_end(6)
            self.preview_scroll.set_margin_start(6)
            self.editor_scroll.show()
            self.preview_scroll.show()
            note = self._find_selected_note()
            self._render_preview(str(note.get("content") or "") if note else "")

    def _schedule_preview(self, content: str) -> None:
        if self.editor_mode == "write":
            return
        if self._preview_timeout_id is not None:
            GLib.source_remove(self._preview_timeout_id)

        def _run() -> bool:
            self._preview_timeout_id = None
            if not self._alive:
                return False
            self._render_preview(content)
            return False

        self._preview_timeout_id = GLib.timeout_add(120, _run)

    def _render_preview(self, content: str, *, force: bool = False) -> None:
        if not force and content == self._last_preview_text:
            return
        self._last_preview_text = content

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

        def _make_wrapped_label(markup: str, *, selectable: bool = False) -> Gtk.Label:
            lbl = Gtk.Label()
            lbl.set_markup(markup)
            lbl.set_xalign(0.0)
            lbl.set_line_wrap(True)
            lbl.set_max_width_chars(64)
            if selectable:
                lbl.set_selectable(True)
            return lbl

        lines = content.replace("\r\n", "\n").split("\n")
        in_code = False
        code_buf: list[str] = []

        def _flush_code() -> None:
            code_lbl = Gtk.Label(label="\n".join(code_buf))
            code_lbl.set_xalign(0.0)
            code_lbl.set_line_wrap(True)
            code_lbl.set_max_width_chars(64)
            code_lbl.set_selectable(True)
            code_lbl.get_style_context().add_class("cn-cn-md-code")
            self.preview_box.pack_start(code_lbl, False, False, 2)

        for idx, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("```"):
                if not in_code:
                    in_code = True
                    code_buf = []
                else:
                    _flush_code()
                    in_code = False
                    code_buf = []
                continue
            if in_code:
                code_buf.append(line)
                continue
            if not stripped:
                continue

            if _HR_RE.match(stripped):
                self.preview_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 6)
                continue

            if stripped.startswith("### "):
                self.preview_box.pack_start(
                    _make_wrapped_label(f"<b>{_inline_markdown_to_pango(stripped[4:].strip())}</b>"),
                    False,
                    False,
                    2,
                )
                continue
            if stripped.startswith("## "):
                self.preview_box.pack_start(
                    _make_wrapped_label(f"<span size='large' weight='bold'>{_inline_markdown_to_pango(stripped[3:].strip())}</span>"),
                    False,
                    False,
                    4,
                )
                continue
            if stripped.startswith("# "):
                self.preview_box.pack_start(
                    _make_wrapped_label(f"<span size='x-large' weight='bold'>{_inline_markdown_to_pango(stripped[2:].strip())}</span>"),
                    False,
                    False,
                    6,
                )
                continue

            cb = _CHECKBOX_RE.match(line)
            if cb:
                checked = cb.group(2).lower() == "x"
                check_btn = Gtk.CheckButton()
                check_btn.get_style_context().add_class("cn-cn-checkbox")
                check_btn.set_active(checked)
                body_markup = _inline_markdown_to_pango(cb.group(3).strip())
                txt_lbl = _make_wrapped_label(f"<s>{body_markup}</s>" if checked else body_markup)
                if checked:
                    txt_lbl.get_style_context().add_class("dim-label")
                check_btn.add(txt_lbl)
                check_btn.connect("toggled", lambda _b, line_i=idx: self._on_preview_checkbox_toggled(line_i))
                self.preview_box.pack_start(check_btn, False, False, 1)
                continue

            if stripped.startswith("> "):
                quote_lbl = _make_wrapped_label(_inline_markdown_to_pango(stripped[2:].strip()))
                quote_lbl.get_style_context().add_class("cn-cn-md-quote")
                self.preview_box.pack_start(quote_lbl, False, False, 2)
                continue

            if re.match(r"^\s*[-*+]\s+", line):
                item_text = re.sub(r"^\s*[-*+]\s+", "", line)
                self.preview_box.pack_start(
                    _make_wrapped_label(f"• {_inline_markdown_to_pango(item_text)}"),
                    False,
                    False,
                    1,
                )
                continue

            ord_m = _ORDERED_RE.match(line)
            if ord_m:
                self.preview_box.pack_start(
                    _make_wrapped_label(
                        f"{GLib.markup_escape_text(ord_m.group(1))}. {_inline_markdown_to_pango(ord_m.group(2))}"
                    ),
                    False,
                    False,
                    1,
                )
                continue

            self.preview_box.pack_start(
                _make_wrapped_label(_inline_markdown_to_pango(stripped), selectable=True),
                False,
                False,
                1,
            )

        if in_code and code_buf:
            _flush_code()

        self.preview_box.show_all()

    # ------------------------------------------------------------------
    # EREIGNISSE & BEARBEITUNG
    # ------------------------------------------------------------------
    def _on_tab_toggled(self, btn: Gtk.ToggleButton, tab_key: str) -> None:
        if self._switching_toggle:
            return
        self._switching_toggle = True
        try:
            if not btn.get_active():
                if tab_key == self.view_tab:
                    btn.set_active(True)
                return
            if tab_key == "notes":
                self.tab_journal_btn.set_active(False)
            else:
                self.tab_notes_btn.set_active(False)
            self.view_tab = tab_key
        finally:
            self._switching_toggle = False
        self._rebuild_list()
        self._load_selected_into_editor(force=False)

    def _on_editor_mode_toggled(self, btn: Gtk.ToggleButton, mode_key: str) -> None:
        if self._switching_toggle:
            return
        self._switching_toggle = True
        try:
            if not btn.get_active():
                if mode_key == self.editor_mode:
                    btn.set_active(True)
                return
            for k, other in self.mode_buttons.items():
                if k != mode_key:
                    other.set_active(False)
            self.editor_mode = mode_key
        finally:
            self._switching_toggle = False
        self._apply_editor_mode_visibility()

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self.search_query = entry.get_text()
        self._rebuild_list()
        self._load_selected_into_editor(force=False)

    def _on_cat_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._updating_filters:
            return
        self.selected_category = combo.get_active_id() or ""
        self._rebuild_list()
        self._load_selected_into_editor(force=False)

    def _on_tag_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._updating_filters:
            return
        self.selected_tag = combo.get_active_id() or ""
        self._rebuild_list()
        self._load_selected_into_editor(force=False)

    def _on_row_selected(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._rebuilding_list or row is None or not hasattr(row, "note_id"):
            return
        nid = str(getattr(row, "note_id"))
        if nid != self.selected_note_id:
            self._flush_pending_save()
            self.selected_note_id = nid
            self._load_selected_into_editor(force=True)

    def _flush_pending_save(self) -> None:
        if self._save_timeout_id is not None:
            GLib.source_remove(self._save_timeout_id)
            self._save_timeout_id = None
            if self.on_persist_quiet is not None:
                self.on_persist_quiet()
            else:
                self.on_mutate()

    def _schedule_persist(self) -> None:
        if self._save_timeout_id is not None:
            GLib.source_remove(self._save_timeout_id)
        self._save_timeout_id = GLib.timeout_add(300, self._commit_persist)

    def _commit_persist(self) -> bool:
        self._save_timeout_id = None
        if not self._alive:
            return False
        if self.on_persist_quiet is not None:
            self.on_persist_quiet()
        else:
            self.on_mutate()
        self._sync_filter_combos(self._get_notes(), self._get_sources())
        self._rebuild_list()
        return False

    def _mark_note_dirty(self, note: dict[str, Any]) -> None:
        note["updated_at"] = _now_iso()
        src = next((s for s in self._get_sources() if s.get("id") == note.get("source_id")), None)
        if src and src.get("provider") == "nextcloud_notes":
            note["sync_dirty"] = True

    def _on_meta_changed(self, *_args: Any) -> None:
        if self._loading_note or self._updating_filters:
            return
        note = self._find_selected_note()
        if note is None:
            return
        new_title = self.title_entry.get_text().strip() or "Ohne Titel"
        new_cat = self.cat_entry.get_text().strip() or "Allgemein"
        new_tags = [t.strip() for t in self.tags_entry.get_text().split(",") if t.strip()]
        new_jdate = self.journal_entry.get_text().strip()
        new_pinned = bool(self.pin_btn.get_active())
        new_fav = bool(self.fav_btn.get_active())
        src_id = self.note_source_combo.get_active_id() or str(note.get("source_id") or "nsrc_local")

        changed = (
            str(note.get("title") or "") != new_title
            or str(note.get("category") or "Allgemein") != new_cat
            or list(note.get("tags") or []) != new_tags
            or str(note.get("journal_date") or "") != new_jdate
            or bool(note.get("pinned", False)) != new_pinned
            or bool(note.get("favorite", False)) != new_fav
            or str(note.get("source_id") or "nsrc_local") != src_id
        )
        if not changed:
            return

        note["title"] = new_title
        note["category"] = new_cat
        note["tags"] = new_tags
        note["journal_date"] = new_jdate
        note["pinned"] = new_pinned
        note["favorite"] = new_fav
        fav_ctx = self.fav_btn.get_style_context()
        if new_fav:
            fav_ctx.add_class("cn-cn-star")
        else:
            fav_ctx.remove_class("cn-cn-star")
        note["source_id"] = src_id
        self._mark_note_dirty(note)
        self._schedule_persist()

    def _on_content_changed(self, buf: Gtk.TextBuffer) -> None:
        if self._loading_note or self._updating_filters:
            return
        note = self._find_selected_note()
        if note is None:
            return
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
        if text == str(note.get("content") or ""):
            return
        note["content"] = text
        self._mark_note_dirty(note)
        self._update_footer_stats(text)
        self._schedule_preview(text)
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
        self._update_footer_stats(updated)
        self._render_preview(updated, force=True)
        if self.on_persist_quiet is not None:
            self.on_persist_quiet()
        else:
            self.on_mutate()
        self._rebuild_list()

    def _insert_snippet(self, snippet: str) -> None:
        if self._find_selected_note() is None:
            return
        buf = self.text_view.get_buffer()
        buf.insert_at_cursor(snippet)
        self.text_view.grab_focus()

    def _on_new_note(self, _btn: Gtk.Button | None) -> None:
        self._flush_pending_save()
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
        self._flush_pending_save()
        today_iso = date.today().isoformat()
        existing = next((n for n in self._get_notes() if n.get("journal_date") == today_iso), None)
        self._switching_toggle = True
        try:
            self.view_tab = "journal"
            self.tab_journal_btn.set_active(True)
            self.tab_notes_btn.set_active(False)
        finally:
            self._switching_toggle = False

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

        if self._save_timeout_id is not None:
            GLib.source_remove(self._save_timeout_id)
            self._save_timeout_id = None

        store = self.get_store()
        if note.get("remote_id") is not None:
            store.setdefault("note_pending_deletes", []).append(
                {"source_id": note.get("source_id"), "remote_id": note.get("remote_id")}
            )
        store["notes"] = [n for n in store.get("notes", []) if n.get("id") != note.get("id")]
        self.selected_note_id = None
        self._loaded_note_id = None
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
        self._flush_pending_save()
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
                if not self._alive:
                    return False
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
