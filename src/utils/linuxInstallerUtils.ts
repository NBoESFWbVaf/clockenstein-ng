import { ThemeMode } from '../types/clockenstein';
import { APP_VERSION } from '../version';

export interface InstallerArtifact {
  id: string;
  filename: string;
  title: string;
  description: string;
  language: 'bash' | 'python' | 'desktop';
  mimeType: string;
  content: string;
}

export function buildClockensteinGtk3ThemePy(themeMode: ThemeMode, preferGtk3: boolean): string {
  const modeStr = themeMode;
  const preferGtk3Py = preferGtk3 ? 'True' : 'False';
  return `#!/usr/bin/env python3
"""
Clockenstein GTK3 Theme Helper (v${APP_VERSION})
Priorisiert explizit das konfigurierte GTK3-Desktop-Theme (Dark/Light).
Kompatibel mit Linux Mint (Cinnamon), MATE, XFCE und xapp-project/clockenstein.
"""

import os
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gtk, Gio


DEFAULT_THEME_MODE = "${modeStr}"  # "system" | "light" | "dark"
GTK3_HAS_PRIORITY = ${preferGtk3Py}


def _read_gtk3_settings_ini() -> tuple[str | None, bool | None]:
    """Liest ~/.config/gtk-3.0/settings.ini fuer explizite GTK3-Vorgaben."""
    ini_path = os.path.expanduser("~/.config/gtk-3.0/settings.ini")
    if not os.path.isfile(ini_path):
        return None, None

    theme_name = None
    prefer_dark = None
    try:
        with open(ini_path, "r", encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or line.startswith("#") or line.startswith("["):
                    continue
                if "=" not in line:
                    continue
                key, val = [p.strip() for p in line.split("=", 1)]
                if key == "gtk-theme-name":
                    theme_name = val
                elif key == "gtk-application-prefer-dark-theme":
                    prefer_dark = val.lower() in ("1", "true", "yes")
    except OSError:
        pass
    return theme_name, prefer_dark


def _read_portal_color_scheme() -> str | None:
    """Liest org.gnome.desktop.interface color-scheme (Fallback hinter GTK3)."""
    try:
        schema_source = Gio.SettingsSchemaSource.get_default()
        if schema_source and schema_source.lookup("org.gnome.desktop.interface", True):
            gsettings = Gio.Settings.new("org.gnome.desktop.interface")
            if "color-scheme" in gsettings.list_keys():
                return gsettings.get_string("color-scheme")
    except Exception:
        pass
    return None


def apply_clockenstein_theme(mode: str = DEFAULT_THEME_MODE) -> dict:
    """
    Wendet das bevorzugte Dark/Light-Theme auf Gtk.Settings an.
    GTK3-Konfiguration (GTK_THEME / gtk-3.0/settings.ini / Gtk.Settings) hat Vorrang.
    """
    gtk_settings = Gtk.Settings.get_default()
    if gtk_settings is None:
        return {"applied": False, "reason": "Kein aktiver GTK3-Display-Kontext"}

    if mode == "dark":
        gtk_settings.set_property("gtk-application-prefer-dark-theme", True)
        return {"applied": True, "source": "override", "dark": True}

    if mode == "light":
        gtk_settings.set_property("gtk-application-prefer-dark-theme", False)
        return {"applied": True, "source": "override", "dark": False}

    # System / GTK3-Vorrang
    env_gtk_theme = os.environ.get("GTK_THEME", "")
    ini_theme, ini_prefer_dark = _read_gtk3_settings_ini()
    current_gtk_theme = gtk_settings.get_property("gtk-theme-name") or ""

    if GTK3_HAS_PRIORITY:
        # 1. Umgebungsvariable GTK_THEME (z. B. Mint-Y-Dark-Aqua:dark)
        if env_gtk_theme:
            is_dark = "dark" in env_gtk_theme.lower()
            gtk_settings.set_property("gtk-application-prefer-dark-theme", is_dark)
            return {"applied": True, "source": "GTK_THEME", "theme": env_gtk_theme, "dark": is_dark}

        # 2. Explizite gtk-3.0/settings.ini Vorgabe
        if ini_prefer_dark is not None:
            gtk_settings.set_property("gtk-application-prefer-dark-theme", ini_prefer_dark)
            return {"applied": True, "source": "gtk-3.0/settings.ini", "theme": ini_theme or current_gtk_theme, "dark": ini_prefer_dark}

        # 3. Aktiver GTK3-Theme-Name (z. B. Mint-Y-Dark vs. Mint-Y)
        active_name = ini_theme or current_gtk_theme
        if active_name:
            is_dark = "dark" in active_name.lower()
            gtk_settings.set_property("gtk-application-prefer-dark-theme", is_dark)
            return {"applied": True, "source": "Gtk.Settings(gtk-theme-name)", "theme": active_name, "dark": is_dark}

    # 4. Fallback: XDG / GNOME color-scheme Portal
    portal_scheme = _read_portal_color_scheme()
    is_dark = portal_scheme == "prefer-dark"
    gtk_settings.set_property("gtk-application-prefer-dark-theme", is_dark)
    return {"applied": True, "source": "org.gnome.desktop.interface", "dark": is_dark}


if __name__ == "__main__":
    result = apply_clockenstein_theme()
    print(f"Clockenstein GTK3-Theme aktiv: {result}")
`;
}

export function buildGtk3InstallScript(themeMode: ThemeMode, preferGtk3: boolean): string {
  return `#!/usr/bin/env bash
# ==============================================================================
# Clockenstein (xapp-project/clockenstein) — Linux Mint / Debian GTK3 Installer (v${APP_VERSION})
# Baut Clockenstein direkt aus dem offiziellen GitHub-Repository, integriert den
# GTK3-Theme-Vorrang (Dark/Light) und installiert das fertige .deb-Paket.
# ==============================================================================
set -euo pipefail

REPO_URL="https://github.com/xapp-project/clockenstein.git"
BUILD_DIR="\${HOME}/.cache/clockenstein-build"
SCRIPT_DIR="$(cd "$(dirname "\${BASH_SOURCE[0]}")" && pwd)"

echo "==> [1/5] Pruefe und installiere Build-Abhaengigkeiten (Debian / Linux Mint)..."
sudo apt-get update
sudo apt-get install -y \\
  git \\
  build-essential \\
  debhelper \\
  dpkg-dev \\
  meson \\
  ninja-build \\
  python3 \\
  python3-gi \\
  gir1.2-gtk-3.0 \\
  gir1.2-xapp-1.0 \\
  libgtk-3-dev \\
  gettext

echo "==> [2/5] Klone bzw. aktualisiere xapp-project/clockenstein..."
mkdir -p "\${BUILD_DIR}"
if [ -d "\${BUILD_DIR}/clockenstein/.git" ]; then
  git -C "\${BUILD_DIR}/clockenstein" fetch --all
  git -C "\${BUILD_DIR}/clockenstein" pull --ff-only
else
  git clone "\${REPO_URL}" "\${BUILD_DIR}/clockenstein"
fi

echo "==> [3/5] Installiere GTK3-Theme-Vorrang-Modul (Modus: ${themeMode}, GTK3-Vorrang: ${preferGtk3 ? 'ja' : 'nein'})..."
LOCAL_EXT_DIR="\${HOME}/.local/share/clockenstein/extensions"
mkdir -p "\${LOCAL_EXT_DIR}"
if [ -f "\${SCRIPT_DIR}/clockenstein_gtk3_theme.py" ]; then
  cp "\${SCRIPT_DIR}/clockenstein_gtk3_theme.py" "\${LOCAL_EXT_DIR}/clockenstein_gtk3_theme.py"
  chmod +x "\${LOCAL_EXT_DIR}/clockenstein_gtk3_theme.py"
  python3 "\${LOCAL_EXT_DIR}/clockenstein_gtk3_theme.py" || true
fi

echo "==> [4/5] Baue Debian-Paket (.deb) aus dem Quellcode..."
cd "\${BUILD_DIR}/clockenstein"
if [ -f "debian/control" ]; then
  sudo apt-get build-dep -y . || true
  dpkg-buildpackage -us -uc -b
  DEB_FILE="$(ls -t ../clockenstein_*.deb | head -n 1)"
  echo "==> [5/5] Installiere gebautes Paket: \${DEB_FILE}"
  sudo apt-get install -y "\${DEB_FILE}"
elif [ -f "meson.build" ]; then
  meson setup build --prefix=/usr/local --wipe || meson setup build --prefix=/usr/local
  ninja -C build
  echo "==> [5/5] Installiere via Ninja nach /usr/local..."
  sudo ninja -C build install
else
  echo "Hinweis: Weder debian/control noch meson.build gefunden. Bitte README in \${BUILD_DIR}/clockenstein pruefen."
  exit 1
fi

echo ""
echo "Fertig! Clockenstein wurde installiert und verwendet bevorzugt Ihr GTK3-Theme."
`;
}

export function buildDesktopEntry(appUrl: string): string {
  const cleanUrl = appUrl.replace(/\s+/g, '');
  return `[Desktop Entry]
Version=1.0
Type=Application
Name=Clockenstein (Erweitert)
GenericName=Kalender, Aufgaben & Wecker
Comment=Erweiterter Clockenstein Kalender mit Serienterminen, Aufgaben-Zeitblockung, Wecker, Weltzeit und ICS-Sync
Exec=sh -c 'if command -v chromium >/dev/null 2>&1; then exec chromium --app="${cleanUrl}"; elif command -v google-chrome >/dev/null 2>&1; then exec google-chrome --app="${cleanUrl}"; elif command -v brave-browser >/dev/null 2>&1; then exec brave-browser --app="${cleanUrl}"; else exec xdg-open "${cleanUrl}"; fi'
Icon=x-office-calendar
Terminal=false
Categories=Office;Calendar;GTK;
StartupNotify=true
StartupWMClass=clockenstein-extended
`;
}

export function buildDesktopLauncherInstaller(appUrl: string): string {
  const desktopContent = buildDesktopEntry(appUrl);
  return `#!/usr/bin/env bash
# ==============================================================================
# Clockenstein (Erweitert v${APP_VERSION}) — Linux Desktop-Starter Installer (.desktop)
# Registriert die erweiterte Clockenstein-App direkt im Linux-Startmenue
# (Cinnamon / MATE / XFCE / GNOME) als eigenstaendiges App-Fenster.
# ==============================================================================
set -euo pipefail

APP_DIR="\${HOME}/.local/share/applications"
DESKTOP_FILE="\${APP_DIR}/clockenstein-extended.desktop"

mkdir -p "\${APP_DIR}"

cat > "\${DESKTOP_FILE}" <<'EOF'
${desktopContent.trim()}
EOF

chmod +x "\${DESKTOP_FILE}"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "\${APP_DIR}" || true
fi

echo "Installiert: \${DESKTOP_FILE}"
echo "Sie finden 'Clockenstein (Erweitert)' ab sofort in Ihrem Anwendungsmenue unter Buero / Kalender."
`;
}

export function getAllInstallerArtifacts(
  appUrl: string,
  themeMode: ThemeMode,
  preferGtk3: boolean
): InstallerArtifact[] {
  return [
    {
      id: 'gtk3_install_sh',
      filename: 'install-clockenstein-gtk3.sh',
      title: 'GTK3-Quellcode & .deb Installer (Linux Mint / Debian)',
      description:
        'Klont xapp-project/clockenstein, bindet das GTK3-Theme-Vorrang-Modul ein, baut ein natives .deb-Paket und installiert es sauber ueber apt.',
      language: 'bash',
      mimeType: 'text/x-shellscript;charset=utf-8',
      content: buildGtk3InstallScript(themeMode, preferGtk3),
    },
    {
      id: 'gtk3_theme_py',
      filename: 'clockenstein_gtk3_theme.py',
      title: 'GTK3-Theme-Vorrang Modul (Python 3 / PyGObject)',
      description:
        'Liest GTK_THEME, ~/.config/gtk-3.0/settings.ini und Gtk.Settings mit Vorrang vor Portal-Defaults fuer konsistenten Dark-/Light-Mode.',
      language: 'python',
      mimeType: 'text/x-python;charset=utf-8',
      content: buildClockensteinGtk3ThemePy(themeMode, preferGtk3),
    },
    {
      id: 'desktop_launcher_sh',
      filename: 'install-clockenstein-desktop.sh',
      title: 'Desktop-App Starter Installer (fuer diese Web-Erweiterung)',
      description:
        'Installiert diese erweiterte Clockenstein-Oberflaeche mit einem Befehl als eigenstaendiges App-Fenster ins Linux-Startmenue.',
      language: 'bash',
      mimeType: 'text/x-shellscript;charset=utf-8',
      content: buildDesktopLauncherInstaller(appUrl),
    },
    {
      id: 'desktop_entry',
      filename: 'clockenstein-extended.desktop',
      title: 'Freedesktop .desktop Starter-Datei',
      description:
        'Standardkonforme XDG-Starterdatei zum manuellen Ablegen in ~/.local/share/applications/ (Kategorie Office;Calendar;GTK).',
      language: 'desktop',
      mimeType: 'application/x-desktop;charset=utf-8',
      content: buildDesktopEntry(appUrl),
    },
  ];
}
