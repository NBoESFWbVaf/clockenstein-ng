# Changelog

Alle wesentlichen Änderungen an diesem Projekt werden in dieser Datei dokumentiert.

Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
und dieses Projekt folgt [Semantic Versioning](https://semver.org/lang/de/).

## [Unreleased]

## [1.0.0] - 2026-12-21

### Hinzugefügt
- **Kalenderansichten:** Monats-, Wochen-, Tages- und 45-Tage-Agenda-Ansicht mit ISO-Kalenderwochen (KW), Live-Zeitlinie, Konflikterkennung und Freie-Zeit-Finder.
- **Serientermine & Schnelleingabe:** Wiederkehrende Termine (Täglich, Werktags, Wöchentlich, Monatlich, Jährlich) sowie natürlichsprachliche deutsche Schnelleingabe (`Strg+K` / `N`).
- **Aufgaben & Zeitblockung:** Integrierte Aufgabenverwaltung mit Prioritäten und Ein-Klick-Einplanung in den nächsten freien Kalenderslot.
- **Wecker, Fokus-Timer & Benachrichtigungs-Agent:** Wiederkehrende Desktop-Wecker mit Web-Audio-Signaltönen, Schlummerfunktion und Hintergrund-Pomodoro-/Countdown-Timer.
- **Weltzeituhr & Zeitzonen-Planer:** Echtzeit-Weltuhren mit interaktivem Zeitversatz-Regler für internationale Terminplanung.
- **Kalenderquellen & iCalendar (.ics):** Multi-Kalender-Verwaltung (Lokal, CalDAV/Nextcloud, Google, WebCal) mit Offline-Nur-Lesen-Cache-Schutz sowie RFC-5545-`.ics`-Import und -Export.
- **GTK3-Theme-Vorrang & Linux-Installation:** Automatische Übernahme des bevorzugten Dark-/Light-Systemthemes (`System / GTK3` als Standard) sowie herunterladbare Linux-Installationsskripte (`install-clockenstein-gtk3.sh`, `clockenstein_gtk3_theme.py`, `install-clockenstein-desktop.sh`, `clockenstein-extended.desktop`).
- **Repository-Dokumentation:** `README.md`, `INSTALL.md`, `CHANGELOG.md`, `VERSION` und erweiterte `.gitignore`.

### Behoben
- **Stundenraster-Ausrichtung:** Kumulativer vertikaler Versatz der linken Stundenbeschriftungen in Wochen- und Tagesansicht korrigiert, sodass Termine und Zeitlinie exakt in der jeweiligen Stundenzeile liegen.
