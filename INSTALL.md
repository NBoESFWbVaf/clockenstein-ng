# Installationsanleitung — clockenstein-ng

**clockenstein-ng** ist eine native Linux-GTK3-Systemanwendung (Python 3 / PyGObject / GTK 3) mit eigenem Hintergrund-Daemon (`clockenstein-ng-agent`) für Linux Mint, Debian und Ubuntu.

---

## 1. Systemvoraussetzungen (Linux Mint / Debian / Ubuntu)

```bash
sudo apt update
sudo apt install -y python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-pango-1.0 libnotify-bin
```

Für den Bau eines nativen `.deb`-Pakets zusätzlich:

```bash
sudo apt install -y debhelper dpkg-dev meson ninja-build
```

---

## 2. Installation der nativen GTK3-Systemanwendung

Repository klonen und in das Verzeichnis wechseln:

```bash
git clone <IHRE-GITHUB-REPO-URL>/clockenstein-ng.git
cd clockenstein-ng
chmod +x install.sh
```

### Variante A: Benutzer-Installation (empfohlen, ohne `sudo`)
Installiert Programm, `.desktop`-Starter und `systemd --user`-Daemon nach `~/.local`:

```bash
./install.sh
```

Starten über das Anwendungsmenü (**Büro → Clockenstein NG**) oder im Terminal:

```bash
~/.local/bin/clockenstein-ng
```

### Variante B: Systemweite Installation nach `/usr/local`

```bash
sudo ./install.sh --system
clockenstein-ng
```

### Variante C: Natives Debian-Paket (`.deb`) bauen & über `apt` installieren

```bash
./install.sh --deb
```

Alternativ direkt über `dpkg-buildpackage`:

```bash
dpkg-buildpackage -us -uc -b
sudo apt install ../clockenstein-ng_*.deb
```

### Direkt ohne Installation aus dem Repo testen

```bash
python3 -m clockenstein_ng
```

---

## 3. Hintergrund-Daemon (`clockenstein-ng-agent`)

Der Installer aktiviert automatisch den Benutzer-Dienst für Termin-Erinnerungen und Wecker. Status prüfen:

```bash
systemctl --user status clockenstein-ng-agent.service
```

---

## 4. GTK3-Theme-Vorrang (Dark / Light Mode)

`clockenstein-ng` priorisiert standardmäßig das konfigurierte GTK3-Theme in folgender Reihenfolge:

1. Umgebungsvariable `GTK_THEME` (z. B. `GTK_THEME=Mint-Y-Dark clockenstein-ng`)
2. `~/.config/gtk-3.0/settings.ini` (`gtk-application-prefer-dark-theme` und `gtk-theme-name`)
3. Aktive `Gtk.Settings` (`gtk-theme-name`)
4. Fallback: `org.gnome.desktop.interface` (`color-scheme`)

Beispiel `~/.config/gtk-3.0/settings.ini`:

```ini
[Settings]
gtk-theme-name=Mint-Y-Dark
gtk-application-prefer-dark-theme=1
```

In der Kopfzeile der Anwendung kann jederzeit zwischen **GTK3 / System**, **Hell** und **Dunkel** umgeschaltet werden.

---

## 5. Deinstallation

- **Benutzer-Installation:**
  ```bash
  systemctl --user disable --now clockenstein-ng-agent.service || true
  rm -f ~/.local/bin/clockenstein-ng ~/.local/bin/clockenstein-ng-agent
  rm -f ~/.local/share/applications/clockenstein-ng.desktop
  rm -f ~/.config/systemd/user/clockenstein-ng-agent.service
  rm -rf "$(python3 -m site --user-site)/clockenstein_ng"
  ```
- **Debian-Paket (`.deb`):**
  ```bash
  sudo apt remove clockenstein-ng
  ```

---

## 6. Optionale Web-Vorschau (Entwicklung)

Die ergänzende Web-Vorschau im Ordner `src/` (für Browser-Tests) lässt sich bei Bedarf mit Node.js >= 20 starten:

```bash
npm install
npm run dev
```
