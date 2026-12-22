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
clockenstein-ng GTK3 Theme Helper (v${APP_VERSION})
Priorisiert explizit das konfigurierte GTK3-Desktop-Theme (Dark/Light).
Identisch mit clockenstein_ng/theme.py im GitHub-Repository.
"""

import os
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gtk, Gio


DEFAULT_THEME_MODE = "${modeStr}"  # "system" | "light" | "dark"
GTK3_HAS_PRIORITY = ${preferGtk3Py}


def _read_gtk3_settings_ini():
    ini_path = os.path.expanduser("~/.config/gtk-3.0/settings.ini")
    if not os.path.isfile(ini_path):
        return None, None

    theme_name = None
    prefer_dark = None
    try:
        with open(ini_path, "r", encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or line.startswith("#") or line.startswith("[") or "=" not in line:
                    continue
                key, val = [p.strip() for p in line.split("=", 1)]
                if key == "gtk-theme-name":
                    theme_name = val
                elif key == "gtk-application-prefer-dark-theme":
                    prefer_dark = val.lower() in ("1", "true", "yes")
    except OSError:
        pass
    return theme_name, prefer_dark


def apply_preferred_gtk3_theme(mode: str = DEFAULT_THEME_MODE) -> dict:
    gtk_settings = Gtk.Settings.get_default()
    if gtk_settings is None:
        return {"applied": False, "reason": "Kein aktiver GTK3-Display-Kontext"}

    if mode == "dark":
        gtk_settings.set_property("gtk-application-prefer-dark-theme", True)
        return {"applied": True, "source": "override", "dark": True}
    if mode == "light":
        gtk_settings.set_property("gtk-application-prefer-dark-theme", False)
        return {"applied": True, "source": "override", "dark": False}

    env_gtk_theme = os.environ.get("GTK_THEME", "")
    ini_theme, ini_prefer_dark = _read_gtk3_settings_ini()
    current_gtk_theme = gtk_settings.get_property("gtk-theme-name") or ""

    if GTK3_HAS_PRIORITY:
        if env_gtk_theme:
            is_dark = "dark" in env_gtk_theme.lower()
            gtk_settings.set_property("gtk-application-prefer-dark-theme", is_dark)
            return {"applied": True, "source": "GTK_THEME", "theme": env_gtk_theme, "dark": is_dark}
        if ini_prefer_dark is not None:
            gtk_settings.set_property("gtk-application-prefer-dark-theme", ini_prefer_dark)
            return {"applied": True, "source": "gtk-3.0/settings.ini", "dark": ini_prefer_dark}
        active_name = ini_theme or current_gtk_theme
        if active_name:
            is_dark = "dark" in active_name.lower()
            gtk_settings.set_property("gtk-application-prefer-dark-theme", is_dark)
            return {"applied": True, "source": "Gtk.Settings", "theme": active_name, "dark": is_dark}

    return {"applied": True, "source": "default", "dark": False}


if __name__ == "__main__":
    print(f"clockenstein-ng GTK3-Theme: {apply_preferred_gtk3_theme()}")
`;
}

export function buildGtk3InstallScript(themeMode: ThemeMode, preferGtk3: boolean): string {
  return `#!/usr/bin/env bash
# ==============================================================================
# clockenstein-ng (v${APP_VERSION}) — Nativer Linux GTK3 Installer
# Ausfuehren im geklonten clockenstein-ng Repository:
#   ./install.sh            -> Benutzer-Installation (~/.local)
#   sudo ./install.sh --system -> Systemweit (/usr/local)
#   ./install.sh --deb      -> Natives Debian-Paket (.deb) bauen & installieren
# Konfiguriertes Standard-Theme: ${themeMode} (GTK3-Vorrang: ${preferGtk3 ? 'ja' : 'nein'})
# ==============================================================================
set -euo pipefail

if [ ! -f "./install.sh" ] || [ ! -d "./clockenstein_ng" ]; then
  echo "Bitte fuehren Sie dieses Skript direkt im geklonten clockenstein-ng Repository aus."
  exit 1
fi

chmod +x ./install.sh
./install.sh "\${1:-user}"
`;
}

export function buildDesktopEntry(_appUrl: string): string {
  return `[Desktop Entry]
Version=1.0
Type=Application
Name=Clockenstein NG
GenericName=Kalender, Aufgaben & Wecker
Comment=Native GTK3 Kalender-, Aufgaben-, Wecker- und Zeitplaner-Anwendung mit GTK3-Theme-Vorrang
Exec=clockenstein-ng
Icon=x-office-calendar
Terminal=false
Categories=Office;Calendar;GTK;
Keywords=Kalender;Termine;Wecker;Aufgaben;ICS;GTK3;
StartupNotify=true
StartupWMClass=clockenstein-ng
`;
}

export function buildSystemdService(): string {
  return `[Unit]
Description=Clockenstein NG Benachrichtigungs- und Wecker-Agent
After=graphical-session.target

[Service]
Type=simple
ExecStart=/usr/bin/env clockenstein-ng-agent
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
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
      filename: 'install-clockenstein-ng.sh',
      title: 'Nativer Linux GTK3 Installer (Wrapper für ./install.sh)',
      description:
        'Startet die native Benutzer-, System- oder .deb-Installation direkt aus Ihrem geklonten clockenstein-ng Repository.',
      language: 'bash',
      mimeType: 'text/x-shellscript;charset=utf-8',
      content: buildGtk3InstallScript(themeMode, preferGtk3),
    },
    {
      id: 'gtk3_theme_py',
      filename: 'clockenstein_ng_theme.py',
      title: 'GTK3-Theme-Vorrang Modul (Python 3 / PyGObject)',
      description:
        'Priorisiert GTK_THEME, ~/.config/gtk-3.0/settings.ini und Gtk.Settings vor Desktop-Portalen (auch unter clockenstein_ng/theme.py im Repo).',
      language: 'python',
      mimeType: 'text/x-python;charset=utf-8',
      content: buildClockensteinGtk3ThemePy(themeMode, preferGtk3),
    },
    {
      id: 'desktop_entry',
      filename: 'clockenstein-ng.desktop',
      title: 'Freedesktop .desktop Starter (Native GTK3 App)',
      description:
        'XDG-Starterdatei für das Linux-Startmenü (auch unter data/clockenstein-ng.desktop im Repo).',
      language: 'desktop',
      mimeType: 'application/x-desktop;charset=utf-8',
      content: buildDesktopEntry(appUrl),
    },
    {
      id: 'systemd_unit',
      filename: 'clockenstein-ng-agent.service',
      title: 'systemd User-Dienst (Benachrichtigungs-Agent)',
      description:
        'Hintergrunddienst für Termin-Erinnerungen und Wecker (auch unter data/clockenstein-ng-agent.service im Repo).',
      language: 'desktop',
      mimeType: 'text/plain;charset=utf-8',
      content: buildSystemdService(),
    },
  ];
}
