#!/usr/bin/env bash
# ==============================================================================
# clockenstein-ng — Nativer Linux GTK3 Installer (Linux Mint / Debian / Ubuntu)
#
# Nutzung:
#   ./install.sh            -> Benutzer-Installation nach ~/.local (kein sudo)
#   sudo ./install.sh --system -> Systemweite Installation nach /usr/local
#   ./install.sh --deb      -> Baut und installiert das Debian-Paket (.deb)
# ==============================================================================
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE="${1:-user}"

check_python_gtk3() {
  if ! python3 -c "import gi; gi.require_version('Gtk', '3.0'); gi.require_version('PangoCairo', '1.0'); from gi.repository import Gtk, PangoCairo; import cairo" >/dev/null 2>&1; then
    echo "Fehlende Systempakete: python3-gi / python3-gi-cairo / gir1.2-gtk-3.0."
    echo "Bitte installieren Sie diese zuerst mit:"
    echo "  sudo apt update && sudo apt install -y python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-pango-1.0 libnotify-bin"
    exit 1
  fi
}

if [ "${MODE}" = "--deb" ]; then
  echo "==> Baue natives Debian-Paket (.deb) fuer clockenstein-ng..."
  sudo apt-get update
  sudo apt-get install -y debhelper dpkg-dev meson ninja-build python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-pango-1.0 libnotify-bin
  cd "${REPO_DIR}"
  dpkg-buildpackage -us -uc -b
  DEB_FILE="$(ls -t ../clockenstein-ng_*.deb | head -n 1)"
  echo "==> Installiere ${DEB_FILE}..."
  sudo apt-get install -y "${DEB_FILE}"
  systemctl --user daemon-reload || true
  systemctl --user enable --now clockenstein-ng-agent.service || true
  echo "Fertig! Starten Sie 'clockenstein-ng' ueber das Anwendungsmenue oder im Terminal."
  exit 0
fi

check_python_gtk3

if [ "${MODE}" = "--system" ]; then
  PREFIX="/usr/local"
  PY_SITE="$(python3 -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
  BIN_DIR="${PREFIX}/bin"
  APP_DIR="${PREFIX}/share/applications"
  UNIT_DIR="${PREFIX}/lib/systemd/user"
else
  PREFIX="${HOME}/.local"
  PY_SITE="$(python3 -m site --user-site)"
  BIN_DIR="${PREFIX}/bin"
  APP_DIR="${PREFIX}/share/applications"
  UNIT_DIR="${HOME}/.config/systemd/user"
fi

echo "==> Installiere clockenstein-ng nach ${PREFIX}..."
mkdir -p "${PY_SITE}/clockenstein_ng" "${BIN_DIR}" "${APP_DIR}" "${UNIT_DIR}"

cp "${REPO_DIR}"/clockenstein_ng/*.py "${PY_SITE}/clockenstein_ng/"
install -m 755 "${REPO_DIR}/bin/clockenstein-ng" "${BIN_DIR}/clockenstein-ng"
install -m 755 "${REPO_DIR}/bin/clockenstein-ng-agent" "${BIN_DIR}/clockenstein-ng-agent"
install -m 644 "${REPO_DIR}/data/clockenstein-ng.desktop" "${APP_DIR}/clockenstein-ng.desktop"
install -m 644 "${REPO_DIR}/data/clockenstein-ng-agent.service" "${UNIT_DIR}/clockenstein-ng-agent.service"

if [ "${MODE}" != "--system" ]; then
  sed -i "s|^Exec=clockenstein-ng|Exec=${BIN_DIR}/clockenstein-ng|" "${APP_DIR}/clockenstein-ng.desktop"
  sed -i "s|^ExecStart=.*|ExecStart=${BIN_DIR}/clockenstein-ng-agent|" "${UNIT_DIR}/clockenstein-ng-agent.service"
fi

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${APP_DIR}" || true
fi

if command -v systemctl >/dev/null 2>&1; then
  systemctl --user daemon-reload || true
  systemctl --user enable --now clockenstein-ng-agent.service || true
fi

echo ""
echo "Fertig! clockenstein-ng (GTK3) wurde erfolgreich installiert."
echo "Starten ueber das Startmenue ('Clockenstein NG') oder im Terminal: ${BIN_DIR}/clockenstein-ng"
