"""Multilingual gettext loader supporting German (de) and English (en)."""

from __future__ import annotations

import gettext
import locale
from pathlib import Path
from typing import Callable

from clockenstein_ng.deck_kanban import GETTEXT_DOMAIN

DE_FALLBACK: dict[str, str] = {
    "My Boards": "Meine Boards",
    "New Board": "Neues Board",
    "Edit Board": "Board bearbeiten",
    "Delete Board": "Board löschen",
    "Board title": "Board-Titel",
    "Board Color": "Board-Farbe",
    "Custom Color": "Benutzerdefinierte Farbe",
    "Archived": "Archiviert",
    "Board deleted": "Board gelöscht",
    "Undo": "Rückgängig",
    "Add Stack": "Neue Spalte",
    "Add Card": "Karte hinzufügen",
    "Edit Card": "Karte bearbeiten",
    "New Card": "Neue Karte",
    "Delete Card": "Karte löschen",
    "Save": "Speichern",
    "Cancel": "Abbrechen",
    "Rename Stack": "Spalte umbenennen",
    "Delete Stack": "Spalte löschen",
    "Edit Stack": "Spalte bearbeiten",
    "Stack title": "Spaltentitel",
    "WIP Limit (0 = unlimited)": "WIP-Limit (0 = unbegrenzt)",
    "To Clarify": "Zu klären",
    "Move to To Clarify": "In 'Zu klären' verschieben",
    "Move back to Column": "Zurück in die Spalte verschieben",
    "Move to Board": "In anderes Board verschieben",
    "Move to Column": "In andere Spalte verschieben",
    "Park in Group": "In Spaltengruppe parken",
    "Restore from Group": "Aus Spaltengruppe zurückholen",
    "Column Group": "Spaltengruppe",
    "Expand Column Group": "Spaltengruppe ausklappen",
    "Collapse Column Group": "Spaltengruppe einklappen",
    "Expand Boards Sidebar": "Board-Leiste einblenden",
    "Collapse Boards Sidebar": "Board-Leiste ausblenden",
    "Sync with Nextcloud Deck": "Mit Nextcloud Deck synchronisieren",
    "Search cards across all boards...": "Karten über alle Boards suchen...",
    "No matching cards found": "Keine passenden Karten gefunden",
    "%d suggestion": "%d Vorschlag",
    "%d suggestions": "%d Vorschläge",
    "Drag to reorder boards": "Ziehen, um Boards neu anzuordnen",
    "Connected via GNOME Online Accounts": "Verbunden über GNOME Online-Konten",
    "Synchronizing...": "Synchronisiere...",
    "Offline Cache (SQLite WAL)": "Offline-Cache (SQLite WAL)",
    "No Nextcloud account in Online Accounts": "Kein Nextcloud-Konto in Online-Konten konfiguriert",
    "Drop columns here to group them side-by-side": "Spalten hier ablegen, um sie nebeneinander zu gruppieren",
    "Drop a column here": "Spalte hier ablegen",
    "Segment Overlay (Ctrl+Alt+Shift+N)": "Segment-Overlay (Strg+Alt+Umschalt+N)",
    "segments": "Segmente",
    "No description": "Keine Beschreibung",
    "Rendered": "Gerendert",
    "Markdown": "Markdown",
    "Start": "Start",
    "Due": "Fällig",
    "Tags": "Schlagwörter",
    "New tag...": "Neues Schlagwort...",
    "Add": "Hinzufügen",
    "Title": "Titel",
    "Description": "Beschreibung",
    "Clear": "Leeren",
    "Today": "Heute",
    "Tomorrow": "Morgen",
    "Next Week": "Nächste Woche",
}


class Translator:
    """Thin wrapper around GNU gettext allowing live runtime language switching."""

    def __init__(self, locale_dir: Path, language: str = "de") -> None:
        self._locale_dir = locale_dir
        self._language = language
        self._gettext: Callable[[str], str] = lambda s: s
        self.set_language(language)

    @property
    def language(self) -> str:
        return self._language

    def set_language(self, language: str) -> None:
        """Activate 'de', 'en', or 'auto' (reads LC_MESSAGES / LANG)."""
        if language == "auto":
            sys_locale, _ = locale.getlocale()
            resolved = "de" if (sys_locale or "").lower().startswith("de") else "de"
        else:
            resolved = language

        self._language = resolved
        translation = gettext.translation(
            domain=GETTEXT_DOMAIN,
            localedir=str(self._locale_dir),
            languages=[resolved],
            fallback=True,
        )
        self._gettext = translation.gettext

    def _(self, message: str) -> str:
        """Translate a msgid into the active interface language."""
        translated = self._gettext(message)
        if translated == message and self._language == "de":
            return DE_FALLBACK.get(message, message)
        return translated


def setup_i18n(language: str = "de") -> Translator:
    """Resolve system or local checkout locale directory and return a Translator."""
    candidates = [
        Path.home() / ".local/share/locale",
        Path("/usr/share/locale"),
        Path(__file__).resolve().parents[2] / "locale",
    ]
    locale_dir = next((p for p in candidates if p.exists()), candidates[-1])
    return Translator(locale_dir=locale_dir, language=language)
