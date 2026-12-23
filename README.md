# clockenstein-ng

**clockenstein-ng** ist eine native **Linux-GTK3-Systemanwendung** (Python 3 / PyGObject / GTK 3 / Meson / Debian `.deb`), die die Ideen von [xapp-project/clockenstein](https://github.com/xapp-project/clockenstein) (Linux Mint / XApp-Projekt) erweitert — inklusive striktem **GTK3-Theme-Vorrang (Dark/Light)**, Hintergrund-Benachrichtigungs-Daemon (`clockenstein-ng-agent`) und ergänzender Browser-Vorschau.

## Architektur im Repository

- **`clockenstein_ng/`** — Native Linux-GTK3-Systemanwendung (`Gtk.Application`, `Gtk.HeaderBar`, `Gtk.Calendar`, Aufgaben-Zeitblockung, Wecker & Fokus-Timer, Weltzeituhr, RFC-5545-ICS, XDG-Speicherung unter `~/.local/share/clockenstein-ng/store.json`).
- **`bin/` & `data/`** — Ausführbare Starter (`clockenstein-ng`, `clockenstein-ng-agent`), Freedesktop-Starter (`clockenstein-ng.desktop`) und `systemd`-User-Service (`clockenstein-ng-agent.service`).
- **`meson.build`, `debian/`, `install.sh`** — Direkt lauffähige Linux-Installation (`./install.sh`, `sudo ./install.sh --system` oder natives `.deb`-Paket via `./install.sh --deb`).
- **`src/`** — Interaktive Web-Vorschau für die AI-Studio-Sandbox.

## Funktionen

- **GTK3-Theme-Vorrang (Dark/Light):** `clockenstein_ng/theme.py` priorisiert `GTK_THEME`, `~/.config/gtk-3.0/settings.ini` und `Gtk.Settings` vor Desktop-Portalen und passt sich nahtlos an Linux Mint (Mint-Y / Mint-Y-Dark) an.
- **Kalender & Serientermine:** Monats-/Tagesplanung mit ISO-Kalenderwochen (KW), wiederkehrenden Terminen (täglich, werktags, wöchentlich, monatlich, jährlich) und Kalenderfiltern.
- **Aufgaben & Zeitblockung:** Aufgaben verwalten und per Klick direkt in das nächste konfliktfreie Zeitfenster im Kalender einplanen.
- **Wecker, Fokus-Timer & Hintergrund-Daemon:** Wiederkehrende Wecker und Fokus-Timer mit nativen Linux-Desktop-Benachrichtigungen über `clockenstein-ng-agent` (`systemd --user`).
- **Weltzeituhr:** Echtzeit-Zeitzonenanzeige über Python `zoneinfo`.
- **Kalenderquellen & iCalendar (`.ics`):** Offline-Nur-Lesen-Cache-Schutz sowie RFC-5545-`.ics`-Import und -Export.

## Schnellinstallation (Linux Mint / Debian / Ubuntu)

Ausführliche Hinweise finden Sie in [`INSTALL.md`](./INSTALL.md).

```bash
# 1. Benutzer-Installation nach ~/.local (kein sudo erforderlich)
chmod +x install.sh
./install.sh

# 2. Alternativ: Natives Debian-Paket (.deb) bauen & installieren
./install.sh --deb
```

## Versionierung & Releases

Dieses Repository nutzt **[Semantic Versioning 2.0.0](https://semver.org/lang/de/)** (`MAJOR.MINOR.PATCH`). Aktuelle Version: **`1.13.0`** (siehe [`VERSION`](./VERSION) und [`CHANGELOG.md`](./CHANGELOG.md)).

```bash
# Version erhöhen (Beispiel Patch-Release)
npm run version:patch
node -p "require('./package.json').version" > VERSION
# Danach CHANGELOG.md, meson.build, clockenstein_ng/__init__.py und debian/changelog aktualisieren
git tag -a "v$(cat VERSION)" -m "Release v$(cat VERSION)"
git push origin main --follow-tags
```

## Datenschutz

Alle Daten liegen ausschließlich lokal unter `~/.local/share/clockenstein-ng/store.json` (bzw. lokal im Browser in der Web-Vorschau) ohne Cloud-Zwang oder Tracking.
