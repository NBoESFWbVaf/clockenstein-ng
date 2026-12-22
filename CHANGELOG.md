# Changelog

Alle wesentlichen Änderungen an **clockenstein-ng** werden in dieser Datei dokumentiert.

Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
und dieses Projekt folgt [Semantic Versioning](https://semver.org/lang/de/).

## [Unreleased]

## [1.0.1] - 2026-12-21

### Behoben
- **GTK3-Fensteranzeige & Fensterschaltknöpfe (`clockenstein_ng/app.py`):** Fehlendes `show_all()` vor `present()` ergänzt (GTK 3 blendet Kind-Widgets sonst standardmäßig aus) und die Titelzeile auf native Fensterdekoration (Minimieren/Maximieren/Schließen über den Window Manager) mit oberer GTK3-Werkzeugleiste umgestellt.
- **GTK3-Dialog-Schaltflächen:** Veraltete `Gtk.STOCK_*`-Konstanten durch klare deutsche Schaltflächen ersetzt.

## [1.0.0] - 2026-12-21

### Hinzugefügt
- **Native Linux-GTK3-Systemanwendung (`clockenstein_ng/`):** Vollständige PyGObject/GTK3-Desktop-Anwendung (`Gtk.Application`, `Gtk.HeaderBar`, `Gtk.Calendar`, Aufgaben mit Zeitblockung, Wecker & Fokus-Timer, Weltzeituhr, Quellen & RFC-5545-`.ics`-Import/Export).
- **Hintergrund-Daemon (`clockenstein-ng-agent`):** `systemd --user`-Dienst für Termin-Erinnerungen und Wecker via `notify-send`.
- **GTK3-Theme-Vorrang (`clockenstein_ng/theme.py`):** Priorisiert `GTK_THEME`, `~/.config/gtk-3.0/settings.ini` und `Gtk.Settings` vor Desktop-Portalen (Dark/Light).
- **Linux-Paketierung & Installer:** `install.sh` (User, System & `.deb`), `meson.build`, `debian/control`, `debian/rules`, `debian/changelog`, `data/clockenstein-ng.desktop` und `data/clockenstein-ng-agent.service`.
- **Interaktive Web-Vorschau (`src/`):** Vollständige Browser-Vorschau mit Monats-, Wochen-, Tages- und Agenda-Ansicht, Serienterminen, Konflikterkennung, Freie-Zeit-Finder, Aufgaben-Zeitblockung, Wecker/Timer, Weltzeit und Skript-Download.
- **Repository-Dateien:** `.gitignore`, `README.md`, `INSTALL.md`, `CHANGELOG.md` und `VERSION`.

### Behoben
- **Stundenraster-Ausrichtung (Web-Vorschau):** Kumulativer Versatz der linken Stundenbeschriftungen in Wochen- und Tagesansicht korrigiert.
