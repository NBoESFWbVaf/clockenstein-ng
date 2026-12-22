# Clockenstein (Erweitert)

Eine erweiterte, lokal gespeicherte Kalender-, Aufgaben-, Erinnerungs- und Wecker-Anwendung auf Basis der Ideen von [xapp-project/clockenstein](https://github.com/xapp-project/clockenstein) (Linux Mint / XApp-Projekt) — ergänzt um moderne Zeitplanung, GTK3-Theme-Vorrang und fertige Linux-Installationsskripte.

## Funktionen

- **Kalenderansichten:** Monats-, Wochen-, Tages- und 45-Tage-Agenda-Ansicht mit ISO-Kalenderwochen (KW), Live-Zeitlinie, Konflikterkennung und automatischem Freie-Zeit-Finder.
- **Serientermine & Schnelleingabe:** Wiederkehrende Termine (täglich, werktags, wöchentlich, monatlich, jährlich) sowie natürlichsprachliche deutsche Schnelleingabe über `Strg+K` oder `N` (z. B. `Team-Sync morgen 10:00 1h @Büro`).
- **Aufgaben & Zeitblockung:** Aufgaben mit Prioritäten, Fälligkeitsdatum und geschätzter Dauer per Klick direkt in den nächsten freien Kalenderslot einplanen.
- **Wecker, Fokus-Timer & Benachrichtigungs-Agent:** Wiederkehrende Wochentags-Wecker mit Web-Audio-Signaltönen und Schlummerfunktion sowie ein im Hintergrund weiterlaufender Pomodoro-/Countdown-Timer.
- **Weltzeituhr & Zeitzonen-Planer:** Echtzeit-Anzeige beliebiger Zeitzonen mit interaktivem Zeitversatz-Regler zum konfliktfreien Planen internationaler Meetings.
- **Kalenderquellen & iCalendar (.ics):** Verwaltung lokaler Kalender sowie von CalDAV-/Nextcloud-, Google- und WebCal-Quellen inklusive **Offline-Nur-Lesen-Cache-Schutz** und RFC-5545-`.ics`-Import/Export.
- **Bevorzugtes Theme (Dark/Light, GTK3-Vorrang):** Nutzt standardmäßig das System-/GTK3-Farbschema (`prefers-color-scheme`) in Echtzeit; für native Linux-/GTK3-Umgebungen steht das Modul `clockenstein_gtk3_theme.py` bereit.
- **Integrierte Linux-Installationsdateien:** Im Bereich **Linux & Installation** lassen sich `.sh`-Installer, das GTK3-Theme-Modul und die `.desktop`-Starterdatei direkt prüfen und herunterladen.

## Tastaturkürzel

| Kürzel | Aktion |
| :--- | :--- |
| `Strg+K` oder `N` | Schnelleingabe öffnen |
| `T` | Zu „Heute“ springen |
| `M` / `W` / `D` / `A` | Ansicht wechseln (Monat / Woche / Tag / Agenda) |
| `←` / `→` | Vorheriger / Nächster Zeitraum |

## Installation

Eine vollständige Schritt-für-Schritt-Anleitung für lokale Entwicklung, Linux-Desktop-Starter (`.desktop`) und den nativen GTK3-`.deb`-Bau unter Linux Mint / Debian / Ubuntu finden Sie in [`INSTALL.md`](./INSTALL.md).

Kurzstart für die lokale Web-Entwicklung:

```bash
npm install
npm run dev
```

## Projektstruktur

```text
.
├── CHANGELOG.md                 # Änderungsprotokoll (Keep a Changelog)
├── INSTALL.md                   # Installationsanleitung (Web, Desktop-Starter, GTK3/.deb)
├── README.md                    # Projektübersicht
├── VERSION                      # Aktuelle SemVer-Version
├── package.json                 # Abhängigkeiten, Skripte & Paketversion
└── src/
    ├── App.tsx                  # Hauptanwendung, Hintergrund-Agent & Theme-Steuerung
    ├── version.ts               # Zentrale Versionskonstante aus package.json
    ├── components/              # Kalenderansichten, Aufgaben, Wecker, Weltzeit, Quellen, Installation
    ├── data/                    # Beispieldaten & Standardkonfiguration
    ├── types/                   # TypeScript-Datenmodelle
    └── utils/                   # Datum/Serien/Konflikte, RFC-5545-ICS, Audio & Linux-Installer
```

## Versionierung & Releases

Dieses Repository verwendet **[Semantic Versioning 2.0.0](https://semver.org/lang/de/)** (`MAJOR.MINOR.PATCH`):

- **MAJOR** (`X.0.0`): Inkompatible Änderungen an Datenformaten oder Grundarchitektur.
- **MINOR** (`0.X.0`): Neue, abwärtskompatible Funktionen.
- **PATCH** (`0.0.X`): Fehlerbehebungen und Detailverbesserungen.

### Neues Release erstellen

1. Version erhöhen (`package.json` und `VERSION` synchron halten):
   ```bash
   npm run version:patch   # oder version:minor / version:major
   node -p "require('./package.json').version" > VERSION
   ```
2. Änderungen in `CHANGELOG.md` unter der neuen Versionsnummer dokumentieren.
3. Build und Typprüfung verifizieren:
   ```bash
   npm run lint
   npm run build
   ```
4. Release committen, taggen und nach GitHub pushen:
   ```bash
   VERSION=$(cat VERSION)
   git add package.json VERSION CHANGELOG.md
   git commit -m "chore(release): v${VERSION}"
   git tag -a "v${VERSION}" -m "Release v${VERSION}"
   git push origin main --follow-tags
   ```

## Datenschutz

Alle Kalenderdaten, Termine, Aufgaben, Wecker und Einstellungen werden ausschließlich lokal im Browser (`localStorage`) gespeichert. Es gibt kein Tracking und keine externen Telemetrie-Server.
