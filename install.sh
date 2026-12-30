#!/usr/bin/env bash
# ==============================================================================
# clockenstein-ng — Nativer Linux GTK3 Installer (Linux Mint / Debian / Ubuntu)
#
# Nutzung:
#   ./install.sh               -> Benutzer-Installation nach ~/.local (kein sudo)
#   sudo ./install.sh --system -> Systemweite Installation nach /usr/local
#   ./install.sh --deb         -> Baut und installiert das Debian-Paket (.deb)
# ==============================================================================
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE="${1:-user}"
APP_VER="$(cat "${REPO_DIR}/VERSION" 2>/dev/null || echo "unbekannt")"
PYTHON_BIN="$(command -v /usr/bin/python3 || command -v python3)"

# Ermittelt das Benutzer-Home auch bei Aufruf ueber sudo
TARGET_USER_HOME="${HOME}"
if [ -n "${SUDO_USER:-}" ] && [ "${SUDO_USER}" != "root" ]; then
  SUDO_HOME="$(getent passwd "${SUDO_USER}" | cut -d: -f6 || true)"
  if [ -n "${SUDO_HOME}" ]; then
    TARGET_USER_HOME="${SUDO_HOME}"
  fi
fi

check_python_gtk3() {
  if ! "${PYTHON_BIN}" -c "import gi; gi.require_version('Gtk', '3.0'); gi.require_version('PangoCairo', '1.0'); from gi.repository import Gtk, PangoCairo; import cairo" >/dev/null 2>&1; then
    echo "Fehlende Systempakete: python3-gi / python3-gi-cairo / gir1.2-gtk-3.0."
    echo "Bitte installieren Sie diese zuerst mit:"
    echo "  sudo apt update && sudo apt install -y python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-pango-1.0 libnotify-bin"
    exit 1
  fi
}

cleanup_user_shadow_install() {
  local uhome="$1"
  local found=0
  for d in "${uhome}"/.local/lib/python*/site-packages/clockenstein_ng; do
    if [ -d "${d}" ]; then
      rm -rf "${d}"
      found=1
    fi
  done
  for f in \
    "${uhome}/.local/bin/clockenstein-ng" \
    "${uhome}/.local/bin/clockenstein-ng-agent" \
    "${uhome}/.local/share/applications/clockenstein-ng.desktop" \
    "${uhome}/.config/systemd/user/clockenstein-ng-agent.service"; do
    if [ -e "${f}" ]; then
      rm -f "${f}"
      found=1
    fi
  done
  if [ "${found}" -eq 1 ]; then
    echo "==> Aeltere Benutzer-Installation unter ${uhome}/.local entfernt (verhindert Versions-Ueberlagerung)."
  fi
}

cleanup_usr_local_shadow_install() {
  local found=0
  for d in /usr/local/lib/python*/dist-packages/clockenstein_ng /usr/local/lib/python*/site-packages/clockenstein_ng; do
    if [ -d "${d}" ]; then
      sudo rm -rf "${d}"
      found=1
    fi
  done
  for f in \
    /usr/local/bin/clockenstein-ng \
    /usr/local/bin/clockenstein-ng-agent \
    /usr/local/share/applications/clockenstein-ng.desktop \
    /usr/local/lib/systemd/user/clockenstein-ng-agent.service; do
    if [ -e "${f}" ]; then
      sudo rm -f "${f}"
      found=1
    fi
  done
  if [ "${found}" -eq 1 ]; then
    echo "==> Aeltere /usr/local-Installation entfernt (verhindert Versions-Ueberlagerung)."
  fi
}

if [ "${MODE}" = "--deb" ]; then
  echo "==> Baue natives Debian-Paket (.deb) fuer clockenstein-ng v${APP_VER}..."
  sudo apt-get update
  sudo apt-get install -y debhelper dpkg-dev meson ninja-build python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-pango-1.0 libnotify-bin
  cd "${REPO_DIR}"
  dpkg-buildpackage -us -uc -b
  if [ -f "../clockenstein-ng_${APP_VER}-1_all.deb" ]; then
    DEB_FILE="../clockenstein-ng_${APP_VER}-1_all.deb"
  else
    DEB_FILE="$(ls -t ../clockenstein-ng_*.deb | head -n 1)"
  fi
  cleanup_user_shadow_install "${TARGET_USER_HOME}"
  cleanup_usr_local_shadow_install
  echo "==> Installiere ${DEB_FILE}..."
  sudo apt-get install -y --reinstall "${DEB_FILE}"
  if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload || true
    systemctl --user enable clockenstein-ng-agent.service || true
    systemctl --user restart clockenstein-ng-agent.service || true
  fi
  echo "==> Pruefe tatsächlich installierte Python-Version (ausserhalb des Repo-Ordners):"
  (cd /tmp && "${PYTHON_BIN}" -c "import clockenstein_ng; print('    Version:', clockenstein_ng.__version__, 'aus', clockenstein_ng.__file__)")
  echo "Fertig! Bitte eine eventuell laufende clockenstein-ng Instanz beenden und neu starten."
  exit 0
fi

check_python_gtk3

if [ "${MODE}" = "--system" ]; then
  PREFIX="/usr/local"
  PY_SITE="$("${PYTHON_BIN}" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
  BIN_DIR="${PREFIX}/bin"
  APP_DIR="${PREFIX}/share/applications"
  UNIT_DIR="${PREFIX}/lib/systemd/user"
  cleanup_user_shadow_install "${TARGET_USER_HOME}"
else
  if [ "$(id -u)" -eq 0 ] && [ -n "${SUDO_USER:-}" ]; then
    echo "Fehler: Fuer die Benutzer-Installation bitte OHNE sudo ausfuehren ('./install.sh'),"
    echo "        oder fuer eine System-Installation 'sudo ./install.sh --system' bzw. './install.sh --deb' nutzen."
    exit 1
  fi
  PREFIX="${HOME}/.local"
  PY_SITE="$("${PYTHON_BIN}" -m site --user-site)"
  BIN_DIR="${PREFIX}/bin"
  APP_DIR="${PREFIX}/share/applications"
  UNIT_DIR="${HOME}/.config/systemd/user"
fi

echo "==> Installiere clockenstein-ng v${APP_VER} nach ${PREFIX}..."
mkdir -p "${PY_SITE}/clockenstein_ng" "${BIN_DIR}" "${APP_DIR}" "${UNIT_DIR}"

rm -rf "${PY_SITE}/clockenstein_ng/__pycache__" "${PY_SITE}/clockenstein_ng/deck_kanban"
cp "${REPO_DIR}"/clockenstein_ng/*.py "${PY_SITE}/clockenstein_ng/"
cp -r "${REPO_DIR}/clockenstein_ng/deck_kanban" "${PY_SITE}/clockenstein_ng/deck_kanban"
find "${PY_SITE}/clockenstein_ng/deck_kanban" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
install -m 755 "${REPO_DIR}/bin/clockenstein-ng" "${BIN_DIR}/clockenstein-ng"
install -m 755 "${REPO_DIR}/bin/clockenstein-ng-agent" "${BIN_DIR}/clockenstein-ng-agent"
install -m 644 "${REPO_DIR}/data/clockenstein-ng.desktop" "${APP_DIR}/clockenstein-ng.desktop"
install -m 644 "${REPO_DIR}/data/clockenstein-ng-agent.service" "${UNIT_DIR}/clockenstein-ng-agent.service"

if [ "${MODE}" != "--system" ]; then
  sed -i "s|^Exec=clockenstein-ng|Exec=${BIN_DIR}/clockenstein-ng|" "${APP_DIR}/clockenstein-ng.desktop"
  sed -i "s|^ExecStart=.*|ExecStart=${BIN_DIR}/clockenstein-ng-agent|" "${UNIT_DIR}/clockenstein-ng-agent.service"
  if [ -x "/usr/bin/clockenstein-ng" ] || [ -x "/usr/local/bin/clockenstein-ng" ]; then
    echo "Hinweis: Es existiert zusaetzlich eine systemweite Installation (/usr/bin oder /usr/local/bin)."
    echo "         Falls ueber das Menue noch eine aeltere Version startet, nutzen Sie './install.sh --deb' oder 'sudo ./install.sh --system'."
  fi
fi

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${APP_DIR}" || true
fi

if command -v systemctl >/dev/null 2>&1; then
  systemctl --user daemon-reload || true
  systemctl --user enable clockenstein-ng-agent.service || true
  systemctl --user restart clockenstein-ng-agent.service || true
fi

echo "==> Pruefe tatsächlich installierte Python-Version (ausserhalb des Repo-Ordners):"
(cd /tmp && "${PYTHON_BIN}" -c "import clockenstein_ng; print('    Version:', clockenstein_ng.__version__, 'aus', clockenstein_ng.__file__)")
echo ""
echo "Fertig! clockenstein-ng v${APP_VER} (GTK3) wurde erfolgreich installiert."
echo "Bitte eine laufende Instanz vorher komplett schliessen und neu starten: ${BIN_DIR}/clockenstein-ng"
