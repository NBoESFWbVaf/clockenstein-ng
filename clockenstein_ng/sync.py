"""Echte CalDAV/Nextcloud-Zwei-Wege-Synchronisation, GNOME Online Accounts (GOA)
und Linux-Mint-27-Clockenstein-Schnittstelle (nur Systemmittel, ohne neue Pakete).
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import sqlite3
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .ics import export_single_event_ics, export_single_task_ics, import_ics_components

DAV_NS = "DAV:"
CALDAV_NS = "urn:ietf:params:xml:ns:caldav"
CS_NS = "http://calendarserver.org/ns/"
APPLE_NS = "http://apple.com/ns/ical/"

MAX_HTTP_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MB Schutzgrenze
DEFAULT_TIMEOUT_SECONDS = 20

# Sitzungs-Fallback fuer Passwoerter, falls kein System-Schluesselbund verfuegbar ist.
_SESSION_PASSWORDS: dict[str, str] = {}
_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


class SyncError(Exception):
    """Basisfehler fuer Kalender-Synchronisation."""

    def __init__(self, message: str, *, is_auth_error: bool = False, is_network_error: bool = False) -> None:
        super().__init__(message)
        self.is_auth_error = is_auth_error
        self.is_network_error = is_network_error


# ----------------------------------------------------------------------
# URL- & FARB-VALIDIERUNG
# ----------------------------------------------------------------------
def validate_remote_url(raw_url: str, *, allow_empty: bool = False) -> str:
    """Prueft Server-/Feed-URLs auf zulaessige Schemata (https, http, webcal)."""
    cleaned = raw_url.strip()
    if not cleaned:
        if allow_empty:
            return ""
        raise SyncError("Bitte eine gültige Server- oder Kalender-URL angeben.")
    parsed = urllib.parse.urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in ("https", "http", "webcal") or not parsed.netloc:
        raise SyncError("Ungültige URL: Nur https://, http:// oder webcal:// sind zulässig.")
    return cleaned


def _http_url(raw_url: str) -> str:
    cleaned = validate_remote_url(raw_url)
    if cleaned.lower().startswith("webcal://"):
        return "https://" + cleaned[len("webcal://") :]
    return cleaned


def normalize_hex_color(raw_color: str | None, fallback: str = "#1E8E5A") -> str:
    if not raw_color:
        return fallback
    val = raw_color.strip()
    if len(val) == 9 and val.startswith("#"):
        val = val[:7]
    if _HEX_COLOR_RE.match(val):
        return val.upper()
    return fallback


# ----------------------------------------------------------------------
# SYSTEM-SCHLUESSELBUND (libsecret / secret-tool / Sitzungsspeicher)
# ----------------------------------------------------------------------
def _try_load_libsecret() -> Any | None:
    try:
        import gi

        gi.require_version("Secret", "1")
        from gi.repository import Secret  # type: ignore

        return Secret
    except Exception:
        return None


def _build_libsecret_schema(secret_mod: Any) -> Any:
    return secret_mod.Schema.new(
        "org.clockenstein.ng.CalDavCredentials",
        secret_mod.SchemaFlags.NONE,
        {"source_id": secret_mod.SchemaAttributeType.STRING},
    )


def get_secret_backend_label() -> str:
    if _try_load_libsecret() is not None:
        return "Linux-Schlüsselbund (libsecret)"
    if shutil.which("secret-tool"):
        return "Linux-Schlüsselbund (secret-tool)"
    return "Nur Sitzungsspeicher (kein Schlüsselbund aktiv)"


def store_source_password(source_id: str, password: str, label: str = "") -> str:
    """Speichert ein CalDAV-App-Passwort sicher im System-Schluesselbund (niemals in store.json)."""
    if not source_id:
        return "memory"
    _SESSION_PASSWORDS[source_id] = password
    if not password:
        delete_source_password(source_id)
        return "memory"

    secret_mod = _try_load_libsecret()
    if secret_mod is not None:
        try:
            schema = _build_libsecret_schema(secret_mod)
            display_label = f"clockenstein-ng CalDAV ({label or source_id})"
            secret_mod.password_store_sync(
                schema,
                {"source_id": source_id},
                secret_mod.COLLECTION_DEFAULT,
                display_label,
                password,
                None,
            )
            return "keyring"
        except Exception:
            pass

    if shutil.which("secret-tool"):
        try:
            display_label = f"clockenstein-ng CalDAV ({label or source_id})"
            res = subprocess.run(
                [
                    "secret-tool",
                    "store",
                    f"--label={display_label}",
                    "application",
                    "clockenstein-ng",
                    "source_id",
                    source_id,
                ],
                input=password,
                text=True,
                capture_output=True,
                timeout=8,
                check=False,
            )
            if res.returncode == 0:
                return "keyring"
        except Exception:
            pass

    return "memory"


def load_source_password(source_id: str) -> str:
    """Laedt das gespeicherte CalDAV-App-Passwort aus dem System-Schluesselbund oder Sitzungsspeicher."""
    if not source_id:
        return ""
    if source_id in _SESSION_PASSWORDS:
        return _SESSION_PASSWORDS[source_id]

    secret_mod = _try_load_libsecret()
    if secret_mod is not None:
        try:
            schema = _build_libsecret_schema(secret_mod)
            secret_val = secret_mod.password_lookup_sync(schema, {"source_id": source_id}, None)
            if secret_val:
                _SESSION_PASSWORDS[source_id] = str(secret_val)
                return str(secret_val)
        except Exception:
            pass

    if shutil.which("secret-tool"):
        try:
            res = subprocess.run(
                [
                    "secret-tool",
                    "lookup",
                    "application",
                    "clockenstein-ng",
                    "source_id",
                    source_id,
                ],
                text=True,
                capture_output=True,
                timeout=8,
                check=False,
            )
            if res.returncode == 0 and res.stdout:
                secret_val = res.stdout.rstrip("\r\n")
                _SESSION_PASSWORDS[source_id] = secret_val
                return secret_val
        except Exception:
            pass

    return ""


def delete_source_password(source_id: str) -> None:
    """Entfernt gespeicherte Zugangsdaten einer Kalenderquelle aus Schluesselbund & Speicher."""
    _SESSION_PASSWORDS.pop(source_id, None)
    if not source_id:
        return

    secret_mod = _try_load_libsecret()
    if secret_mod is not None:
        try:
            schema = _build_libsecret_schema(secret_mod)
            secret_mod.password_clear_sync(schema, {"source_id": source_id}, None)
        except Exception:
            pass

    if shutil.which("secret-tool"):
        try:
            subprocess.run(
                [
                    "secret-tool",
                    "clear",
                    "application",
                    "clockenstein-ng",
                    "source_id",
                    source_id,
                ],
                capture_output=True,
                timeout=8,
                check=False,
            )
        except Exception:
            pass


# ----------------------------------------------------------------------
# D-BUS HELFER (PyGObject Gio — bereits Teil der GTK3-Basis)
# ----------------------------------------------------------------------
def _get_session_bus() -> Any | None:
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio  # type: ignore

        return Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except Exception:
        return None


# ----------------------------------------------------------------------
# SYSTEM-SCHNITTSTELLE 1: GNOME ONLINE ACCOUNTS (Linux Mint 22.x & aelter)
# ----------------------------------------------------------------------
def discover_goa_accounts() -> list[dict[str, Any]]:
    """Liest konfigurierte Nextcloud/ownCloud/CalDAV-Konten aus org.gnome.OnlineAccounts."""
    bus = _get_session_bus()
    if bus is None:
        return []

    try:
        from gi.repository import Gio  # type: ignore

        res = bus.call_sync(
            "org.gnome.OnlineAccounts",
            "/org/gnome/OnlineAccounts",
            "org.freedesktop.DBus.ObjectManager",
            "GetManagedObjects",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            3000,
            None,
        )
        managed = res.unpack()[0]
    except Exception:
        return []

    accounts: list[dict[str, Any]] = []
    for object_path, interfaces in managed.items():
        account_props = interfaces.get("org.gnome.OnlineAccounts.Account")
        if not account_props:
            continue
        provider_type = str(account_props.get("ProviderType", "")).lower()
        calendar_props = interfaces.get("org.gnome.OnlineAccounts.Calendar")
        if not calendar_props:
            continue
        if bool(account_props.get("CalendarDisabled", False)):
            continue

        caldav_uri = str(calendar_props.get("Uri") or calendar_props.get("CalDAVUri") or "").strip()
        if not caldav_uri and provider_type not in ("owncloud", "nextcloud", "webdav", "caldav"):
            continue

        has_password = "org.gnome.OnlineAccounts.PasswordBased" in interfaces
        username = str(account_props.get("Identity") or account_props.get("PresentationIdentity") or "").strip()
        presentation = str(account_props.get("PresentationIdentity") or username or provider_type).strip()
        provider_name = str(account_props.get("ProviderName") or provider_type).strip()

        accounts.append(
            {
                "backend": "goa",
                "goa_object_path": str(object_path),
                "goa_account_id": str(account_props.get("Id") or object_path),
                "provider_type": provider_type,
                "provider_name": provider_name,
                "presentation_identity": presentation,
                "username": username,
                "caldav_uri": caldav_uri,
                "has_password_based": has_password,
            }
        )
    return accounts


def get_goa_password(goa_object_path: str) -> str:
    """Ruft das Passwort/App-Token fuer ein GOA-Konto sicher ueber D-Bus ab."""
    if not goa_object_path:
        return ""
    bus = _get_session_bus()
    if bus is None:
        return ""
    try:
        from gi.repository import Gio, GLib  # type: ignore

        res = bus.call_sync(
            "org.gnome.OnlineAccounts",
            goa_object_path,
            "org.gnome.OnlineAccounts.PasswordBased",
            "GetPassword",
            GLib.Variant("(s)", ("password",)),
            None,
            Gio.DBusCallFlags.NONE,
            5000,
            None,
        )
        unpacked = res.unpack()
        return str(unpacked[0]) if unpacked else ""
    except Exception:
        return ""


# ----------------------------------------------------------------------
# SYSTEM-SCHNITTSTELLE 2: LINUX MINT 27 CLOCKENSTEIN (xapp-project/clockenstein)
# ----------------------------------------------------------------------
def _get_mint_clockenstein_data_dir() -> Path:
    xdg_data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(xdg_data) / "clockenstein"


def _introspect_dbus_methods(bus: Any, bus_name: str, object_path: str) -> dict[str, list[str]]:
    """Liest verfuegbare D-Bus-Interfaces und -Methoden per Introspektion dynamisch aus."""
    discovered: dict[str, list[str]] = {}
    try:
        from gi.repository import Gio  # type: ignore

        res = bus.call_sync(
            bus_name,
            object_path,
            "org.freedesktop.DBus.Introspectable",
            "Introspect",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            2000,
            None,
        )
        xml_str = res.unpack()[0]
        root = ET.fromstring(xml_str)
        for iface in root.findall("interface"):
            iface_name = iface.attrib.get("name", "")
            if not iface_name or iface_name.startswith("org.freedesktop.DBus"):
                continue
            methods = [m.attrib.get("name", "") for m in iface.findall("method") if m.attrib.get("name")]
            if methods:
                discovered[iface_name] = methods
    except Exception:
        pass
    return discovered


def detect_mint_clockenstein_service() -> dict[str, Any]:
    """Erkennt einen aktiven Linux-Mint-27-Clockenstein-Dienst (D-Bus & lokaler Speicher)."""
    bus_names: list[str] = []
    discovered_interfaces: dict[str, dict[str, list[str]]] = {}

    bus = _get_session_bus()
    if bus is not None:
        try:
            from gi.repository import Gio  # type: ignore

            res = bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "ListNames",
                None,
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            all_names = res.unpack()[0]
            for name in all_names:
                low = str(name).lower()
                if "clockenstein" in low and not low.startswith("org.clockenstein.ng"):
                    bus_names.append(str(name))
        except Exception:
            pass

        for bname in bus_names:
            candidate_paths = [
                "/" + bname.replace(".", "/"),
                "/org/x/clockenstein/Daemon",
                "/org/x/clockenstein/Calendar",
                "/org/x/clockenstein",
            ]
            for path in candidate_paths:
                methods = _introspect_dbus_methods(bus, bname, path)
                if methods:
                    discovered_interfaces[f"{bname}:{path}"] = methods
                    break

    data_dir = _get_mint_clockenstein_data_dir()
    db_candidates = [
        data_dir / "calendars.db",
        data_dir / "calendar.db",
        data_dir / "clockenstein.db",
    ]
    db_path = next((str(p) for p in db_candidates if p.is_file()), None)

    return {
        "available": bool(bus_names or db_path),
        "bus_names": bus_names,
        "db_path": db_path,
        "data_dir_exists": data_dir.is_dir(),
        "discovered_interfaces": discovered_interfaces,
    }


def notify_mint_clockenstein_refresh() -> bool:
    """Triggert dynamisch einen Refresh/Sync beim Mint-27-Clockenstein-Daemon ueber D-Bus."""
    info = detect_mint_clockenstein_service()
    bus = _get_session_bus()
    if bus is None or not info["discovered_interfaces"]:
        return False

    try:
        from gi.repository import Gio  # type: ignore

        refresh_names = {"Refresh", "RefreshAll", "QueueRefresh", "Sync", "SyncAll", "Reload"}
        for target, iface_map in info["discovered_interfaces"].items():
            bus_name, object_path = target.split(":", 1)
            for iface_name, methods in iface_map.items():
                for method in methods:
                    if method in refresh_names:
                        try:
                            bus.call_sync(
                                bus_name,
                                object_path,
                                iface_name,
                                method,
                                None,
                                None,
                                Gio.DBusCallFlags.NONE,
                                2000,
                                None,
                            )
                            return True
                        except Exception:
                            continue
    except Exception:
        pass
    return False


def _open_sqlite_readonly(db_path: str) -> sqlite3.Connection:
    uri = f"file:{urllib.parse.quote(db_path)}?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=3.0)


def _pick_column(columns: list[str], candidates: tuple[str, ...]) -> str | None:
    lower_map = {c.lower(): c for c in columns}
    for cand in candidates:
        if cand in lower_map:
            return lower_map[cand]
    return None


def discover_mint_clockenstein_calendars() -> list[dict[str, Any]]:
    """Liest Kalender-Eintraege dynamisch und schreibgeschuetzt aus dem Mint-27-Clockenstein-Speicher."""
    info = detect_mint_clockenstein_service()
    db_path = info.get("db_path")
    if not db_path:
        return []

    calendars: list[dict[str, Any]] = []
    conn: sqlite3.Connection | None = None
    try:
        conn = _open_sqlite_readonly(db_path)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        tables = [
            row[0]
            for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            if row and row[0]
        ]

        cal_tables = [t for t in tables if "calendar" in t.lower() or "source" in t.lower()]
        for table in cal_tables:
            safe_table = table.replace('"', '""')
            col_rows = cur.execute(f'PRAGMA table_info("{safe_table}")').fetchall()
            cols = [str(r[1]) for r in col_rows]
            id_col = _pick_column(cols, ("id", "uid", "calendar_id"))
            name_col = _pick_column(cols, ("name", "display_name", "title", "summary"))
            if not id_col or not name_col:
                continue
            url_col = _pick_column(cols, ("url", "caldav_url", "remote_url", "uri", "href"))
            color_col = _pick_column(cols, ("color", "colour", "hex_color"))
            prov_col = _pick_column(cols, ("provider", "type", "backend", "kind", "source_type"))
            user_col = _pick_column(cols, ("username", "user", "account", "email"))

            rows = cur.execute(f'SELECT * FROM "{safe_table}"').fetchall()
            for row in rows:
                cal_id = str(row[id_col] or "").strip()
                name = str(row[name_col] or "").strip()
                if not cal_id or not name:
                    continue
                calendars.append(
                    {
                        "backend": "mint_clockenstein",
                        "db_path": db_path,
                        "remote_calendar_id": cal_id,
                        "name": name,
                        "url": str(row[url_col] or "").strip() if url_col else "",
                        "color": normalize_hex_color(str(row[color_col] or "") if color_col else None),
                        "provider": str(row[prov_col] or "caldav").lower() if prov_col else "caldav",
                        "username": str(row[user_col] or "").strip() if user_col else "",
                    }
                )
            if calendars:
                break
    except Exception:
        return []
    finally:
        if conn is not None:
            conn.close()
    return calendars


def sync_mint_clockenstein_source(
    source: dict[str, Any],
    existing_events: list[dict[str, Any]],
    existing_tasks: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int]:
    """Synchronisiert Termine und Aufgaben aus dem lokalen Mint-27-Clockenstein-Cache (read-only)."""
    info = detect_mint_clockenstein_service()
    db_path = source.get("mint_db_path") or info.get("db_path")
    if not db_path or not Path(db_path).is_file():
        raise SyncError("Linux-Mint-27-Clockenstein-Datenbank nicht gefunden.", is_network_error=True)

    notify_mint_clockenstein_refresh()

    target_cal_id = str(source.get("mint_calendar_id") or "")
    pulled_events: list[dict[str, Any]] = []
    pulled_tasks: list[dict[str, Any]] = []
    conn: sqlite3.Connection | None = None
    try:
        conn = _open_sqlite_readonly(db_path)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        tables = [
            row[0]
            for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            if row and row[0]
        ]
        event_tables = [t for t in tables if "event" in t.lower() or "item" in t.lower()]
        for table in event_tables:
            safe_table = table.replace('"', '""')
            cols = [str(r[1]) for r in cur.execute(f'PRAGMA table_info("{safe_table}")').fetchall()]
            cal_col = _pick_column(cols, ("calendar_id", "calendar_uid", "source_id"))
            ics_col = _pick_column(cols, ("ics", "ical", "raw_ics", "icalendar", "vcalendar", "data"))
            title_col = _pick_column(cols, ("summary", "title", "name"))
            start_col = _pick_column(cols, ("start", "dtstart", "start_time", "start_dt"))
            end_col = _pick_column(cols, ("end", "dtend", "end_time", "end_dt"))
            uid_col = _pick_column(cols, ("uid", "id", "event_uid"))
            desc_col = _pick_column(cols, ("description", "notes", "body"))
            loc_col = _pick_column(cols, ("location", "place"))
            allday_col = _pick_column(cols, ("all_day", "is_all_day", "allday"))

            if not ics_col and not (title_col and start_col):
                continue

            if cal_col and target_cal_id:
                rows = cur.execute(
                    f'SELECT * FROM "{safe_table}" WHERE "{cal_col}" = ?',
                    (target_cal_id,),
                ).fetchall()
            else:
                rows = cur.execute(f'SELECT * FROM "{safe_table}"').fetchall()

            for row in rows:
                if ics_col and row[ics_col]:
                    evs, tsks = import_ics_components(str(row[ics_col]), source["id"])
                    pulled_events.extend(evs)
                    pulled_tasks.extend(tsks)
                    continue
                if title_col and start_col and row[start_col]:
                    start_val = str(row[start_col]).strip()[:16].replace(" ", "T")
                    end_val = (
                        str(row[end_col]).strip()[:16].replace(" ", "T")
                        if end_col and row[end_col]
                        else start_val
                    )
                    pulled_events.append(
                        {
                            "id": f"mint_{uuid.uuid4().hex[:8]}",
                            "calendar_id": source["id"],
                            "remote_uid": str(row[uid_col]) if uid_col and row[uid_col] else "",
                            "title": str(row[title_col] or "Termin"),
                            "description": str(row[desc_col] or "") if desc_col else "",
                            "location": str(row[loc_col] or "") if loc_col else "",
                            "start": start_val,
                            "end": end_val,
                            "all_day": bool(row[allday_col]) if allday_col else False,
                            "reminder_minutes": 15,
                            "recurrence": "none",
                        }
                    )
            break

        # Optional separate task/todo tables in Mint 27 Clockenstein SQLite
        task_tables = [t for t in tables if "task" in t.lower() or "todo" in t.lower()]
        for table in task_tables:
            safe_table = table.replace('"', '""')
            cols = [str(r[1]) for r in cur.execute(f'PRAGMA table_info("{safe_table}")').fetchall()]
            cal_col = _pick_column(cols, ("calendar_id", "calendar_uid", "source_id"))
            ics_col = _pick_column(cols, ("ics", "ical", "raw_ics", "icalendar", "vcalendar", "data"))
            title_col = _pick_column(cols, ("summary", "title", "name"))
            uid_col = _pick_column(cols, ("uid", "id", "task_uid"))
            desc_col = _pick_column(cols, ("description", "notes", "body"))
            due_col = _pick_column(cols, ("due", "due_date", "dtend"))
            done_col = _pick_column(cols, ("completed", "done", "is_completed", "status"))
            if not ics_col and not title_col:
                continue
            if cal_col and target_cal_id:
                rows = cur.execute(
                    f'SELECT * FROM "{safe_table}" WHERE "{cal_col}" = ?',
                    (target_cal_id,),
                ).fetchall()
            else:
                rows = cur.execute(f'SELECT * FROM "{safe_table}"').fetchall()
            for row in rows:
                if ics_col and row[ics_col]:
                    _evs, tsks = import_ics_components(str(row[ics_col]), source["id"])
                    pulled_tasks.extend(tsks)
                    continue
                if title_col and row[title_col]:
                    raw_done = row[done_col] if done_col else False
                    is_done = (
                        str(raw_done).upper() in ("1", "TRUE", "COMPLETED", "DONE")
                        if isinstance(raw_done, str)
                        else bool(raw_done)
                    )
                    pulled_tasks.append(
                        {
                            "id": f"task_{uuid.uuid4().hex[:8]}",
                            "calendar_id": source["id"],
                            "remote_uid": str(row[uid_col]) if uid_col and row[uid_col] else "",
                            "title": str(row[title_col]),
                            "notes": str(row[desc_col] or "") if desc_col else "",
                            "priority": "medium",
                            "duration_minutes": 30,
                            "due_date": str(row[due_col] or "")[:10] if due_col else "",
                            "completed": is_done,
                        }
                    )
            break
    except sqlite3.Error as exc:
        raise SyncError(f"Mint-27-Datenbank konnte nicht gelesen werden: {exc}") from exc
    finally:
        if conn is not None:
            conn.close()

    merged_events = _merge_synced_events(source["id"], existing_events, pulled_events)
    merged_tasks = _merge_synced_tasks(source["id"], existing_tasks or [], pulled_tasks)
    source["sync_status"] = "synced"
    source["last_synced_at"] = datetime.now(timezone.utc).isoformat()
    source.pop("error_message", None)
    return merged_events, merged_tasks, len(pulled_events), len(pulled_tasks)


# ----------------------------------------------------------------------
# HTTP / WEBDAV / CALDAV TRANSPORT (Python Stdlib, sicher bei Redirects)
# ----------------------------------------------------------------------
class _SafeAuthRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Folgt Redirects sicher: entfernt Authorization bei Host-Wechsel/Downgrade und erhaelt WebDAV-Methoden."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        old_parts = urllib.parse.urlsplit(req.full_url)
        new_parts = urllib.parse.urlsplit(newurl)
        if new_parts.scheme.lower() not in ("https", "http"):
            raise SyncError("Weiterleitung auf ein nicht unterstütztes Protokoll blockiert.")

        same_origin = (
            old_parts.hostname == new_parts.hostname
            and old_parts.port == new_parts.port
            and not (old_parts.scheme.lower() == "https" and new_parts.scheme.lower() == "http")
        )

        new_headers = {
            k: v
            for k, v in req.header_items()
            if k.lower() not in ("content-length", "host")
            and (same_origin or k.lower() != "authorization")
        }

        method = req.get_method()
        data = req.data
        if code in (301, 302, 303) and method not in ("GET", "HEAD", "PROPFIND", "REPORT", "OPTIONS"):
            method = "GET"
            data = None

        return urllib.request.Request(
            newurl,
            data=data,
            headers=new_headers,
            method=method,
        )


def _dav_request(
    method: str,
    url: str,
    username: str = "",
    password: str = "",
    body: bytes | str | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[int, dict[str, str], bytes]:
    target_url = _http_url(url)
    req_headers: dict[str, str] = {
        "User-Agent": f"clockenstein-ng/{__version__} (Linux GTK3 CalDAV)",
    }
    if headers:
        req_headers.update(headers)
    if username or password:
        token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
        req_headers["Authorization"] = f"Basic {token}"

    data_bytes = body.encode("utf-8") if isinstance(body, str) else body
    req = urllib.request.Request(target_url, data=data_bytes, headers=req_headers, method=method)
    opener = urllib.request.build_opener(_SafeAuthRedirectHandler())

    try:
        with opener.open(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 200))
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            payload = resp.read(MAX_HTTP_RESPONSE_BYTES + 1)
            if len(payload) > MAX_HTTP_RESPONSE_BYTES:
                raise SyncError("Server-Antwort überschreitet das Sicherheitslimit von 10 MB.")
            return status, resp_headers, payload
    except urllib.error.HTTPError as exc:
        err_status = int(exc.code)
        err_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        try:
            err_body = exc.read(65536)
        except Exception:
            err_body = b""
        if err_status in (401, 403):
            raise SyncError(
                "Anmeldung fehlgeschlagen (HTTP 401/403). Bitte Benutzername und Nextcloud-App-Passwort prüfen.",
                is_auth_error=True,
            ) from exc
        return err_status, err_headers, err_body
    except urllib.error.URLError as exc:
        raise SyncError(
            f"Server nicht erreichbar ({exc.reason}). Kalender bleibt im Offline-Cache verfügbar.",
            is_network_error=True,
        ) from exc
    except TimeoutError as exc:
        raise SyncError(
            "Zeitüberschreitung bei der Verbindung zum Kalender-Server.",
            is_network_error=True,
        ) from exc
    except OSError as exc:
        raise SyncError(f"Netzwerkfehler: {exc}", is_network_error=True) from exc


def _resolve_href(base_url: str, href: str) -> str:
    return urllib.parse.urljoin(base_url, href.strip())


def _first_href(element: ET.Element | None) -> str | None:
    if element is None:
        return None
    href_el = element.find(f"{{{DAV_NS}}}href")
    if href_el is not None and href_el.text:
        return href_el.text.strip()
    return None


def _parse_multistatus_responses(xml_bytes: bytes) -> list[ET.Element]:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise SyncError(f"Ungültige CalDAV-XML-Antwort vom Server: {exc}") from exc
    return root.findall(f"{{{DAV_NS}}}response")


def _extract_ok_prop(resp_el: ET.Element) -> ET.Element | None:
    for propstat in resp_el.findall(f"{{{DAV_NS}}}propstat"):
        status_el = propstat.find(f"{{{DAV_NS}}}status")
        if status_el is not None and status_el.text and " 200 " in status_el.text:
            prop = propstat.find(f"{{{DAV_NS}}}prop")
            if prop is not None:
                return prop
    propstat = resp_el.find(f"{{{DAV_NS}}}propstat")
    return propstat.find(f"{{{DAV_NS}}}prop") if propstat is not None else None


# ----------------------------------------------------------------------
# NEXTCLOUD / CALDAV AUTODISCOVERY
# ----------------------------------------------------------------------
def _propfind_calendars_at(
    url: str, username: str, password: str, depth: str = "1"
) -> list[dict[str, Any]]:
    body = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav" '
        'xmlns:CS="http://calendarserver.org/ns/" xmlns:A="http://apple.com/ns/ical/">'
        "<D:prop>"
        "<D:resourcetype/>"
        "<D:displayname/>"
        "<A:calendar-color/>"
        "<CS:getctag/>"
        "<C:supported-calendar-component-set/>"
        "<D:current-user-privilege-set/>"
        "</D:prop>"
        "</D:propfind>"
    )
    status, _headers, payload = _dav_request(
        "PROPFIND",
        url,
        username,
        password,
        body=body,
        headers={"Depth": depth, "Content-Type": "application/xml; charset=utf-8"},
    )
    if status not in (200, 207):
        return []

    found: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for resp_el in _parse_multistatus_responses(payload):
        href_el = resp_el.find(f"{{{DAV_NS}}}href")
        if href_el is None or not href_el.text:
            continue
        prop = _extract_ok_prop(resp_el)
        if prop is None:
            continue
        rtype = prop.find(f"{{{DAV_NS}}}resourcetype")
        if rtype is None or rtype.find(f"{{{CALDAV_NS}}}calendar") is None:
            continue

        comps: set[str] = set()
        comp_set = prop.find(f"{{{CALDAV_NS}}}supported-calendar-component-set")
        if comp_set is not None:
            comps = {
                str(c.attrib.get("name", "")).upper()
                for c in comp_set.findall(f"{{{CALDAV_NS}}}comp")
            }
            if comps and not (comps & {"VEVENT", "VTODO"}):
                continue

        cal_url = _resolve_href(url, href_el.text)
        if not cal_url.endswith("/"):
            cal_url += "/"
        if cal_url in seen_urls:
            continue
        seen_urls.add(cal_url)

        name_el = prop.find(f"{{{DAV_NS}}}displayname")
        slug = urllib.parse.unquote(cal_url.rstrip("/").rsplit("/", 1)[-1]) or "Kalender"
        display_name = (name_el.text or "").strip() if name_el is not None else ""
        if not display_name:
            display_name = slug

        color_el = prop.find(f"{{{APPLE_NS}}}calendar-color")
        color = normalize_hex_color(color_el.text if color_el is not None else None)

        ctag_el = prop.find(f"{{{CS_NS}}}getctag")
        ctag = (ctag_el.text or "").strip() if ctag_el is not None else ""

        read_only = False
        priv_set = prop.find(f"{{{DAV_NS}}}current-user-privilege-set")
        if priv_set is not None:
            priv_tags = {
                child.tag
                for priv in priv_set.findall(f"{{{DAV_NS}}}privilege")
                for child in list(priv)
            }
            writable_tags = {
                f"{{{DAV_NS}}}write",
                f"{{{DAV_NS}}}write-content",
                f"{{{DAV_NS}}}all",
            }
            if priv_tags and not (priv_tags & writable_tags):
                read_only = True

        found.append(
            {
                "name": display_name,
                "url": cal_url,
                "color": color,
                "ctag": ctag,
                "read_only": read_only,
                "supported_components": sorted(comps) if comps else ["VEVENT", "VTODO"],
            }
        )
    return found


def discover_caldav_calendars(base_url: str, username: str, password: str) -> list[dict[str, Any]]:
    """Erkennt automatisch alle CalDAV-Kalender (unterstuetzt Nextcloud-Basis-URL, DAV-Root oder Einzelkalender)."""
    normalized = _http_url(base_url)

    # 1. Direktpruefung: Ist die angegebene URL bereits ein einzelner Kalender?
    direct = _propfind_calendars_at(normalized, username, password, depth="0")
    if direct:
        return direct

    # 2. Kandidaten fuer Principal-Discovery (inkl. Nextcloud Standard-Pfade)
    parsed = urllib.parse.urlsplit(normalized)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    candidates = [normalized]
    if not parsed.path or parsed.path == "/":
        candidates.extend([f"{origin}/.well-known/caldav", f"{origin}/remote.php/dav/"])
    elif "/remote.php/dav" not in parsed.path:
        base_prefix = normalized.rstrip("/")
        candidates.extend([f"{base_prefix}/.well-known/caldav", f"{base_prefix}/remote.php/dav/"])

    principal_url: str | None = None
    principal_body = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<D:propfind xmlns:D="DAV:">'
        "<D:prop><D:current-user-principal/></D:prop>"
        "</D:propfind>"
    )

    last_error: SyncError | None = None
    for cand in candidates:
        try:
            status, _hdrs, payload = _dav_request(
                "PROPFIND",
                cand,
                username,
                password,
                body=principal_body,
                headers={"Depth": "0", "Content-Type": "application/xml; charset=utf-8"},
            )
            if status in (200, 207):
                for resp_el in _parse_multistatus_responses(payload):
                    prop = _extract_ok_prop(resp_el)
                    if prop is None:
                        continue
                    href = _first_href(prop.find(f"{{{DAV_NS}}}current-user-principal"))
                    if href:
                        principal_url = _resolve_href(cand, href)
                        break
            if principal_url:
                break
        except SyncError as exc:
            if exc.is_auth_error:
                raise
            last_error = exc

    # 3. calendar-home-set ueber Principal ermitteln
    calendar_home_url: str | None = None
    if principal_url:
        home_body = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
            "<D:prop><C:calendar-home-set/></D:prop>"
            "</D:propfind>"
        )
        status, _hdrs, payload = _dav_request(
            "PROPFIND",
            principal_url,
            username,
            password,
            body=home_body,
            headers={"Depth": "0", "Content-Type": "application/xml; charset=utf-8"},
        )
        if status in (200, 207):
            for resp_el in _parse_multistatus_responses(payload):
                prop = _extract_ok_prop(resp_el)
                if prop is None:
                    continue
                href = _first_href(prop.find(f"{{{CALDAV_NS}}}calendar-home-set"))
                if href:
                    calendar_home_url = _resolve_href(principal_url, href)
                    break

    if calendar_home_url:
        cals = _propfind_calendars_at(calendar_home_url, username, password, depth="1")
        if cals:
            return cals

    # 4. Fallback: Depth 1 direkt auf die angegebene URL oder Nextcloud-Standard-Home
    fallback_urls = [normalized]
    if username:
        enc_user = urllib.parse.quote(username, safe="")
        fallback_urls.append(f"{origin}/remote.php/dav/calendars/{enc_user}/")
    for fb in fallback_urls:
        try:
            cals = _propfind_calendars_at(fb, username, password, depth="1")
            if cals:
                return cals
        except SyncError as exc:
            if exc.is_auth_error:
                raise
            last_error = exc

    if last_error is not None:
        raise last_error
    raise SyncError(
        "Keine CalDAV-Kalender unter dieser Adresse gefunden. Bitte Server-URL oder Nextcloud-Pfad prüfen."
    )


# ----------------------------------------------------------------------
# ZUGANGSDATEN-AUFLOESUNG (GOA oder Keyring)
# ----------------------------------------------------------------------
def _resolve_source_credentials(source: dict[str, Any]) -> tuple[str, str]:
    username = str(source.get("username") or "").strip()
    if source.get("sync_backend") == "goa" and source.get("goa_object_path"):
        password = get_goa_password(str(source["goa_object_path"]))
        if password:
            return username, password
    password = load_source_password(str(source.get("id") or ""))
    return username, password


# ----------------------------------------------------------------------
# ZWEI-WEGE CALDAV PUSH (PUT / DELETE) & PULL (REPORT / FALLBACK GET)
# ----------------------------------------------------------------------
def push_caldav_event(
    source: dict[str, Any],
    event: dict[str, Any],
    all_events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Schreibt einen erstellten oder geaenderten Termin (inkl. Serien-Geschwistern) per CalDAV PUT auf Nextcloud."""
    cal_url = str(source.get("remote_url") or "").strip()
    if not cal_url or source.get("provider") != "caldav":
        return event
    if source.get("read_only") or is_demo_placeholder_source(source):
        return event

    username, password = _resolve_source_credentials(source)
    uid = str(event.get("remote_uid") or f"{event['id']}@clockenstein-ng.local").strip()
    event["remote_uid"] = uid

    remote_href = str(event.get("remote_href") or "").strip()
    if not remote_href:
        base_cal = _http_url(cal_url)
        if not base_cal.endswith("/"):
            base_cal += "/"
        safe_file = re.sub(r"[^A-Za-z0-9._@-]", "_", uid)
        remote_href = urllib.parse.urljoin(base_cal, f"{safe_file}.ics")

    related_events = [
        other
        for other in (all_events or [])
        if other.get("id") != event.get("id")
        and other.get("calendar_id") == source.get("id")
        and str(other.get("remote_uid") or "").strip() == uid
    ]
    ics_payload = export_single_event_ics(event, related_events=related_events)
    headers: dict[str, str] = {"Content-Type": "text/calendar; charset=utf-8"}
    etag = str(event.get("remote_etag") or "").strip()
    if etag and event.get("remote_href"):
        headers["If-Match"] = etag

    status, resp_headers, _body = _dav_request(
        "PUT",
        remote_href,
        username,
        password,
        body=ics_payload,
        headers=headers,
    )
    if status == 412 and "If-Match" in headers:
        # ETag auf Server hat sich geaendert -> sauber ohne If-Match erneut schreiben
        headers.pop("If-Match", None)
        status, resp_headers, _body = _dav_request(
            "PUT",
            remote_href,
            username,
            password,
            body=ics_payload,
            headers=headers,
        )

    if status not in (200, 201, 204):
        raise SyncError(f"Termin konnte nicht auf dem CalDAV-Server gespeichert werden (HTTP {status}).")

    event["remote_href"] = remote_href
    new_etag = resp_headers.get("etag", "").strip()
    if new_etag:
        event["remote_etag"] = new_etag
    event.pop("sync_pending", None)
    return event


def delete_caldav_event(source: dict[str, Any], event: dict[str, Any]) -> None:
    """Loescht einen Termin per CalDAV DELETE auf Nextcloud."""
    if source.get("provider") != "caldav" or source.get("read_only") or is_demo_placeholder_source(source):
        return
    remote_href = str(event.get("remote_href") or "").strip()
    if not remote_href:
        cal_url = str(source.get("remote_url") or "").strip()
        uid = str(event.get("remote_uid") or "").strip()
        if not cal_url or not uid:
            return
        base_cal = _http_url(cal_url)
        if not base_cal.endswith("/"):
            base_cal += "/"
        safe_file = re.sub(r"[^A-Za-z0-9._@-]", "_", uid)
        remote_href = urllib.parse.urljoin(base_cal, f"{safe_file}.ics")

    username, password = _resolve_source_credentials(source)
    headers: dict[str, str] = {}
    etag = str(event.get("remote_etag") or "").strip()
    if etag:
        headers["If-Match"] = etag

    status, _resp_headers, _body = _dav_request(
        "DELETE",
        remote_href,
        username,
        password,
        headers=headers,
    )
    if status == 412 and "If-Match" in headers:
        status, _resp_headers, _body = _dav_request(
            "DELETE",
            remote_href,
            username,
            password,
        )
    if status not in (200, 204, 404, 410):
        raise SyncError(f"Termin konnte auf dem CalDAV-Server nicht gelöscht werden (HTTP {status}).")


def push_caldav_task(source: dict[str, Any], task: dict[str, Any]) -> dict[str, Any]:
    """Schreibt eine erstellte oder geaenderte Aufgabe als VTODO per CalDAV PUT auf Nextcloud."""
    cal_url = str(source.get("remote_url") or "").strip()
    if not cal_url or source.get("provider") != "caldav":
        return task
    if source.get("read_only") or is_demo_placeholder_source(source):
        return task
    supp = source.get("supported_components")
    if isinstance(supp, list) and supp and "VTODO" not in [str(c).upper() for c in supp]:
        task.pop("sync_pending", None)
        return task

    username, password = _resolve_source_credentials(source)
    uid = str(task.get("remote_uid") or f"{task['id']}@clockenstein-ng.local").strip()
    task["remote_uid"] = uid

    remote_href = str(task.get("remote_href") or "").strip()
    if not remote_href:
        base_cal = _http_url(cal_url)
        if not base_cal.endswith("/"):
            base_cal += "/"
        safe_file = re.sub(r"[^A-Za-z0-9._@-]", "_", uid)
        remote_href = urllib.parse.urljoin(base_cal, f"{safe_file}.ics")

    ics_payload = export_single_task_ics(task)
    headers: dict[str, str] = {"Content-Type": "text/calendar; charset=utf-8"}
    etag = str(task.get("remote_etag") or "").strip()
    if etag and task.get("remote_href"):
        headers["If-Match"] = etag

    status, resp_headers, _body = _dav_request(
        "PUT",
        remote_href,
        username,
        password,
        body=ics_payload,
        headers=headers,
    )
    if status == 412 and "If-Match" in headers:
        headers.pop("If-Match", None)
        status, resp_headers, _body = _dav_request(
            "PUT",
            remote_href,
            username,
            password,
            body=ics_payload,
            headers=headers,
        )

    if status not in (200, 201, 204):
        raise SyncError(f"Aufgabe konnte nicht auf dem CalDAV-Server gespeichert werden (HTTP {status}).")

    task["remote_href"] = remote_href
    new_etag = resp_headers.get("etag", "").strip()
    if new_etag:
        task["remote_etag"] = new_etag
    task.pop("sync_pending", None)
    return task


def delete_caldav_task(source: dict[str, Any], task: dict[str, Any]) -> None:
    """Loescht eine Aufgabe (VTODO) per CalDAV DELETE auf Nextcloud."""
    delete_caldav_event(source, task)


def _extract_multistatus_calendar_items(
    cal_url: str, payload: bytes, source_id: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    events: list[dict[str, Any]] = []
    tasks: list[dict[str, Any]] = []
    for resp_el in _parse_multistatus_responses(payload):
        href_el = resp_el.find(f"{{{DAV_NS}}}href")
        prop = _extract_ok_prop(resp_el)
        if prop is None:
            continue
        cal_data_el = prop.find(f"{{{CALDAV_NS}}}calendar-data")
        if cal_data_el is None or not cal_data_el.text:
            continue
        etag_el = prop.find(f"{{{DAV_NS}}}getetag")
        etag = (etag_el.text or "").strip() if etag_el is not None else ""
        full_href = _resolve_href(cal_url, href_el.text) if (href_el is not None and href_el.text) else ""

        parsed_events, parsed_tasks = import_ics_components(cal_data_el.text, source_id)
        for ev in parsed_events:
            if full_href:
                ev["remote_href"] = full_href
            if etag:
                ev["remote_etag"] = etag
            events.append(ev)
        for tsk in parsed_tasks:
            if full_href:
                tsk["remote_href"] = full_href
            if etag:
                tsk["remote_etag"] = etag
            tasks.append(tsk)
    return events, tasks


def _build_caldav_report_xml(comp_name: str | None = None) -> str:
    inner = f'<C:comp-filter name="{comp_name}"/>' if comp_name else ""
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<C:calendar-query xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
        "<D:prop>"
        "<D:getetag/>"
        "<C:calendar-data/>"
        "</D:prop>"
        "<C:filter>"
        f'<C:comp-filter name="VCALENDAR">{inner}</C:comp-filter>'
        "</C:filter>"
        "</C:calendar-query>"
    )


def _pull_caldav_items(
    cal_url: str,
    username: str,
    password: str,
    source_id: str,
    supported_components: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Ruft sowohl VEVENT-Termine als auch VTODO-Aufgaben ueber CalDAV REPORT (mit Fallbacks) ab."""
    status, _headers, payload = _dav_request(
        "REPORT",
        cal_url,
        username,
        password,
        body=_build_caldav_report_xml(None),
        headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
    )

    if status in (200, 207):
        return _extract_multistatus_calendar_items(cal_url, payload, source_id)

    # Fallback 1: Strenge Server, die ein konkretes comp-filter (VEVENT / VTODO) verlangen
    if status in (400, 403, 415, 500):
        want_comps = [str(c).upper() for c in (supported_components or ["VEVENT", "VTODO"]) if str(c).upper() in ("VEVENT", "VTODO")]
        if not want_comps:
            want_comps = ["VEVENT", "VTODO"]
        all_events: list[dict[str, Any]] = []
        all_tasks: list[dict[str, Any]] = []
        any_ok = False
        for comp_name in want_comps:
            c_status, _ch, c_payload = _dav_request(
                "REPORT",
                cal_url,
                username,
                password,
                body=_build_caldav_report_xml(comp_name),
                headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
            )
            if c_status in (200, 207):
                any_ok = True
                evs, tsks = _extract_multistatus_calendar_items(cal_url, c_payload, source_id)
                all_events.extend(evs)
                all_tasks.extend(tsks)
        if any_ok:
            return all_events, all_tasks

    # Fallback 2: Server ohne REPORT calendar-query -> PROPFIND + GET fuer .ics-Ressourcen
    if status in (400, 405, 501):
        prop_body = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<D:propfind xmlns:D="DAV:"><D:prop><D:getetag/></D:prop></D:propfind>'
        )
        p_status, _ph, p_payload = _dav_request(
            "PROPFIND",
            cal_url,
            username,
            password,
            body=prop_body,
            headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
        )
        if p_status not in (200, 207):
            raise SyncError(f"CalDAV-Abruf fehlgeschlagen (HTTP {p_status}).")
        events: list[dict[str, Any]] = []
        tasks: list[dict[str, Any]] = []
        for resp_el in _parse_multistatus_responses(p_payload):
            href_el = resp_el.find(f"{{{DAV_NS}}}href")
            if href_el is None or not href_el.text or not href_el.text.strip().lower().endswith(".ics"):
                continue
            full_href = _resolve_href(cal_url, href_el.text)
            g_status, g_hdrs, g_body = _dav_request("GET", full_href, username, password)
            if g_status == 200:
                etag = g_hdrs.get("etag", "").strip()
                evs, tsks = import_ics_components(g_body.decode("utf-8", errors="replace"), source_id)
                for ev in evs:
                    ev["remote_href"] = full_href
                    if etag:
                        ev["remote_etag"] = etag
                    events.append(ev)
                for tsk in tsks:
                    tsk["remote_href"] = full_href
                    if etag:
                        tsk["remote_etag"] = etag
                    tasks.append(tsk)
        return events, tasks

    raise SyncError(f"CalDAV-Synchronisation fehlgeschlagen (HTTP {status}).")


def _merge_synced_events(
    source_id: str,
    existing_events: list[dict[str, Any]],
    pulled_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Fuehrt abgerufene Remote-Termine stabil mit lokalen IDs zusammen (inkl. RECURRENCE-ID-Instanzen)."""
    other_events = [e for e in existing_events if e.get("calendar_id") != source_id]
    prev_for_cal = [e for e in existing_events if e.get("calendar_id") == source_id]

    by_uid_rec: dict[tuple[str, str], dict[str, Any]] = {}
    by_href_rec: dict[tuple[str, str], dict[str, Any]] = {}
    for old in prev_for_cal:
        rec_key = str(old.get("recurrence_id") or "")
        if old.get("remote_uid"):
            by_uid_rec[(str(old["remote_uid"]), rec_key)] = old
        if old.get("remote_href"):
            by_href_rec[(str(old["remote_href"]), rec_key)] = old

    merged_for_cal: list[dict[str, Any]] = []
    for item in pulled_events:
        rec_key = str(item.get("recurrence_id") or "")
        match = None
        if item.get("remote_uid") and (str(item["remote_uid"]), rec_key) in by_uid_rec:
            match = by_uid_rec[(str(item["remote_uid"]), rec_key)]
        elif item.get("remote_href") and (str(item["remote_href"]), rec_key) in by_href_rec:
            match = by_href_rec[(str(item["remote_href"]), rec_key)]
        if match is not None:
            item["id"] = match["id"]
            if match.get("linked_task_id"):
                item["linked_task_id"] = match["linked_task_id"]
        merged_for_cal.append(item)

    return other_events + merged_for_cal


def _merge_synced_tasks(
    source_id: str,
    existing_tasks: list[dict[str, Any]],
    pulled_tasks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Fuehrt abgerufene Remote-Aufgaben (VTODO) stabil mit lokalen IDs zusammen."""
    other_tasks = [t for t in existing_tasks if t.get("calendar_id") != source_id]
    prev_for_cal = [t for t in existing_tasks if t.get("calendar_id") == source_id]

    by_uid: dict[str, dict[str, Any]] = {}
    by_href: dict[str, dict[str, Any]] = {}
    for old in prev_for_cal:
        if old.get("remote_uid"):
            by_uid[str(old["remote_uid"])] = old
        if old.get("remote_href"):
            by_href[str(old["remote_href"])] = old

    merged_for_cal: list[dict[str, Any]] = []
    seen_uids: set[str] = set()
    for item in pulled_tasks:
        uid = str(item.get("remote_uid") or "")
        if uid:
            if uid in seen_uids:
                continue
            seen_uids.add(uid)
        match = None
        if uid and uid in by_uid:
            match = by_uid[uid]
        elif item.get("remote_href") and str(item["remote_href"]) in by_href:
            match = by_href[str(item["remote_href"])]
        if match is not None:
            item["id"] = match["id"]
            if match.get("scheduled_event_id"):
                item["scheduled_event_id"] = match["scheduled_event_id"]
            if not item.get("has_explicit_duration") and match.get("duration_minutes"):
                item["duration_minutes"] = match["duration_minutes"]
        merged_for_cal.append(item)

    return other_tasks + merged_for_cal


def sync_caldav_source(
    source: dict[str, Any],
    existing_events: list[dict[str, Any]],
    existing_tasks: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int]:
    """Fuehrt einen vollstaendigen Zwei-Wege-Sync (VEVENT + VTODO) fuer eine CalDAV/Nextcloud-Quelle durch."""
    cal_url = str(source.get("remote_url") or "").strip()
    if not cal_url:
        raise SyncError("Keine CalDAV-Kalender-URL hinterlegt.")

    username, password = _resolve_source_credentials(source)
    tasks_in = existing_tasks if existing_tasks is not None else []

    # 1. Ausstehende lokale Loeschungen (Termine & Aufgaben) zuerst auf Server uebertragen
    pending_deletes = list(source.get("pending_deletes") or [])
    remaining_deletes: list[dict[str, str]] = []
    for del_item in pending_deletes:
        try:
            delete_caldav_event(source, del_item)
        except SyncError as exc:
            if exc.is_network_error:
                remaining_deletes.append(del_item)
                raise
    source["pending_deletes"] = remaining_deletes

    # 2. Ausstehende lokale Aenderungen/Neuanlagen (Termine & Aufgaben) zuerst hochladen
    pushed_event_uids: set[str] = set()
    for ev in existing_events:
        if ev.get("calendar_id") == source["id"] and ev.get("sync_pending") == "upsert":
            ev_uid = str(ev.get("remote_uid") or "").strip()
            if ev_uid and ev_uid in pushed_event_uids:
                ev.pop("sync_pending", None)
                continue
            push_caldav_event(source, ev, all_events=existing_events)
            if ev.get("remote_uid"):
                pushed_event_uids.add(str(ev["remote_uid"]).strip())

    for task in tasks_in:
        if task.get("calendar_id") == source["id"] and task.get("sync_pending") == "upsert":
            push_caldav_task(source, task)

    # 3. Aktuellen Stand (VEVENT + VTODO) vom Server abrufen und zusammenfuehren
    pulled_events, pulled_tasks = _pull_caldav_items(
        cal_url,
        username,
        password,
        source["id"],
        supported_components=source.get("supported_components"),
    )
    merged_events = _merge_synced_events(source["id"], existing_events, pulled_events)
    merged_tasks = _merge_synced_tasks(source["id"], tasks_in, pulled_tasks)

    source["sync_status"] = "synced"
    source["last_synced_at"] = datetime.now(timezone.utc).isoformat()
    source.pop("error_message", None)
    return merged_events, merged_tasks, len(pulled_events), len(pulled_tasks)


def sync_webcal_source(
    source: dict[str, Any],
    existing_events: list[dict[str, Any]],
    existing_tasks: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int]:
    """Synchronisiert ein Nur-Lesen WebCal/.ics-Abonnement ueber HTTPS/HTTP (inkl. VTODO)."""
    feed_url = str(source.get("remote_url") or "").strip()
    if not feed_url:
        raise SyncError("Keine WebCal-URL hinterlegt.")
    status, _headers, payload = _dav_request("GET", feed_url)
    if status != 200:
        raise SyncError(f"WebCal-Feed konnte nicht geladen werden (HTTP {status}).")
    pulled_events, pulled_tasks = import_ics_components(payload.decode("utf-8", errors="replace"), source["id"])
    merged_events = _merge_synced_events(source["id"], existing_events, pulled_events)
    merged_tasks = _merge_synced_tasks(source["id"], existing_tasks or [], pulled_tasks)
    source["sync_status"] = "synced"
    source["last_synced_at"] = datetime.now(timezone.utc).isoformat()
    source.pop("error_message", None)
    return merged_events, merged_tasks, len(pulled_events), len(pulled_tasks)


def is_demo_placeholder_source(source: dict[str, Any]) -> bool:
    """Erkennt vorinstallierte Beispiel-Quellen (*.example.de/.com/.org ohne Zugangsdaten)."""
    if source.get("sync_backend") in ("goa", "mint_clockenstein"):
        return False
    if str(source.get("username") or "").strip():
        return False
    raw_url = str(source.get("remote_url") or "").strip()
    if not raw_url:
        return True
    host = (urllib.parse.urlsplit(raw_url).hostname or "").lower()
    return host in ("example.de", "example.com", "example.org") or host.endswith(
        (".example.de", ".example.com", ".example.org")
    )


def sync_source(
    source: dict[str, Any],
    existing_events: list[dict[str, Any]],
    existing_tasks: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int]:
    """Waehlt das passende Sync-Backend (CalDAV/GOA, Mint 27 Clockenstein oder WebCal)."""
    tasks_in = existing_tasks if existing_tasks is not None else []
    provider = str(source.get("provider") or "local").lower()
    if provider == "local":
        return existing_events, tasks_in, 0, 0

    backend = str(source.get("sync_backend") or "").lower()
    if backend == "mint_clockenstein" and not source.get("remote_url"):
        return sync_mint_clockenstein_source(source, existing_events, tasks_in)
    if is_demo_placeholder_source(source):
        return existing_events, tasks_in, 0, 0
    if provider == "webcal":
        return sync_webcal_source(source, existing_events, tasks_in)
    if provider == "caldav":
        return sync_caldav_source(source, existing_events, tasks_in)
    return existing_events, tasks_in, 0, 0


def _sync_item_identity_keys(item: dict[str, Any]) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    item_id = str(item.get("id") or "").strip()
    if item_id:
        keys.add(("id", item_id))
    rec_id = str(item.get("recurrence_id") or "").strip()
    remote_href = str(item.get("remote_href") or "").strip()
    if remote_href:
        keys.add(("href", f"{remote_href}::{rec_id}"))
    remote_uid = str(item.get("remote_uid") or "").strip()
    if remote_uid:
        keys.add(("uid", f"{remote_uid}::{rec_id}"))
    return keys


def merge_background_sync_items(
    source_id: str,
    snapshot_items: list[dict[str, Any]],
    current_items: list[dict[str, Any]],
    synced_items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Fuehrt Hintergrund-Sync-Ergebnisse verlustfrei mit waehrend des Syncs erfolgten lokalen Aenderungen zusammen."""
    snap_src = [i for i in snapshot_items if i.get("calendar_id") == source_id]
    cur_src = [i for i in current_items if i.get("calendar_id") == source_id]

    snap_by_id = {str(i["id"]): i for i in snap_src if i.get("id")}
    cur_by_id = {str(i["id"]): i for i in cur_src if i.get("id")}

    removed_keys: set[tuple[str, str]] = set()
    for item_id, snap_item in snap_by_id.items():
        if item_id not in cur_by_id:
            removed_keys.update(_sync_item_identity_keys(snap_item))

    local_overrides: list[dict[str, Any]] = []
    override_keys: set[tuple[str, str]] = set()
    for cur_item in cur_src:
        item_id = str(cur_item.get("id") or "")
        snap_item = snap_by_id.get(item_id) if item_id else None
        if snap_item is None or cur_item != snap_item:
            local_overrides.append(cur_item)
            override_keys.update(_sync_item_identity_keys(cur_item))
            if snap_item is not None:
                override_keys.update(_sync_item_identity_keys(snap_item))

    merged: list[dict[str, Any]] = []
    for s_item in synced_items:
        if s_item.get("calendar_id") != source_id:
            continue
        s_keys = _sync_item_identity_keys(s_item)
        if s_keys & removed_keys:
            continue
        if s_keys & override_keys:
            continue
        merged.append(s_item)

    merged.extend(local_overrides)
    return merged


def _pending_delete_key(item: dict[str, Any]) -> tuple[str, str]:
    return (
        str(item.get("remote_href") or "").strip(),
        str(item.get("remote_uid") or "").strip(),
    )


def merge_pending_deletes(
    snapshot_deletes: list[dict[str, Any]],
    current_deletes: list[dict[str, Any]],
    synced_deletes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Erhaelt waehrend eines laufenden Syncs lokal neu eingereihte pending_deletes."""
    snap_keys = {_pending_delete_key(d) for d in snapshot_deletes if isinstance(d, dict)}
    merged: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in synced_deletes:
        if not isinstance(item, dict):
            continue
        k = _pending_delete_key(item)
        if k != ("", "") and k not in seen:
            seen.add(k)
            merged.append(item)
    for item in current_deletes:
        if not isinstance(item, dict):
            continue
        k = _pending_delete_key(item)
        if k != ("", "") and k not in snap_keys and k not in seen:
            seen.add(k)
            merged.append(item)
    return merged
