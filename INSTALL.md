# Installationsanleitung — Clockenstein (Erweitert)

Diese Anleitung beschreibt drei Wege, um **Clockenstein (Erweitert)** lokal auszuführen, als eigenständige Desktop-App in Ihr Linux-Startmenü einzubinden oder das native GTK3-Paket von `xapp-project/clockenstein` inklusive GTK3-Theme-Vorrang zu bauen.

---

## Voraussetzungen

### Für die erweiterte Web-Anwendung (lokal oder als Desktop-App)
- **Node.js** >= 20 LTS und **npm** >= 10
- Moderner Browser (Chromium, Brave, Firefox oder Google Chrome)

### Für den nativen Linux-GTK3-Build (`xapp-project/clockenstein`)
- **Linux Mint** (empfohlen), **Debian** oder **Ubuntu**
- Pakete: `git`, `build-essential`, `debhelper`, `dpkg-dev`, `meson`, `ninja-build`, `python3`, `python3-gi`, `gir1.2-gtk-3.0`, `gir1.2-xapp-1.0`, `libgtk-3-dev`, `gettext`

---

## Weg 1: Lokal aus dem GitHub-Repository starten

1. Repository klonen und in das Projektverzeichnis wechseln:
   ```bash
   git clone <IHRE-GITHUB-REPO-URL>
   cd clockenstein-extended
   ```

2. Abhängigkeiten installieren:
   ```bash
   npm install
   ```

3. Entwicklungsserver starten (läuft auf Port `3000`):
   ```bash
   npm run dev
   ```
   Die Anwendung ist anschließend unter `http://localhost:3000` erreichbar.

4. Produktions-Build erstellen und lokal testen:
   ```bash
   npm run lint
   npm run build
   npm run preview
   ```

---

## Weg 2: Als Desktop-App ins Linux-Startmenü einbinden (`.desktop`)

Sie können die erweiterte Oberfläche direkt über das Anwendungsmenü von **Cinnamon**, **MATE**, **XFCE** oder **GNOME** als eigenständiges App-Fenster starten:

1. Öffnen Sie in der laufenden App links in der Seitenleiste den Bereich **Linux & Installation**.
2. Prüfen Sie unter **Weg B** die eingetragene App-URL (z. B. `http://localhost:3000` oder Ihre veröffentlichte URL).
3. Laden Sie `install-clockenstein-desktop.sh` herunter und führen Sie es aus:
   ```bash
   chmod +x install-clockenstein-desktop.sh
   ./install-clockenstein-desktop.sh
   ```
4. Der Starter wird nach `~/.local/share/applications/clockenstein-extended.desktop` installiert und erscheint sofort unter **Büro → Kalender**.

### Deinstallation des Desktop-Starters
```bash
rm -f ~/.local/share/applications/clockenstein-extended.desktop
update-desktop-database ~/.local/share/applications/
```

---

## Weg 3: Natives GTK3-Paket (`.deb`) mit GTK3-Theme-Vorrang bauen

Um das originale Linux-Mint-Paket [`xapp-project/clockenstein`](https://github.com/xapp-project/clockenstein) aus dem Quellcode zu bauen und das GTK3-Theme-Vorrang-Modul einzubinden:

1. Öffnen Sie in der App den Bereich **Linux & Installation**.
2. Laden Sie beide Dateien in denselben Ordner (z. B. `~/Downloads`) herunter:
   - `install-clockenstein-gtk3.sh`
   - `clockenstein_gtk3_theme.py`
3. Starten Sie das Installationsskript im Terminal:
   ```bash
   cd ~/Downloads
   chmod +x install-clockenstein-gtk3.sh
   ./install-clockenstein-gtk3.sh
   ```
   Das Skript installiert die benötigten Debian-/Mint-Build-Pakete, klont `xapp-project/clockenstein`, installiert `clockenstein_gtk3_theme.py` nach `~/.local/share/clockenstein/extensions/`, baut das `.deb`-Paket via `dpkg-buildpackage` (bzw. Meson/Ninja als Fallback) und installiert es über `apt`.

### Deinstallation des nativen `.deb`-Pakets
```bash
sudo apt remove clockenstein
rm -rf ~/.local/share/clockenstein/extensions/clockenstein_gtk3_theme.py
```

---

## Bevorzugtes Farbschema (Dark/Light, GTK3 hat Vorrang)

- **Web-Oberfläche:** Standardmäßig auf **System / GTK3** eingestellt (`prefers-color-scheme`), reagiert live auf Änderungen des Systemthemes und lässt sich jederzeit oben rechts oder unter **Kalenderquellen / Linux & Installation** umschalten.
- **Native GTK3-Priorität (`clockenstein_gtk3_theme.py`):** Wertet die Theme-Quellen in genau dieser Reihenfolge aus:
  1. Umgebungsvariable `GTK_THEME` (z. B. `Mint-Y-Dark-Aqua:dark`)
  2. `~/.config/gtk-3.0/settings.ini` (`gtk-application-prefer-dark-theme` und `gtk-theme-name`)
  3. Aktive `Gtk.Settings` (`gtk-theme-name`)
  4. Fallback: `org.gnome.desktop.interface` (`color-scheme`)

Beispiel für explizite GTK3-Konfiguration in `~/.config/gtk-3.0/settings.ini`:

```ini
[Settings]
gtk-theme-name=Mint-Y-Dark
gtk-application-prefer-dark-theme=1
```

---

## Aktualisierung (Updates)

Bei neuen Releases aus Ihrem GitHub-Repository:

```bash
git pull origin main
npm install
npm run build
```

Die jeweils installierte Version wird in `VERSION`, `package.json` sowie unten links in der Seitenleiste angezeigt.
