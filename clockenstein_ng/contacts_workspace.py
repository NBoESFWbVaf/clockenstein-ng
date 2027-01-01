"""Nativer GTK3-Arbeitsbereich für das Adressbuch (Lokal, vCard 3.0/4.0, CardDAV)."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from .contacts_notes_io import (
    export_contact_vcard,
    export_vcard_file,
    import_vcard_file,
    sanitize_safe_url,
    sync_carddav_source,
)

EMAIL_TYPE_LABELS = {"work": "Geschäftlich", "home": "Privat", "other": "Sonstige"}
PHONE_TYPE_LABELS = {"mobile": "Mobil", "work": "Geschäftlich", "home": "Privat", "other": "Sonstige"}
ADDR_TYPE_LABELS = {"home": "Privat", "work": "Geschäftlich", "other": "Sonstige"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _contact_initials(contact: dict[str, Any]) -> str:
    first = str(contact.get("first_name") or "").strip()
    last = str(contact.get("last_name") or "").strip()
    if first and last:
        return f"{first[0]}{last[0]}".upper()
    display = str(contact.get("display_name") or "?").strip()
    parts = [p for p in display.split() if p]
    if len(parts) >= 2:
        return f"{parts[0][0]}{parts[-1][0]}".upper()
    return (display[:2] or "?").upper()


def _format_bday_german(raw: str) -> str:
    val = (raw or "").strip()
    if len(val) == 10 and val[4] == "-" and val[7] == "-":
        return f"{val[8:10]}.{val[5:7]}.{val[0:4]}"
    return val


class ContactsPage(Gtk.Box):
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

        self.selected_contact_id: str | None = None
        self.edit_mode: bool = False
        self.favorites_only: bool = False
        self.selected_group: str = ""
        self.selected_source_filter: str = ""
        self.search_query: str = ""
        self._syncing: bool = False
        self._alive: bool = True
        self._updating_filters: bool = False
        self._rebuilding_list: bool = False

        # Snapshots gegen unnoetiges Neuzeichnen / Flackern
        self._last_group_items: list[tuple[str, str]] = []
        self._last_source_items: list[tuple[str, str]] = []
        self._last_list_sig: tuple[Any, ...] | None = None
        self._last_detail_sig: tuple[Any, ...] | None = None

        # Editor-State-Container
        self._edit_widgets: dict[str, Any] = {}
        self._edit_email_rows: list[tuple[Gtk.Box, Gtk.ComboBoxText, Gtk.Entry]] = []
        self._edit_phone_rows: list[tuple[Gtk.Box, Gtk.ComboBoxText, Gtk.Entry]] = []
        self._edit_addr_rows: list[tuple[Gtk.Box, Gtk.ComboBoxText, Gtk.Entry, Gtk.Entry, Gtk.Entry, Gtk.Entry]] = []

        self._build_ui()

    def shutdown(self) -> None:
        self._alive = False

    def start_new_contact(self) -> None:
        """Öffentliche Aktion für den Topbar-Button '+ Neuer Kontakt'."""
        self._on_new_contact(None)

    def _build_ui(self) -> None:
        # Kompakte Aktionsleiste (Titel 'Adressbuch' steht bereits in der Topbar)
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.subtitle_lbl = Gtk.Label(label="Lokale Kontakte, vCard-Import/Export und CardDAV")
        self.subtitle_lbl.set_xalign(0.0)
        self.subtitle_lbl.set_valign(Gtk.Align.CENTER)
        self.subtitle_lbl.set_margin_start(2)
        self.subtitle_lbl.get_style_context().add_class("dim-label")
        header.pack_start(self.subtitle_lbl, True, True, 0)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.sync_btn = Gtk.Button(label="CardDAV abgleichen")
        self.sync_btn.set_tooltip_text("Synchronisiert alle konfigurierten CardDAV-Adressbücher")
        self.sync_btn.connect("clicked", self._on_sync_clicked)

        import_btn = Gtk.Button(label=".vcf importieren")
        import_btn.connect("clicked", self._on_import_vcard)

        export_btn = Gtk.Button(label=".vcf exportieren")
        export_btn.connect("clicked", self._on_export_all_vcard)

        actions.pack_start(self.sync_btn, False, False, 0)
        actions.pack_start(import_btn, False, False, 0)
        actions.pack_start(export_btn, False, False, 0)
        header.pack_end(actions, False, False, 0)
        self.pack_start(header, False, False, 0)

        # Statusbanner (nur bei Bedarf sichtbar)
        self.status_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.status_bar.get_style_context().add_class("cn-cn-status-bar")
        self.status_lbl = Gtk.Label(label="")
        self.status_lbl.set_xalign(0.0)
        self.status_lbl.set_line_wrap(True)
        close_status_btn = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        close_status_btn.set_relief(Gtk.ReliefStyle.NONE)
        close_status_btn.connect("clicked", lambda _b: self.status_bar.hide())
        self.status_bar.pack_start(self.status_lbl, True, True, 0)
        self.status_bar.pack_end(close_status_btn, False, False, 0)
        self.pack_start(self.status_bar, False, False, 0)
        self.status_bar.set_no_show_all(True)
        self.status_bar.hide()

        # Master-Detail-Paned (konsistente 320px-Liste + 12px Spaltenabstand wie Notizen)
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(320)
        paned.set_wide_handle(False)

        # Linke Spalte: Suche, Filter, Liste
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_size_request(310, -1)
        left.set_margin_end(6)
        left.get_style_context().add_class("cn-panel")

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Kontakte durchsuchen…")
        self.search_entry.connect("search-changed", self._on_search_changed)
        left.pack_start(self.search_entry, False, False, 0)

        filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.group_combo = Gtk.ComboBoxText()
        self.group_combo.connect("changed", self._on_group_changed)
        self.fav_toggle = Gtk.ToggleButton(label="★ Favoriten")
        self.fav_toggle.get_style_context().add_class("cn-toggle-btn")
        self.fav_toggle.connect("toggled", self._on_fav_toggled)
        filter_row.pack_start(self.group_combo, True, True, 0)
        filter_row.pack_start(self.fav_toggle, False, False, 0)
        left.pack_start(filter_row, False, False, 0)

        self.source_combo = Gtk.ComboBoxText()
        self.source_combo.connect("changed", self._on_source_filter_changed)
        self.source_combo.set_no_show_all(True)
        left.pack_start(self.source_combo, False, False, 0)

        self.list_scroll = Gtk.ScrolledWindow()
        self.list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.contact_listbox = Gtk.ListBox()
        self.contact_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.contact_listbox.get_style_context().add_class("cn-cn-listbox")
        self.contact_listbox.connect("row-selected", self._on_row_selected)
        self.list_scroll.add(self.contact_listbox)
        left.pack_start(self.list_scroll, True, True, 0)

        # Rechte Spalte: Detail / Bearbeiten
        right_scroll = Gtk.ScrolledWindow()
        right_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        right_scroll.set_margin_start(6)
        self._detail_body_box: Gtk.Box | None = None
        self.detail_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.detail_container.get_style_context().add_class("cn-panel")
        self.detail_container.connect("size-allocate", self._on_detail_size_allocate)
        right_scroll.add(self.detail_container)

        paned.pack1(left, False, False)
        paned.pack2(right_scroll, True, False)
        self.pack_start(paned, True, True, 0)

    def _on_detail_size_allocate(self, _widget: Gtk.Widget, alloc: Any) -> None:
        body = self._detail_body_box
        if body is None:
            return
        avail = int(getattr(alloc, "width", 0) or 0) - 28  # 14px Innenabstand je Seite
        target_margin_end = max(0, avail - 780) if avail > 780 else 0
        if body.get_margin_end() != target_margin_end:
            body.set_margin_end(target_margin_end)

    def _show_status(self, message: str) -> None:
        self.status_lbl.set_text(message)
        self.status_bar.show_all()

    def _get_contacts(self) -> list[dict[str, Any]]:
        return list(self.get_store().get("contacts") or [])

    def _get_sources(self) -> list[dict[str, Any]]:
        return list(self.get_store().get("contact_sources") or [])

    def _filtered_contacts(self) -> list[dict[str, Any]]:
        query = self.search_query.strip().lower()
        result: list[dict[str, Any]] = []
        for c in self._get_contacts():
            if self.favorites_only and not c.get("favorite"):
                continue
            if self.selected_source_filter and c.get("source_id") != self.selected_source_filter:
                continue
            if self.selected_group and self.selected_group not in (c.get("groups") or []):
                continue
            if query:
                haystack_parts = [
                    str(c.get("display_name") or ""),
                    str(c.get("first_name") or ""),
                    str(c.get("last_name") or ""),
                    str(c.get("organization") or ""),
                    str(c.get("job_title") or ""),
                    str(c.get("notes") or ""),
                    " ".join(str(g) for g in (c.get("groups") or [])),
                    " ".join(str(e.get("value") or "") for e in (c.get("emails") or [])),
                    " ".join(str(p.get("value") or "") for p in (c.get("phones") or [])),
                ]
                if query not in " ".join(haystack_parts).lower():
                    continue
            result.append(c)

        result.sort(
            key=lambda item: (
                (str(item.get("last_name") or item.get("display_name") or "")).lower(),
                (str(item.get("first_name") or "")).lower(),
            )
        )
        return result

    @staticmethod
    def _sync_combo_items(
        combo: Gtk.ComboBoxText,
        items: list[tuple[str, str]],
        last_items: list[tuple[str, str]],
        active_id: str,
    ) -> list[tuple[str, str]]:
        if items != last_items:
            combo.remove_all()
            for item_id, label in items:
                combo.append(item_id, label)
            last_items = list(items)
        if combo.get_active_id() != active_id:
            combo.set_active_id(active_id)
        return last_items

    def refresh(self) -> None:
        all_contacts = self._get_contacts()
        sources = self._get_sources()
        carddav_count = sum(1 for s in sources if s.get("provider") == "carddav")
        sync_hint = f" · {carddav_count} CardDAV-Adressbuch" + ("er" if carddav_count > 1 else "") if carddav_count else " · Lokal"
        self.subtitle_lbl.set_text(f"{len(all_contacts)} Kontakte{sync_hint}")
        self.sync_btn.set_label("Synchronisiere…" if self._syncing else ("CardDAV abgleichen" if carddav_count else "CardDAV einrichten"))
        self.sync_btn.set_sensitive(not self._syncing)

        self._updating_filters = True
        try:
            groups = sorted({str(g).strip() for c in all_contacts for g in (c.get("groups") or []) if str(g).strip()})
            group_items = [("", "Alle Gruppen")] + [(g, g) for g in groups]
            if self.selected_group not in groups:
                self.selected_group = ""
            self._last_group_items = self._sync_combo_items(
                self.group_combo, group_items, self._last_group_items, self.selected_group
            )

            source_items = [("", "Alle Adressbücher")] + [
                (str(src.get("id") or ""), str(src.get("name") or "Adressbuch")) for src in sources
            ]
            valid_source_ids = {sid for sid, _ in source_items}
            if self.selected_source_filter not in valid_source_ids:
                self.selected_source_filter = ""
            self._last_source_items = self._sync_combo_items(
                self.source_combo, source_items, self._last_source_items, self.selected_source_filter
            )
            if len(sources) > 1:
                self.source_combo.show()
            else:
                self.selected_source_filter = ""
                self.source_combo.hide()
        finally:
            self._updating_filters = False

        self._rebuild_list()
        if not self.edit_mode:
            self._rebuild_detail(force=False)

    def _rebuild_list(self, *, force: bool = False) -> None:
        filtered = self._filtered_contacts()
        if filtered:
            if not self.edit_mode and (
                not self.selected_contact_id or not any(c.get("id") == self.selected_contact_id for c in filtered)
            ):
                self.selected_contact_id = str(filtered[0].get("id"))
        else:
            if not self.edit_mode and self.selected_contact_id is not None and self._find_selected_contact() is None:
                self.selected_contact_id = None

        row_entries: list[tuple[str, dict[str, Any], str, str, str]] = []
        sig_rows: list[tuple[Any, ...]] = []
        for contact in filtered:
            sort_key = (str(contact.get("last_name") or contact.get("display_name") or "#")).strip()
            letter = sort_key[0].upper() if sort_key and sort_key[0].isalpha() else "#"
            initials = _contact_initials(contact)
            display_name = str(contact.get("display_name") or "Kontakt")
            sub_parts: list[str] = []
            if contact.get("organization"):
                sub_parts.append(str(contact["organization"]))
            elif contact.get("emails"):
                sub_parts.append(str(contact["emails"][0].get("value") or ""))
            elif contact.get("phones"):
                sub_parts.append(str(contact["phones"][0].get("value") or ""))
            sub_text = " · ".join(p for p in sub_parts if p) or "Kein Zusatz"
            row_entries.append((letter, contact, initials, display_name, sub_text))
            sig_rows.append((letter, contact.get("id"), initials, display_name, sub_text, bool(contact.get("favorite"))))

        list_sig = (
            bool(self.search_query or self.selected_group or self.favorites_only),
            tuple(sig_rows),
        )
        if not force and list_sig == self._last_list_sig:
            self._select_row_by_id(self.selected_contact_id)
            return
        self._last_list_sig = list_sig

        vadj = self.list_scroll.get_vadjustment()
        scroll_val = vadj.get_value() if vadj is not None else 0.0

        self._rebuilding_list = True
        try:
            for child in self.contact_listbox.get_children():
                self.contact_listbox.remove(child)

            if not row_entries:
                empty_row = Gtk.ListBoxRow()
                empty_row.set_selectable(False)
                empty_row.set_activatable(False)
                lbl = Gtk.Label(
                    label="Keine passenden Kontakte gefunden." if (self.search_query or self.selected_group or self.favorites_only) else "Noch keine Kontakte angelegt."
                )
                lbl.set_margin_top(24)
                lbl.set_margin_bottom(24)
                lbl.set_line_wrap(True)
                lbl.get_style_context().add_class("dim-label")
                empty_row.add(lbl)
                self.contact_listbox.add(empty_row)
                self.contact_listbox.show_all()
                return

            last_letter = ""
            row_to_select: Gtk.ListBoxRow | None = None
            for letter, contact, initials, display_name, sub_text in row_entries:
                if letter != last_letter:
                    last_letter = letter
                    hdr_row = Gtk.ListBoxRow()
                    hdr_row.set_selectable(False)
                    hdr_row.set_activatable(False)
                    hdr_lbl = Gtk.Label(label=letter)
                    hdr_lbl.set_xalign(0.0)
                    hdr_lbl.get_style_context().add_class("cn-cn-alpha-header")
                    hdr_row.add(hdr_lbl)
                    self.contact_listbox.add(hdr_row)

                row = Gtk.ListBoxRow()
                row.contact_id = contact.get("id")  # type: ignore[attr-defined]
                box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                box.set_border_width(6)

                avatar = Gtk.Label(label=initials)
                avatar.set_size_request(32, 32)
                avatar.get_style_context().add_class("cn-cn-avatar-sm")
                box.pack_start(avatar, False, False, 0)

                text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                name_lbl = Gtk.Label(label=display_name)
                name_lbl.set_xalign(0.0)
                name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                name_lbl.get_style_context().add_class("cn-cn-item-title")

                sub_lbl = Gtk.Label(label=sub_text)
                sub_lbl.set_xalign(0.0)
                sub_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                sub_lbl.get_style_context().add_class("dim-label")

                text_box.pack_start(name_lbl, False, False, 0)
                text_box.pack_start(sub_lbl, False, False, 0)
                box.pack_start(text_box, True, True, 0)

                if contact.get("favorite"):
                    star = Gtk.Label(label="★")
                    star.get_style_context().add_class("cn-cn-star")
                    box.pack_end(star, False, False, 0)

                row.add(box)
                self.contact_listbox.add(row)
                if contact.get("id") == self.selected_contact_id:
                    row_to_select = row

            self.contact_listbox.show_all()
            if row_to_select is not None:
                self.contact_listbox.select_row(row_to_select)
            if vadj is not None and scroll_val > 0:
                vadj.set_value(min(scroll_val, max(0.0, vadj.get_upper() - vadj.get_page_size())))
        finally:
            self._rebuilding_list = False

    def _select_row_by_id(self, target_id: str | None) -> None:
        cur = self.contact_listbox.get_selected_row()
        if cur is not None and getattr(cur, "contact_id", None) == target_id:
            return
        self._rebuilding_list = True
        try:
            if target_id is None:
                self.contact_listbox.unselect_all()
                return
            for row in self.contact_listbox.get_children():
                if getattr(row, "contact_id", None) == target_id:
                    self.contact_listbox.select_row(row)
                    return
        finally:
            self._rebuilding_list = False

    def _find_selected_contact(self) -> dict[str, Any] | None:
        if not self.selected_contact_id:
            return None
        for c in self._get_contacts():
            if c.get("id") == self.selected_contact_id:
                return c
        return None

    def _detail_signature(self, contact: dict[str, Any] | None) -> tuple[Any, ...]:
        if contact is None:
            return ("empty",)
        src = next((s for s in self._get_sources() if s.get("id") == contact.get("source_id")), None)
        return (
            "view",
            contact.get("id"),
            contact.get("display_name"),
            contact.get("first_name"),
            contact.get("last_name"),
            contact.get("organization"),
            contact.get("job_title"),
            contact.get("birthday"),
            contact.get("website"),
            contact.get("notes"),
            bool(contact.get("favorite")),
            tuple(contact.get("groups") or []),
            tuple((e.get("type"), e.get("value")) for e in (contact.get("emails") or [])),
            tuple((p.get("type"), p.get("value")) for p in (contact.get("phones") or [])),
            tuple(
                (a.get("type"), a.get("street"), a.get("postal_code"), a.get("city"), a.get("country"))
                for a in (contact.get("addresses") or [])
            ),
            src.get("name") if src else "",
        )

    def _rebuild_detail(self, *, force: bool = True) -> None:
        contact = self._find_selected_contact()
        if self.edit_mode:
            self._last_detail_sig = None
            self._detail_body_box = None
            for child in self.detail_container.get_children():
                self.detail_container.remove(child)
            self._build_editor_view(contact)
            self.detail_container.show_all()
            return

        detail_sig = self._detail_signature(contact)
        if not force and detail_sig == self._last_detail_sig:
            return
        self._last_detail_sig = detail_sig

        self._detail_body_box = None
        for child in self.detail_container.get_children():
            self.detail_container.remove(child)

        if contact is None:
            empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            empty_box.set_valign(Gtk.Align.CENTER)
            empty_box.set_margin_top(60)
            lbl = Gtk.Label(label="Kein Kontakt ausgewählt")
            lbl.get_style_context().add_class("cn-section-title")
            sub = Gtk.Label(label="Wählen Sie links einen Kontakt aus, legen Sie einen neuen Eintrag an oder importieren Sie eine .vcf-Datei.")
            sub.set_line_wrap(True)
            sub.get_style_context().add_class("dim-label")
            btn = Gtk.Button(label="+ Neuen Kontakt anlegen")
            btn.get_style_context().add_class("cn-primary-btn")
            btn.set_halign(Gtk.Align.CENTER)
            btn.connect("clicked", self._on_new_contact)
            empty_box.pack_start(lbl, False, False, 0)
            empty_box.pack_start(sub, False, False, 0)
            empty_box.pack_start(btn, False, False, 6)
            self.detail_container.pack_start(empty_box, True, True, 0)
            self.detail_container.show_all()
            return

        # Lesebreiten-begrenzter Detail-Wrapper (max. ~780px wie Web max-w-2xl, fluchtende linke Kante)
        detail_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._detail_body_box = detail_body

        # Kontakt-Kopfzeile
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        avatar = Gtk.Label(label=_contact_initials(contact))
        avatar.set_size_request(54, 54)
        avatar.set_valign(Gtk.Align.CENTER)
        avatar.get_style_context().add_class("cn-cn-avatar-lg")
        top.pack_start(avatar, False, False, 0)

        meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        meta.set_valign(Gtk.Align.CENTER)
        name_lbl = Gtk.Label(label=str(contact.get("display_name") or "Kontakt"))
        name_lbl.set_xalign(0.0)
        name_lbl.set_selectable(True)
        name_lbl.get_style_context().add_class("cn-section-title")
        meta.pack_start(name_lbl, False, False, 0)

        role_parts = [str(contact.get("job_title") or "").strip(), str(contact.get("organization") or "").strip()]
        role_text = " · ".join(p for p in role_parts if p)
        if role_text:
            role_lbl = Gtk.Label(label=role_text)
            role_lbl.set_xalign(0.0)
            role_lbl.set_selectable(True)
            role_lbl.get_style_context().add_class("dim-label")
            meta.pack_start(role_lbl, False, False, 0)

        src = next((s for s in self._get_sources() if s.get("id") == contact.get("source_id")), None)
        info_parts: list[str] = []
        if src:
            info_parts.append(str(src.get("name") or "Adressbuch"))
        groups = [str(g).strip() for g in (contact.get("groups") or []) if str(g).strip()]
        if groups:
            info_parts.append(" · ".join(groups))
        if info_parts:
            info_lbl = Gtk.Label(label=" · ".join(info_parts))
            info_lbl.set_xalign(0.0)
            info_lbl.get_style_context().add_class("dim-label")
            meta.pack_start(info_lbl, False, False, 0)
        top.pack_start(meta, True, True, 0)

        btn_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_bar.set_valign(Gtk.Align.CENTER)
        fav_btn = Gtk.Button(label="★" if contact.get("favorite") else "☆")
        fav_btn.set_tooltip_text("Favorit umschalten")
        if contact.get("favorite"):
            fav_btn.get_style_context().add_class("cn-cn-star")
        fav_btn.connect("clicked", lambda _b: self._toggle_favorite(contact))

        edit_btn = Gtk.Button(label="Bearbeiten")
        edit_btn.get_style_context().add_class("cn-primary-btn")
        edit_btn.connect("clicked", lambda _b: self._enter_edit_mode(contact))

        exp_btn = Gtk.Button(label="vCard")
        exp_btn.set_tooltip_text("Diesen Kontakt als .vcf exportieren")
        exp_btn.connect("clicked", lambda _b: self._on_export_single_vcard(contact))

        del_btn = Gtk.Button(label="Löschen")
        del_btn.connect("clicked", lambda _b: self._confirm_delete(contact))

        btn_bar.pack_start(fav_btn, False, False, 0)
        btn_bar.pack_start(edit_btn, False, False, 0)
        btn_bar.pack_start(exp_btn, False, False, 0)
        btn_bar.pack_start(del_btn, False, False, 0)
        top.pack_end(btn_bar, False, False, 0)

        detail_body.pack_start(top, False, False, 0)
        detail_body.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)

        # Kompakte Detailzeilen ohne unnötige Doppelabstände (fluchtend auf 0px)
        fields_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        def add_field_row(
            section_label: str,
            value_text: str,
            *,
            mono: bool = False,
            copyable: bool = True,
            open_uri: str | None = None,
        ) -> None:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.get_style_context().add_class("cn-cn-field-row")
            key_lbl = Gtk.Label(label=section_label)
            key_lbl.set_xalign(0.0)
            key_lbl.set_valign(Gtk.Align.CENTER)
            key_lbl.set_size_request(165, -1)
            key_lbl.get_style_context().add_class("dim-label")
            val_lbl = Gtk.Label(label=value_text)
            val_lbl.set_xalign(0.0)
            val_lbl.set_valign(Gtk.Align.CENTER)
            val_lbl.set_line_wrap(True)
            val_lbl.set_selectable(True)
            if mono:
                val_lbl.get_style_context().add_class("cn-mono")
            if open_uri:
                val_lbl.get_style_context().add_class("cn-cn-link-text")
            row.pack_start(key_lbl, False, False, 0)
            row.pack_start(val_lbl, True, True, 0)
            if copyable:
                copy_btn = Gtk.Button(label="Kopieren")
                copy_btn.set_relief(Gtk.ReliefStyle.NONE)
                copy_btn.set_valign(Gtk.Align.CENTER)
                copy_btn.connect("clicked", lambda b, txt=value_text: self._copy_text(txt, b))
                row.pack_end(copy_btn, False, False, 0)
            if open_uri:
                open_btn = Gtk.Button(label="Öffnen")
                open_btn.set_relief(Gtk.ReliefStyle.NONE)
                open_btn.set_valign(Gtk.Align.CENTER)
                open_btn.connect("clicked", lambda _b, uri=open_uri: self._open_uri(uri))
                row.pack_end(open_btn, False, False, 0)
            fields_box.pack_start(row, False, False, 0)

        for email in contact.get("emails") or []:
            val = str(email.get("value") or "").strip()
            if val:
                label = f"E-Mail · {EMAIL_TYPE_LABELS.get(str(email.get('type')), 'Sonstige')}"
                add_field_row(label, val, open_uri=f"mailto:{val}")

        for phone in contact.get("phones") or []:
            val = str(phone.get("value") or "").strip()
            if val:
                label = f"Telefon · {PHONE_TYPE_LABELS.get(str(phone.get('type')), 'Sonstige')}"
                add_field_row(label, val, mono=True)

        for addr in contact.get("addresses") or []:
            parts = [
                str(addr.get("street") or "").strip(),
                f"{str(addr.get('postal_code') or '').strip()} {str(addr.get('city') or '').strip()}".strip(),
                str(addr.get("country") or "").strip(),
            ]
            formatted = ", ".join(p for p in parts if p)
            if formatted:
                label = f"Adresse · {ADDR_TYPE_LABELS.get(str(addr.get('type')), 'Privat')}"
                add_field_row(label, formatted)

        bday = str(contact.get("birthday") or "").strip()
        if bday:
            add_field_row("Geburtstag", _format_bday_german(bday), mono=True)

        website = sanitize_safe_url(str(contact.get("website") or ""))
        if website:
            add_field_row("Webseite", website, open_uri=website)

        detail_body.pack_start(fields_box, False, False, 0)

        notes = str(contact.get("notes") or "").strip()
        if notes:
            detail_body.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)
            notes_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            notes_box.set_margin_top(2)
            n_hdr = Gtk.Label(label="Notizen")
            n_hdr.set_xalign(0.0)
            n_hdr.get_style_context().add_class("dim-label")
            n_lbl = Gtk.Label(label=notes)
            n_lbl.set_xalign(0.0)
            n_lbl.set_line_wrap(True)
            n_lbl.set_selectable(True)
            notes_box.pack_start(n_hdr, False, False, 0)
            notes_box.pack_start(n_lbl, False, False, 0)
            detail_body.pack_start(notes_box, False, False, 0)

        self.detail_container.pack_start(detail_body, False, False, 0)
        self.detail_container.show_all()

    def _build_editor_view(self, contact: dict[str, Any] | None) -> None:
        is_new = contact is None
        data = contact or {
            "source_id": self._get_sources()[0]["id"] if self._get_sources() else "csrc_local",
            "first_name": "",
            "last_name": "",
            "display_name": "",
            "organization": "",
            "job_title": "",
            "emails": [{"type": "work", "value": ""}],
            "phones": [{"type": "mobile", "value": ""}],
            "addresses": [],
            "birthday": "",
            "website": "",
            "groups": [],
            "notes": "",
            "favorite": False,
        }

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title = Gtk.Label(label="Neuer Kontakt" if is_new else "Kontakt bearbeiten")
        title.set_xalign(0.0)
        title.get_style_context().add_class("cn-section-title")
        cancel_btn = Gtk.Button(label="Abbrechen")
        cancel_btn.connect("clicked", lambda _b: self._cancel_edit())
        save_btn = Gtk.Button(label="Speichern")
        save_btn.get_style_context().add_class("cn-primary-btn")
        save_btn.connect("clicked", lambda _b: self._save_edit(contact))
        hdr.pack_start(title, True, True, 0)
        hdr.pack_end(save_btn, False, False, 0)
        hdr.pack_end(cancel_btn, False, False, 0)
        self.detail_container.pack_start(hdr, False, False, 0)
        self.detail_container.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)

        grid = Gtk.Grid(column_spacing=10, row_spacing=8)

        def add_entry(row_idx: int, label_text: str, value: str, placeholder: str = "") -> Gtk.Entry:
            lbl = Gtk.Label(label=label_text)
            lbl.set_xalign(0.0)
            entry = Gtk.Entry()
            entry.set_text(value)
            entry.set_hexpand(True)
            if placeholder:
                entry.set_placeholder_text(placeholder)
            grid.attach(lbl, 0, row_idx, 1, 1)
            grid.attach(entry, 1, row_idx, 1, 1)
            return entry

        row_idx = 0
        src_combo = Gtk.ComboBoxText()
        for src in self._get_sources():
            if not src.get("read_only"):
                src_combo.append(str(src["id"]), str(src.get("name") or "Adressbuch"))
        src_combo.set_active_id(str(data.get("source_id") or "csrc_local"))
        if len(self._get_sources()) > 1:
            lbl = Gtk.Label(label="Adressbuch")
            lbl.set_xalign(0.0)
            grid.attach(lbl, 0, row_idx, 1, 1)
            grid.attach(src_combo, 1, row_idx, 1, 1)
            row_idx += 1

        first_entry = add_entry(row_idx, "Vorname", str(data.get("first_name") or ""))
        row_idx += 1
        last_entry = add_entry(row_idx, "Nachname", str(data.get("last_name") or ""))
        row_idx += 1
        display_entry = add_entry(row_idx, "Anzeigename", str(data.get("display_name") or ""), "Optional – wird sonst automatisch gebildet")
        row_idx += 1
        org_entry = add_entry(row_idx, "Organisation", str(data.get("organization") or ""))
        row_idx += 1
        title_entry = add_entry(row_idx, "Position", str(data.get("job_title") or ""))
        row_idx += 1
        bday_entry = add_entry(row_idx, "Geburtstag", str(data.get("birthday") or ""), "JJJJ-MM-TT")
        row_idx += 1
        web_entry = add_entry(row_idx, "Webseite", str(data.get("website") or ""), "https://…")
        row_idx += 1
        groups_entry = add_entry(row_idx, "Gruppen", ", ".join(str(g) for g in (data.get("groups") or [])), "z. B. Arbeit, Familie")
        row_idx += 1

        fav_check = Gtk.CheckButton(label="Als Favorit markieren")
        fav_check.set_active(bool(data.get("favorite", False)))
        grid.attach(fav_check, 1, row_idx, 1, 1)
        self.detail_container.pack_start(grid, False, False, 0)

        # Dynamische E-Mail-Zeilen
        self._edit_email_rows = []
        email_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        email_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        elbl = Gtk.Label(label="E-Mail-Adressen")
        elbl.set_xalign(0.0)
        elbl.get_style_context().add_class("dim-label")
        add_email_btn = Gtk.Button(label="+ E-Mail")
        add_email_btn.connect("clicked", lambda _b: self._append_email_row(email_box, "work", ""))
        email_hdr.pack_start(elbl, True, True, 0)
        email_hdr.pack_end(add_email_btn, False, False, 0)
        email_box.pack_start(email_hdr, False, False, 0)
        for em in (data.get("emails") or [{"type": "work", "value": ""}]):
            self._append_email_row(email_box, str(em.get("type") or "work"), str(em.get("value") or ""))
        self.detail_container.pack_start(email_box, False, False, 4)

        # Dynamische Telefon-Zeilen
        self._edit_phone_rows = []
        phone_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        phone_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        plbl = Gtk.Label(label="Telefonnummern")
        plbl.set_xalign(0.0)
        plbl.get_style_context().add_class("dim-label")
        add_phone_btn = Gtk.Button(label="+ Telefon")
        add_phone_btn.connect("clicked", lambda _b: self._append_phone_row(phone_box, "mobile", ""))
        phone_hdr.pack_start(plbl, True, True, 0)
        phone_hdr.pack_end(add_phone_btn, False, False, 0)
        phone_box.pack_start(phone_hdr, False, False, 0)
        for ph in (data.get("phones") or [{"type": "mobile", "value": ""}]):
            self._append_phone_row(phone_box, str(ph.get("type") or "mobile"), str(ph.get("value") or ""))
        self.detail_container.pack_start(phone_box, False, False, 4)

        # Dynamische Adress-Zeilen
        self._edit_addr_rows = []
        addr_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        addr_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        albl = Gtk.Label(label="Adressen")
        albl.set_xalign(0.0)
        albl.get_style_context().add_class("dim-label")
        add_addr_btn = Gtk.Button(label="+ Adresse")
        add_addr_btn.connect("clicked", lambda _b: self._append_addr_row(addr_box, "home", "", "", "", ""))
        addr_hdr.pack_start(albl, True, True, 0)
        addr_hdr.pack_end(add_addr_btn, False, False, 0)
        addr_box.pack_start(addr_hdr, False, False, 0)
        for adr in (data.get("addresses") or []):
            self._append_addr_row(
                addr_box,
                str(adr.get("type") or "home"),
                str(adr.get("street") or ""),
                str(adr.get("postal_code") or ""),
                str(adr.get("city") or ""),
                str(adr.get("country") or ""),
            )
        self.detail_container.pack_start(addr_box, False, False, 4)

        # Notizen
        nlbl = Gtk.Label(label="Notizen")
        nlbl.set_xalign(0.0)
        nlbl.get_style_context().add_class("dim-label")
        notes_view = Gtk.TextView()
        notes_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        notes_view.get_buffer().set_text(str(data.get("notes") or ""))
        notes_scroll = Gtk.ScrolledWindow()
        notes_scroll.set_min_content_height(90)
        notes_scroll.set_shadow_type(Gtk.ShadowType.IN)
        notes_scroll.add(notes_view)
        self.detail_container.pack_start(nlbl, False, False, 0)
        self.detail_container.pack_start(notes_scroll, False, False, 0)

        self._edit_widgets = {
            "source_id": src_combo,
            "first_name": first_entry,
            "last_name": last_entry,
            "display_name": display_entry,
            "organization": org_entry,
            "job_title": title_entry,
            "birthday": bday_entry,
            "website": web_entry,
            "groups": groups_entry,
            "favorite": fav_check,
            "notes": notes_view,
        }

    def _append_email_row(self, container: Gtk.Box, type_key: str, value: str) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        combo = Gtk.ComboBoxText()
        for k, lbl in EMAIL_TYPE_LABELS.items():
            combo.append(k, lbl)
        combo.set_active_id(type_key if type_key in EMAIL_TYPE_LABELS else "work")
        entry = Gtk.Entry()
        entry.set_text(value)
        entry.set_placeholder_text("name@beispiel.de")
        rem = Gtk.Button(label="×")
        entry_tuple = (row, combo, entry)
        rem.connect("clicked", lambda _b: self._remove_row(container, self._edit_email_rows, entry_tuple))
        row.pack_start(combo, False, False, 0)
        row.pack_start(entry, True, True, 0)
        row.pack_start(rem, False, False, 0)
        self._edit_email_rows.append(entry_tuple)
        container.pack_start(row, False, False, 0)
        container.show_all()

    def _append_phone_row(self, container: Gtk.Box, type_key: str, value: str) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        combo = Gtk.ComboBoxText()
        for k, lbl in PHONE_TYPE_LABELS.items():
            combo.append(k, lbl)
        combo.set_active_id(type_key if type_key in PHONE_TYPE_LABELS else "mobile")
        entry = Gtk.Entry()
        entry.set_text(value)
        entry.set_placeholder_text("+49 …")
        rem = Gtk.Button(label="×")
        entry_tuple = (row, combo, entry)
        rem.connect("clicked", lambda _b: self._remove_row(container, self._edit_phone_rows, entry_tuple))
        row.pack_start(combo, False, False, 0)
        row.pack_start(entry, True, True, 0)
        row.pack_start(rem, False, False, 0)
        self._edit_phone_rows.append(entry_tuple)
        container.pack_start(row, False, False, 0)
        container.show_all()

    def _append_addr_row(
        self,
        container: Gtk.Box,
        type_key: str,
        street: str,
        postal: str,
        city: str,
        country: str,
    ) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        combo = Gtk.ComboBoxText()
        for k, lbl in ADDR_TYPE_LABELS.items():
            combo.append(k, lbl)
        combo.set_active_id(type_key if type_key in ADDR_TYPE_LABELS else "home")
        e_street = Gtk.Entry()
        e_street.set_text(street)
        e_street.set_placeholder_text("Straße & Nr.")
        e_postal = Gtk.Entry()
        e_postal.set_text(postal)
        e_postal.set_width_chars(8)
        e_postal.set_placeholder_text("PLZ")
        e_city = Gtk.Entry()
        e_city.set_text(city)
        e_city.set_placeholder_text("Ort")
        e_country = Gtk.Entry()
        e_country.set_text(country)
        e_country.set_placeholder_text("Land")
        rem = Gtk.Button(label="×")
        entry_tuple = (row, combo, e_street, e_postal, e_city, e_country)
        rem.connect("clicked", lambda _b: self._remove_row(container, self._edit_addr_rows, entry_tuple))
        row.pack_start(combo, False, False, 0)
        row.pack_start(e_street, True, True, 0)
        row.pack_start(e_postal, False, False, 0)
        row.pack_start(e_city, True, True, 0)
        row.pack_start(e_country, False, False, 0)
        row.pack_start(rem, False, False, 0)
        self._edit_addr_rows.append(entry_tuple)
        container.pack_start(row, False, False, 0)
        container.show_all()

    def _remove_row(self, container: Gtk.Box, items: list[Any], entry_tuple: Any) -> None:
        if entry_tuple in items:
            items.remove(entry_tuple)
            container.remove(entry_tuple[0])

    # ------------------------------------------------------------------
    # AKTIONEN
    # ------------------------------------------------------------------
    def _copy_text(self, text: str, btn: Gtk.Button) -> None:
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clip.set_text(text, -1)
        btn.set_label("Kopiert")

        def _restore() -> bool:
            if self._alive and btn.get_parent() is not None:
                btn.set_label("Kopieren")
            return False

        GLib.timeout_add(1400, _restore)

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self.search_query = entry.get_text()
        self._rebuild_list()
        if not self.edit_mode:
            self._rebuild_detail(force=False)

    def _on_group_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._updating_filters:
            return
        self.selected_group = combo.get_active_id() or ""
        self._rebuild_list()
        if not self.edit_mode:
            self._rebuild_detail(force=False)

    def _on_source_filter_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._updating_filters:
            return
        self.selected_source_filter = combo.get_active_id() or ""
        self._rebuild_list()
        if not self.edit_mode:
            self._rebuild_detail(force=False)

    def _on_fav_toggled(self, btn: Gtk.ToggleButton) -> None:
        self.favorites_only = btn.get_active()
        self._rebuild_list()
        if not self.edit_mode:
            self._rebuild_detail(force=False)

    def _on_row_selected(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if self._rebuilding_list or row is None or not hasattr(row, "contact_id"):
            return
        cid = getattr(row, "contact_id")
        if cid != self.selected_contact_id or self.edit_mode:
            self.selected_contact_id = str(cid)
            self.edit_mode = False
            self._rebuild_detail(force=True)

    def _open_uri(self, uri: str) -> None:
        safe = uri if uri.startswith("mailto:") else sanitize_safe_url(uri)
        if not safe:
            return
        try:
            top = self.get_toplevel()
            win = top if isinstance(top, Gtk.Window) else None
            Gtk.show_uri_on_window(win, safe, Gdk.CURRENT_TIME)
        except Exception as exc:
            self._show_status(f"Konnte Link nicht öffnen: {exc}")

    def _on_new_contact(self, _btn: Gtk.Button | None) -> None:
        self.selected_contact_id = None
        self.edit_mode = True
        self._rebuild_detail(force=True)

    def _enter_edit_mode(self, contact: dict[str, Any]) -> None:
        self.selected_contact_id = str(contact.get("id"))
        self.edit_mode = True
        self._rebuild_detail(force=True)

    def _cancel_edit(self) -> None:
        self.edit_mode = False
        self._rebuild_detail(force=True)

    def _save_edit(self, existing: dict[str, Any] | None) -> None:
        w = self._edit_widgets
        first = w["first_name"].get_text().strip()
        last = w["last_name"].get_text().strip()
        display = w["display_name"].get_text().strip() or f"{first} {last}".strip() or w["organization"].get_text().strip()
        if not display:
            self._show_status("Bitte mindestens Vor-, Nachname, Anzeigename oder Organisation angeben.")
            return

        emails = [
            {"type": combo.get_active_id() or "work", "value": entry.get_text().strip()}
            for _row, combo, entry in self._edit_email_rows
            if entry.get_text().strip()
        ]
        phones = [
            {"type": combo.get_active_id() or "mobile", "value": entry.get_text().strip()}
            for _row, combo, entry in self._edit_phone_rows
            if entry.get_text().strip()
        ]
        addresses = []
        for _row, combo, e_st, e_po, e_ci, e_co in self._edit_addr_rows:
            st, po, ci, co = e_st.get_text().strip(), e_po.get_text().strip(), e_ci.get_text().strip(), e_co.get_text().strip()
            if any((st, po, ci, co)):
                addresses.append(
                    {"type": combo.get_active_id() or "home", "street": st, "postal_code": po, "city": ci, "country": co}
                )

        notes_buf = w["notes"].get_buffer()
        notes_text = notes_buf.get_text(notes_buf.get_start_iter(), notes_buf.get_end_iter(), True).strip()
        groups = [g.strip() for g in w["groups"].get_text().split(",") if g.strip()]
        source_id = w["source_id"].get_active_id() or "csrc_local"
        src = next((s for s in self._get_sources() if s.get("id") == source_id), None)
        is_remote = bool(src and src.get("provider") == "carddav")
        now_iso = _now_iso()

        store = self.get_store()
        contacts = store.setdefault("contacts", [])

        if existing is not None:
            existing.update(
                {
                    "source_id": source_id,
                    "first_name": first,
                    "last_name": last,
                    "display_name": display,
                    "organization": w["organization"].get_text().strip(),
                    "job_title": w["job_title"].get_text().strip(),
                    "emails": emails,
                    "phones": phones,
                    "addresses": addresses,
                    "birthday": w["birthday"].get_text().strip(),
                    "website": sanitize_safe_url(w["website"].get_text()),
                    "groups": groups,
                    "notes": notes_text,
                    "favorite": bool(w["favorite"].get_active()),
                    "updated_at": now_iso,
                    "sync_dirty": is_remote or bool(existing.get("sync_dirty")),
                }
            )
            self.selected_contact_id = str(existing["id"])
        else:
            new_id = f"cnt_{uuid.uuid4().hex[:10]}"
            contacts.append(
                {
                    "id": new_id,
                    "source_id": source_id,
                    "uid": f"clockenstein-cnt-{uuid.uuid4().hex}@local",
                    "first_name": first,
                    "last_name": last,
                    "display_name": display,
                    "organization": w["organization"].get_text().strip(),
                    "job_title": w["job_title"].get_text().strip(),
                    "emails": emails,
                    "phones": phones,
                    "addresses": addresses,
                    "birthday": w["birthday"].get_text().strip(),
                    "website": sanitize_safe_url(w["website"].get_text()),
                    "groups": groups,
                    "notes": notes_text,
                    "favorite": bool(w["favorite"].get_active()),
                    "created_at": now_iso,
                    "updated_at": now_iso,
                    "sync_dirty": is_remote,
                }
            )
            self.selected_contact_id = new_id

        self.edit_mode = False
        self.on_mutate()
        self.refresh()

    def _toggle_favorite(self, contact: dict[str, Any]) -> None:
        contact["favorite"] = not bool(contact.get("favorite"))
        contact["updated_at"] = _now_iso()
        src = next((s for s in self._get_sources() if s.get("id") == contact.get("source_id")), None)
        if src and src.get("provider") == "carddav":
            contact["sync_dirty"] = True
        self.on_mutate()
        self.refresh()

    def _confirm_delete(self, contact: dict[str, Any]) -> None:
        dlg = Gtk.MessageDialog(
            transient_for=self.get_toplevel() if isinstance(self.get_toplevel(), Gtk.Window) else None,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text=f"Kontakt „{contact.get('display_name', '')}“ löschen?",
        )
        dlg.format_secondary_text("Der Eintrag wird aus dem Adressbuch entfernt.")
        resp = dlg.run()
        dlg.destroy()
        if resp != Gtk.ResponseType.OK:
            return

        store = self.get_store()
        if contact.get("remote_href"):
            store.setdefault("contact_pending_deletes", []).append(
                {"source_id": contact.get("source_id"), "remote_href": contact.get("remote_href")}
            )
        store["contacts"] = [c for c in store.get("contacts", []) if c.get("id") != contact.get("id")]
        self.selected_contact_id = None
        self.edit_mode = False
        self.on_mutate()
        self.refresh()

    def _on_import_vcard(self, _btn: Gtk.Button) -> None:
        parent = self.get_toplevel() if isinstance(self.get_toplevel(), Gtk.Window) else None
        dlg = Gtk.FileChooserDialog(
            title="vCard-Datei (.vcf) importieren",
            parent=parent,
            action=Gtk.FileChooserAction.OPEN,
        )
        dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "Importieren", Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name("vCard-Dateien (*.vcf)")
        flt.add_pattern("*.vcf")
        flt.add_pattern("*.VCF")
        dlg.add_filter(flt)

        if dlg.run() == Gtk.ResponseType.OK:
            path = dlg.get_filename()
            dlg.destroy()
            if path:
                try:
                    imported = import_vcard_file(path, source_id="csrc_local")
                    store = self.get_store()
                    existing = store.setdefault("contacts", [])
                    by_uid = {str(c.get("uid")): c for c in existing if c.get("uid")}
                    added = 0
                    updated = 0
                    for item in imported:
                        prev = by_uid.get(item["uid"])
                        if prev is not None:
                            item["id"] = prev["id"]
                            prev.update(item)
                            updated += 1
                        else:
                            existing.append(item)
                            by_uid[item["uid"]] = item
                            added += 1
                    self.on_mutate()
                    self.refresh()
                    self._show_status(f"vCard importiert: {added} neu, {updated} aktualisiert.")
                except Exception as exc:
                    self._show_status(f"Import fehlgeschlagen: {exc}")
        else:
            dlg.destroy()

    def _on_export_all_vcard(self, _btn: Gtk.Button) -> None:
        contacts = self._filtered_contacts()
        if not contacts:
            self._show_status("Keine Kontakte zum Exportieren vorhanden.")
            return
        self._save_vcard_dialog(contacts, "clockenstein-kontakte.vcf")

    def _on_export_single_vcard(self, contact: dict[str, Any]) -> None:
        slug = "".join(ch if ch.isalnum() else "-" for ch in str(contact.get("display_name") or "kontakt")).strip("-").lower()
        self._save_vcard_dialog([contact], f"{slug or 'kontakt'}.vcf")

    def _save_vcard_dialog(self, contacts: list[dict[str, Any]], suggested_name: str) -> None:
        parent = self.get_toplevel() if isinstance(self.get_toplevel(), Gtk.Window) else None
        dlg = Gtk.FileChooserDialog(
            title="Als vCard (.vcf) exportieren",
            parent=parent,
            action=Gtk.FileChooserAction.SAVE,
        )
        dlg.add_buttons(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "Speichern", Gtk.ResponseType.OK)
        dlg.set_do_overwrite_confirmation(True)
        dlg.set_current_name(suggested_name)
        if dlg.run() == Gtk.ResponseType.OK:
            path = dlg.get_filename()
            dlg.destroy()
            if path:
                try:
                    if len(contacts) == 1:
                        with open(path, "w", encoding="utf-8") as fh:
                            fh.write(export_contact_vcard(contacts[0]))
                    else:
                        export_vcard_file(path, contacts)
                    self._show_status(f"{len(contacts)} Kontakt(e) nach {path} exportiert.")
                except Exception as exc:
                    self._show_status(f"Export fehlgeschlagen: {exc}")
        else:
            dlg.destroy()

    def _on_sync_clicked(self, _btn: Gtk.Button) -> None:
        carddav_sources = [s for s in self._get_sources() if s.get("provider") == "carddav"]
        if not carddav_sources:
            if self.on_open_settings:
                self.on_open_settings("contacts_sync")
            else:
                self._show_status("Noch kein CardDAV-Adressbuch eingerichtet. Bitte in den Einstellungen hinzufügen.")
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
            for src in carddav_sources:
                try:
                    res = sync_carddav_source(store, str(src["id"]))
                    total_pulled += res["pulled"]
                    total_pushed += res["pushed"]
                except Exception as exc:
                    src["sync_status"] = "error"
                    src["error_message"] = str(exc)
                    errors.append(f"{src.get('name', 'CardDAV')}: {exc}")

            def finish() -> bool:
                if not self._alive:
                    return False
                self._syncing = False
                self.on_mutate()
                self.refresh()
                if errors:
                    self._show_status("CardDAV-Fehler: " + " | ".join(errors))
                else:
                    self._show_status(f"CardDAV abgeglichen: {total_pulled} empfangen, {total_pushed} gesendet.")
                return False

            GLib.idle_add(finish)

        threading.Thread(target=worker, daemon=True).start()
