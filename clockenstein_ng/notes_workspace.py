"""Nativer GTK3-Arbeitsbereich für Notizen & Tagesjournal (Markdown, Checklisten, Nextcloud Notes)."""

from __future__ import annotations

import re
import threading
import urllib.request
import uuid
from datetime import date, datetime, timezone
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from .contacts_notes_io import (
    count_markdown_checklist,
    count_markdown_words,
    export_markdown_file,
    import_markdown_file,
    sync_nextcloud_notes_source,
    toggle_markdown_checkbox,
)
from .notes_markdown import (
    inline_markdown_to_pango,
    make_lucide_image,
    parse_markdown_document,
    render_lucide_pixbuf,
)
from .theme import is_dark_theme, theme_accent_hex

_CALLOUT_META: dict[str, tuple[str, str, str, str]] = {
    # kind: (default_label, icon_name, accent_token, css_class)
    "note": ("Hinweis", "info", "blue", "cn-cn-md-callout-note"),
    "tip": ("Tipp", "lightbulb", "emerald", "cn-cn-md-callout-tip"),
    "important": ("Wichtig", "shield-alert", "violet", "cn-cn-md-callout-important"),
    "warning": ("Warnung", "alert-triangle", "amber", "cn-cn-md-callout-warning"),
    "caution": ("Achtung", "flame", "red", "cn-cn-md-callout-caution"),
}

_MAX_REMOTE_IMAGE_BYTES = 2 * 1024 * 1024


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
        self._preview_gen: int = 0
        self._last_dark_state: bool | None = None
        self._toolbar_icons: list[tuple[Gtk.Image, str, int]] = []
        self._toolbar_controls: list[Gtk.Widget] = []

        self._build_ui()
        self.connect("style-updated", self._on_style_updated)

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

        # Notiz-Metadaten-Zeile 1: Titel + Pin/Fav/Löschen (Lucide-Icons wie Web-Vorschau)
        dark = is_dark_theme(self)
        self._last_dark_state = dark

        def _make_icon(icon_name: str, size: int = 15) -> Gtk.Image:
            img = make_lucide_image(icon_name, size=size, dark=dark)
            self._toolbar_icons.append((img, icon_name, size))
            return img

        meta1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.title_entry = Gtk.Entry()
        self.title_entry.set_placeholder_text("Titel der Notiz…")
        self.title_entry.get_style_context().add_class("cn-cn-note-title-entry")
        self.title_entry.connect("changed", self._on_meta_changed)

        self._pin_img = make_lucide_image("pin", size=15, dark=dark)
        self.pin_btn = Gtk.ToggleButton()
        self.pin_btn.set_tooltip_text("Oben anheften")
        self.pin_btn.set_image(self._pin_img)
        self.pin_btn.set_always_show_image(True)
        self.pin_btn.get_style_context().add_class("cn-toggle-btn")
        self.pin_btn.get_style_context().add_class("cn-note-action-btn")
        self.pin_btn.connect("toggled", self._on_meta_changed)

        self._fav_img = make_lucide_image("star", size=15, dark=dark)
        self.fav_btn = Gtk.ToggleButton()
        self.fav_btn.set_tooltip_text("Favorit umschalten")
        self.fav_btn.set_image(self._fav_img)
        self.fav_btn.set_always_show_image(True)
        self.fav_btn.get_style_context().add_class("cn-note-action-btn")
        self.fav_btn.get_style_context().add_class("cn-note-fav-btn")
        self.fav_btn.connect("toggled", self._on_meta_changed)

        self.del_btn = Gtk.Button()
        self.del_btn.set_tooltip_text("Notiz löschen")
        self.del_btn.set_image(_make_icon("trash2", 15))
        self.del_btn.set_always_show_image(True)
        self.del_btn.get_style_context().add_class("cn-note-action-btn")
        self.del_btn.get_style_context().add_class("cn-note-del-btn")
        self.del_btn.connect("clicked", self._on_delete_note)

        meta1.pack_start(self.title_entry, True, True, 0)
        meta1.pack_start(self.pin_btn, False, False, 0)
        meta1.pack_start(self.fav_btn, False, False, 0)
        meta1.pack_start(self.del_btn, False, False, 0)
        self.right_box.pack_start(meta1, False, False, 0)

        # Notiz-Metadaten-Zeile 2: Kategorie, Tags, Journaldatum (+ Kalender-Picker), Quelle
        meta2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.cat_entry = Gtk.Entry()
        self.cat_entry.set_width_chars(15)
        self.cat_entry.set_placeholder_text("Kategorie (z. B. Allgemein)")
        self.cat_entry.connect("changed", self._on_meta_changed)

        self.tags_entry = Gtk.Entry()
        self.tags_entry.set_placeholder_text("Tags (kommagetrennt)")
        self.tags_entry.connect("changed", self._on_meta_changed)

        journal_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        journal_box.get_style_context().add_class("linked")
        self.journal_entry = Gtk.Entry()
        self.journal_entry.set_width_chars(10)
        self.journal_entry.set_placeholder_text("JJJJ-MM-TT")
        self.journal_entry.set_tooltip_text("Optionales Datum für das Tagesjournal")
        self.journal_entry.connect("changed", self._on_meta_changed)
        self.journal_date_btn = Gtk.Button()
        self.journal_date_btn.set_tooltip_text("Datum im Kalender auswählen")
        self.journal_date_btn.set_image(_make_icon("calendar", 14))
        self.journal_date_btn.set_always_show_image(True)
        self.journal_date_btn.connect("clicked", self._open_journal_date_popover)
        journal_box.pack_start(self.journal_entry, False, False, 0)
        journal_box.pack_start(self.journal_date_btn, False, False, 0)

        self.note_source_combo = Gtk.ComboBoxText()
        self.note_source_combo.connect("changed", self._on_meta_changed)
        self.note_source_combo.set_no_show_all(True)

        meta2.pack_start(self.cat_entry, False, False, 0)
        meta2.pack_start(self.tags_entry, True, True, 0)
        meta2.pack_start(journal_box, False, False, 0)
        meta2.pack_start(self.note_source_combo, False, False, 0)
        self.right_box.pack_start(meta2, False, False, 0)

        # Moderne Formatierungs- & Ansichtsleiste (kompakt, einzeilig, ohne Scrollbalken)
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        fmt_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=1)

        def _add_sep() -> None:
            sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
            sep.get_style_context().add_class("cn-md-toolbar-sep")
            fmt_box.pack_start(sep, False, False, 1)

        def _add_fmt_btn(icon_name: str, tooltip: str, callback: Callable[[], None]) -> Gtk.Button:
            btn = Gtk.Button()
            btn.set_relief(Gtk.ReliefStyle.NONE)
            btn.set_tooltip_text(tooltip)
            btn.get_style_context().add_class("cn-md-toolbar-btn")
            btn.set_image(_make_icon(icon_name, 14))
            btn.set_always_show_image(True)
            btn.connect("clicked", lambda _b, cb=callback: cb())
            fmt_box.pack_start(btn, False, False, 0)
            self._toolbar_controls.append(btn)
            return btn

        # Überschriften-Menü (H1–H6)
        heading_btn = Gtk.MenuButton()
        heading_btn.set_relief(Gtk.ReliefStyle.NONE)
        heading_btn.set_tooltip_text("Überschriften (H1–H6)")
        heading_btn.get_style_context().add_class("cn-md-toolbar-btn")
        heading_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=1)
        heading_inner.pack_start(_make_icon("heading", 14), False, False, 0)
        heading_inner.pack_start(_make_icon("chevron-down", 11), False, False, 0)
        heading_btn.add(heading_inner)

        heading_popover = Gtk.Popover.new(heading_btn)
        heading_menu_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        heading_menu_box.set_border_width(6)
        for level in range(1, 7):
            item_btn = Gtk.Button()
            item_btn.set_relief(Gtk.ReliefStyle.NONE)
            item_btn.get_style_context().add_class("cn-md-heading-item")
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row_box.pack_start(_make_icon(f"heading{level}", 15), False, False, 0)
            lbl = Gtk.Label(label=f"Überschrift {level}")
            lbl.set_xalign(0.0)
            row_box.pack_start(lbl, True, True, 0)
            item_btn.add(row_box)

            def _apply_h(_b: Gtk.Button, lvl: int = level, pop: Gtk.Popover = heading_popover) -> None:
                pop.popdown()
                self._prefix_lines(f"{'#' * lvl} ", f"Überschrift {lvl}")

            item_btn.connect("clicked", _apply_h)
            heading_menu_box.pack_start(item_btn, False, False, 0)
        heading_menu_box.show_all()
        heading_popover.add(heading_menu_box)
        heading_btn.set_popover(heading_popover)
        fmt_box.pack_start(heading_btn, False, False, 0)
        self._toolbar_controls.append(heading_btn)

        _add_sep()
        # Textformatierung
        _add_fmt_btn("bold", "Fett (Strg+B)", lambda: self._wrap_selection("**", "**", "fetter Text"))
        _add_fmt_btn("italic", "Kursiv (Strg+I)", lambda: self._wrap_selection("*", "*", "kursiver Text"))
        _add_fmt_btn("underline", "Unterstrichen (Strg+U)", lambda: self._wrap_selection("<u>", "</u>", "unterstrichen"))
        _add_fmt_btn("strikethrough", "Durchgestrichen (Strg+Umschalt+X)", lambda: self._wrap_selection("~~", "~~", "durchgestrichen"))
        _add_fmt_btn("highlighter", "Hervorheben (Strg+Umschalt+H)", lambda: self._wrap_selection("==", "==", "markiert"))
        _add_fmt_btn("superscript", "Hochgestellt (^Text^)", lambda: self._wrap_selection("^", "^", "hoch"))
        _add_fmt_btn("subscript", "Tiefgestellt (~Text~)", lambda: self._wrap_selection("~", "~", "tief"))

        _add_sep()
        # Listen
        _add_fmt_btn("list-todo", "Checkliste (- [ ])", lambda: self._prefix_lines("- [ ] ", "Aufgabe"))
        _add_fmt_btn("list", "Aufzählung (- )", lambda: self._prefix_lines("- ", "Listenpunkt"))
        _add_fmt_btn("list-ordered", "Nummerierte Liste (1. )", lambda: self._prefix_lines("1. ", "Erster Punkt", ordered=True))

        _add_sep()
        # Blöcke
        _add_fmt_btn("quote", "Zitat (> )", lambda: self._prefix_lines("> ", "Zitat"))
        _add_fmt_btn(
            "info",
            "Hinweisbox (> [!NOTE])",
            lambda: self._insert_block("> [!NOTE]\n> Wichtiger Hinweis für diese Notiz."),
        )
        _add_fmt_btn("code", "Inline-Code (Strg+E)", lambda: self._wrap_selection("`", "`", "code"))
        _add_fmt_btn(
            "square-code",
            "Codeblock (```)",
            lambda: self._insert_block("```bash\n# Befehl oder Code\n```"),
        )
        _add_fmt_btn(
            "table",
            "Tabelle (GFM)",
            lambda: self._insert_block("| Spalte 1 | Spalte 2 | Status |\n| :--- | :---: | ---: |\n| Eintrag | Details | Offen |"),
        )
        _add_fmt_btn("minus", "Trennlinie (---)", lambda: self._insert_block("---"))
        _add_fmt_btn(
            "chevrons-up-down",
            "Klappbereich (<details>)",
            lambda: self._insert_block("<details>\n<summary>Details anzeigen</summary>\n\nHier stehen zusätzliche Informationen.\n</details>"),
        )

        _add_sep()
        # Links, Bilder & Fußnoten
        _add_fmt_btn("link2", "Link einfügen (Strg+K)", lambda: self._wrap_selection("[", "](https://)", "Linktext"))
        _add_fmt_btn("image", "Bild einfügen (![alt](url))", lambda: self._wrap_selection("![", "](https://)", "Bildbeschreibung"))
        _add_fmt_btn("asterisk", "Fußnote einfügen ([^1])", self._insert_footnote)

        mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        mode_box.get_style_context().add_class("linked")
        mode_box.get_style_context().add_class("cn-segmented")
        mode_box.get_style_context().add_class("cn-md-mode-box")
        self.mode_buttons: dict[str, Gtk.ToggleButton] = {}
        for key, label, icon_name in [
            ("write", "Schreiben", "pen-line"),
            ("split", "Geteilt", "columns2"),
            ("preview", "Vorschau", "eye"),
        ]:
            mb = Gtk.ToggleButton()
            mb_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            mb_inner.pack_start(_make_icon(icon_name, 13), False, False, 0)
            mb_inner.pack_start(Gtk.Label(label=label), False, False, 0)
            mb.add(mb_inner)
            mb.set_active(key == self.editor_mode)
            mb.connect("toggled", self._on_editor_mode_toggled, key)
            mode_box.pack_start(mb, False, False, 0)
            self.mode_buttons[key] = mb

        toolbar.pack_start(fmt_box, False, False, 0)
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
        self.text_view.connect("key-press-event", self._on_editor_key_press)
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
                self.journal_date_btn,
                self.pin_btn,
                self.fav_btn,
                self.del_btn,
                self.text_view,
                *self._toolbar_controls,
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
                self._sync_action_icons()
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
            self._sync_action_icons()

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

    def _sync_action_icons(self) -> None:
        dark = is_dark_theme(self)
        neutral = "#E2E8F0" if dark else "#475569"
        pin_color = ("#34D399" if dark else "#1E8E5A") if self.pin_btn.get_active() else neutral
        pb_pin = render_lucide_pixbuf("pin", size=15, color=pin_color)
        if pb_pin is not None:
            self._pin_img.set_from_pixbuf(pb_pin)

        if self.fav_btn.get_active():
            pb_fav = render_lucide_pixbuf("star-filled", size=15, color="#F59E0B")
        else:
            pb_fav = render_lucide_pixbuf("star", size=15, color=neutral)
        if pb_fav is not None:
            self._fav_img.set_from_pixbuf(pb_fav)

    def _open_journal_date_popover(self, btn: Gtk.Button) -> None:
        pop = Gtk.Popover.new(btn)
        cal = Gtk.Calendar()
        try:
            d = date.fromisoformat(self.journal_entry.get_text().strip())
            cal.select_month(d.month - 1, d.year)
            cal.select_day(d.day)
        except ValueError:
            pass

        def _apply_date(c: Gtk.Calendar, close: bool = False) -> None:
            y, m, day_num = c.get_date()
            self.journal_entry.set_text(f"{y:04d}-{m + 1:02d}-{day_num:02d}")
            if close:
                pop.popdown()

        cal.connect("day-selected", lambda c: _apply_date(c, False))
        cal.connect("day-selected-double-click", lambda c: _apply_date(c, True))

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_border_width(8)
        box.pack_start(cal, False, False, 0)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        today_btn = Gtk.Button(label="Heute")
        today_btn.connect("clicked", lambda _b: (self.journal_entry.set_text(date.today().isoformat()), pop.popdown()))
        clear_btn = Gtk.Button(label="Leeren")
        clear_btn.connect("clicked", lambda _b: (self.journal_entry.set_text(""), pop.popdown()))
        btn_row.pack_start(today_btn, True, True, 0)
        btn_row.pack_start(clear_btn, True, True, 0)
        box.pack_start(btn_row, False, False, 0)

        pop.add(box)
        pop.show_all()
        pop.popup()

    def _on_style_updated(self, *_args: Any) -> None:
        dark = is_dark_theme(self)
        if dark == self._last_dark_state:
            return
        self._last_dark_state = dark
        stroke = "#E2E8F0" if dark else "#334155"
        for img, name, size in self._toolbar_icons:
            pb = render_lucide_pixbuf(name, size=size, color=stroke)
            if pb is not None:
                img.set_from_pixbuf(pb)
        self._sync_action_icons()
        if self._last_preview_text is not None and self.editor_mode != "write":
            self._render_preview(self._last_preview_text, force=True)

    @staticmethod
    def _make_markup_label(
        markup: str,
        raw_fallback: str = "",
        *,
        selectable: bool = False,
        xalign: float = 0.0,
        max_width_chars: int = 64,
    ) -> Gtk.Label:
        lbl = Gtk.Label()
        try:
            lbl.set_markup(markup)
        except Exception:
            lbl.set_text(raw_fallback or markup)
        lbl.set_xalign(xalign)
        lbl.set_line_wrap(True)
        lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        if max_width_chars > 0:
            lbl.set_max_width_chars(max_width_chars)
        if selectable:
            lbl.set_selectable(True)
        return lbl

    def _copy_to_clipboard(self, text: str) -> None:
        try:
            cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            cb.set_text(text, -1)
            self._show_status("Codeblock in die Zwischenablage kopiert.")
        except Exception:
            pass

    def _load_remote_image_async(self, url: str, target_image: Gtk.Image, gen: int) -> None:
        def worker() -> None:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "clockenstein-ng/1.29"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = resp.read(_MAX_REMOTE_IMAGE_BYTES + 1)
                if len(data) > _MAX_REMOTE_IMAGE_BYTES or not data:
                    return
                loader = GdkPixbuf.PixbufLoader()
                loader.write(data)
                loader.close()
                pb = loader.get_pixbuf()
                if pb is None:
                    return
                w, h = pb.get_width(), pb.get_height()
                if w > 520 and h > 0:
                    nh = max(1, int(h * (520.0 / w)))
                    pb = pb.scale_simple(520, nh, GdkPixbuf.InterpType.BILINEAR)
            except Exception:
                return

            def apply_pixbuf() -> bool:
                if not self._alive or gen != self._preview_gen:
                    return False
                try:
                    target_image.set_from_pixbuf(pb)
                    target_image.show()
                except Exception:
                    pass
                return False

            GLib.idle_add(apply_pixbuf)

        threading.Thread(target=worker, daemon=True).start()

    def _render_blocks_into(
        self,
        container: Gtk.Box,
        blocks: list[dict[str, Any]],
        references: dict[str, dict[str, str]],
        fn_map: dict[str, int],
        dark: bool,
        gen: int,
    ) -> None:
        bullet_glyphs = ("•", "◦", "▪")
        heading_specs: dict[int, tuple[str, int]] = {
            1: ("xx-large", 6),
            2: ("x-large", 5),
            3: ("large", 4),
            4: ("medium", 3),
            5: ("small", 2),
            6: ("small", 2),
        }

        def _inline(text: str) -> str:
            return inline_markdown_to_pango(text, references=references, footnote_index_by_id=fn_map, dark=dark)

        for block in blocks:
            btype = block.get("type")

            if btype == "hr":
                container.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 6)
                continue

            if btype == "heading":
                level = int(block.get("level") or 2)
                raw_txt = str(block.get("text") or "")
                size_name, pad = heading_specs.get(level, ("medium", 3))
                inner = _inline(raw_txt)
                if level == 6:
                    lbl = self._make_markup_label(f"<span size='{size_name}' weight='bold'>{inner}</span>", raw_txt, selectable=True)
                    lbl.get_style_context().add_class("dim-label")
                else:
                    lbl = self._make_markup_label(f"<span size='{size_name}' weight='bold'>{inner}</span>", raw_txt, selectable=True)
                container.pack_start(lbl, False, False, pad)
                if level in (1, 2):
                    container.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)
                continue

            if btype == "checkbox":
                checked = bool(block.get("checked", False))
                line_i = int(block.get("line_index", 0))
                indent = int(block.get("indent", 0))
                raw_txt = str(block.get("text") or "")
                check_btn = Gtk.CheckButton()
                check_btn.get_style_context().add_class("cn-cn-checkbox")
                if indent > 0:
                    check_btn.set_margin_start(indent * 20)
                check_btn.set_active(checked)
                body_markup = _inline(raw_txt)
                txt_lbl = self._make_markup_label(f"<s>{body_markup}</s>" if checked else body_markup, raw_txt)
                if checked:
                    txt_lbl.get_style_context().add_class("dim-label")
                check_btn.add(txt_lbl)
                check_btn.connect("toggled", lambda _b, li=line_i: self._on_preview_checkbox_toggled(li))
                container.pack_start(check_btn, False, False, 1)
                continue

            if btype == "bullet":
                indent = int(block.get("indent", 0))
                raw_txt = str(block.get("text") or "")
                glyph = bullet_glyphs[min(indent, len(bullet_glyphs) - 1)]
                lbl = self._make_markup_label(f"{glyph} {_inline(raw_txt)}", raw_txt, selectable=True)
                if indent > 0:
                    lbl.set_margin_start(indent * 20)
                container.pack_start(lbl, False, False, 1)
                continue

            if btype == "ordered":
                indent = int(block.get("indent", 0))
                num = GLib.markup_escape_text(str(block.get("number") or "1"))
                raw_txt = str(block.get("text") or "")
                lbl = self._make_markup_label(f"<b>{num}.</b> {_inline(raw_txt)}", raw_txt, selectable=True)
                if indent > 0:
                    lbl.set_margin_start(indent * 20)
                container.pack_start(lbl, False, False, 1)
                continue

            if btype == "blockquote":
                depth = max(1, int(block.get("depth") or 1))
                q_lines = [str(ln) for ln in (block.get("lines") or [])]
                joined_raw = "\n".join(q_lines)
                q_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                q_box.get_style_context().add_class("cn-cn-md-quote")
                if depth > 1:
                    q_box.set_margin_start((depth - 1) * 14)
                q_lbl = self._make_markup_label(_inline(joined_raw), joined_raw, selectable=True)
                q_box.pack_start(q_lbl, False, False, 0)
                container.pack_start(q_box, False, False, 3)
                continue

            if btype == "callout":
                kind = str(block.get("kind") or "note").lower()
                default_lbl, icon_name, accent_token, css_cls = _CALLOUT_META.get(kind, _CALLOUT_META["note"])
                title = str(block.get("title") or "").strip() or default_lbl
                c_lines = [str(ln) for ln in (block.get("lines") or [])]
                accent_hex = theme_accent_hex(accent_token, self)

                c_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                c_box.get_style_context().add_class(css_cls)
                hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                hdr.pack_start(make_lucide_image(icon_name, size=15, dark=dark, color=accent_hex), False, False, 0)
                hdr_lbl = self._make_markup_label(
                    f"<span foreground='{accent_hex}' weight='bold'>{GLib.markup_escape_text(title)}</span>",
                    title,
                )
                hdr.pack_start(hdr_lbl, True, True, 0)
                c_box.pack_start(hdr, False, False, 0)
                if c_lines:
                    body_raw = "\n".join(c_lines)
                    c_box.pack_start(self._make_markup_label(_inline(body_raw), body_raw, selectable=True), False, False, 0)
                container.pack_start(c_box, False, False, 4)
                continue

            if btype == "codeblock":
                lang = str(block.get("language") or "").strip()
                code_text = str(block.get("code") or "")
                wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
                wrap.get_style_context().add_class("cn-cn-md-code-wrap")

                hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                hdr.get_style_context().add_class("cn-cn-md-code-hdr")
                lang_lbl = Gtk.Label(label=lang or "code")
                lang_lbl.set_xalign(0.0)
                lang_lbl.get_style_context().add_class("dim-label")
                lang_lbl.get_style_context().add_class("cn-mono")
                hdr.pack_start(lang_lbl, True, True, 0)

                copy_btn = Gtk.Button()
                copy_btn.set_relief(Gtk.ReliefStyle.NONE)
                copy_btn.set_tooltip_text("Code kopieren")
                copy_btn.get_style_context().add_class("cn-md-toolbar-btn")
                copy_btn.set_image(make_lucide_image("copy", size=13, dark=dark))
                copy_btn.set_always_show_image(True)
                copy_btn.connect("clicked", lambda _b, ct=code_text: self._copy_to_clipboard(ct))
                hdr.pack_end(copy_btn, False, False, 0)
                wrap.pack_start(hdr, False, False, 0)

                code_lbl = Gtk.Label(label=code_text)
                code_lbl.set_xalign(0.0)
                code_lbl.set_line_wrap(True)
                code_lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
                code_lbl.set_max_width_chars(64)
                code_lbl.set_selectable(True)
                code_lbl.get_style_context().add_class("cn-cn-md-code-body")
                wrap.pack_start(code_lbl, False, False, 0)
                container.pack_start(wrap, False, False, 4)
                continue

            if btype == "mathblock":
                math_code = str(block.get("code") or "")
                accent_hex = theme_accent_hex("emerald", self)
                math_lbl = self._make_markup_label(
                    f"<tt><i><span foreground='{accent_hex}'>{GLib.markup_escape_text(math_code)}</span></i></tt>",
                    math_code,
                    selectable=True,
                    xalign=0.5,
                )
                math_lbl.get_style_context().add_class("cn-cn-md-math")
                container.pack_start(math_lbl, False, False, 4)
                continue

            if btype == "table":
                headers = list(block.get("headers") or [])
                alignments = list(block.get("alignments") or [])
                rows = list(block.get("rows") or [])
                align_map = {"left": 0.0, "center": 0.5, "right": 1.0}

                tbl_scroll = Gtk.ScrolledWindow()
                tbl_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
                tbl_scroll.set_shadow_type(Gtk.ShadowType.NONE)
                tbl_scroll.set_propagate_natural_height(True)

                grid = Gtk.Grid()
                grid.set_row_spacing(0)
                grid.set_column_spacing(0)
                grid.get_style_context().add_class("cn-cn-md-table")

                for col_i, h_text in enumerate(headers):
                    xa = align_map.get(alignments[col_i] if col_i < len(alignments) else "left", 0.0)
                    hlbl = self._make_markup_label(
                        f"<b>{_inline(str(h_text))}</b>",
                        str(h_text),
                        selectable=True,
                        xalign=xa,
                        max_width_chars=36,
                    )
                    hlbl.set_hexpand(True)
                    hlbl.get_style_context().add_class("cn-cn-md-table-head")
                    grid.attach(hlbl, col_i, 0, 1, 1)

                for r_i, row_cells in enumerate(rows, start=1):
                    for col_i, cell_text in enumerate(row_cells):
                        xa = align_map.get(alignments[col_i] if col_i < len(alignments) else "left", 0.0)
                        clbl = self._make_markup_label(
                            _inline(str(cell_text)),
                            str(cell_text),
                            selectable=True,
                            xalign=xa,
                            max_width_chars=36,
                        )
                        clbl.set_hexpand(True)
                        clbl.get_style_context().add_class("cn-cn-md-table-cell")
                        grid.attach(clbl, col_i, r_i, 1, 1)

                tbl_scroll.add(grid)
                container.pack_start(tbl_scroll, False, False, 4)
                continue

            if btype == "details":
                summary = str(block.get("summary") or "Details")
                inner_blocks = list(block.get("blocks") or [])
                expander = Gtk.Expander()
                expander.set_use_markup(True)
                expander.set_label(f"<b>{_inline(summary)}</b>")
                expander.get_style_context().add_class("cn-cn-md-details")
                inner_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                inner_box.set_margin_top(6)
                inner_box.set_margin_start(6)
                self._render_blocks_into(inner_box, inner_blocks, references, fn_map, dark, gen)
                expander.add(inner_box)
                container.pack_start(expander, False, False, 4)
                continue

            if btype == "image":
                src = str(block.get("src") or "")
                alt = str(block.get("alt") or "Bild")
                title = str(block.get("title") or "")
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                card.get_style_context().add_class("cn-cn-md-img-card")

                img_widget = Gtk.Image()
                img_widget.set_halign(Gtk.Align.START)
                img_widget.set_no_show_all(True)
                img_widget.hide()
                card.pack_start(img_widget, False, False, 0)

                cap_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                cap_row.pack_start(make_lucide_image("image", size=14, dark=dark), False, False, 0)
                cap_txt = title or alt
                cap_lbl = self._make_markup_label(
                    f'<a href="{GLib.markup_escape_text(src)}">{GLib.markup_escape_text(cap_txt)}</a>',
                    cap_txt,
                )
                cap_row.pack_start(cap_lbl, True, True, 0)
                card.pack_start(cap_row, False, False, 0)
                container.pack_start(card, False, False, 4)
                if src.startswith(("https://", "http://")):
                    self._load_remote_image_async(src, img_widget, gen)
                continue

            # Standard-Absatz
            raw_para = str(block.get("text") or "")
            if raw_para:
                container.pack_start(
                    self._make_markup_label(_inline(raw_para), raw_para, selectable=True),
                    False,
                    False,
                    2,
                )

    def _render_preview(self, content: str, *, force: bool = False) -> None:
        if not force and content == self._last_preview_text:
            return
        self._last_preview_text = content
        self._preview_gen += 1
        gen = self._preview_gen

        for child in self.preview_box.get_children():
            self.preview_box.remove(child)

        if not content.strip():
            empty = Gtk.Label(label="Noch kein Inhalt – schreiben Sie links Markdown oder nutzen Sie die Symbolleiste.")
            empty.set_xalign(0.0)
            empty.set_line_wrap(True)
            empty.get_style_context().add_class("dim-label")
            self.preview_box.pack_start(empty, False, False, 0)
            self.preview_box.show_all()
            return

        doc = parse_markdown_document(content)
        dark = is_dark_theme(self)
        refs = doc["references"]
        fn_map = doc["footnote_index_by_id"]

        self._render_blocks_into(self.preview_box, doc["blocks"], refs, fn_map, dark, gen)

        footnotes = doc.get("footnotes") or []
        if footnotes:
            self.preview_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 8)
            fn_hdr = Gtk.Label(label="FUSSNOTEN")
            fn_hdr.set_xalign(0.0)
            fn_hdr.get_style_context().add_class("cn-cn-md-footnotes-title")
            self.preview_box.pack_start(fn_hdr, False, False, 2)
            for fn in footnotes:
                idx = fn.get("index", 1)
                raw_fn = str(fn.get("text") or "")
                fn_markup = inline_markdown_to_pango(raw_fn, references=refs, footnote_index_by_id=fn_map, dark=dark)
                fn_lbl = self._make_markup_label(f"<small><b>[{idx}]</b> {fn_markup}</small>", f"[{idx}] {raw_fn}", selectable=True)
                self.preview_box.pack_start(fn_lbl, False, False, 1)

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
        self._sync_action_icons()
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

    def _wrap_selection(self, before: str, after: str, placeholder: str) -> None:
        if self._find_selected_note() is None:
            return
        buf = self.text_view.get_buffer()
        bounds = buf.get_selection_bounds()
        if bounds:
            start_it, end_it = bounds
            start_off = start_it.get_offset()
            selected = buf.get_text(start_it, end_it, True)
            buf.begin_user_action()
            buf.delete(start_it, end_it)
            ins = buf.get_iter_at_offset(start_off)
            buf.insert(ins, f"{before}{selected}{after}")
            buf.end_user_action()
            sel_s = buf.get_iter_at_offset(start_off + len(before))
            sel_e = buf.get_iter_at_offset(start_off + len(before) + len(selected))
            buf.select_range(sel_s, sel_e)
        else:
            ins_mark = buf.get_insert()
            start_off = buf.get_iter_at_mark(ins_mark).get_offset()
            buf.begin_user_action()
            buf.insert_at_cursor(f"{before}{placeholder}{after}")
            buf.end_user_action()
            sel_s = buf.get_iter_at_offset(start_off + len(before))
            sel_e = buf.get_iter_at_offset(start_off + len(before) + len(placeholder))
            buf.select_range(sel_s, sel_e)
        self.text_view.grab_focus()

    def _prefix_lines(self, prefix: str, placeholder: str, *, ordered: bool = False) -> None:
        if self._find_selected_note() is None:
            return
        buf = self.text_view.get_buffer()
        bounds = buf.get_selection_bounds()
        if bounds:
            start_it, end_it = bounds
            start_it.set_line_offset(0)
            if not end_it.ends_line():
                end_it.forward_to_line_end()
            start_off = start_it.get_offset()
            raw = buf.get_text(start_it, end_it, True)
            out_lines: list[str] = []
            for idx, ln in enumerate(raw.split("\n"), start=1):
                p = f"{idx}. " if ordered else prefix
                out_lines.append(f"{p}{ln}" if ln.strip() else ln)
            replaced = "\n".join(out_lines)
            buf.begin_user_action()
            buf.delete(start_it, end_it)
            buf.insert(buf.get_iter_at_offset(start_off), replaced)
            buf.end_user_action()
            sel_s = buf.get_iter_at_offset(start_off)
            sel_e = buf.get_iter_at_offset(start_off + len(replaced))
            buf.select_range(sel_s, sel_e)
        else:
            ins = buf.get_iter_at_mark(buf.get_insert())
            need_nl = ins.get_line_offset() > 0
            text_to_insert = ("\n" if need_nl else "") + prefix + placeholder
            start_off = ins.get_offset() + (1 if need_nl else 0) + len(prefix)
            buf.begin_user_action()
            buf.insert_at_cursor(text_to_insert)
            buf.end_user_action()
            buf.select_range(buf.get_iter_at_offset(start_off), buf.get_iter_at_offset(start_off + len(placeholder)))
        self.text_view.grab_focus()

    def _insert_block(self, block_text: str) -> None:
        if self._find_selected_note() is None:
            return
        buf = self.text_view.get_buffer()
        ins = buf.get_iter_at_mark(buf.get_insert())
        prefix = "" if ins.get_offset() == 0 else ("\n\n" if ins.get_line_offset() > 0 else "\n")
        buf.begin_user_action()
        buf.insert_at_cursor(f"{prefix}{block_text}\n")
        buf.end_user_action()
        self.text_view.grab_focus()

    def _insert_footnote(self) -> None:
        if self._find_selected_note() is None:
            return
        buf = self.text_view.get_buffer()
        full = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True)
        existing_nums = [int(m) for m in re.findall(r"\[\^(\d+)\]", full)]
        next_num = (max(existing_nums) + 1) if existing_nums else 1
        marker = f"[^{next_num}]"
        buf.begin_user_action()
        buf.insert_at_cursor(marker)
        end_it = buf.get_end_iter()
        sep = "\n\n" if not full.endswith("\n\n") else ""
        buf.insert(end_it, f"{sep}[^{next_num}]: Fußnotentext\n")
        buf.end_user_action()
        self.text_view.grab_focus()

    def _on_editor_key_press(self, _tv: Gtk.TextView, event: Gdk.EventKey) -> bool:
        state = event.state & Gtk.accelerator_get_default_mod_mask()
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        keyval = event.keyval

        if ctrl and not shift:
            if keyval in (Gdk.KEY_b, Gdk.KEY_B):
                self._wrap_selection("**", "**", "fetter Text")
                return True
            if keyval in (Gdk.KEY_i, Gdk.KEY_I):
                self._wrap_selection("*", "*", "kursiver Text")
                return True
            if keyval in (Gdk.KEY_u, Gdk.KEY_U):
                self._wrap_selection("<u>", "</u>", "unterstrichen")
                return True
            if keyval in (Gdk.KEY_k, Gdk.KEY_K):
                self._wrap_selection("[", "](https://)", "Linktext")
                return True
            if keyval in (Gdk.KEY_e, Gdk.KEY_E):
                self._wrap_selection("`", "`", "code")
                return True
        elif ctrl and shift:
            if keyval in (Gdk.KEY_x, Gdk.KEY_X):
                self._wrap_selection("~~", "~~", "durchgestrichen")
                return True
            if keyval in (Gdk.KEY_h, Gdk.KEY_H):
                self._wrap_selection("==", "==", "markiert")
                return True
        elif not ctrl and keyval in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
            buf = self.text_view.get_buffer()
            ins = buf.get_iter_at_mark(buf.get_insert())
            line_start = ins.copy()
            line_start.set_line_offset(0)
            if shift or keyval == Gdk.KEY_ISO_Left_Tab:
                probe = line_start.copy()
                probe.forward_chars(2)
                if buf.get_text(line_start, probe, True) == "  ":
                    buf.begin_user_action()
                    buf.delete(line_start, probe)
                    buf.end_user_action()
                return True
            buf.begin_user_action()
            buf.insert_at_cursor("  ")
            buf.end_user_action()
            return True
        return False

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
