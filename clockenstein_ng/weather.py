"""Wettermodul (Open-Meteo DWD ICON, Luftqualitaet/Pollen, Bright Sky DWD-Warnungen) & GTK3-Ansicht."""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from .storage import GERMAN_MONTHS, GERMAN_WEEKDAYS_FULL
from .theme import is_dark_theme as _theme_is_dark, theme_accent_hex as _theme_accent_hex

USER_AGENT = "clockenstein-ng/1.0 (+https://clockenstein.local)"

SEVERITY_RANK: dict[str, int] = {
    "minor": 1,
    "moderate": 2,
    "severe": 3,
    "extreme": 4,
}

ALL_WEATHER_WIDGET_IDS: tuple[str, ...] = (
    "current",
    "sun_uv",
    "air_quality",
    "hourly",
    "radar",
    "daily",
)

DEFAULT_WEATHER_LAYOUT: list[list[list[str]]] = [
    [["current"], ["sun_uv"], ["air_quality"]],
    [["hourly"]],
    [["radar"]],
    [["daily"]],
]

_DND_WEATHER_TARGETS: list[Gtk.TargetEntry] = [
    Gtk.TargetEntry.new("text/plain", Gtk.TargetFlags.SAME_APP, 0)
]


def _clone_weather_layout(layout: list[list[list[str]]]) -> list[list[list[str]]]:
    return [[list(col) for col in row] for row in layout]


def normalize_weather_layout(raw: Any) -> list[list[list[str]]]:
    """Bereinigt und validiert ein gespeichertes Zeilen-/Spalten-/Stapel-Layout (inkl. 2D-Migration)."""
    if not isinstance(raw, list):
        return _clone_weather_layout(DEFAULT_WEATHER_LAYOUT)
    valid = set(ALL_WEATHER_WIDGET_IDS)
    seen: set[str] = set()
    rows: list[list[list[str]]] = []
    for row in raw:
        if not isinstance(row, list):
            continue
        clean_row: list[list[str]] = []
        for entry in row:
            if isinstance(entry, str) and entry in valid and entry not in seen:
                # Rueckwaertskompatibilitaet fuer bisherige 2D-Layouts: ["current", "sun_uv"]
                seen.add(entry)
                clean_row.append([entry])
            elif isinstance(entry, list):
                clean_col: list[str] = []
                for item in entry:
                    if isinstance(item, str) and item in valid and item not in seen:
                        seen.add(item)
                        clean_col.append(item)
                if clean_col:
                    clean_row.append(clean_col)
        if clean_row:
            rows.append(clean_row)
    for wid in ALL_WEATHER_WIDGET_IDS:
        if wid not in seen:
            rows.append([[wid]])
    return rows if rows else _clone_weather_layout(DEFAULT_WEATHER_LAYOUT)


def is_default_weather_layout(layout: list[list[list[str]]]) -> bool:
    return layout == DEFAULT_WEATHER_LAYOUT


def _find_weather_widget_pos(
    layout: list[list[list[str]]], widget_id: str
) -> tuple[int, int, int] | None:
    for r_i, row in enumerate(layout):
        for c_i, col in enumerate(row):
            if widget_id in col:
                return (r_i, c_i, col.index(widget_id))
    return None


def is_noop_weather_move(
    layout: list[list[list[str]]],
    widget_id: str,
    kind: str,
    row_idx: int,
    col_idx: int = 0,
    item_idx: int = 0,
) -> bool:
    """Prueft, ob ein Ziel-Slot ein No-Op fuer das aktuell gezogene Widget waere."""
    if widget_id not in ALL_WEATHER_WIDGET_IDS:
        return True
    pos = _find_weather_widget_pos(layout, widget_id)
    if pos is None:
        return True
    src_r, src_c, src_i = pos
    row_len = len(layout[src_r])
    col_len = len(layout[src_r][src_c])
    if kind == "row":
        return row_len == 1 and col_len == 1 and row_idx in (src_r, src_r + 1)
    if kind == "col":
        return row_idx == src_r and col_len == 1 and col_idx in (src_c, src_c + 1)
    if kind == "stack":
        return row_idx == src_r and col_idx == src_c and item_idx in (src_i, src_i + 1)
    return True


def move_weather_widget(
    layout: list[list[list[str]]],
    widget_id: str,
    kind: str,
    row_idx: int,
    col_idx: int = 0,
    item_idx: int = 0,
) -> list[list[list[str]]]:
    """Verschiebt ein Wetter-Widget in eine neue Zeile, Spalte oder vertikal in eine Spalte (stack)."""
    if widget_id not in ALL_WEATHER_WIDGET_IDS:
        return layout
    if is_noop_weather_move(layout, widget_id, kind, row_idx, col_idx, item_idx):
        return layout

    pos = _find_weather_widget_pos(layout, widget_id)
    if pos is None:
        return layout
    src_r, src_c, src_i = pos

    next_rows = _clone_weather_layout(layout)
    next_rows[src_r][src_c].pop(src_i)

    col_emptied = len(next_rows[src_r][src_c]) == 0
    if col_emptied:
        next_rows[src_r].pop(src_c)
    row_emptied = len(next_rows[src_r]) == 0
    if row_emptied:
        next_rows.pop(src_r)

    if kind == "row":
        insert_r = row_idx
        if row_emptied and src_r < insert_r:
            insert_r -= 1
        insert_r = max(0, min(insert_r, len(next_rows)))
        next_rows.insert(insert_r, [[widget_id]])
        return normalize_weather_layout(next_rows)

    if kind == "col":
        target_r = row_idx
        if row_emptied and src_r == target_r:
            insert_r = max(0, min(target_r, len(next_rows)))
            next_rows.insert(insert_r, [[widget_id]])
            return normalize_weather_layout(next_rows)
        if row_emptied and src_r < target_r:
            target_r -= 1
        if target_r < 0 or target_r >= len(next_rows):
            next_rows.append([[widget_id]])
            return normalize_weather_layout(next_rows)
        target_c = col_idx
        if (not row_emptied) and src_r == row_idx and col_emptied and src_c < target_c:
            target_c -= 1
        target_c = max(0, min(target_c, len(next_rows[target_r])))
        next_rows[target_r].insert(target_c, [widget_id])
        return normalize_weather_layout(next_rows)

    # kind == "stack"
    target_r = row_idx
    if row_emptied and src_r < target_r:
        target_r -= 1
    if target_r < 0 or target_r >= len(next_rows):
        next_rows.append([[widget_id]])
        return normalize_weather_layout(next_rows)

    target_c = col_idx
    if (not row_emptied) and src_r == row_idx and col_emptied and src_c < target_c:
        target_c -= 1
    target_c = max(0, min(target_c, len(next_rows[target_r]) - 1))

    target_i = item_idx
    if (not col_emptied) and src_r == row_idx and src_c == col_idx and src_i < target_i:
        target_i -= 1
    target_i = max(0, min(target_i, len(next_rows[target_r][target_c])))
    next_rows[target_r][target_c].insert(target_i, widget_id)
    return normalize_weather_layout(next_rows)


def get_weather_cache_path() -> Path:
    cache_home = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    cache_dir = cache_home / "clockenstein-ng"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / "weather_cache.json"


def load_weather_cache() -> dict[str, dict[str, Any]]:
    path = get_weather_cache_path()
    if not path.is_file():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_weather_cache(snapshots: dict[str, dict[str, Any]]) -> None:
    path = get_weather_cache_path()
    tmp_path = path.with_name(f".weather_cache.{os.getpid()}.tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(snapshots, fh, ensure_ascii=False)
        os.replace(tmp_path, path)
    except OSError:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


_MAX_HTTP_JSON_BYTES = 5 * 1024 * 1024
_MAX_HTTP_TILE_BYTES = 2 * 1024 * 1024
_HTTP_CHUNK_BYTES = 64 * 1024
_DEFAULT_RAINVIEWER_HOST = "https://tilecache.rainviewer.com"
_SAFE_RAINVIEWER_PATH_RE = re.compile(r"^/[A-Za-z0-9_./-]+$")


def _validate_http_url(url: str, *, require_https: bool = True) -> str:
    """Validiert eine Netzwerk-URL auf erlaubtes Protokoll (standardmaessig nur HTTPS) ohne Zugangsdaten."""
    cleaned = str(url or "").strip()
    if not cleaned or any(ord(ch) < 32 or ch.isspace() for ch in cleaned):
        raise ValueError("Ungueltige oder leere HTTP-URL")
    parsed = urllib.parse.urlsplit(cleaned)
    allowed_schemes = ("https",) if require_https else ("https", "http")
    if parsed.scheme.lower() not in allowed_schemes:
        raise ValueError(f"Nicht erlaubtes URL-Protokoll: {parsed.scheme!r}")
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        raise ValueError("Ungueltiger Hostname oder eingebettete Zugangsdaten in URL")
    return cleaned


def _sanitize_rainviewer_host(raw_host: Any) -> str:
    """Prueft den externen RainViewer-Host gegen eine strikte HTTPS-Allowlist (*.rainviewer.com)."""
    if not isinstance(raw_host, str):
        return _DEFAULT_RAINVIEWER_HOST
    candidate = raw_host.strip().rstrip("/")
    if not candidate:
        return _DEFAULT_RAINVIEWER_HOST
    try:
        parsed = urllib.parse.urlsplit(candidate)
    except ValueError:
        return _DEFAULT_RAINVIEWER_HOST
    hostname = (parsed.hostname or "").lower()
    if (
        parsed.scheme.lower() != "https"
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or parsed.port not in (None, 443)
    ):
        return _DEFAULT_RAINVIEWER_HOST
    if hostname != "rainviewer.com" and not hostname.endswith(".rainviewer.com"):
        return _DEFAULT_RAINVIEWER_HOST
    return f"https://{hostname}"


def _sanitize_rainviewer_path(raw_path: Any) -> str | None:
    """Validiert einen RainViewer-Frame-Pfad gegen Pfad-Traversal und unerwartete Zeichen."""
    if not isinstance(raw_path, str):
        return None
    cleaned = raw_path.strip()
    if (
        not cleaned
        or len(cleaned) > 256
        or ".." in cleaned
        or "//" in cleaned
        or not _SAFE_RAINVIEWER_PATH_RE.match(cleaned)
    ):
        return None
    return cleaned


class _SafeWeatherRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Erlaubt HTTP-Weiterleitungen nur auf sichere HTTPS-Ziele ohne Protokoll-Downgrade."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        _validate_http_url(resolved, require_https=True)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


_WEATHER_URL_OPENER = urllib.request.build_opener(_SafeWeatherRedirectHandler())


def _read_bounded_response(resp: Any, max_bytes: int) -> bytes:
    """Liest eine HTTP-Antwort blockweise bis maximal max_bytes ein."""
    limit = max(1, int(max_bytes))
    content_length = resp.headers.get("Content-Length") if getattr(resp, "headers", None) else None
    if content_length is not None:
        try:
            declared_len = int(content_length)
        except (TypeError, ValueError):
            declared_len = -1
        if declared_len > limit:
            raise ValueError(f"HTTP-Antwort ueberschreitet Limit von {limit} Bytes")
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = resp.read(min(_HTTP_CHUNK_BYTES, limit - total + 1))
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise ValueError(f"HTTP-Antwort ueberschreitet Limit von {limit} Bytes")
        chunks.append(chunk)
    return b"".join(chunks)


def _http_get_json(url: str, timeout: float = 10.0, max_bytes: int = _MAX_HTTP_JSON_BYTES) -> Any:
    safe_url = _validate_http_url(url, require_https=True)
    req = urllib.request.Request(
        safe_url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with _WEATHER_URL_OPENER.open(req, timeout=timeout) as resp:
        raw = _read_bounded_response(resp, max_bytes).decode("utf-8", errors="replace")
        return json.loads(raw)


def get_wmo_meta(code: int, is_day: bool = True) -> dict[str, str]:
    c = int(code or 0)
    if c == 0:
        return {
            "label": "Klar" if is_day else "Klare Nacht",
            "emoji": "☀" if is_day else "☾",
            "icon_key": "sun" if is_day else "moon",
        }
    if c == 1:
        return {
            "label": "Überwiegend klar",
            "emoji": "☀" if is_day else "☾",
            "icon_key": "cloud-sun" if is_day else "moon",
        }
    if c == 2:
        return {
            "label": "Teilweise bewölkt",
            "emoji": "⛅" if is_day else "☁",
            "icon_key": "cloud-sun" if is_day else "cloud",
        }
    if c == 3:
        return {"label": "Bedeckt", "emoji": "☁", "icon_key": "cloud"}
    if c in (45, 48):
        return {
            "label": "Nebel" if c == 45 else "Nebel mit Reif",
            "emoji": "≡",
            "icon_key": "fog",
        }
    if c in (51, 53, 55):
        labels = {51: "Leichter Nieselregen", 53: "Nieselregen", 55: "Starker Nieselregen"}
        return {"label": labels[c], "emoji": "🌦", "icon_key": "drizzle"}
    if c in (56, 57, 66, 67):
        return {"label": "Gefrierender Regen", "emoji": "🌧", "icon_key": "rain"}
    if c in (61, 63, 65):
        labels = {61: "Leichter Regen", 63: "Regen", 65: "Starker Regen"}
        return {"label": labels[c], "emoji": "🌧", "icon_key": "rain"}
    if c in (71, 73, 75, 77):
        labels = {
            71: "Leichter Schneefall",
            73: "Schneefall",
            75: "Starker Schneefall",
            77: "Schneegriesel",
        }
        return {"label": labels[c], "emoji": "❄", "icon_key": "snow"}
    if c in (80, 81, 82):
        labels = {
            80: "Leichte Regenschauer",
            81: "Regenschauer",
            82: "Heftige Regenschauer",
        }
        return {"label": labels[c], "emoji": "🌦", "icon_key": "drizzle" if c == 80 else "rain"}
    if c in (85, 86):
        return {"label": "Schneeschauer", "emoji": "❄", "icon_key": "snow"}
    if c == 95:
        return {"label": "Gewitter", "emoji": "⛈", "icon_key": "thunder"}
    if c in (96, 99):
        return {"label": "Schweres Gewitter mit Hagel", "emoji": "⛈", "icon_key": "thunder"}
    return {"label": "Wechselhaft", "emoji": "⛅", "icon_key": "cloud-sun"}


def format_temp(celsius: float | None, unit: str = "celsius", with_unit: bool = True) -> str:
    if celsius is None or math.isnan(float(celsius)):
        return "—"
    val = float(celsius)
    if unit == "fahrenheit":
        num = round((val * 9.0) / 5.0 + 32.0)
        return f"{num}°F" if with_unit else f"{num}°"
    num = round(val)
    return f"{num}°C" if with_unit else f"{num}°"


def format_wind_dir(deg: float | None) -> str:
    if deg is None:
        return "—"
    dirs = ["N", "NO", "O", "SO", "S", "SW", "W", "NW"]
    idx = round((float(deg) % 360.0) / 45.0) % 8
    return dirs[idx]


def get_uv_meta(uv: float | None) -> tuple[str, str, str]:
    val = float(uv or 0.0)
    if val < 3:
        return ("Niedrig", "#1E8E5A", "Kein besonderer Schutz nötig.")
    if val < 6:
        return ("Mäßig", "#D97706", "Sonnenbrille und Sonnenschutz um die Mittagszeit.")
    if val < 8:
        return ("Hoch", "#EA580C", "Schatten zwischen 11 und 15 Uhr, LSF 30+ empfohlen.")
    if val < 11:
        return ("Sehr hoch", "#DC2626", "Direkte Mittagssonne meiden, Schutzkleidung & LSF 50+.")
    return ("Extrem", "#7C3AED", "Aufenthalt im Freien mittags möglichst vermeiden.")


def get_eaqi_meta(eaqi: float | None) -> tuple[str, str]:
    if eaqi is None:
        return ("Keine Daten", "#6B7280")
    val = float(eaqi)
    if val <= 20:
        return ("Sehr gut", "#10B981")
    if val <= 40:
        return ("Gut", "#65A30D")
    if val <= 60:
        return ("Mäßig", "#D97706")
    if val <= 80:
        return ("Schlecht", "#EA580C")
    if val <= 100:
        return ("Sehr schlecht", "#DC2626")
    return ("Extrem schlecht", "#7C3AED")


WEATHER_ABBR_HELP: dict[str, str] = {
    "EAQI": (
        "EAQI (Europäischer Luftqualitätsindex): Einheitliche EU-Skala von 0 (Sehr gut) "
        "bis 100+ (Sehr schlecht), berechnet aus Feinstaub, Ozon und Stickstoffdioxid."
    ),
    "PM2.5": (
        "PM2.5 (Feinstaub ≤ 2,5 µm): Sehr feine Partikel (z. B. aus Verkehr, Heizung, Industrie), "
        "die tief in die Lunge gelangen können. Einheit: µg/m³ (Mikrogramm pro Kubikmeter Luft)."
    ),
    "PM10": (
        "PM10 (Feinstaub ≤ 10 µm): Schwebstaubpartikel (z. B. Straßenabrieb, Pollen, Rauch), "
        "die bis in die oberen Atemwege eindringen können. Einheit: µg/m³."
    ),
    "O₃": (
        "O₃ (Bodennahes Ozon): Reizgas, das besonders bei starker Sonneneinstrahlung entsteht "
        "und in höheren Konzentrationen Atemwege und Augen reizen kann. Einheit: µg/m³."
    ),
    "NO₂": (
        "NO₂ (Stickstoffdioxid): Verbrennungsabgas (vor allem aus Straßenverkehr und Heizungen), "
        "das die Atemwege belasten kann. Einheit: µg/m³."
    ),
    "UV": (
        "UV-Index (Ultraviolett-Index): Maß für die sonnenbrandwirksame UV-Strahlung "
        "(0–2 niedrig, 3–5 mäßig, 6–7 hoch, 8–10 sehr hoch, 11+ extrem)."
    ),
    "HPA": (
        "hPa (Hektopascal): Einheit für den Luftdruck auf Meereshöhe. Normaldruck liegt bei "
        "ca. 1013 hPa; steigender Druck deutet meist auf ruhigeres, fallender auf wechselhafteres Wetter hin."
    ),
    "HT": "H / T: Prognostizierte Tageshöchst- (H) und Tagestiefsttemperatur (T).",
    "MM": "mm (Millimeter Niederschlag): Entspricht 1 Liter Regen pro Quadratmeter Bodenfläche.",
    "WIND": (
        "Windgeschwindigkeit in km/h (Kilometer pro Stunde), Windrichtung "
        "(N = Nord, NO = Nordost, O = Ost, SO = Südost, S = Süd, SW = Südwest, W = West, NW = Nordwest) "
        "und maximale Windböen."
    ),
    "MODEL": (
        "DWD ICON (Icosahedral Nonhydrostatic): Hochauflösendes Wettervorhersagemodell des "
        "Deutschen Wetterdienstes (DWD), bereitgestellt über Open-Meteo."
    ),
    "POLLEN": (
        "Pollenkonzentration in der Luft (Pollenkörner pro Kubikmeter): "
        "Keine (< 1), Gering (1–14), Mäßig (15–59), Hoch (60–149), Sehr hoch (≥ 150)."
    ),
}


def _with_tooltip(widget: Gtk.Widget, text: str) -> Gtk.Widget:
    """Kapselt Container/Labels in eine unsichtbare EventBox fuer zuverlaessige Hover-Tooltips."""
    ev = Gtk.EventBox()
    ev.set_visible_window(False)
    ev.set_tooltip_text(text)
    ev.add(widget)
    return ev


def get_pollen_meta(value: float | None) -> tuple[str, str]:
    if value is None:
        return ("Keine Daten", "#6B7280")
    v = float(value)
    if v < 1:
        return ("Keine", "#6B7280")
    if v < 15:
        return ("Gering", "#1E8E5A")
    if v < 60:
        return ("Mäßig", "#D97706")
    if v < 150:
        return ("Hoch", "#EA580C")
    return ("Sehr hoch", "#DC2626")


def get_alert_severity_meta(severity: str) -> tuple[str, str]:
    sev = str(severity or "moderate").lower()
    if sev == "extreme":
        return ("Extrem", "#991B1B")
    if sev == "severe":
        return ("Stark", "#DC2626")
    if sev == "moderate":
        return ("Markant", "#D97706")
    return ("Hinweis", "#2563EB")


def alert_meets_min_severity(severity: str, min_severity: str) -> bool:
    return SEVERITY_RANK.get(str(severity).lower(), 1) >= SEVERITY_RANK.get(
        str(min_severity).lower(), 2
    )


_SYNODIC_MONTH_DAYS = 29.530588853
_NEW_MOON_EPOCH_TS = datetime(2000, 1, 6, 18, 14, 0, tzinfo=timezone.utc).timestamp()


def get_moon_phase_info(
    date_iso: str | None = None,
    latitude: float | None = None,
    utc_offset_seconds: int = 0,
    is_today: bool = True,
) -> dict[str, Any]:
    """Astronomische Mondphase, Beleuchtung (%), Hemisphaere und naechster Voll-/Neumond."""
    try:
        if is_today:
            target_ts = datetime.now(timezone.utc).timestamp()
        elif date_iso and len(date_iso) >= 10:
            y, m, d = [int(p) for p in date_iso[:10].split("-")]
            target_ts = (
                datetime(y, m, d, 12, 0, 0, tzinfo=timezone.utc).timestamp()
                - float(utc_offset_seconds)
            )
        else:
            target_ts = datetime.now(timezone.utc).timestamp()
    except (ValueError, TypeError):
        target_ts = datetime.now(timezone.utc).timestamp()

    days_since_new = (target_ts - _NEW_MOON_EPOCH_TS) / 86400.0
    age_days = days_since_new % _SYNODIC_MONTH_DAYS
    phase = age_days / _SYNODIC_MONTH_DAYS
    illumination = round(((1.0 - math.cos(2.0 * math.pi * phase)) / 2.0) * 100.0)

    if phase < 0.035 or phase >= 0.965:
        label = "Neumond"
    elif phase < 0.215:
        label = "Zunehmende Sichel"
    elif phase < 0.285:
        label = "Erstes Viertel"
    elif phase < 0.465:
        label = "Zunehmender Mond"
    elif phase < 0.535:
        label = "Vollmond"
    elif phase < 0.715:
        label = "Abnehmender Mond"
    elif phase < 0.785:
        label = "Letztes Viertel"
    else:
        label = "Abnehmende Sichel"

    days_to_full = max(1, round(((0.5 - phase) % 1.0) * _SYNODIC_MONTH_DAYS))
    days_to_new = max(1, round(((1.0 - phase) % 1.0) * _SYNODIC_MONTH_DAYS))

    if 0.465 <= phase <= 0.535:
        next_milestone = "Heute Vollmond"
    elif phase < 0.035 or phase >= 0.965:
        next_milestone = "Heute Neumond"
    elif days_to_full <= days_to_new:
        next_milestone = f"Vollmond in {days_to_full} {'Tag' if days_to_full == 1 else 'Tagen'}"
    else:
        next_milestone = f"Neumond in {days_to_new} {'Tag' if days_to_new == 1 else 'Tagen'}"

    southern = bool(latitude is not None and float(latitude) < 0.0)
    hemisphere_label = "Südhalbkugel" if southern else "Nordhalbkugel"

    return {
        "phase": phase,
        "age_days": age_days,
        "illumination": illumination,
        "label": label,
        "next_milestone": next_milestone,
        "southern_hemisphere": southern,
        "hemisphere_label": hemisphere_label,
    }


# ------------------------------------------------------------------
# CAIRO-VEKTOR-WIDGETS (Wetter-Icons, Mondphase, Regen-, Tageslicht- & Temp-Balken)
# ------------------------------------------------------------------
def _rounded_bar(cr: Any, x: float, y: float, w: float, h: float, r: float) -> None:
    if w <= 0 or h <= 0:
        return
    rad = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - rad, y + rad, rad, -math.pi / 2.0, 0.0)
    cr.arc(x + w - rad, y + h - rad, rad, 0.0, math.pi / 2.0)
    cr.arc(x + rad, y + h - rad, rad, math.pi / 2.0, math.pi)
    cr.arc(x + rad, y + rad, rad, math.pi, 3.0 * math.pi / 2.0)
    cr.close_path()


class WeatherIconWidget(Gtk.DrawingArea):
    """Scharfe farbige Cairo-Vektor-Wettericons (1:1 zur Lucide-Vorschau, ohne Emoji-Fehler)."""

    def __init__(self, icon_key: str, size: int = 22) -> None:
        super().__init__()
        self._icon_key = icon_key
        self._size = size
        self.set_size_request(size, size)
        self.set_valign(Gtk.Align.CENTER)
        self.set_halign(Gtk.Align.CENTER)
        self.connect("draw", self._on_draw)

    def _draw_cloud(self, cr: Any, cx: float, cy: float, scale: float, color: tuple[float, float, float]) -> None:
        if scale <= 1e-4:
            return
        cr.save()
        cr.translate(cx, cy)
        cr.scale(scale, scale)
        cr.set_source_rgb(*color)
        # Sanfte stilisierte Wolke aus 3 Kreisen + Basis
        cr.new_path()
        cr.arc(-3.6, 1.4, 3.3, 0, 2 * math.pi)
        cr.new_sub_path()
        cr.arc(0.4, -0.8, 4.3, 0, 2 * math.pi)
        cr.new_sub_path()
        cr.arc(4.2, 1.6, 3.0, 0, 2 * math.pi)
        cr.fill()
        _rounded_bar(cr, -4.6, 0.6, 9.8, 4.1, 2.0)
        cr.fill()
        cr.restore()

    def _draw_sun_disc(self, cr: Any, cx: float, cy: float, radius: float, rays: bool = True) -> None:
        cr.save()
        cr.set_source_rgb(0.961, 0.620, 0.043)  # #F59E0B Amber
        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.fill()
        if rays:
            cr.set_line_width(max(1.2, radius * 0.28))
            cr.set_line_cap(1)  # CAIRO_LINE_CAP_ROUND
            for i in range(8):
                ang = i * math.pi / 4.0
                r1 = radius * 1.42
                r2 = radius * 1.92
                cr.move_to(cx + math.cos(ang) * r1, cy + math.sin(ang) * r1)
                cr.line_to(cx + math.cos(ang) * r2, cy + math.sin(ang) * r2)
            cr.stroke()
        cr.restore()

    def _on_draw(self, widget: Gtk.Widget, cr: Any) -> bool:
        alloc = widget.get_allocation()
        if alloc.width <= 0 or alloc.height <= 0:
            return False
        s = float(min(alloc.width, alloc.height))
        cx = alloc.width / 2.0
        cy = alloc.height / 2.0
        u = s / 24.0
        key = self._icon_key
        cr.set_line_cap(1)
        cr.set_line_join(1)

        if key == "sun":
            self._draw_sun_disc(cr, cx, cy, 4.6 * u, rays=True)
        elif key == "moon":
            cr.save()
            cr.set_source_rgb(0.506, 0.549, 0.973)  # #818CF8 Indigo
            cr.arc(cx, cy, 6.8 * u, 0.35 * math.pi, 1.78 * math.pi)
            cr.arc_negative(cx + 3.2 * u, cy - 2.2 * u, 5.4 * u, 1.55 * math.pi, 0.55 * math.pi)
            cr.close_path()
            cr.fill()
            cr.restore()
        elif key == "cloud-sun":
            self._draw_sun_disc(cr, cx + 3.6 * u, cy - 3.6 * u, 3.2 * u, rays=True)
            self._draw_cloud(cr, cx - 1.2 * u, cy + 2.2 * u, 0.95 * u, (0.580, 0.639, 0.722))
        elif key == "cloud":
            self._draw_cloud(cr, cx, cy + 0.5 * u, 1.12 * u, (0.580, 0.639, 0.722))
        elif key == "fog":
            self._draw_cloud(cr, cx, cy - 2.5 * u, 0.92 * u, (0.580, 0.639, 0.722))
            cr.set_source_rgb(0.580, 0.639, 0.722)
            cr.set_line_width(max(1.4, 1.7 * u))
            for idx, (x1, x2, dy) in enumerate([(-6.5, 6.5, 4.0), (-5.0, 5.5, 7.0), (-3.5, 4.0, 9.8)]):
                cr.move_to(cx + x1 * u, cy + dy * u)
                cr.line_to(cx + x2 * u, cy + dy * u)
            cr.stroke()
        elif key == "drizzle":
            self._draw_cloud(cr, cx, cy - 2.8 * u, 0.96 * u, (0.580, 0.639, 0.722))
            cr.set_source_rgb(0.220, 0.741, 0.973)  # #38BDF8 Sky-400
            cr.set_line_width(max(1.5, 1.8 * u))
            for dx in (-3.2, 2.2):
                cr.move_to(cx + dx * u, cy + 3.4 * u)
                cr.line_to(cx + (dx - 1.3) * u, cy + 7.2 * u)
            cr.stroke()
        elif key == "rain":
            self._draw_cloud(cr, cx, cy - 3.0 * u, 0.96 * u, (0.486, 0.545, 0.635))
            cr.set_source_rgb(0.055, 0.647, 0.914)  # #0EA5E9 Sky-500
            cr.set_line_width(max(1.5, 1.85 * u))
            for dx in (-4.4, 0.0, 4.4):
                cr.move_to(cx + dx * u, cy + 3.0 * u)
                cr.line_to(cx + (dx - 1.8) * u, cy + 8.6 * u)
            cr.stroke()
        elif key == "snow":
            self._draw_cloud(cr, cx, cy - 3.0 * u, 0.96 * u, (0.580, 0.639, 0.722))
            cr.set_source_rgb(0.490, 0.827, 0.988)  # #7DD3FC Sky-300
            for sx, sy in [(-4.2, 5.2), (0.0, 7.6), (4.2, 5.2)]:
                cr.arc(cx + sx * u, cy + sy * u, max(1.3, 1.55 * u), 0, 2 * math.pi)
                cr.fill()
        elif key == "thunder":
            self._draw_cloud(cr, cx, cy - 3.4 * u, 0.96 * u, (0.392, 0.455, 0.545))
            cr.set_source_rgb(0.961, 0.620, 0.043)  # #F59E0B Amber
            cr.new_path()
            cr.move_to(cx + 0.6 * u, cy + 1.5 * u)
            cr.line_to(cx - 2.4 * u, cy + 6.0 * u)
            cr.line_to(cx + 0.3 * u, cy + 6.0 * u)
            cr.line_to(cx - 1.4 * u, cy + 10.6 * u)
            cr.line_to(cx + 3.0 * u, cy + 4.8 * u)
            cr.line_to(cx + 0.4 * u, cy + 4.8 * u)
            cr.close_path()
            cr.fill()
        elif key in ("sunrise", "sunset"):
            col = (0.961, 0.620, 0.043) if key == "sunrise" else (0.976, 0.451, 0.086)
            cr.set_source_rgb(*col)
            cr.set_line_width(max(1.3, 1.6 * u))
            # Horizontlinie
            cr.move_to(cx - 8.0 * u, cy + 4.2 * u)
            cr.line_to(cx + 8.0 * u, cy + 4.2 * u)
            cr.stroke()
            # Halb-Sonne ueber Horizont
            cr.arc(cx, cy + 4.2 * u, 4.5 * u, math.pi, 2.0 * math.pi)
            cr.fill()
            # Kleiner Pfeil oben (Aufgang hoch / Untergang runter)
            cr.move_to(cx, cy - 7.8 * u)
            cr.line_to(cx, cy - 2.5 * u)
            if key == "sunrise":
                cr.move_to(cx - 2.6 * u, cy - 5.2 * u)
                cr.line_to(cx, cy - 7.8 * u)
                cr.line_to(cx + 2.6 * u, cy - 5.2 * u)
            else:
                cr.move_to(cx - 2.6 * u, cy - 5.0 * u)
                cr.line_to(cx, cy - 2.5 * u)
                cr.line_to(cx + 2.6 * u, cy - 5.0 * u)
            cr.stroke()
        else:
            self._draw_cloud(cr, cx, cy, 1.0 * u, (0.580, 0.639, 0.722))
        return False


class MoonPhaseWidget(Gtk.DrawingArea):
    """Praezise Cairo-Vektorzeichnung der aktuellen Mondphase (Nord- & Suedhalbkugel)."""

    def __init__(
        self,
        phase: float,
        illumination: int,
        size: int = 38,
        southern_hemisphere: bool = False,
    ) -> None:
        super().__init__()
        self._phase = float(phase) % 1.0
        self._illumination = int(illumination)
        self._southern_hemisphere = bool(southern_hemisphere)
        self.set_size_request(size, size)
        self.set_valign(Gtk.Align.CENTER)
        self.set_halign(Gtk.Align.CENTER)
        self.connect("draw", self._on_draw)

    def _on_draw(self, widget: Gtk.Widget, cr: Any) -> bool:
        alloc = widget.get_allocation()
        if alloc.width <= 0 or alloc.height <= 0:
            return False
        s = float(min(alloc.width, alloc.height))
        cx = alloc.width / 2.0
        cy = alloc.height / 2.0
        r = max(4.0, s * 0.42)

        dark_col = (0.145, 0.192, 0.255)  # #253141 Deep Moon Shadow
        lit_col = (0.992, 0.902, 0.541)   # #FDE68A Warm Moon Gold

        # 1. Dunkle Grundscheibe
        cr.arc(cx, cy, r, 0, 2.0 * math.pi)
        cr.set_source_rgb(*dark_col)
        cr.fill()

        # 2. Beleuchtete Flaeche exakt innerhalb der Mondscheibe clippen
        cr.save()
        cr.arc(cx, cy, r - 0.4, 0, 2.0 * math.pi)
        cr.clip()
        if self._illumination >= 99:
            cr.set_source_rgb(*lit_col)
            cr.rectangle(cx - r, cy - r, 2.0 * r, 2.0 * r)
            cr.fill()
        elif self._illumination > 1:
            k = math.cos(2.0 * math.pi * self._phase)
            # Nordhalbkugel: zunehmend rechts, abnehmend links;
            # Suedhalbkugel (z. B. Rio de Janeiro): spiegelverkehrt (zunehmend links, abnehmend rechts)
            lit_on_right = (self._phase < 0.5) ^ self._southern_hemisphere
            cr.set_source_rgb(*lit_col)
            if lit_on_right:
                cr.rectangle(cx, cy - r, r + 1.0, 2.0 * r)
            else:
                cr.rectangle(cx - r - 1.0, cy - r, r + 1.0, 2.0 * r)
            cr.fill()
            # Terminator-Ellipse (Sichel ausstanzen oder gibbous erweitern)
            rx = abs(k) * r
            if rx > 0.35:
                cr.save()
                cr.translate(cx, cy)
                cr.scale(rx / r, 1.0)
                cr.arc(0.0, 0.0, r, 0, 2.0 * math.pi)
                if k > 0.0:
                    cr.set_source_rgb(*dark_col)
                else:
                    cr.set_source_rgb(*lit_col)
                cr.fill()
                cr.restore()
        cr.restore()

        # 3. Dezenter Aussenrand
        cr.arc(cx, cy, r, 0, 2.0 * math.pi)
        cr.set_source_rgba(0.580, 0.639, 0.722, 0.65)
        cr.set_line_width(1.1 if s >= 26.0 else 0.85)
        cr.stroke()
        return False


class MiniProgressBarWidget(Gtk.DrawingArea):
    """Schlanker runder Cairo-Fortschrittsbalken (Tageslicht-Amber oder Regen-Blau)."""

    def __init__(
        self,
        fraction: float,
        fill_rgb: tuple[float, float, float],
        height: int = 6,
    ) -> None:
        super().__init__()
        self._fraction = max(0.0, min(1.0, float(fraction)))
        self._fill_rgb = fill_rgb
        self.set_size_request(24, height)
        self.set_hexpand(True)
        self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self._on_draw)

    def _on_draw(self, widget: Gtk.Widget, cr: Any) -> bool:
        alloc = widget.get_allocation()
        if alloc.width <= 0 or alloc.height <= 0:
            return False
        w = float(alloc.width)
        h = float(alloc.height)
        ctx = widget.get_style_context()
        fg = ctx.get_color(Gtk.StateFlags.NORMAL)
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.14)
        _rounded_bar(cr, 0.0, 0.0, w, h, h / 2.0)
        cr.fill()
        if self._fraction > 0.0:
            fw = max(h, w * self._fraction)
            cr.set_source_rgb(*self._fill_rgb)
            _rounded_bar(cr, 0.0, 0.0, min(w, fw), h, h / 2.0)
            cr.fill()
        return False


class TempRangeBarWidget(Gtk.DrawingArea):
    """Proportionaler Min-Max-Temperaturbalken fuer die 7-Tage-Vorhersage."""

    def __init__(self, day_min: float, day_max: float, week_min: float, week_max: float) -> None:
        super().__init__()
        span = max(1.0, float(week_max) - float(week_min))
        self._left = max(0.0, min(1.0, (float(day_min) - float(week_min)) / span))
        self._width = max(0.06, min(1.0 - self._left, (float(day_max) - float(day_min)) / span))
        self.set_size_request(90, 7)
        self.set_hexpand(True)
        self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self._on_draw)

    def _on_draw(self, widget: Gtk.Widget, cr: Any) -> bool:
        alloc = widget.get_allocation()
        if alloc.width <= 0 or alloc.height <= 0:
            return False
        w = float(alloc.width)
        h = float(alloc.height)
        ctx = widget.get_style_context()
        fg = ctx.get_color(Gtk.StateFlags.NORMAL)
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.14)
        _rounded_bar(cr, 0.0, 0.0, w, h, h / 2.0)
        cr.fill()
        sx = w * self._left
        sw = max(h, w * self._width)
        if sx + sw > w:
            sx = max(0.0, w - sw)
        cr.set_source_rgb(0.118, 0.557, 0.353)  # #1E8E5A Emerald
        _rounded_bar(cr, sx, 0.0, sw, h, h / 2.0)
        cr.fill()
        return False


class AirQualityScaleWidget(Gtk.DrawingArea):
    """Farbskala fuer die Luftqualitaet (Sehr gut -> Sehr schlecht) mit beweglichem Marker."""

    def __init__(self, eaqi: float | None) -> None:
        super().__init__()
        self._eaqi = float(eaqi) if eaqi is not None else None
        self.set_size_request(120, 18)
        self.set_hexpand(True)
        self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self._on_draw)

    @staticmethod
    def _color_for_eaqi(val: float) -> tuple[float, float, float]:
        if val <= 20.0:
            return (0.063, 0.725, 0.506)  # #10B981 Emerald
        if val <= 40.0:
            return (0.518, 0.800, 0.086)  # #84CC16 Lime
        if val <= 60.0:
            return (0.961, 0.620, 0.043)  # #F59E0B Amber
        if val <= 80.0:
            return (0.976, 0.451, 0.086)  # #F97316 Orange
        return (0.863, 0.149, 0.149)      # #DC2626 Red

    _SCALE_STOPS: tuple[tuple[float, float, float, float], ...] = (
        (0.00, 0.063, 0.725, 0.506),  # Sehr gut (#10B981)
        (0.25, 0.518, 0.800, 0.086),  # Gut (#84CC16)
        (0.50, 0.961, 0.620, 0.043),  # Maessig (#F59E0B)
        (0.75, 0.976, 0.451, 0.086),  # Schlecht (#F97316)
        (1.00, 0.863, 0.149, 0.149),  # Sehr schlecht (#DC2626)
    )

    @classmethod
    def _sample_gradient(cls, t: float) -> tuple[float, float, float]:
        t = max(0.0, min(1.0, t))
        stops = cls._SCALE_STOPS
        for idx in range(len(stops) - 1):
            p0, r0, g0, b0 = stops[idx]
            p1, r1, g1, b1 = stops[idx + 1]
            if t <= p1:
                local = 0.0 if p1 <= p0 else (t - p0) / (p1 - p0)
                return (
                    r0 + (r1 - r0) * local,
                    g0 + (g1 - g0) * local,
                    b0 + (b1 - b0) * local,
                )
        _, r_end, g_end, b_end = stops[-1]
        return (r_end, g_end, b_end)

    def _on_draw(self, widget: Gtk.Widget, cr: Any) -> bool:
        alloc = widget.get_allocation()
        if alloc.width <= 0 or alloc.height <= 0:
            return False
        w = float(alloc.width)
        h = float(alloc.height)
        pad = 7.0
        bar_w = max(20.0, w - 2.0 * pad)
        bar_h = 8.0
        bar_y = (h - bar_h) / 2.0

        # Sanfter Farbverlauf ohne direkte pycairo-LinearGradient-Abhaengigkeit
        cr.save()
        _rounded_bar(cr, pad, bar_y, bar_w, bar_h, bar_h / 2.0)
        cr.clip()
        steps = 64
        step_w = bar_w / float(steps)
        for i in range(steps):
            t = (i + 0.5) / float(steps)
            r, g, b = self._sample_gradient(t)
            cr.set_source_rgb(r, g, b)
            cr.rectangle(pad + i * step_w, bar_y, step_w + 0.75, bar_h)
            cr.fill()
        cr.restore()

        if self._eaqi is not None:
            frac = max(0.0, min(1.0, self._eaqi / 100.0))
            mx = pad + frac * bar_w
            my = h / 2.0

            ctx = widget.get_style_context()
            fg = ctx.get_color(Gtk.StateFlags.NORMAL)
            is_dark = (0.299 * fg.red + 0.587 * fg.green + 0.114 * fg.blue) > 0.5

            # Weicher Schatten
            cr.arc(mx, my + 0.6, 7.2, 0, 2.0 * math.pi)
            cr.set_source_rgba(0.0, 0.0, 0.0, 0.35 if is_dark else 0.28)
            cr.fill()

            # Theme-angepasster Aussenring (dunkel im Dark-Theme, weiss im Light-Theme)
            cr.arc(mx, my, 6.4, 0, 2.0 * math.pi)
            if is_dark:
                cr.set_source_rgb(0.11, 0.13, 0.16)
            else:
                cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.fill()
            if is_dark:
                cr.arc(mx, my, 6.4, 0, 2.0 * math.pi)
                cr.set_source_rgba(0.88, 0.91, 0.95, 0.55)
                cr.set_line_width(1.0)
                cr.stroke()

            # Farbiger Kern passend zum aktuellen EAQI-Wert
            cr.arc(mx, my, 4.2, 0, 2.0 * math.pi)
            cr.set_source_rgb(*self._color_for_eaqi(self._eaqi))
            cr.fill()

        return False


class UvIndexScaleWidget(Gtk.DrawingArea):
    """Farbskala fuer den UV-Index (0 Niedrig -> 11+ Extrem) mit beweglichem Marker."""

    _SCALE_STOPS: tuple[tuple[float, float, float, float], ...] = (
        (0.00, 0.063, 0.725, 0.506),  # Niedrig (#10B981)
        (0.27, 0.918, 0.702, 0.031),  # Maessig (#EAB308)
        (0.55, 0.976, 0.451, 0.086),  # Hoch (#F97316)
        (0.78, 0.863, 0.149, 0.149),  # Sehr hoch (#DC2626)
        (1.00, 0.486, 0.227, 0.929),  # Extrem (#7C3AED)
    )

    def __init__(self, value: float, max_value: float | None = None) -> None:
        super().__init__()
        self._value = max(0.0, float(value))
        self._max_value = max(0.0, float(max_value)) if max_value is not None else None
        self.set_size_request(120, 18)
        self.set_hexpand(True)
        self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self._on_draw)

    @staticmethod
    def _color_for_uv(val: float) -> tuple[float, float, float]:
        if val < 3.0:
            return (0.063, 0.725, 0.506)  # #10B981
        if val < 6.0:
            return (0.918, 0.702, 0.031)  # #EAB308
        if val < 8.0:
            return (0.976, 0.451, 0.086)  # #F97316
        if val < 11.0:
            return (0.863, 0.149, 0.149)  # #DC2626
        return (0.486, 0.227, 0.929)      # #7C3AED

    @classmethod
    def _sample_gradient(cls, t: float) -> tuple[float, float, float]:
        t = max(0.0, min(1.0, t))
        stops = cls._SCALE_STOPS
        for idx in range(len(stops) - 1):
            p0, r0, g0, b0 = stops[idx]
            p1, r1, g1, b1 = stops[idx + 1]
            if t <= p1:
                local = 0.0 if p1 <= p0 else (t - p0) / (p1 - p0)
                return (
                    r0 + (r1 - r0) * local,
                    g0 + (g1 - g0) * local,
                    b0 + (b1 - b0) * local,
                )
        _, r_end, g_end, b_end = stops[-1]
        return (r_end, g_end, b_end)

    def _on_draw(self, widget: Gtk.Widget, cr: Any) -> bool:
        alloc = widget.get_allocation()
        if alloc.width <= 0 or alloc.height <= 0:
            return False
        w = float(alloc.width)
        h = float(alloc.height)
        pad = 7.0
        bar_w = max(20.0, w - 2.0 * pad)
        bar_h = 8.0
        bar_y = (h - bar_h) / 2.0

        cr.save()
        _rounded_bar(cr, pad, bar_y, bar_w, bar_h, bar_h / 2.0)
        cr.clip()
        steps = 64
        step_w = bar_w / float(steps)
        for i in range(steps):
            t = (i + 0.5) / float(steps)
            r, g, b = self._sample_gradient(t)
            cr.set_source_rgb(r, g, b)
            cr.rectangle(pad + i * step_w, bar_y, step_w + 0.75, bar_h)
            cr.fill()
        cr.restore()

        # Optionaler Tagesmaximum-Strich, wenn Max deutlich ueber dem aktuellen Wert liegt
        if self._max_value is not None and self._max_value > self._value + 0.35:
            max_frac = max(0.0, min(1.0, self._max_value / 11.0))
            tx = pad + max_frac * bar_w
            ctx = widget.get_style_context()
            fg = ctx.get_color(Gtk.StateFlags.NORMAL)
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.75)
            cr.set_line_width(2.0)
            cr.move_to(tx, (h - 13.0) / 2.0)
            cr.line_to(tx, (h + 13.0) / 2.0)
            cr.stroke()

        frac = max(0.0, min(1.0, self._value / 11.0))
        mx = pad + frac * bar_w
        my = h / 2.0

        ctx = widget.get_style_context()
        fg = ctx.get_color(Gtk.StateFlags.NORMAL)
        is_dark = (0.299 * fg.red + 0.587 * fg.green + 0.114 * fg.blue) > 0.5

        # Weicher Schatten
        cr.arc(mx, my + 0.6, 7.2, 0, 2.0 * math.pi)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.35 if is_dark else 0.28)
        cr.fill()

        # Theme-angepasster Aussenring (dunkel im Dark-Theme, weiss im Light-Theme)
        cr.arc(mx, my, 6.4, 0, 2.0 * math.pi)
        if is_dark:
            cr.set_source_rgb(0.11, 0.13, 0.16)
        else:
            cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.fill()
        if is_dark:
            cr.arc(mx, my, 6.4, 0, 2.0 * math.pi)
            cr.set_source_rgba(0.88, 0.91, 0.95, 0.55)
            cr.set_line_width(1.0)
            cr.stroke()

        # Farbiger Kern passend zum UV-Wert
        cr.arc(mx, my, 4.2, 0, 2.0 * math.pi)
        cr.set_source_rgb(*self._color_for_uv(self._value))
        cr.fill()
        return False


# ------------------------------------------------------------------
# WETTERRADAR (RainViewer Live-Niederschlagsradar + CARTO Basemap)
# ------------------------------------------------------------------
_RADAR_MIN_ZOOM = 4
_RADAR_MAX_ZOOM = 10
_RADAR_DEFAULT_ZOOM = 7
_RADAR_MAX_TILE_ZOOM = 7
_RADAR_TILE_SIZE = 256
_RADAR_META_TTL_SEC = 300.0
_RADAR_MAX_CACHED_TILES = 240
_RADAR_TILE_RETRY_COOLDOWN_SEC = 30.0
_RADAR_TILE_WORKERS = 4

_RADAR_META_LOCK = threading.Lock()
_RADAR_META_CACHE: dict[str, Any] | None = None
_RADAR_TILE_LOCK = threading.Lock()
_RADAR_TILE_CACHE: dict[str, GdkPixbuf.Pixbuf] = {}
_RADAR_TILE_FAILED_AT: dict[str, float] = {}
_RADAR_TILE_INFLIGHT: set[str] = set()
_RADAR_TILE_EXECUTOR: ThreadPoolExecutor | None = None


def _get_radar_tile_executor() -> ThreadPoolExecutor:
    """Liefert den begrenzten Worker-Pool fuer Radar- und Basemap-Kachelabrufe."""
    global _RADAR_TILE_EXECUTOR
    with _RADAR_TILE_LOCK:
        if _RADAR_TILE_EXECUTOR is None:
            _RADAR_TILE_EXECUTOR = ThreadPoolExecutor(
                max_workers=_RADAR_TILE_WORKERS,
                thread_name_prefix="clockenstein-radar-tile",
            )
        return _RADAR_TILE_EXECUTOR


def _clear_radar_tile_failures() -> None:
    """Entfernt gespeicherte Fehler-Cooldowns (z. B. beim manuellen Neu-Laden)."""
    with _RADAR_TILE_LOCK:
        _RADAR_TILE_FAILED_AT.clear()


def _radar_clamp_lat(lat: float) -> float:
    return max(-85.0511, min(85.0511, float(lat)))


def _radar_wrap_lon(lon: float) -> float:
    return ((float(lon) + 180.0) % 360.0) - 180.0


def _radar_latlon_to_world_px(lat: float, lon: float, zoom: int) -> tuple[float, float]:
    clamped = _radar_clamp_lat(lat)
    sin_lat = math.sin(math.radians(clamped))
    world_size = float(_RADAR_TILE_SIZE * (1 << zoom))
    x = ((lon + 180.0) / 360.0) * world_size
    y = (0.5 - math.log((1.0 + sin_lat) / (1.0 - sin_lat)) / (4.0 * math.pi)) * world_size
    return (x, y)


def _radar_world_px_to_latlon(wx: float, wy: float, zoom: int) -> tuple[float, float]:
    world_size = float(_RADAR_TILE_SIZE * (1 << zoom))
    lon = _radar_wrap_lon((wx / world_size) * 360.0 - 180.0)
    n = math.pi - (2.0 * math.pi * wy) / world_size
    lat = _radar_clamp_lat(math.degrees(math.atan(0.5 * (math.exp(n) - math.exp(-n)))))
    return (lat, lon)


def _radar_basemap_url(z: int, x: int, y: int, is_dark: bool) -> str:
    if is_dark:
        return (
            "https://services.arcgisonline.com/ArcGIS/rest/services/"
            f"Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}"
        )
    return f"https://tile.openstreetmap.de/{z}/{x}/{y}.png"


def _radar_dark_ref_url(z: int, x: int, y: int) -> str:
    return (
        "https://services.arcgisonline.com/ArcGIS/rest/services/"
        f"Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}"
    )


def _radar_overlay_url(host: str, path: str, z: int, x: int, y: int) -> str:
    safe_host = _sanitize_rainviewer_host(host)
    safe_path = _sanitize_rainviewer_path(path)
    if safe_path is None:
        return ""
    return f"{safe_host}{safe_path}/{_RADAR_TILE_SIZE}/{z}/{x}/{y}/2/1_1.png"


def _format_radar_frame_hhmm(unix_ts: int) -> str:
    try:
        dt = datetime.fromtimestamp(int(unix_ts))
        return dt.strftime("%H:%M Uhr")
    except Exception:
        return "—"


def _format_radar_relative_age(unix_ts: int, is_nowcast: bool = False) -> str:
    diff_min = round((float(unix_ts) - time.time()) / 60.0)
    if is_nowcast and diff_min > 2:
        return f"+{diff_min} Min."
    if abs(diff_min) <= 12:
        return "Aktuell"
    if diff_min < 0:
        return f"{diff_min} Min."
    return f"+{diff_min} Min."


def fetch_rainviewer_meta(force: bool = False) -> dict[str, Any]:
    global _RADAR_META_CACHE
    with _RADAR_META_LOCK:
        if (
            not force
            and _RADAR_META_CACHE is not None
            and (time.time() - float(_RADAR_META_CACHE.get("fetched_at", 0.0))) < _RADAR_META_TTL_SEC
        ):
            return _RADAR_META_CACHE

    data = _http_get_json("https://api.rainviewer.com/public/weather-maps.json", timeout=8.0)
    if not isinstance(data, dict):
        raise ValueError("Ungueltiges RainViewer-Antwortformat")
    host = _sanitize_rainviewer_host(data.get("host"))
    radar_block = data.get("radar") if isinstance(data.get("radar"), dict) else {}
    frames: list[dict[str, Any]] = []
    for item in radar_block.get("past") or []:
        if isinstance(item, dict):
            safe_path = _sanitize_rainviewer_path(item.get("path"))
            if safe_path:
                frames.append(
                    {
                        "time": int(item.get("time", 0)),
                        "path": safe_path,
                        "is_nowcast": False,
                    }
                )
    for item in radar_block.get("nowcast") or []:
        if isinstance(item, dict):
            safe_path = _sanitize_rainviewer_path(item.get("path"))
            if safe_path:
                frames.append(
                    {
                        "time": int(item.get("time", 0)),
                        "path": safe_path,
                        "is_nowcast": True,
                    }
                )
    meta = {
        "host": host,
        "fetched_at": time.time(),
        "frames": frames,
    }
    with _RADAR_META_LOCK:
        _RADAR_META_CACHE = meta
    return meta


def _http_get_bytes(url: str, timeout: float = 8.0, max_bytes: int = _MAX_HTTP_TILE_BYTES) -> bytes:
    safe_url = _validate_http_url(url, require_https=True)
    req = urllib.request.Request(
        safe_url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "image/png,image/*,*/*;q=0.8",
        },
    )
    with _WEATHER_URL_OPENER.open(req, timeout=timeout) as resp:
        return _read_bounded_response(resp, max_bytes)


def _bytes_to_pixbuf(raw: bytes) -> GdkPixbuf.Pixbuf | None:
    if not raw:
        return None
    loader = GdkPixbuf.PixbufLoader()
    try:
        loader.write(raw)
        loader.close()
        return loader.get_pixbuf()
    except Exception:
        try:
            loader.close()
        except Exception:
            pass
        return None


def _trim_radar_tile_cache_locked(now: float | None = None) -> None:
    while len(_RADAR_TILE_CACHE) > _RADAR_MAX_CACHED_TILES:
        oldest_key = next(iter(_RADAR_TILE_CACHE))
        _RADAR_TILE_CACHE.pop(oldest_key, None)
    if _RADAR_TILE_FAILED_AT:
        cur = time.monotonic() if now is None else now
        expired = [
            url
            for url, failed_at in _RADAR_TILE_FAILED_AT.items()
            if (cur - failed_at) >= _RADAR_TILE_RETRY_COOLDOWN_SEC
        ]
        for url in expired:
            _RADAR_TILE_FAILED_AT.pop(url, None)
        while len(_RADAR_TILE_FAILED_AT) > _RADAR_MAX_CACHED_TILES:
            oldest_failed = next(iter(_RADAR_TILE_FAILED_AT))
            _RADAR_TILE_FAILED_AT.pop(oldest_failed, None)


class RadarLegendBarWidget(Gtk.DrawingArea):
    """Kompakte Farblegende fuer die Niederschlagsintensitaet (RainViewer Universal Blue)."""

    _STOPS: tuple[tuple[float, float, float, float], ...] = (
        (0.00, 0.490, 0.827, 0.988),  # #7DD3FC Leicht
        (0.25, 0.055, 0.647, 0.914),  # #0EA5E9
        (0.48, 0.145, 0.388, 0.922),  # #2563EB Maessig
        (0.68, 0.980, 0.800, 0.082),  # #FACC15
        (0.84, 0.976, 0.451, 0.086),  # #F97316 Stark
        (0.94, 0.863, 0.149, 0.149),  # #DC2626
        (1.00, 0.576, 0.200, 0.918),  # #9333EA Hagel
    )

    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(118, 8)
        self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self._on_draw)

    @classmethod
    def _sample(cls, t: float) -> tuple[float, float, float]:
        t = max(0.0, min(1.0, t))
        stops = cls._STOPS
        for idx in range(len(stops) - 1):
            p0, r0, g0, b0 = stops[idx]
            p1, r1, g1, b1 = stops[idx + 1]
            if t <= p1:
                local = 0.0 if p1 <= p0 else (t - p0) / (p1 - p0)
                return (
                    r0 + (r1 - r0) * local,
                    g0 + (g1 - g0) * local,
                    b0 + (b1 - b0) * local,
                )
        _, r_e, g_e, b_e = stops[-1]
        return (r_e, g_e, b_e)

    def _on_draw(self, widget: Gtk.Widget, cr: Any) -> bool:
        alloc = widget.get_allocation()
        if alloc.width <= 0 or alloc.height <= 0:
            return False
        w = float(alloc.width)
        h = float(alloc.height)
        cr.save()
        _rounded_bar(cr, 0.0, 0.0, w, h, h / 2.0)
        cr.clip()
        steps = 48
        step_w = w / float(steps)
        for i in range(steps):
            r, g, b = self._sample((i + 0.5) / float(steps))
            cr.set_source_rgb(r, g, b)
            cr.rectangle(i * step_w, 0.0, step_w + 0.75, h)
            cr.fill()
        cr.restore()
        return False


class WeatherRadarMapArea(Gtk.DrawingArea):
    """Interaktive GTK3-Kachelkarte (CARTO + RainViewer Radar-Overlay mit Overzoom & Panning)."""

    def __init__(
        self,
        latitude: float,
        longitude: float,
        location_name: str,
        height_px: int = 320,
        on_zoom_changed: Callable[[int], None] | None = None,
    ) -> None:
        super().__init__()
        self._loc_lat = float(latitude)
        self._loc_lon = float(longitude)
        self._loc_name = str(location_name)
        self._center_lat = self._loc_lat
        self._center_lon = self._loc_lon
        self._zoom = _RADAR_DEFAULT_ZOOM
        self._host = "https://tilecache.rainviewer.com"
        self._frames: list[dict[str, Any]] = []
        self._frame_idx = 0
        self._alive = True
        self._retry_timer_id: int | None = None
        self._panning = False
        self._pan_start_x = 0.0
        self._pan_start_y = 0.0
        self._pan_start_wx = 0.0
        self._pan_start_wy = 0.0
        self._on_zoom_changed = on_zoom_changed

        self.set_size_request(180, height_px)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        self.connect("draw", self._on_draw)
        self.connect("button-press-event", self._on_button_press)
        self.connect("motion-notify-event", self._on_motion)
        self.connect("button-release-event", self._on_button_release)
        self.connect("destroy", self._on_destroy)

    def _on_destroy(self, *_args: Any) -> None:
        self._alive = False
        if self._retry_timer_id is not None:
            try:
                GLib.source_remove(self._retry_timer_id)
            except Exception:
                pass
            self._retry_timer_id = None

    def _schedule_retry_redraw(self, delay_sec: float | None = None) -> None:
        if not self._alive or self._retry_timer_id is not None:
            return
        wait_sec = _RADAR_TILE_RETRY_COOLDOWN_SEC if delay_sec is None else max(0.05, float(delay_sec))
        delay_ms = max(100, int(wait_sec * 1000) + 100)

        def _on_retry_timer() -> bool:
            self._retry_timer_id = None
            if self._alive:
                self.queue_draw()
            return False

        self._retry_timer_id = GLib.timeout_add(delay_ms, _on_retry_timer)

    def set_radar_data(self, host: str, frames: list[dict[str, Any]], frame_idx: int) -> None:
        self._host = _sanitize_rainviewer_host(host)
        self._frames = frames
        self._frame_idx = max(0, min(frame_idx, max(0, len(frames) - 1)))
        self.queue_draw()

    def set_frame_index(self, idx: int) -> None:
        if not self._frames:
            return
        self._frame_idx = max(0, min(idx, len(self._frames) - 1))
        self.queue_draw()

    def get_zoom(self) -> int:
        return self._zoom

    def set_zoom(self, next_zoom: int) -> None:
        clamped = max(_RADAR_MIN_ZOOM, min(_RADAR_MAX_ZOOM, int(next_zoom)))
        if clamped != self._zoom:
            self._zoom = clamped
            if self._on_zoom_changed:
                self._on_zoom_changed(self._zoom)
            self.queue_draw()

    def recenter(self) -> None:
        self._center_lat = self._loc_lat
        self._center_lon = self._loc_lon
        self.set_zoom(_RADAR_DEFAULT_ZOOM)
        self.queue_draw()

    def _set_cursor(self, name: str) -> None:
        win = self.get_window()
        if win is None:
            return
        try:
            cursor = Gdk.Cursor.new_from_name(win.get_display(), name)
            win.set_cursor(cursor)
        except Exception:
            pass

    def _on_button_press(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button != 1:
            return False
        if event.type == Gdk.EventType._2BUTTON_PRESS:
            self.set_zoom(self._zoom + 1)
            return True
        wx, wy = _radar_latlon_to_world_px(self._center_lat, self._center_lon, self._zoom)
        self._panning = True
        self._pan_start_x = float(event.x)
        self._pan_start_y = float(event.y)
        self._pan_start_wx = wx
        self._pan_start_wy = wy
        self._set_cursor("grabbing")
        return True

    def _on_motion(self, _widget: Gtk.Widget, event: Gdk.EventMotion) -> bool:
        if not self._panning:
            return False
        dx = float(event.x) - self._pan_start_x
        dy = float(event.y) - self._pan_start_y
        lat, lon = _radar_world_px_to_latlon(
            self._pan_start_wx - dx,
            self._pan_start_wy - dy,
            self._zoom,
        )
        self._center_lat = lat
        self._center_lon = lon
        self.queue_draw()
        return True

    def _on_button_release(self, _widget: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 1 and self._panning:
            self._panning = False
            self._set_cursor("grab")
            return True
        return False

    def _get_or_request_tile(self, url: str) -> GdkPixbuf.Pixbuf | None:
        if not url:
            return None
        try:
            url = _validate_http_url(url, require_https=True)
        except ValueError:
            return None
        now = time.monotonic()
        remaining = 0.0
        with _RADAR_TILE_LOCK:
            cached = _RADAR_TILE_CACHE.get(url)
            if cached is not None:
                return cached
            if url in _RADAR_TILE_INFLIGHT:
                return None
            failed_at = _RADAR_TILE_FAILED_AT.get(url)
            if failed_at is not None:
                elapsed = now - failed_at
                if elapsed < _RADAR_TILE_RETRY_COOLDOWN_SEC:
                    remaining = _RADAR_TILE_RETRY_COOLDOWN_SEC - elapsed
                else:
                    _RADAR_TILE_FAILED_AT.pop(url, None)
            if remaining <= 0.0:
                _RADAR_TILE_INFLIGHT.add(url)
        if remaining > 0.0:
            self._schedule_retry_redraw(remaining)
            return None

        def _worker() -> None:
            if not self._alive:
                with _RADAR_TILE_LOCK:
                    _RADAR_TILE_INFLIGHT.discard(url)
                return
            raw: bytes | None = None
            try:
                raw = _http_get_bytes(url, timeout=8.0)
            except Exception:
                raw = None

            def _apply_on_main() -> bool:
                pb = _bytes_to_pixbuf(raw) if raw else None
                finished_at = time.monotonic()
                with _RADAR_TILE_LOCK:
                    _RADAR_TILE_INFLIGHT.discard(url)
                    if pb is not None:
                        _RADAR_TILE_FAILED_AT.pop(url, None)
                        _RADAR_TILE_CACHE[url] = pb
                    else:
                        _RADAR_TILE_FAILED_AT[url] = finished_at
                    _trim_radar_tile_cache_locked(finished_at)
                if self._alive:
                    if pb is not None:
                        self.queue_draw()
                    else:
                        self._schedule_retry_redraw()
                return False

            try:
                GLib.idle_add(_apply_on_main)
            except Exception:
                with _RADAR_TILE_LOCK:
                    _RADAR_TILE_INFLIGHT.discard(url)

        try:
            _get_radar_tile_executor().submit(_worker)
        except Exception:
            with _RADAR_TILE_LOCK:
                _RADAR_TILE_INFLIGHT.discard(url)
        return None

    def _on_draw(self, widget: Gtk.Widget, cr: Any) -> bool:
        alloc = widget.get_allocation()
        if alloc.width <= 0 or alloc.height <= 0:
            return False
        w = float(alloc.width)
        h = float(alloc.height)

        ctx = widget.get_style_context()
        fg = ctx.get_color(Gtk.StateFlags.NORMAL)
        is_dark = (0.299 * fg.red + 0.587 * fg.green + 0.114 * fg.blue) > 0.5

        cr.save()
        _rounded_bar(cr, 0.0, 0.0, w, h, 6.0)
        cr.clip()

        # Hintergrund passend zum Theme
        if is_dark:
            cr.set_source_rgb(0.055, 0.078, 0.106)
        else:
            cr.set_source_rgb(0.910, 0.937, 0.961)
        cr.rectangle(0.0, 0.0, w, h)
        cr.fill()

        cwx, cwy = _radar_latlon_to_world_px(self._center_lat, self._center_lon, self._zoom)
        origin_x = cwx - w / 2.0
        origin_y = cwy - h / 2.0

        num_tiles = 1 << self._zoom
        min_tx = math.floor(origin_x / _RADAR_TILE_SIZE)
        max_tx = math.floor((origin_x + w) / _RADAR_TILE_SIZE)
        min_ty = max(0, math.floor(origin_y / _RADAR_TILE_SIZE))
        max_ty = min(num_tiles - 1, math.floor((origin_y + h) / _RADAR_TILE_SIZE))

        # 1. Basemap-Kacheln (CARTO Dark Matter / Voyager)
        for ty in range(min_ty, max_ty + 1):
            for tx in range(min_tx, max_tx + 1):
                wrapped_x = tx % num_tiles
                dx = math.floor(tx * _RADAR_TILE_SIZE - origin_x)
                dy = math.floor(ty * _RADAR_TILE_SIZE - origin_y)
                pb = self._get_or_request_tile(_radar_basemap_url(self._zoom, wrapped_x, ty, is_dark))
                if pb is not None:
                    cr.save()
                    Gdk.cairo_set_source_pixbuf(cr, pb, float(dx), float(dy))
                    cr.paint()
                    cr.restore()

        # 2. RainViewer-Niederschlags-Overlay (nahtloses Overzoom oberhalb z=7)
        if self._frames:
            frame = self._frames[min(self._frame_idx, len(self._frames) - 1)]
            radar_z = min(self._zoom, _RADAR_MAX_TILE_ZOOM)
            scale_factor = float(1 << (self._zoom - radar_z))
            span_px = float(_RADAR_TILE_SIZE) * scale_factor
            r_num = 1 << radar_z

            min_rx = math.floor(origin_x / span_px)
            max_rx = math.floor((origin_x + w) / span_px)
            min_ry = max(0, math.floor(origin_y / span_px))
            max_ry = min(r_num - 1, math.floor((origin_y + h) / span_px))

            for ry in range(min_ry, max_ry + 1):
                for rx in range(min_rx, max_rx + 1):
                    wrapped_rx = rx % r_num
                    dx = rx * span_px - origin_x
                    dy = ry * span_px - origin_y
                    r_url = _radar_overlay_url(self._host, frame["path"], radar_z, wrapped_rx, ry)
                    r_pb = self._get_or_request_tile(r_url)
                    if r_pb is not None:
                        cr.save()
                        cr.translate(dx, dy)
                        if scale_factor != 1.0:
                            cr.scale(scale_factor, scale_factor)
                        Gdk.cairo_set_source_pixbuf(cr, r_pb, 0.0, 0.0)
                        cr.paint_with_alpha(0.72)
                        cr.restore()

            # Naechsten Frame leise vorladen fuer fluessige Animation
            if len(self._frames) > 1:
                nxt = self._frames[(self._frame_idx + 1) % len(self._frames)]
                if nxt["path"] != frame["path"]:
                    for ry in range(min_ry, max_ry + 1):
                        for rx in range(min_rx, max_rx + 1):
                            self._get_or_request_tile(
                                _radar_overlay_url(self._host, nxt["path"], radar_z, rx % r_num, ry)
                            )

        # 2b. Dark-Theme Orts- und Grenzbeschriftungen ueber dem Radar-Overlay
        if is_dark:
            for ty in range(min_ty, max_ty + 1):
                for tx in range(min_tx, max_tx + 1):
                    wrapped_x = tx % num_tiles
                    dx = math.floor(tx * _RADAR_TILE_SIZE - origin_x)
                    dy = math.floor(ty * _RADAR_TILE_SIZE - origin_y)
                    ref_pb = self._get_or_request_tile(_radar_dark_ref_url(self._zoom, wrapped_x, ty))
                    if ref_pb is not None:
                        cr.save()
                        Gdk.cairo_set_source_pixbuf(cr, ref_pb, float(dx), float(dy))
                        cr.paint()
                        cr.restore()

        # 3. Standort-Markierung (Smaragd-Pin + Ortsname)
        lwx, lwy = _radar_latlon_to_world_px(self._loc_lat, self._loc_lon, self._zoom)
        px = lwx - origin_x
        py = lwy - origin_y
        if -40.0 <= px <= w + 40.0 and -40.0 <= py <= h + 40.0:
            cr.arc(px, py, 13.0, 0.0, 2.0 * math.pi)
            cr.set_source_rgba(0.063, 0.725, 0.506, 0.24)
            cr.fill()

            cr.arc(px, py, 6.5, 0.0, 2.0 * math.pi)
            if is_dark:
                cr.set_source_rgb(0.06, 0.09, 0.16)
            else:
                cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.fill()

            cr.arc(px, py, 4.5, 0.0, 2.0 * math.pi)
            if is_dark:
                cr.set_source_rgb(0.204, 0.827, 0.600)  # #34D399
            else:
                cr.set_source_rgb(0.118, 0.557, 0.353)  # #1E8E5A
            cr.fill()

            if self._loc_name:
                try:
                    cr.select_font_face("Sans", 0, 1)
                    cr.set_font_size(11.0)
                    ext = cr.text_extents(self._loc_name)
                    pad_x = 7.0
                    box_w = float(ext.width) + pad_x * 2.0
                    box_h = 20.0
                    box_x = min(w - box_w - 8.0, max(8.0, px + 12.0))
                    box_y = min(h - box_h - 8.0, max(8.0, py - box_h / 2.0))

                    _rounded_bar(cr, box_x, box_y, box_w, box_h, 6.0)
                    if is_dark:
                        cr.set_source_rgba(0.06, 0.09, 0.16, 0.86)
                    else:
                        cr.set_source_rgba(1.0, 1.0, 1.0, 0.92)
                    cr.fill_preserve()
                    if is_dark:
                        cr.set_source_rgba(0.58, 0.64, 0.72, 0.30)
                    else:
                        cr.set_source_rgba(0.06, 0.09, 0.16, 0.16)
                    cr.set_line_width(1.0)
                    cr.stroke()

                    if is_dark:
                        cr.set_source_rgb(0.95, 0.96, 0.98)
                    else:
                        cr.set_source_rgb(0.06, 0.09, 0.16)
                    cr.move_to(box_x + pad_x, box_y + box_h / 2.0 + float(ext.height) / 2.0 - 1.0)
                    cr.show_text(self._loc_name)
                except Exception:
                    pass

        cr.restore()
        return False


class WeatherRadarCardWidget(Gtk.Box):
    """Komplettes GTK3-Niederschlagsradar-Modul mit Zoom, Zeitstrahl, Animation & Legende."""

    def __init__(
        self,
        latitude: float,
        longitude: float,
        location_name: str,
        row_cols: int,
        emerald_hex: str,
        drag_handle: Gtk.Widget,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.get_style_context().add_class("cn-panel")
        self._emerald_hex = emerald_hex
        self._alive = True
        self._frames: list[dict[str, Any]] = []
        self._host = "https://tilecache.rainviewer.com"
        self._frame_idx = 0
        self._playing = False
        self._play_timer_id: int | None = None
        self._updating_scale = False

        self.connect("destroy", self._on_destroy)

        # 1. Kopfzeile
        hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        title_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hdr_lbl = Gtk.Label()
        hdr_lbl.set_markup("<small><b>NIEDERSCHLAGSRADAR</b></small>")
        hdr_lbl.set_xalign(0.0)
        hdr_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        hdr_lbl.get_style_context().add_class("dim-label")
        title_box.pack_start(hdr_lbl, False, False, 0)

        self._time_badge = Gtk.Label()
        self._time_badge.set_xalign(0.0)
        self._time_badge.set_ellipsize(Pango.EllipsizeMode.END)
        title_box.pack_start(self._time_badge, False, False, 0)
        hdr_row.pack_start(title_box, True, True, 0)

        ctrl_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._zoom_out_btn = Gtk.Button.new_with_label("−")
        self._zoom_out_btn.get_style_context().add_class("cn-weather-radar-btn")
        self._zoom_out_btn.set_tooltip_text("Herauszoomen")
        self._zoom_out_btn.connect("clicked", lambda *_: self._map.set_zoom(self._map.get_zoom() - 1))

        self._zoom_in_btn = Gtk.Button.new_with_label("+")
        self._zoom_in_btn.get_style_context().add_class("cn-weather-radar-btn")
        self._zoom_in_btn.set_tooltip_text("Hineinzoomen")
        self._zoom_in_btn.connect("clicked", lambda *_: self._map.set_zoom(self._map.get_zoom() + 1))

        center_btn = Gtk.Button.new_with_label("⌖")
        center_btn.get_style_context().add_class("cn-weather-radar-btn")
        center_btn.set_tooltip_text(f"Auf {location_name} zentrieren")
        center_btn.connect("clicked", lambda *_: self._map.recenter())

        self._reload_btn = Gtk.Button.new_with_label("↻")
        self._reload_btn.get_style_context().add_class("cn-weather-radar-btn")
        self._reload_btn.set_tooltip_text("Radardaten aktualisieren")
        self._reload_btn.connect("clicked", lambda *_: self._load_meta_async(force=True))

        ctrl_box.pack_start(self._zoom_out_btn, False, False, 0)
        ctrl_box.pack_start(self._zoom_in_btn, False, False, 0)
        ctrl_box.pack_start(center_btn, False, False, 0)
        ctrl_box.pack_start(self._reload_btn, False, False, 0)
        ctrl_box.pack_start(drag_handle, False, False, 2)
        hdr_row.pack_end(ctrl_box, False, False, 0)
        self.pack_start(hdr_row, False, False, 0)

        # 2. Interaktive Kartenflaeche
        height_px = 340 if row_cols == 1 else (300 if row_cols == 2 else 260)
        map_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        map_frame.get_style_context().add_class("cn-weather-radar-frame")
        self._map = WeatherRadarMapArea(
            latitude=latitude,
            longitude=longitude,
            location_name=location_name,
            height_px=height_px,
            on_zoom_changed=self._sync_zoom_buttons,
        )
        map_frame.pack_start(self._map, True, True, 0)
        self.pack_start(map_frame, True, True, 0)

        # 3. Zeitstrahl & Wiedergabe
        play_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._play_btn = Gtk.Button.new_with_label("▶ Abspielen")
        self._play_btn.get_style_context().add_class("cn-primary-btn")
        self._play_btn.set_sensitive(False)
        self._play_btn.connect("clicked", self._on_toggle_play)
        play_row.pack_start(self._play_btn, False, False, 0)

        slider_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._scale_adj = Gtk.Adjustment(value=0, lower=0, upper=1, step_increment=1, page_increment=1)
        self._scale = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self._scale_adj)
        self._scale.set_draw_value(False)
        self._scale.set_digits(0)
        self._scale.set_hexpand(True)
        self._scale.set_sensitive(False)
        self._scale.connect("value-changed", self._on_scale_changed)
        slider_col.pack_start(self._scale, False, False, 0)

        time_bounds = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._start_lbl = Gtk.Label()
        self._start_lbl.set_markup("<span size='x-small'><tt>−2 Std.</tt></span>")
        self._start_lbl.set_xalign(0.0)
        self._start_lbl.get_style_context().add_class("dim-label")
        self._end_lbl = Gtk.Label()
        self._end_lbl.set_markup("<span size='x-small'><tt>Aktuell</tt></span>")
        self._end_lbl.set_xalign(1.0)
        self._end_lbl.get_style_context().add_class("dim-label")
        time_bounds.pack_start(self._start_lbl, True, True, 0)
        time_bounds.pack_end(self._end_lbl, False, False, 0)
        slider_col.pack_start(time_bounds, False, False, 0)
        play_row.pack_start(slider_col, True, True, 0)
        self.pack_start(play_row, False, False, 0)

        # 4. Intensitaetslegende & Quellenangabe
        footer_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        legend_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        l_prefix = Gtk.Label()
        l_prefix.set_markup("<span size='x-small'><b>Niederschlag:</b> Leicht</span>")
        l_prefix.get_style_context().add_class("dim-label")
        l_suffix = Gtk.Label()
        l_suffix.set_markup("<span size='x-small'>Stark / Hagel</span>")
        l_suffix.get_style_context().add_class("dim-label")
        legend_box.pack_start(l_prefix, False, False, 0)
        legend_box.pack_start(RadarLegendBarWidget(), False, False, 0)
        legend_box.pack_start(l_suffix, False, False, 0)
        footer_row.pack_start(legend_box, False, False, 0)

        attr_lbl = Gtk.Label()
        attr_lbl.set_markup("<span size='x-small'>© OpenStreetMap · Esri · RainViewer</span>")
        attr_lbl.set_xalign(1.0)
        attr_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        attr_lbl.get_style_context().add_class("dim-label")
        footer_row.pack_end(attr_lbl, True, True, 0)
        self.pack_start(footer_row, False, False, 0)

        self._sync_zoom_buttons(self._map.get_zoom())
        self._load_meta_async(force=False)

    def _on_destroy(self, *_args: Any) -> None:
        self._alive = False
        self._stop_playback()

    def _sync_zoom_buttons(self, zoom: int) -> None:
        self._zoom_out_btn.set_sensitive(zoom > _RADAR_MIN_ZOOM)
        self._zoom_in_btn.set_sensitive(zoom < _RADAR_MAX_ZOOM)

    def _stop_playback(self) -> None:
        self._playing = False
        if self._play_timer_id is not None:
            try:
                GLib.source_remove(self._play_timer_id)
            except Exception:
                pass
            self._play_timer_id = None
        if self._alive:
            self._play_btn.set_label("▶ Abspielen")

    def _schedule_next_step(self) -> None:
        if not self._alive or not self._playing or len(self._frames) <= 1:
            return
        at_end = self._frame_idx >= len(self._frames) - 1
        delay_ms = 1300 if at_end else 650
        self._play_timer_id = GLib.timeout_add(delay_ms, self._on_play_tick)

    def _on_play_tick(self) -> bool:
        self._play_timer_id = None
        if not self._alive or not self._playing or len(self._frames) <= 1:
            return False
        self._set_frame_index((self._frame_idx + 1) % len(self._frames))
        self._schedule_next_step()
        return False

    def _on_toggle_play(self, *_args: Any) -> None:
        if len(self._frames) <= 1:
            return
        if self._playing:
            self._stop_playback()
        else:
            self._playing = True
            self._play_btn.set_label("⏸ Pause")
            self._schedule_next_step()

    def _on_scale_changed(self, scale: Gtk.Scale) -> None:
        if self._updating_scale or not self._frames:
            return
        idx = int(round(scale.get_value()))
        if idx != self._frame_idx:
            self._stop_playback()
            self._set_frame_index(idx)

    def _set_frame_index(self, idx: int) -> None:
        if not self._frames:
            return
        self._frame_idx = max(0, min(idx, len(self._frames) - 1))
        self._updating_scale = True
        self._scale_adj.set_value(float(self._frame_idx))
        self._updating_scale = False
        self._map.set_frame_index(self._frame_idx)
        frame = self._frames[self._frame_idx]
        hhmm = _format_radar_frame_hhmm(frame["time"])
        rel = _format_radar_relative_age(frame["time"], bool(frame.get("is_nowcast")))
        self._time_badge.set_markup(
            f"<small><span foreground='{self._emerald_hex}'>"
            f"<b><tt>{GLib.markup_escape_text(hhmm)}</tt> · {GLib.markup_escape_text(rel)}</b>"
            "</span></small>"
        )

    def _load_meta_async(self, force: bool = False) -> None:
        if force:
            _clear_radar_tile_failures()
            self._map.queue_draw()
        self._reload_btn.set_sensitive(False)
        if not self._frames:
            self._time_badge.set_markup("<small><span alpha='70%'>Lade Radar…</span></small>")

        def _worker() -> None:
            try:
                meta = fetch_rainviewer_meta(force=force)
                err = ""
            except Exception as exc:
                meta = None
                err = str(exc)

            def _apply() -> bool:
                if not self._alive:
                    return False
                self._reload_btn.set_sensitive(True)
                if meta and meta.get("frames"):
                    self._host = _sanitize_rainviewer_host(meta.get("host"))
                    self._frames = list(meta["frames"])
                    last_past_idx = len(self._frames) - 1
                    for i, fr in enumerate(self._frames):
                        if not fr.get("is_nowcast"):
                            last_past_idx = i
                    self._updating_scale = True
                    self._scale_adj.set_upper(float(max(1, len(self._frames) - 1)))
                    self._updating_scale = False
                    self._scale.set_sensitive(len(self._frames) > 1)
                    self._play_btn.set_sensitive(len(self._frames) > 1)
                    self._start_lbl.set_markup(
                        f"<span size='x-small'><tt>{GLib.markup_escape_text(_format_radar_frame_hhmm(self._frames[0]['time']))}</tt></span>"
                    )
                    self._end_lbl.set_markup(
                        f"<span size='x-small'><tt>{GLib.markup_escape_text(_format_radar_frame_hhmm(self._frames[-1]['time']))}</tt></span>"
                    )
                    self._map.set_radar_data(self._host, self._frames, last_past_idx)
                    self._set_frame_index(last_past_idx)
                elif err:
                    self._time_badge.set_markup(
                        "<small><span alpha='70%'>Radardaten derzeit nicht erreichbar</span></small>"
                    )
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_worker, daemon=True, name="clockenstein-radar-meta").start()


def search_weather_locations(query: str) -> list[dict[str, Any]]:
    q = query.strip()
    if len(q) < 2:
        return []
    params = urllib.parse.urlencode(
        {"name": q, "count": 8, "language": "de", "format": "json"}
    )
    url = f"https://geocoding-api.open-meteo.com/v1/search?{params}"
    data = _http_get_json(url, timeout=8.0)
    results = data.get("results") or []
    out: list[dict[str, Any]] = []
    for item in results:
        lat = float(item.get("latitude", 0.0))
        lon = float(item.get("longitude", 0.0))
        out.append(
            {
                "id": f"wloc_{item.get('id', f'{lat:.3f}_{lon:.3f}')}",
                "name": str(item.get("name") or q),
                "admin1": str(item.get("admin1") or ""),
                "country": str(item.get("country") or ""),
                "country_code": str(item.get("country_code") or "").upper(),
                "latitude": lat,
                "longitude": lon,
                "time_zone": str(item.get("timezone") or "Europe/Berlin"),
                "is_default": False,
            }
        )
    return out


def _fetch_brightsky_alerts(lat: float, lon: float) -> list[dict[str, Any]]:
    url = f"https://api.brightsky.dev/alerts?lat={lat:.4f}&lon={lon:.4f}"
    try:
        data = _http_get_json(url, timeout=7.0)
    except Exception:
        return []
    alerts_raw = data.get("alerts") or []
    alerts: list[dict[str, Any]] = []
    for item in alerts_raw:
        raw_sev = str(item.get("severity") or "moderate").lower()
        sev = raw_sev if raw_sev in SEVERITY_RANK else "moderate"
        headline = str(
            item.get("headline_de")
            or item.get("headline_en")
            or item.get("event_de")
            or "Wetterwarnung"
        )
        desc = str(item.get("description_de") or item.get("description_en") or "").strip()
        instr = str(item.get("instruction_de") or item.get("instruction_en") or "").strip()
        event_name = str(item.get("event_de") or item.get("event_en") or headline)
        onset = str(item.get("onset") or item.get("effective") or "")
        expires = str(item.get("expires") or "")
        alert_id = str(item.get("alert_id") or item.get("id") or f"dwd_{onset}_{event_name}")
        alerts.append(
            {
                "id": alert_id,
                "severity": sev,
                "headline": headline,
                "event": event_name,
                "description": desc,
                "instruction": instr,
                "onset": onset,
                "expires": expires,
                "source": "dwd",
            }
        )
    return alerts


def _synthesize_wmo_alerts(
    location: dict[str, Any],
    daily: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    for d in daily[:3]:
        code = int(d.get("weather_code", 0))
        gusts = float(d.get("wind_gusts_max", 0.0))
        day_iso = str(d.get("date", ""))
        if code in (96, 99):
            alerts.append(
                {
                    "id": f"wmo_{location['id']}_{day_iso}_hail",
                    "severity": "severe",
                    "headline": f"Schweres Gewitter mit Hagel ({location['name']})",
                    "event": "Gewitter / Hagel",
                    "description": "Für diesen Tag werden schwere Gewitter mit möglichem Hagel prognostiziert.",
                    "instruction": "Aufenthalt im Freien meiden und lose Gegenstände sichern.",
                    "onset": f"{day_iso}T00:00",
                    "expires": f"{day_iso}T23:59",
                    "source": "wmo-fallback",
                }
            )
        elif code == 95:
            alerts.append(
                {
                    "id": f"wmo_{location['id']}_{day_iso}_storm",
                    "severity": "moderate",
                    "headline": f"Gewitterwarnung ({location['name']})",
                    "event": "Gewitter",
                    "description": "Lokale Gewitter mit Starkregen und Böen möglich.",
                    "instruction": "Wetterentwicklung im Blick behalten.",
                    "onset": f"{day_iso}T00:00",
                    "expires": f"{day_iso}T23:59",
                    "source": "wmo-fallback",
                }
            )
        elif code in (66, 67):
            alerts.append(
                {
                    "id": f"wmo_{location['id']}_{day_iso}_ice",
                    "severity": "severe",
                    "headline": f"Glatteis / Gefrierender Regen ({location['name']})",
                    "event": "Gefrierender Regen",
                    "description": "Hohe Glättegefahr durch gefrierenden Regen.",
                    "instruction": "Besondere Vorsicht im Straßen- und Fußgängerverkehr.",
                    "onset": f"{day_iso}T00:00",
                    "expires": f"{day_iso}T23:59",
                    "source": "wmo-fallback",
                }
            )
        elif code == 75:
            alerts.append(
                {
                    "id": f"wmo_{location['id']}_{day_iso}_snow",
                    "severity": "moderate",
                    "headline": f"Starker Schneefall ({location['name']})",
                    "event": "Starker Schneefall",
                    "description": "Kräftiger Schneefall mit möglichen Verkehrsbehinderungen.",
                    "instruction": "Mehr Zeit einplanen.",
                    "onset": f"{day_iso}T00:00",
                    "expires": f"{day_iso}T23:59",
                    "source": "wmo-fallback",
                }
            )
        elif gusts >= 75.0:
            sev = "severe" if gusts >= 95.0 else "moderate"
            alerts.append(
                {
                    "id": f"wmo_{location['id']}_{day_iso}_wind",
                    "severity": sev,
                    "headline": f"Sturmböen bis {round(gusts)} km/h ({location['name']})",
                    "event": "Sturmböen",
                    "description": f"Es werden Windböen bis {round(gusts)} km/h erwartet.",
                    "instruction": "Lose Gegenstände sichern, Wälder bei Sturm meiden.",
                    "onset": f"{day_iso}T00:00",
                    "expires": f"{day_iso}T23:59",
                    "source": "wmo-fallback",
                }
            )
    return alerts


def fetch_weather_snapshot(location: dict[str, Any]) -> dict[str, Any]:
    lat = float(location["latitude"])
    lon = float(location["longitude"])
    tz = str(location.get("time_zone") or "auto")

    base_params = {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "timezone": tz,
        "forecast_days": 7,
        "current": ",".join(
            [
                "temperature_2m",
                "apparent_temperature",
                "relative_humidity_2m",
                "cloud_cover",
                "precipitation",
                "weather_code",
                "wind_speed_10m",
                "wind_gusts_10m",
                "wind_direction_10m",
                "pressure_msl",
                "is_day",
            ]
        ),
        "hourly": ",".join(
            [
                "temperature_2m",
                "precipitation_probability",
                "precipitation",
                "weather_code",
                "wind_speed_10m",
                "wind_gusts_10m",
                "uv_index",
                "is_day",
            ]
        ),
        "daily": ",".join(
            [
                "weather_code",
                "temperature_2m_max",
                "temperature_2m_min",
                "precipitation_sum",
                "precipitation_probability_max",
                "wind_speed_10m_max",
                "wind_gusts_10m_max",
                "sunrise",
                "sunset",
                "uv_index_max",
            ]
        ),
    }

    # Open-Meteo best_match nutzt in DE/EU automatisch DWD ICON und liefert weltweit
    # vollstaendige UV-Index-Werte (icon_seamless enthaelt kein uv_index / uv_index_max).
    model_used = "Open-Meteo (best_match)"
    url_best = f"https://api.open-meteo.com/v1/forecast?{urllib.parse.urlencode(base_params)}"
    forecast_data = _http_get_json(url_best, timeout=10.0)
    if not forecast_data.get("current") or not forecast_data.get("daily"):
        raise ValueError("Unvollständige Wetterdaten von Open-Meteo")

    # Luftqualitaet & Pollenflug (optional, blockiert nicht bei Ausfall)
    aq_data: dict[str, Any] = {}
    try:
        aq_params = urllib.parse.urlencode(
            {
                "latitude": f"{lat:.4f}",
                "longitude": f"{lon:.4f}",
                "timezone": tz,
                "current": ",".join(
                    [
                        "european_aqi",
                        "pm2_5",
                        "pm10",
                        "ozone",
                        "nitrogen_dioxide",
                        "uv_index",
                        "alder_pollen",
                        "birch_pollen",
                        "grass_pollen",
                        "mugwort_pollen",
                        "olive_pollen",
                        "ragweed_pollen",
                    ]
                ),
            }
        )
        aq_data = _http_get_json(
            f"https://air-quality-api.open-meteo.com/v1/air-quality?{aq_params}",
            timeout=8.0,
        )
    except Exception:
        aq_data = {}

    cur = forecast_data.get("current") or {}
    hourly_raw = forecast_data.get("hourly") or {}
    daily_raw = forecast_data.get("daily") or {}

    hourly_times = hourly_raw.get("time") or []
    hourly: list[dict[str, Any]] = []
    for idx, t_str in enumerate(hourly_times):
        def _h(key: str, default: Any = 0.0) -> Any:
            arr = hourly_raw.get(key) or []
            val = arr[idx] if idx < len(arr) else None
            return default if val is None else val

        hourly.append(
            {
                "time": str(t_str),
                "temperature": float(_h("temperature_2m", 0.0)),
                "precipitation_probability": int(round(float(_h("precipitation_probability", 0)))),
                "precipitation": float(_h("precipitation", 0.0)),
                "weather_code": int(_h("weather_code", 0)),
                "wind_speed": float(_h("wind_speed_10m", 0.0)),
                "wind_gusts": float(_h("wind_gusts_10m", 0.0)),
                "uv_index": float(_h("uv_index", 0.0)),
                "is_day": bool(_h("is_day", 1)),
            }
        )

    daily_times = daily_raw.get("time") or []
    daily: list[dict[str, Any]] = []
    for idx, d_str in enumerate(daily_times):
        def _d(key: str, default: Any = 0.0) -> Any:
            arr = daily_raw.get(key) or []
            val = arr[idx] if idx < len(arr) else None
            return default if val is None else val

        daily.append(
            {
                "date": str(d_str),
                "weather_code": int(_d("weather_code", 0)),
                "temp_max": float(_d("temperature_2m_max", 0.0)),
                "temp_min": float(_d("temperature_2m_min", 0.0)),
                "precipitation_sum": float(_d("precipitation_sum", 0.0)),
                "precipitation_probability_max": int(
                    round(float(_d("precipitation_probability_max", 0)))
                ),
                "wind_speed_max": float(_d("wind_speed_10m_max", 0.0)),
                "wind_gusts_max": float(_d("wind_gusts_10m_max", 0.0)),
                "sunrise": str(_d("sunrise", "")),
                "sunset": str(_d("sunset", "")),
                "uv_index_max": float(_d("uv_index_max", 0.0)),
            }
        )

    aq_cur = aq_data.get("current") or {}
    air_quality = {
        "european_aqi": aq_cur.get("european_aqi"),
        "pm2_5": aq_cur.get("pm2_5"),
        "pm10": aq_cur.get("pm10"),
        "ozone": aq_cur.get("ozone"),
        "nitrogen_dioxide": aq_cur.get("nitrogen_dioxide"),
        "uv_index": aq_cur.get("uv_index"),
        "pollen": {
            "alder": aq_cur.get("alder_pollen"),
            "birch": aq_cur.get("birch_pollen"),
            "grass": aq_cur.get("grass_pollen"),
            "mugwort": aq_cur.get("mugwort_pollen"),
            "olive": aq_cur.get("olive_pollen"),
            "ragweed": aq_cur.get("ragweed_pollen"),
        },
    }

    # Aktuelle UV-Schaetzung aus Air-Quality oder stuendlicher Vorhersage in Ortszeit
    cur_time_str = str(cur.get("time") or "")
    cur_uv = aq_cur.get("uv_index")
    if cur_uv is None and hourly:
        now_prefix = cur_time_str[:13] if len(cur_time_str) >= 13 else datetime.now().strftime("%Y-%m-%dT%H")
        match_h = next((h for h in hourly if h["time"].startswith(now_prefix)), hourly[0])
        cur_uv = match_h.get("uv_index", 0.0)

    # DWD-Warnungen (Bright Sky) in DE + WMO-Fallback
    alerts = _fetch_brightsky_alerts(lat, lon)
    if not alerts:
        alerts = _synthesize_wmo_alerts(location, daily)

    return {
        "schema_version": 2,
        "location_id": location["id"],
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "time_zone": str(forecast_data.get("timezone") or tz),
        "utc_offset_seconds": int(forecast_data.get("utc_offset_seconds") or 0),
        "model": model_used,
        "current": {
            "time": cur_time_str,
            "temperature": float(cur.get("temperature_2m", 0.0) or 0.0),
            "apparent_temperature": float(
                cur.get("apparent_temperature", cur.get("temperature_2m", 0.0)) or 0.0
            ),
            "humidity": int(round(float(cur.get("relative_humidity_2m", 0) or 0))),
            "cloud_cover": int(round(float(cur.get("cloud_cover", 0) or 0)))
            if cur.get("cloud_cover") is not None
            else None,
            "precipitation": float(cur.get("precipitation", 0.0) or 0.0),
            "weather_code": int(cur.get("weather_code", 0) or 0),
            "wind_speed": float(cur.get("wind_speed_10m", 0.0) or 0.0),
            "wind_gusts": float(cur.get("wind_gusts_10m", 0.0) or 0.0),
            "wind_direction": float(cur.get("wind_direction_10m", 0.0) or 0.0),
            "pressure": float(cur.get("pressure_msl", 1013.0) or 1013.0),
            "is_day": bool(cur.get("is_day", 1)),
            "uv_index": float(cur_uv or 0.0),
        },
        "hourly": hourly,
        "daily": daily,
        "air_quality": air_quality,
        "alerts": alerts,
    }


def _format_german_day_header(day_iso: str) -> str:
    try:
        d = date.fromisoformat(day_iso[:10])
    except ValueError:
        return day_iso
    today = date.today()
    wd = GERMAN_WEEKDAYS_FULL[d.isoweekday() - 1]
    if d == today:
        return f"Heute ({wd})"
    return f"{wd}, {d.day:02d}.{d.month:02d}."


def _format_day_row_labels(day_iso: str) -> tuple[str, str]:
    try:
        d = date.fromisoformat(day_iso[:10])
    except ValueError:
        return (day_iso, "")
    today = date.today()
    wd = GERMAN_WEEKDAYS_FULL[d.isoweekday() - 1]
    title = f"Heute ({wd})" if d == today else wd
    short_date = f"{d.day:02d}.{d.month:02d}."
    return (title, short_date)


class WeatherPage(Gtk.Box):
    """Nativer GTK3-Arbeitsbereich fuer das Wettermodul (optisch 1:1 zur Web-Vorschau)."""

    def __init__(
        self,
        get_store: Callable[[], dict[str, Any]],
        on_mutate: Callable[[], None],
        on_snapshot_updated: Callable[[str, dict[str, Any]], None],
        external_sidebar: bool = False,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._get_store = get_store
        self._on_mutate = on_mutate
        self._on_snapshot_updated = on_snapshot_updated
        self._external_sidebar = external_sidebar

        self._snapshots: dict[str, dict[str, Any]] = load_weather_cache()
        self._loading_ids: set[str] = set()
        self._errors: dict[str, str] = {}
        self._active_location_id: str | None = None
        self._focus_date_iso: str | None = None
        self._alive = True
        self._search_visible = False
        self._last_fetch_ts: dict[str, float] = {}
        self._dragging_widget_id: str | None = None
        self._row_placeholder_widgets: list[Gtk.EventBox] = []
        self._col_placeholder_widgets: dict[int, list[Gtk.EventBox]] = {}
        self._stack_placeholder_widgets: dict[tuple[int, int], list[Gtk.EventBox]] = {}
        self._active_drop_target: tuple[str, int, int, int] | None = None
        self._drop_clear_timer_id: int | None = None
        self._current_layout: list[list[list[str]]] = []
        self._row_size_groups: list[Gtk.SizeGroup] = []

        self.connect("destroy", self._on_destroy)

        # Seitenleisten-Widget fuer Orte, Aktualisieren, Stand & Ort hinzufuegen
        sidebar_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._sidebar_widget = sidebar_box

        sb_hdr_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sb_hdr_wrap.set_margin_start(12)
        sb_hdr_wrap.set_margin_end(12)
        sb_hdr_wrap.set_margin_top(10)
        sb_hdr_wrap.set_margin_bottom(8)

        sb_hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sb_title = Gtk.Label()
        sb_title.set_markup("<small><b>ORTE</b></small>")
        sb_title.set_xalign(0.0)
        sb_title.get_style_context().add_class("dim-label")
        sb_hdr_row.pack_start(sb_title, True, True, 0)

        self._refresh_btn = Gtk.Button.new_with_label("Aktualisieren")
        self._refresh_btn.connect("clicked", lambda *_: self.refresh_active_location(force=True))
        sb_hdr_row.pack_end(self._refresh_btn, False, False, 0)
        sb_hdr_wrap.pack_start(sb_hdr_row, False, False, 0)

        self._stand_lbl = Gtk.Label()
        self._stand_lbl.set_xalign(0.0)
        self._stand_lbl.get_style_context().add_class("cn-mono")
        self._stand_lbl.get_style_context().add_class("dim-label")
        sb_hdr_wrap.pack_start(self._stand_lbl, False, False, 0)

        sidebar_box.pack_start(sb_hdr_wrap, False, False, 0)
        sidebar_box.pack_start(
            Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0
        )

        sb_scroll = Gtk.ScrolledWindow()
        sb_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sb_scroll.set_overlay_scrolling(False)

        sb_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sb_inner.set_margin_start(10)
        sb_inner.set_margin_end(10)
        sb_inner.set_margin_top(10)
        sb_inner.set_margin_bottom(10)

        self._loc_buttons_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sb_inner.pack_start(self._loc_buttons_box, False, False, 0)

        self._add_loc_btn = Gtk.Button.new_with_label("+ Ort hinzufügen")
        self._add_loc_btn.connect("clicked", self._on_toggle_search)
        sb_inner.pack_start(self._add_loc_btn, False, False, 2)

        self._reset_layout_btn = Gtk.Button.new_with_label("Standard-Anordnung")
        self._reset_layout_btn.set_tooltip_text(
            "Spalten- und Zeilenanordnung der Wetteransicht auf Standard zurücksetzen"
        )
        self._reset_layout_btn.set_no_show_all(True)
        self._reset_layout_btn.connect("clicked", self._on_reset_weather_layout)
        sb_inner.pack_start(self._reset_layout_btn, False, False, 0)

        # Inline-Ortssuche (Open-Meteo Geocoding) direkt in der Seitenleiste
        self._search_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._search_panel.set_no_show_all(True)

        self._search_panel.pack_start(
            Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2
        )
        self._search_entry = Gtk.Entry()
        self._search_entry.set_placeholder_text("Ort suchen (z. B. Hamburg)…")
        self._search_entry.connect("activate", self._on_run_search)
        self._search_panel.pack_start(self._search_entry, False, False, 0)

        s_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        s_go = Gtk.Button.new_with_label("Suchen")
        s_go.get_style_context().add_class("cn-primary-btn")
        s_go.connect("clicked", self._on_run_search)
        s_close = Gtk.Button.new_with_label("Schließen")
        s_close.connect("clicked", self._on_toggle_search)
        s_btn_row.pack_start(s_go, True, True, 0)
        s_btn_row.pack_end(s_close, False, False, 0)
        self._search_panel.pack_start(s_btn_row, False, False, 0)

        self._search_status_lbl = Gtk.Label()
        self._search_status_lbl.set_xalign(0.0)
        self._search_status_lbl.set_line_wrap(True)
        self._search_status_lbl.get_style_context().add_class("dim-label")
        self._search_panel.pack_start(self._search_status_lbl, False, False, 0)

        self._search_results_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._search_panel.pack_start(self._search_results_box, False, False, 0)
        sb_inner.pack_start(self._search_panel, False, False, 0)

        sb_inner.set_focus_vadjustment(sb_scroll.get_vadjustment())
        sb_scroll.add(sb_inner)
        self._sb_scroll = sb_scroll
        sidebar_box.pack_start(sb_scroll, True, True, 0)

        if not self._external_sidebar:
            self.pack_start(sidebar_box, False, False, 0)

        # Scrollbarer Hauptinhalt
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_overlay_scrolling(False)
        self._body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self._body.set_margin_start(18)
        self._body.set_margin_end(18)
        self._body.set_margin_top(14 if self._external_sidebar else 4)
        self._body.set_margin_bottom(24)
        scrolled.add(self._body)
        self.pack_start(scrolled, True, True, 0)

    def get_locations_sidebar_widget(self) -> Gtk.Widget:
        """Liefert das vertikale Orts-Seitenleisten-Widget fuer ClockensteinWindow."""
        return self._sidebar_widget

    def _on_destroy(self, *_args: Any) -> None:
        self._alive = False
        self._cancel_drop_clear()

    def _get_locations(self) -> list[dict[str, Any]]:
        locs = self._get_store().get("weather_locations") or []
        return locs if isinstance(locs, list) else []

    def get_default_location(self) -> dict[str, Any] | None:
        locs = self._get_locations()
        if not locs:
            return None
        return next((loc for loc in locs if loc.get("is_default")), locs[0])

    def get_active_location(self) -> dict[str, Any] | None:
        locs = self._get_locations()
        if not locs:
            return None
        if self._active_location_id:
            found = next((loc for loc in locs if loc.get("id") == self._active_location_id), None)
            if found:
                return found
        default_loc = self.get_default_location()
        self._active_location_id = default_loc["id"] if default_loc else None
        return default_loc

    def get_default_snapshot(self) -> dict[str, Any] | None:
        default_loc = self.get_default_location()
        if not default_loc:
            return None
        return self._snapshots.get(default_loc["id"])

    def focus_date(self, date_iso: str) -> None:
        default_loc = self.get_default_location()
        if default_loc:
            self._active_location_id = default_loc["id"]
        self._focus_date_iso = date_iso[:10]
        self.refresh()
        self.refresh_active_location(force=False)

    def fetch_location_async(self, location: dict[str, Any], force: bool = False) -> None:
        store = self._get_store()
        if not bool(store.get("settings", {}).get("modules", {}).get("weather", False)):
            return
        loc_id = str(location["id"])
        if loc_id in self._loading_ids:
            return
        now_ts = time.time()
        cached_snap = self._snapshots.get(loc_id)
        schema_ok = bool(cached_snap and int(cached_snap.get("schema_version") or 0) >= 2)
        if (
            not force
            and cached_snap is not None
            and schema_ok
            and (now_ts - self._last_fetch_ts.get(loc_id, 0.0)) < 600
        ):
            return

        self._loading_ids.add(loc_id)
        self._errors.pop(loc_id, None)
        self.refresh()

        def _worker() -> None:
            try:
                snap = fetch_weather_snapshot(location)
                err_msg = ""
            except Exception as exc:
                snap = None
                err_msg = str(exc)

            def _apply() -> bool:
                self._loading_ids.discard(loc_id)
                if snap is not None:
                    self._snapshots[loc_id] = snap
                    self._last_fetch_ts[loc_id] = time.time()
                    self._errors.pop(loc_id, None)
                    save_weather_cache(self._snapshots)
                    self._on_snapshot_updated(loc_id, snap)
                elif err_msg:
                    self._errors[loc_id] = err_msg
                if self._alive:
                    self.refresh()
                return False

            GLib.idle_add(_apply)

        threading.Thread(
            target=_worker, daemon=True, name=f"clockenstein-weather-{loc_id}"
        ).start()

    def refresh_active_location(self, force: bool = False) -> None:
        loc = self.get_active_location()
        if loc is not None:
            self.fetch_location_async(loc, force=force)

    def refresh_default_location(self, force: bool = False) -> None:
        loc = self.get_default_location()
        if loc is not None:
            self.fetch_location_async(loc, force=force)

    def _on_toggle_search(self, *_args: Any) -> None:
        self._search_visible = not self._search_visible
        if self._search_visible:
            # In GTK3 bricht show_all() sofort ab, solange no_show_all=True gesetzt ist;
            # daher voruebergehend deaktivieren, Kinder sichtbar machen und wieder schuetzen.
            self._search_panel.set_no_show_all(False)
            self._search_panel.show_all()
            self._search_panel.set_no_show_all(True)
            self._search_entry.grab_focus()
        else:
            self._search_panel.hide()
            self._search_status_lbl.set_text("")
            for ch in self._search_results_box.get_children():
                self._search_results_box.remove(ch)

    def _on_run_search(self, *_args: Any) -> None:
        q = self._search_entry.get_text().strip()
        if len(q) < 2:
            self._search_status_lbl.set_text("Bitte mindestens 2 Zeichen eingeben.")
            return
        self._search_status_lbl.set_text(f"Suche nach „{q}“…")

        def _worker() -> None:
            try:
                hits = search_weather_locations(q)
                err = ""
            except Exception as exc:
                hits = []
                err = f"Suche fehlgeschlagen: {exc}"

            def _render_hits() -> bool:
                if not self._alive:
                    return False
                for ch in self._search_results_box.get_children():
                    self._search_results_box.remove(ch)
                if err:
                    self._search_status_lbl.set_text(err)
                    return False
                if not hits:
                    self._search_status_lbl.set_text("Keine Orte gefunden.")
                    return False
                self._search_status_lbl.set_text(f"{len(hits)} Treffer:")
                for item in hits[:6]:
                    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    sub = ", ".join(p for p in [item.get("admin1"), item.get("country")] if p)
                    lbl_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                    lbl = Gtk.Label()
                    lbl.set_markup(f"<small><b>{GLib.markup_escape_text(item['name'])}</b></small>")
                    lbl.set_xalign(0.0)
                    lbl.set_ellipsize(Pango.EllipsizeMode.END)
                    lbl_box.pack_start(lbl, False, False, 0)
                    if sub:
                        sub_lbl = Gtk.Label()
                        sub_lbl.set_markup(f"<span size='x-small'>{GLib.markup_escape_text(sub)}</span>")
                        sub_lbl.set_xalign(0.0)
                        sub_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                        sub_lbl.get_style_context().add_class("dim-label")
                        lbl_box.pack_start(sub_lbl, False, False, 0)
                    add_b = Gtk.Button.new_with_label("+")
                    add_b.set_tooltip_text(f"{item['name']} hinzufügen")
                    add_b.connect("clicked", self._on_add_location_hit, item)
                    row.pack_start(lbl_box, True, True, 0)
                    row.pack_end(add_b, False, False, 0)
                    self._search_results_box.pack_start(row, False, False, 0)
                self._search_results_box.show_all()
                return False

            GLib.idle_add(_render_hits)

        threading.Thread(target=_worker, daemon=True, name="clockenstein-weather-geo").start()

    def _on_add_location_hit(self, _btn: Gtk.Button, loc: dict[str, Any]) -> None:
        store = self._get_store()
        locs = store.setdefault("weather_locations", [])
        if not any(existing.get("id") == loc["id"] for existing in locs):
            new_loc = dict(loc)
            new_loc["is_default"] = len(locs) == 0
            locs.append(new_loc)
        self._active_location_id = loc["id"]
        self._search_visible = False
        self._search_panel.hide()
        self._search_entry.set_text("")
        self._search_status_lbl.set_text("")
        for ch in self._search_results_box.get_children():
            self._search_results_box.remove(ch)
        self._on_mutate()
        self.fetch_location_async(loc, force=True)

    def _on_select_location(self, _btn: Gtk.Button, loc_id: str) -> None:
        self._active_location_id = loc_id
        self._focus_date_iso = None
        self.refresh()
        self.refresh_active_location(force=False)

    def _on_set_default_location(self, _btn: Gtk.Button, loc_id: str) -> None:
        locs = self._get_store().setdefault("weather_locations", [])
        for loc in locs:
            loc["is_default"] = loc.get("id") == loc_id
        self._on_mutate()
        self.refresh()

    def _on_remove_location(self, _btn: Gtk.Button, loc_id: str) -> None:
        store = self._get_store()
        locs = store.setdefault("weather_locations", [])
        if len(locs) <= 1:
            return
        remaining = [loc for loc in locs if loc.get("id") != loc_id]
        if remaining and not any(loc.get("is_default") for loc in remaining):
            remaining[0]["is_default"] = True
        store["weather_locations"] = remaining
        if self._active_location_id == loc_id and remaining:
            self._active_location_id = remaining[0]["id"]
        self._on_mutate()
        self.refresh()

    def _get_weather_layout(self) -> list[list[list[str]]]:
        settings = self._get_store().get("settings", {})
        return normalize_weather_layout(settings.get("weather_layout"))

    def _on_reset_weather_layout(self, *_args: Any) -> None:
        settings = self._get_store().setdefault("settings", {})
        settings["weather_layout"] = _clone_weather_layout(DEFAULT_WEATHER_LAYOUT)
        self._on_mutate()

    def _commit_layout_move(
        self, widget_id: str, kind: str, row_idx: int, col_idx: int, item_idx: int = 0
    ) -> bool:
        if not self._alive or widget_id not in ALL_WEATHER_WIDGET_IDS:
            return False
        current = self._get_weather_layout()
        updated = move_weather_widget(current, widget_id, kind, row_idx, col_idx, item_idx)
        if updated != current:
            settings = self._get_store().setdefault("settings", {})
            settings["weather_layout"] = updated
            self._on_mutate()
        return False

    def _is_dark_theme(self) -> bool:
        return _theme_is_dark(self)

    def _accent_hex(self, token: str) -> str:
        return _theme_accent_hex(token, self)

    def _theme_adjust_color(self, hex_color: str) -> str:
        mapping = {
            "#1E8E5A": "emerald",
            "#10B981": "emerald",
            "#0284C7": "sky",
            "#2563EB": "blue",
            "#65A30D": "lime",
            "#D97706": "amber",
            "#EA580C": "orange",
            "#DC2626": "red",
            "#7C3AED": "violet",
            "#6B7280": "muted",
        }
        tok = mapping.get(hex_color.upper())
        return self._accent_hex(tok) if tok else hex_color

    def _cancel_drop_clear(self) -> None:
        if self._drop_clear_timer_id is not None:
            try:
                GLib.source_remove(self._drop_clear_timer_id)
            except Exception:
                pass
            self._drop_clear_timer_id = None

    def _schedule_drop_clear(self) -> None:
        self._cancel_drop_clear()
        self._drop_clear_timer_id = GLib.timeout_add(180, self._clear_drop_target_idle)

    def _clear_drop_target_idle(self) -> bool:
        self._drop_clear_timer_id = None
        if self._alive:
            self._set_active_drop_target(None)
        return False

    def _set_active_drop_target(self, target: tuple[str, int, int, int] | None) -> None:
        if not self._alive:
            return
        if target is not None and self._dragging_widget_id:
            if is_noop_weather_move(
                self._current_layout,
                self._dragging_widget_id,
                target[0],
                target[1],
                target[2],
                target[3],
            ):
                target = None
        if target == self._active_drop_target:
            return
        self._active_drop_target = target
        for r_idx, ph in enumerate(self._row_placeholder_widgets):
            ph.set_visible(target == ("row", r_idx, 0, 0))
        for r_idx, ph_list in self._col_placeholder_widgets.items():
            for c_idx, ph in enumerate(ph_list):
                ph.set_visible(target == ("col", r_idx, c_idx, 0))
        for (r_idx, c_idx), ph_list in self._stack_placeholder_widgets.items():
            for i_idx, ph in enumerate(ph_list):
                ph.set_visible(target == ("stack", r_idx, c_idx, i_idx))

    @staticmethod
    def _make_drag_handle() -> Gtk.Label:
        grip = Gtk.Label(label="⋮⋮")
        grip.get_style_context().add_class("cn-weather-drag-handle")
        grip.set_tooltip_text("Mit der Maus ziehen, um diese Kachel in Spalten oder Zeilen neu zu platzieren")
        return grip

    def _build_row_placeholder(self, row_idx: int) -> Gtk.EventBox:
        ev = Gtk.EventBox()
        ev.set_hexpand(True)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        box.set_size_request(-1, 48)
        box.set_hexpand(True)
        box.get_style_context().add_class("cn-weather-drop-placeholder")

        hint_lbl = Gtk.Label()
        hint_lbl.set_markup(
            f"<small><span foreground='{self._accent_hex('emerald')}'>"
            "<b>Als eigene Zeile hier platzieren</b></span></small>"
        )
        hint_lbl.set_halign(Gtk.Align.CENTER)
        hint_lbl.set_valign(Gtk.Align.CENTER)
        box.pack_start(hint_lbl, True, True, 0)
        ev.add(box)
        ev.show_all()
        ev.set_no_show_all(True)
        ev.set_visible(False)

        ev.drag_dest_set(
            Gtk.DestDefaults.MOTION | Gtk.DestDefaults.DROP,
            _DND_WEATHER_TARGETS,
            Gdk.DragAction.MOVE,
        )

        def _on_motion(_w: Gtk.Widget, ctx: Gdk.DragContext, _x: int, _y: int, time_: int) -> bool:
            if not self._dragging_widget_id:
                return False
            self._cancel_drop_clear()
            Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time_)
            self._set_active_drop_target(("row", row_idx, 0, 0))
            return True

        def _on_leave(_w: Gtk.Widget, _ctx: Gdk.DragContext, _time: int) -> None:
            self._schedule_drop_clear()

        def _on_drop(
            _w: Gtk.Widget,
            ctx: Gdk.DragContext,
            _x: int,
            _y: int,
            sel: Gtk.SelectionData,
            _info: int,
            time_: int,
        ) -> None:
            self._cancel_drop_clear()
            self._set_active_drop_target(None)
            wid = (sel.get_text() or self._dragging_widget_id or "").strip()
            valid = wid in ALL_WEATHER_WIDGET_IDS and not is_noop_weather_move(
                self._current_layout, wid, "row", row_idx, 0, 0
            )
            Gtk.drag_finish(ctx, valid, False, time_)
            if valid:
                GLib.idle_add(self._commit_layout_move, wid, "row", row_idx, 0, 0)

        ev.connect("drag-motion", _on_motion)
        ev.connect("drag-leave", _on_leave)
        ev.connect("drag-data-received", _on_drop)
        self._row_placeholder_widgets.append(ev)
        return ev

    def _build_col_placeholder(self, row_idx: int, col_idx: int) -> Gtk.EventBox:
        ev = Gtk.EventBox()
        ev.set_vexpand(True)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.set_size_request(58, -1)
        box.set_vexpand(True)
        box.get_style_context().add_class("cn-weather-drop-placeholder")
        ev.add(box)
        ev.show_all()
        ev.set_no_show_all(True)
        ev.set_visible(False)

        ev.drag_dest_set(
            Gtk.DestDefaults.MOTION | Gtk.DestDefaults.DROP,
            _DND_WEATHER_TARGETS,
            Gdk.DragAction.MOVE,
        )

        def _on_motion(_w: Gtk.Widget, ctx: Gdk.DragContext, _x: int, _y: int, time_: int) -> bool:
            if not self._dragging_widget_id:
                return False
            self._cancel_drop_clear()
            Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time_)
            self._set_active_drop_target(("col", row_idx, col_idx, 0))
            return True

        def _on_leave(_w: Gtk.Widget, _ctx: Gdk.DragContext, _time: int) -> None:
            self._schedule_drop_clear()

        def _on_drop(
            _w: Gtk.Widget,
            ctx: Gdk.DragContext,
            _x: int,
            _y: int,
            sel: Gtk.SelectionData,
            _info: int,
            time_: int,
        ) -> None:
            self._cancel_drop_clear()
            self._set_active_drop_target(None)
            wid = (sel.get_text() or self._dragging_widget_id or "").strip()
            valid = wid in ALL_WEATHER_WIDGET_IDS and not is_noop_weather_move(
                self._current_layout, wid, "col", row_idx, col_idx, 0
            )
            Gtk.drag_finish(ctx, valid, False, time_)
            if valid:
                GLib.idle_add(self._commit_layout_move, wid, "col", row_idx, col_idx, 0)

        ev.connect("drag-motion", _on_motion)
        ev.connect("drag-leave", _on_leave)
        ev.connect("drag-data-received", _on_drop)
        self._col_placeholder_widgets.setdefault(row_idx, []).append(ev)
        return ev

    def _build_stack_placeholder(
        self, row_idx: int, col_idx: int, item_idx: int
    ) -> Gtk.EventBox:
        ev = Gtk.EventBox()
        ev.set_hexpand(True)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        box.set_size_request(-1, 56)
        box.set_hexpand(True)
        box.get_style_context().add_class("cn-weather-drop-placeholder")

        hint_lbl = Gtk.Label()
        hint_lbl.set_markup(
            f"<small><span foreground='{self._accent_hex('emerald')}'>"
            "<b>In dieser Spalte platzieren</b></span></small>"
        )
        hint_lbl.set_halign(Gtk.Align.CENTER)
        hint_lbl.set_valign(Gtk.Align.CENTER)
        box.pack_start(hint_lbl, True, True, 0)
        ev.add(box)
        ev.show_all()
        ev.set_no_show_all(True)
        ev.set_visible(False)

        ev.drag_dest_set(
            Gtk.DestDefaults.MOTION | Gtk.DestDefaults.DROP,
            _DND_WEATHER_TARGETS,
            Gdk.DragAction.MOVE,
        )

        def _on_motion(_w: Gtk.Widget, ctx: Gdk.DragContext, _x: int, _y: int, time_: int) -> bool:
            if not self._dragging_widget_id:
                return False
            self._cancel_drop_clear()
            Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time_)
            self._set_active_drop_target(("stack", row_idx, col_idx, item_idx))
            return True

        def _on_leave(_w: Gtk.Widget, _ctx: Gdk.DragContext, _time: int) -> None:
            self._schedule_drop_clear()

        def _on_drop(
            _w: Gtk.Widget,
            ctx: Gdk.DragContext,
            _x: int,
            _y: int,
            sel: Gtk.SelectionData,
            _info: int,
            time_: int,
        ) -> None:
            self._cancel_drop_clear()
            self._set_active_drop_target(None)
            wid = (sel.get_text() or self._dragging_widget_id or "").strip()
            valid = wid in ALL_WEATHER_WIDGET_IDS and not is_noop_weather_move(
                self._current_layout, wid, "stack", row_idx, col_idx, item_idx
            )
            Gtk.drag_finish(ctx, valid, False, time_)
            if valid:
                GLib.idle_add(self._commit_layout_move, wid, "stack", row_idx, col_idx, item_idx)

        ev.connect("drag-motion", _on_motion)
        ev.connect("drag-leave", _on_leave)
        ev.connect("drag-data-received", _on_drop)
        self._stack_placeholder_widgets.setdefault((row_idx, col_idx), []).append(ev)
        return ev

    def _wrap_draggable_card(
        self,
        widget_id: str,
        card_panel: Gtk.Box,
        row_idx: int,
        col_idx: int,
        item_idx: int,
        col_len: int,
    ) -> Gtk.EventBox:
        ev = Gtk.EventBox()
        ev.get_style_context().add_class("cn-weather-drag-card")
        ev.set_hexpand(True)
        ev.set_vexpand(True)
        ev.add(card_panel)

        ev.drag_source_set(
            Gdk.ModifierType.BUTTON1_MASK,
            _DND_WEATHER_TARGETS,
            Gdk.DragAction.MOVE,
        )
        ev.drag_dest_set(
            Gtk.DestDefaults.MOTION | Gtk.DestDefaults.DROP,
            _DND_WEATHER_TARGETS,
            Gdk.DragAction.MOVE,
        )

        def _compute_card_drop_target(
            w: Gtk.Widget, x: int, y: int
        ) -> tuple[str, int, int, int]:
            alloc = w.get_allocation()
            w_px = max(1, alloc.width)
            h_px = max(1, alloc.height)
            rel_y = float(y) / float(h_px)
            rel_x = float(x) / float(w_px)
            if rel_x < 0.22:
                return ("col", row_idx, col_idx, 0)
            if rel_x > 0.78:
                return ("col", row_idx, col_idx + 1, 0)
            if item_idx == 0 and rel_y < 0.14:
                return ("row", row_idx, 0, 0)
            if item_idx == col_len - 1 and rel_y > 0.86:
                return ("row", row_idx + 1, 0, 0)
            if rel_y < 0.5:
                return ("stack", row_idx, col_idx, item_idx)
            return ("stack", row_idx, col_idx, item_idx + 1)

        def _on_drag_begin(_w: Gtk.Widget, _ctx: Gdk.DragContext) -> None:
            self._cancel_drop_clear()
            self._dragging_widget_id = widget_id
            card_panel.get_style_context().add_class("cn-weather-card-dragging")

        def _on_drag_end(_w: Gtk.Widget, _ctx: Gdk.DragContext) -> None:
            self._cancel_drop_clear()
            self._dragging_widget_id = None
            card_panel.get_style_context().remove_class("cn-weather-card-dragging")
            self._set_active_drop_target(None)

        def _on_drag_data_get(
            _w: Gtk.Widget,
            _ctx: Gdk.DragContext,
            sel: Gtk.SelectionData,
            _info: int,
            _time: int,
        ) -> None:
            sel.set_text(widget_id, -1)

        def _on_drag_motion(
            w: Gtk.Widget, ctx: Gdk.DragContext, x: int, y: int, time_: int
        ) -> bool:
            drag_id = self._dragging_widget_id
            if not drag_id or drag_id == widget_id:
                self._set_active_drop_target(None)
                return False
            self._cancel_drop_clear()
            target = _compute_card_drop_target(w, x, y)
            if is_noop_weather_move(
                self._current_layout, drag_id, target[0], target[1], target[2], target[3]
            ):
                self._set_active_drop_target(None)
                return False
            Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time_)
            self._set_active_drop_target(target)
            return True

        def _on_drag_leave(_w: Gtk.Widget, _ctx: Gdk.DragContext, _time: int) -> None:
            self._schedule_drop_clear()

        def _on_drag_data_received(
            w: Gtk.Widget,
            ctx: Gdk.DragContext,
            x: int,
            y: int,
            sel: Gtk.SelectionData,
            _info: int,
            time_: int,
        ) -> None:
            self._cancel_drop_clear()
            active_target = self._active_drop_target
            self._set_active_drop_target(None)
            wid = (sel.get_text() or self._dragging_widget_id or "").strip()
            if not wid or wid not in ALL_WEATHER_WIDGET_IDS:
                Gtk.drag_finish(ctx, False, False, time_)
                return
            target = active_target or _compute_card_drop_target(w, x, y)
            if is_noop_weather_move(
                self._current_layout, wid, target[0], target[1], target[2], target[3]
            ):
                Gtk.drag_finish(ctx, False, False, time_)
                return
            Gtk.drag_finish(ctx, True, False, time_)
            GLib.idle_add(
                self._commit_layout_move, wid, target[0], target[1], target[2], target[3]
            )

        ev.connect("drag-begin", _on_drag_begin)
        ev.connect("drag-end", _on_drag_end)
        ev.connect("drag-data-get", _on_drag_data_get)
        ev.connect("drag-motion", _on_drag_motion)
        ev.connect("drag-leave", _on_drag_leave)
        ev.connect("drag-data-received", _on_drag_data_received)
        return ev

    def _build_current_card(
        self,
        active_loc: dict[str, Any],
        snap: dict[str, Any],
        cur: dict[str, Any],
        today_daily: dict[str, Any],
        wmo: dict[str, str],
        unit: str,
        row_cols: int,
    ) -> Gtk.Box:
        hero_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        hero_panel.get_style_context().add_class("cn-panel")
        hero_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        hero_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        loc_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        sub_place = " · ".join(p for p in [active_loc.get("admin1"), active_loc.get("country")] if p)
        if sub_place:
            reg_lbl = Gtk.Label()
            reg_lbl.set_markup(f"<small>{GLib.markup_escape_text(sub_place)}</small>")
            reg_lbl.set_xalign(0.0)
            reg_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            reg_lbl.get_style_context().add_class("dim-label")
            loc_info.pack_start(reg_lbl, False, False, 0)

        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        title_lbl = Gtk.Label()
        title_lbl.set_markup(f"<big><b>{GLib.markup_escape_text(active_loc['name'])}</b></big>")
        title_lbl.set_xalign(0.0)
        title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        name_row.pack_start(title_lbl, False, False, 0)
        if active_loc.get("is_default"):
            def_tag = Gtk.Label()
            def_tag.set_markup(
                f"<small><span foreground='{self._accent_hex('emerald')}'><b>Standard</b></span></small>"
            )
            def_tag.set_valign(Gtk.Align.END)
            name_row.pack_start(def_tag, False, False, 0)
        loc_info.pack_start(name_row, False, False, 0)

        model_lbl = Gtk.Label()
        model_lbl.set_markup(f"<small>{GLib.markup_escape_text(str(snap.get('model', 'Open-Meteo')))}</small>")
        model_lbl.set_xalign(0.0)
        model_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        model_lbl.get_style_context().add_class("dim-label")
        loc_info.pack_start(_with_tooltip(model_lbl, WEATHER_ABBR_HELP["MODEL"]), False, False, 0)
        hero_top.pack_start(loc_info, True, True, 0)

        right_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        temp_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        temp_box.set_valign(Gtk.Align.CENTER)
        temp_box.pack_start(
            WeatherIconWidget(wmo["icon_key"], size=56 if row_cols <= 2 else 48), False, False, 0
        )
        big_temp = Gtk.Label()
        big_temp.set_markup(
            f"<span size='xx-large'><b>{GLib.markup_escape_text(format_temp(cur['temperature'], unit))}</b></span>"
        )
        big_temp.get_style_context().add_class("cn-mono")
        temp_box.pack_start(big_temp, False, False, 0)
        right_top.pack_start(temp_box, False, False, 0)

        hero_grip = self._make_drag_handle()
        hero_grip.set_valign(Gtk.Align.START)
        right_top.pack_end(hero_grip, False, False, 0)
        hero_top.pack_end(right_top, False, False, 0)
        hero_inner.pack_start(hero_top, False, False, 0)

        hl_txt = ""
        if today_daily:
            hl_txt = (
                f" · H <tt>{GLib.markup_escape_text(format_temp(today_daily['temp_max'], unit, False))}</tt> / "
                f"T <tt>{GLib.markup_escape_text(format_temp(today_daily['temp_min'], unit, False))}</tt>"
            )
        cond_summary = Gtk.Label()
        cond_summary.set_markup(
            f"<b>{GLib.markup_escape_text(wmo['label'])}</b> · Gefühlt "
            f"<b><tt>{GLib.markup_escape_text(format_temp(cur['apparent_temperature'], unit))}</tt></b>{hl_txt}"
        )
        cond_summary.set_xalign(0.0)
        cond_summary.set_ellipsize(Pango.EllipsizeMode.END)
        hero_inner.pack_start(_with_tooltip(cond_summary, WEATHER_ABBR_HELP["HT"]), False, False, 0)

        hero_inner.pack_start(Gtk.Box(), True, True, 0)
        hero_inner.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)

        metric_cols = 4 if row_cols == 1 else 2
        metrics_grid = Gtk.Grid(column_spacing=12, row_spacing=10)
        metrics_grid.set_column_homogeneous(True)
        rain_prob_today = today_daily.get("precipitation_probability_max", 0) if today_daily else 0
        cloud_cov = cur.get("cloud_cover")
        hum_sub = f" · Wolken {cloud_cov}%" if cloud_cov is not None else ""
        metrics_data = [
            (
                "Niederschlag",
                f"{cur['precipitation']:.1f} mm",
                f" · {rain_prob_today}%",
                WEATHER_ABBR_HELP["MM"],
            ),
            (
                "Wind & Böen",
                f"{round(cur['wind_speed'])} km/h",
                f" {format_wind_dir(cur.get('wind_direction'))} · Böen {round(cur['wind_gusts'])} km/h",
                WEATHER_ABBR_HELP["WIND"],
            ),
            (
                "Luftfeuchtigkeit",
                f"{cur['humidity']}%",
                hum_sub,
                "Relative Luftfeuchtigkeit in Prozent sowie aktueller Bewölkungsgrad des Himmels.",
            ),
            (
                "Luftdruck",
                f"{round(cur['pressure'])} hPa",
                "",
                WEATHER_ABBR_HELP["HPA"],
            ),
        ]
        for idx, (m_title, m_primary, m_secondary, m_tip) in enumerate(metrics_data):
            m_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            mt = Gtk.Label()
            mt.set_markup(f"<small>{GLib.markup_escape_text(m_title)}</small>")
            mt.set_xalign(0.0)
            mt.set_ellipsize(Pango.EllipsizeMode.END)
            mt.get_style_context().add_class("dim-label")
            mv = Gtk.Label()
            sec_markup = (
                f"<span alpha='65%'><tt>{GLib.markup_escape_text(m_secondary)}</tt></span>"
                if m_secondary
                else ""
            )
            mv.set_markup(
                f"<small><b><tt>{GLib.markup_escape_text(m_primary)}</tt></b>{sec_markup}</small>"
            )
            mv.set_xalign(0.0)
            mv.set_ellipsize(Pango.EllipsizeMode.END)
            m_card.pack_start(mt, False, False, 0)
            m_card.pack_start(mv, False, False, 0)
            metrics_grid.attach(
                _with_tooltip(m_card, m_tip), idx % metric_cols, idx // metric_cols, 1, 1
            )

        hero_inner.pack_start(metrics_grid, False, False, 0)
        hero_panel.pack_start(hero_inner, True, True, 0)
        return hero_panel

    def _build_sun_uv_card(
        self,
        active_loc: dict[str, Any],
        snap: dict[str, Any],
        cur: dict[str, Any],
        focused_daily: dict[str, Any],
    ) -> Gtk.Box:
        sun_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sun_panel.get_style_context().add_class("cn-panel")
        sun_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        sun_hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sun_hdr = Gtk.Label()
        sun_hdr.set_markup("<small><b>SONNE &amp; UV-INDEX</b></small>")
        sun_hdr.set_xalign(0.0)
        sun_hdr.set_ellipsize(Pango.EllipsizeMode.END)
        sun_hdr.get_style_context().add_class("dim-label")
        sun_hdr_row.pack_start(sun_hdr, True, True, 0)
        sun_hdr_row.pack_end(self._make_drag_handle(), False, False, 0)
        sun_inner.pack_start(sun_hdr_row, False, False, 0)

        sunrise_raw = str(focused_daily.get("sunrise", "")) if focused_daily else ""
        sunset_raw = str(focused_daily.get("sunset", "")) if focused_daily else ""
        sr_hhmm = sunrise_raw[11:16] if len(sunrise_raw) >= 16 else "—"
        ss_hhmm = sunset_raw[11:16] if len(sunset_raw) >= 16 else "—"

        sun_times_block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sun_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sr_box.pack_start(WeatherIconWidget("sunrise", size=22), False, False, 0)
        sr_l = Gtk.Label()
        sr_l.set_markup(f"<b><tt>{GLib.markup_escape_text(sr_hhmm)}</tt></b>")
        sr_box.pack_start(sr_l, False, False, 0)
        sun_row.pack_start(sr_box, False, False, 0)

        ss_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ss_box.pack_start(WeatherIconWidget("sunset", size=22), False, False, 0)
        ss_l = Gtk.Label()
        ss_l.set_markup(f"<b><tt>{GLib.markup_escape_text(ss_hhmm)}</tt></b>")
        ss_box.pack_start(ss_l, False, False, 0)
        sun_row.pack_end(ss_box, False, False, 0)
        sun_times_block.pack_start(sun_row, False, False, 0)

        cur_time_raw = str(cur.get("time") or "")
        location_today_iso = (
            cur_time_raw[:10]
            if len(cur_time_raw) >= 10
            else (
                str((snap.get("daily") or [{}])[0].get("date", ""))
                or date.today().isoformat()
            )
        )
        is_future_day = bool(self._focus_date_iso and self._focus_date_iso != location_today_iso)

        frac = 0.0
        daylight_val = "—"
        try:
            sr_dt = datetime.fromisoformat(sunrise_raw)
            ss_dt = datetime.fromisoformat(sunset_raw)
            total_s = max(1.0, (ss_dt - sr_dt).total_seconds())
            if cur_time_raw:
                try:
                    loc_now_dt = datetime.fromisoformat(cur_time_raw)
                except ValueError:
                    loc_now_dt = datetime.now()
            else:
                loc_now_dt = datetime.now()
            elapsed_s = (loc_now_dt - sr_dt).total_seconds()
            frac = max(0.0, min(1.0, elapsed_s / total_s))
            hrs, rem = divmod(int(total_s // 60), 60)
            daylight_val = f"{hrs} Std. {rem:02d} Min."
        except ValueError:
            pass
        sun_times_block.pack_start(
            MiniProgressBarWidget(frac, (0.961, 0.620, 0.043), height=7), False, False, 0
        )
        dl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        dl_left = Gtk.Label()
        dl_left.set_markup("<small>Tageslänge</small>")
        dl_left.get_style_context().add_class("dim-label")
        dl_right = Gtk.Label()
        dl_right.set_markup(f"<small><tt>{GLib.markup_escape_text(daylight_val)}</tt></small>")
        dl_right.get_style_context().add_class("dim-label")
        dl_row.pack_start(dl_left, False, False, 0)
        dl_row.pack_end(dl_right, False, False, 0)
        sun_times_block.pack_start(dl_row, False, False, 0)
        sun_inner.pack_start(sun_times_block, False, False, 0)

        # Mondphase (inkl. Hemisphaeren-Ausrichtung fuer Nord-/Suedhalbkugel)
        sun_inner.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 1)
        moon_date_iso = str(focused_daily.get("date", "")) if focused_daily else None
        lat_val = float(active_loc.get("latitude", 0.0))
        utc_off = int(snap.get("utc_offset_seconds") or 0)
        moon = get_moon_phase_info(
            moon_date_iso,
            latitude=lat_val,
            utc_offset_seconds=utc_off,
            is_today=not is_future_day,
        )
        moon_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        moon_row.pack_start(
            MoonPhaseWidget(
                moon["phase"],
                moon["illumination"],
                size=38,
                southern_hemisphere=moon["southern_hemisphere"],
            ),
            False,
            False,
            0,
        )
        moon_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        moon_info.set_valign(Gtk.Align.CENTER)
        moon_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        moon_name = Gtk.Label()
        moon_name.set_markup(f"<small><b>{GLib.markup_escape_text(moon['label'])}</b></small>")
        moon_name.set_xalign(0.0)
        moon_name.set_ellipsize(Pango.EllipsizeMode.END)
        moon_illum = Gtk.Label()
        moon_illum.set_markup(f"<small><tt>{moon['illumination']}%</tt></small>")
        moon_illum.get_style_context().add_class("dim-label")
        moon_top.pack_start(moon_name, True, True, 0)
        moon_top.pack_end(moon_illum, False, False, 0)
        moon_sub = Gtk.Label()
        moon_sub.set_markup(
            f"<small>{GLib.markup_escape_text(moon['hemisphere_label'])} · "
            f"{GLib.markup_escape_text(moon['next_milestone'])}</small>"
        )
        moon_sub.set_xalign(0.0)
        moon_sub.set_ellipsize(Pango.EllipsizeMode.END)
        moon_sub.get_style_context().add_class("dim-label")
        moon_info.pack_start(moon_top, False, False, 0)
        moon_info.pack_start(moon_sub, False, False, 0)
        moon_row.pack_start(moon_info, True, True, 0)
        moon_tip = (
            f"{moon['label']} ({moon['illumination']}% beleuchtet · Mondalter {moon['age_days']:.1f} Tage)\n"
            + (
                "Ansicht Südhalbkugel: Die beleuchtete Seite erscheint gegenüber Europa gespiegelt."
                if moon["southern_hemisphere"]
                else "Ansicht Nordhalbkugel (zunehmend rechts, abnehmend links beleuchtet)."
            )
        )
        sun_inner.pack_start(_with_tooltip(moon_row, moon_tip), False, False, 0)

        sun_inner.pack_start(Gtk.Box(), True, True, 0)
        sun_inner.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 1)

        uv_now = float(cur.get("uv_index", 0.0))
        raw_uv_max = float(focused_daily.get("uv_index_max", uv_now)) if focused_daily else uv_now
        uv_max = raw_uv_max if is_future_day else max(raw_uv_max, uv_now)
        uv_lvl, uv_col_raw, uv_tip = get_uv_meta(max(uv_now, uv_max))
        uv_col = self._theme_adjust_color(uv_col_raw)

        uv_block = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        uv_hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        uv_left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        uv_left.pack_start(WeatherIconWidget("sun", size=22), False, False, 0)
        uv_t = Gtk.Label()
        uv_t.set_markup("<small><b>UV-Index</b></small>")
        uv_left.pack_start(uv_t, False, False, 0)
        uv_badge = Gtk.Label()
        uv_badge.set_markup(
            f"<small><span foreground='{uv_col}'><b>{GLib.markup_escape_text(uv_lvl)}</b></span></small>"
        )
        uv_hdr_row.pack_start(uv_left, False, False, 0)
        uv_hdr_row.pack_end(uv_badge, False, False, 0)
        uv_block.pack_start(uv_hdr_row, False, False, 0)

        uv_vals = Gtk.Label()
        uv_vals.set_markup(
            f"<small><span alpha='70%'>Aktuell:</span></small> <b><tt>{uv_now:.1f}</tt></b>   "
            f"<small><span alpha='70%'>Max:</span></small> <b><tt>{uv_max:.1f}</tt></b>"
        )
        uv_vals.set_xalign(0.0)
        uv_block.pack_start(uv_vals, False, False, 0)

        uv_scale_val = uv_max if is_future_day else uv_now
        uv_scale_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        uv_scale_box.pack_start(
            UvIndexScaleWidget(uv_scale_val, None if is_future_day else uv_max),
            False,
            False,
            0,
        )
        uv_scale_labels = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        uv_sl_left = Gtk.Label()
        uv_sl_left.set_markup("<span size='x-small'>Niedrig</span>")
        uv_sl_left.set_xalign(0.0)
        uv_sl_left.get_style_context().add_class("dim-label")
        uv_sl_mid = Gtk.Label()
        uv_sl_mid.set_markup("<span size='x-small'>Hoch</span>")
        uv_sl_mid.set_xalign(0.5)
        uv_sl_mid.get_style_context().add_class("dim-label")
        uv_sl_right = Gtk.Label()
        uv_sl_right.set_markup("<span size='x-small'>Extrem</span>")
        uv_sl_right.set_xalign(1.0)
        uv_sl_right.get_style_context().add_class("dim-label")
        uv_scale_labels.pack_start(uv_sl_left, True, True, 0)
        uv_scale_labels.pack_start(uv_sl_mid, True, True, 0)
        uv_scale_labels.pack_end(uv_sl_right, True, True, 0)
        uv_scale_box.pack_start(uv_scale_labels, False, False, 0)
        uv_block.pack_start(uv_scale_box, False, False, 0)

        uv_tip_l = Gtk.Label()
        uv_tip_l.set_markup(f"<small>{GLib.markup_escape_text(uv_tip)}</small>")
        uv_tip_l.set_xalign(0.0)
        uv_tip_l.set_line_wrap(True)
        uv_tip_l.get_style_context().add_class("dim-label")
        uv_block.pack_start(uv_tip_l, False, False, 0)
        uv_full_tip = (
            f"UV-Index: Aktuell {uv_now:.1f} · Max {uv_max:.1f} ({uv_lvl})\n"
            f"{WEATHER_ABBR_HELP['UV']}"
        )
        sun_inner.pack_start(_with_tooltip(uv_block, uv_full_tip), False, False, 0)
        sun_panel.pack_start(sun_inner, True, True, 0)
        return sun_panel

    def _build_air_quality_card(self, snap: dict[str, Any], row_cols: int) -> Gtk.Box:
        aq_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        aq_panel.get_style_context().add_class("cn-panel")
        aq_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        aq_hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        aq_hdr = Gtk.Label()
        aq_hdr.set_markup("<small><b>LUFTQUALITÄT &amp; POLLENFLUG</b></small>")
        aq_hdr.set_xalign(0.0)
        aq_hdr.set_ellipsize(Pango.EllipsizeMode.END)
        aq_hdr.get_style_context().add_class("dim-label")
        aq_hdr_row.pack_start(aq_hdr, True, True, 0)
        aq_hdr_row.pack_end(self._make_drag_handle(), False, False, 0)
        aq_inner.pack_start(aq_hdr_row, False, False, 0)

        aq = snap.get("air_quality") or {}
        eaqi = aq.get("european_aqi")
        eaqi_lbl, eaqi_col_raw = get_eaqi_meta(eaqi)
        eaqi_col = self._theme_adjust_color(eaqi_col_raw)
        eaqi_val_txt = str(round(float(eaqi))) if eaqi is not None else "—"

        eaqi_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        eaqi_left = Gtk.Label()
        eaqi_left.set_markup(
            f"<span size='x-large'><b><tt>{GLib.markup_escape_text(eaqi_val_txt)}</tt></b></span> "
            "<small><span alpha='70%'>EAQI</span></small>"
        )
        eaqi_left.set_xalign(0.0)
        eaqi_right = Gtk.Label()
        eaqi_right.set_markup(
            f"<small><span foreground='{eaqi_col}'><b>{GLib.markup_escape_text(eaqi_lbl)}</b></span></small>"
        )
        eaqi_right.set_valign(Gtk.Align.END)
        eaqi_row.pack_start(eaqi_left, False, False, 0)
        eaqi_row.pack_end(eaqi_right, False, False, 0)
        aq_inner.pack_start(_with_tooltip(eaqi_row, WEATHER_ABBR_HELP["EAQI"]), False, False, 0)

        scale_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        scale_box.pack_start(AirQualityScaleWidget(eaqi), False, False, 0)
        scale_labels = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        sl_left = Gtk.Label()
        sl_left.set_markup("<span size='x-small'>Sehr gut</span>")
        sl_left.set_xalign(0.0)
        sl_left.get_style_context().add_class("dim-label")
        sl_mid = Gtk.Label()
        sl_mid.set_markup("<span size='x-small'>Mäßig</span>")
        sl_mid.set_xalign(0.5)
        sl_mid.get_style_context().add_class("dim-label")
        sl_right = Gtk.Label()
        sl_right.set_markup("<span size='x-small'>Sehr schlecht</span>")
        sl_right.set_xalign(1.0)
        sl_right.get_style_context().add_class("dim-label")
        scale_labels.pack_start(sl_left, True, True, 0)
        scale_labels.pack_start(sl_mid, True, True, 0)
        scale_labels.pack_end(sl_right, True, True, 0)
        scale_box.pack_start(scale_labels, False, False, 0)
        scale_tip = (
            f"Aktueller Wert: {eaqi_val_txt} EAQI ({eaqi_lbl})\n"
            "Skala: 0–20 Sehr gut · 21–40 Gut · 41–60 Mäßig · 61–80 Schlecht · 81–100+ Sehr schlecht"
        )
        aq_inner.pack_start(_with_tooltip(scale_box, scale_tip), False, False, 0)

        poll_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        poll_row.set_homogeneous(True)
        for p_key, p_markup, p_val in [
            ("PM2.5", "PM2.5", aq.get("pm2_5")),
            ("PM10", "PM10", aq.get("pm10")),
            ("O₃", "O<sub>3</sub>", aq.get("ozone")),
            ("NO₂", "NO<sub>2</sub>", aq.get("nitrogen_dioxide")),
        ]:
            p_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            p_card.get_style_context().add_class("cn-weather-subcard")
            pl_t = Gtk.Label()
            pl_t.set_markup(f"<span size='x-small'>{p_markup}</span>")
            pl_t.get_style_context().add_class("dim-label")
            val_s = f"{float(p_val):.0f}" if p_val is not None else "—"
            pl_v = Gtk.Label()
            pl_v.set_markup(f"<small><b><tt>{GLib.markup_escape_text(val_s)}</tt></b></small>")
            p_card.pack_start(pl_t, False, False, 0)
            p_card.pack_start(pl_v, False, False, 0)
            p_tip = WEATHER_ABBR_HELP.get(p_key, p_key)
            if p_val is not None:
                p_tip = f"{p_tip}\nAktuell: {float(p_val):.1f} µg/m³"
            poll_row.pack_start(_with_tooltip(p_card, p_tip), True, True, 0)
        aq_inner.pack_start(poll_row, False, False, 0)

        aq_inner.pack_start(Gtk.Box(), True, True, 0)
        aq_inner.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)

        pollen_hdr = Gtk.Label()
        pollen_hdr.set_markup("<small><b>Pollenflug (Europa)</b></small>")
        pollen_hdr.set_xalign(0.0)
        aq_inner.pack_start(_with_tooltip(pollen_hdr, WEATHER_ABBR_HELP["POLLEN"]), False, False, 0)

        pollen_map = aq.get("pollen") or {}
        pollen_defs = [
            ("alder", "Erle"),
            ("birch", "Birke"),
            ("grass", "Gräser"),
            ("mugwort", "Beifuß"),
            ("olive", "Olive"),
            ("ragweed", "Ambrosia"),
        ]
        pollen_cols = 3 if row_cols == 1 else 2
        pollen_grid = Gtk.Grid(column_spacing=14, row_spacing=4)
        pollen_grid.set_column_homogeneous(True)
        for idx, (pkey, plabel) in enumerate(pollen_defs):
            pval = pollen_map.get(pkey)
            p_txt, p_col_raw = get_pollen_meta(pval)
            p_col = self._theme_adjust_color(p_col_raw)
            prow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            prow.get_style_context().add_class("cn-weather-pollen-row")
            pl_name = Gtk.Label()
            pl_name.set_markup(f"<small>{GLib.markup_escape_text(plabel)}</small>")
            pl_name.set_xalign(0.0)
            pl_name.set_ellipsize(Pango.EllipsizeMode.END)
            pl_val = Gtk.Label()
            pl_val.set_markup(
                f"<small><span foreground='{p_col}'><b>{GLib.markup_escape_text(p_txt)}</b></span></small>"
            )
            pl_val.set_xalign(1.0)
            prow.pack_start(pl_name, True, True, 0)
            prow.pack_end(pl_val, False, False, 0)
            p_detail = f" ({float(pval):.1f} Körner/m³)" if pval is not None else ""
            prow_tip = f"{plabel}: {p_txt}{p_detail}\n{WEATHER_ABBR_HELP['POLLEN']}"
            pollen_grid.attach(
                _with_tooltip(prow, prow_tip), idx % pollen_cols, idx // pollen_cols, 1, 1
            )
        aq_inner.pack_start(pollen_grid, False, False, 0)
        aq_panel.pack_start(aq_inner, True, True, 0)
        return aq_panel

    def _build_hourly_card(self, snap: dict[str, Any], unit: str) -> Gtk.Box:
        hourly_all = snap.get("hourly") or []
        if self._focus_date_iso:
            hourly_slice = [h for h in hourly_all if h["time"].startswith(self._focus_date_iso)]
            h_heading = f"STÜNDLICH · {_format_german_day_header(self._focus_date_iso).upper()}"
        else:
            cur_time_raw = str((snap.get("current") or {}).get("time") or "")
            now_key = (
                f"{cur_time_raw[:13]}:00"
                if len(cur_time_raw) >= 13
                else datetime.now().strftime("%Y-%m-%dT%H:00")
            )
            start_i = next((i for i, h in enumerate(hourly_all) if h["time"] >= now_key), 0)
            hourly_slice = hourly_all[start_i : start_i + 24]
            h_heading = "NÄCHSTE 24 STUNDEN"

        sky_col = self._accent_hex("sky")
        emerald_col = self._accent_hex("emerald")

        h_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        h_panel.get_style_context().add_class("cn-panel")

        h_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        h_lbl = Gtk.Label()
        h_lbl.set_markup(f"<small><b>{GLib.markup_escape_text(h_heading)}</b></small>")
        h_lbl.set_xalign(0.0)
        h_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        h_lbl.get_style_context().add_class("dim-label")
        h_top.pack_start(h_lbl, True, True, 0)
        h_top.pack_end(self._make_drag_handle(), False, False, 0)
        if self._focus_date_iso:
            reset_h_btn = Gtk.Button.new_with_label("24 Std.")
            reset_h_btn.set_tooltip_text("Zurück zu den nächsten 24 Stunden")
            reset_h_btn.connect("clicked", self._on_clear_focus_date)
            h_top.pack_end(reset_h_btn, False, False, 0)
        if len(hourly_slice) > 6:
            scroll_hint = Gtk.Label()
            scroll_hint.set_markup("<span size='x-small'>← → scrollen</span>")
            scroll_hint.get_style_context().add_class("dim-label")
            h_top.pack_end(scroll_hint, False, False, 4)
        h_panel.pack_start(h_top, False, False, 0)

        h_scroll = Gtk.ScrolledWindow()
        h_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        h_scroll.set_overlay_scrolling(False)
        h_scroll.set_propagate_natural_width(False)
        h_scroll.set_min_content_width(140)
        h_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        h_strip.set_margin_bottom(6)
        for idx, h in enumerate(hourly_slice):
            is_now = (not self._focus_date_iso) and idx == 0
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            col.set_size_request(82, -1)
            col.get_style_context().add_class(
                "cn-weather-hour-card-now" if is_now else "cn-weather-hour-card"
            )

            hh_lbl = Gtk.Label()
            if is_now:
                hh_lbl.set_markup(
                    f"<small><span foreground='{emerald_col}'><b>Jetzt</b></span></small>"
                )
            else:
                hh_lbl.set_markup(f"<small><tt>{GLib.markup_escape_text(h['time'][11:16])}</tt></small>")
                hh_lbl.get_style_context().add_class("dim-label")

            hwmo = get_wmo_meta(h["weather_code"], h["is_day"])
            icon_w = WeatherIconWidget(hwmo["icon_key"], size=34)

            t_lbl = Gtk.Label()
            t_lbl.set_markup(
                f"<b><tt>{GLib.markup_escape_text(format_temp(h['temperature'], unit, False))}</tt></b>"
            )

            rain_p = max(0, min(100, int(h["precipitation_probability"])))
            rain_bar = MiniProgressBarWidget(rain_p / 100.0, (0.055, 0.647, 0.914), height=4)
            precip_mm = float(h.get("precipitation", 0.0))
            mm_part = f" · {precip_mm:.1f}" if precip_mm >= 0.1 else ""
            p_lbl = Gtk.Label()
            p_lbl.set_markup(
                f"<span size='x-small' foreground='{sky_col}'><tt>{rain_p}%{mm_part}</tt></span>"
            )

            w_lbl = Gtk.Label()
            w_lbl.set_markup(f"<span size='x-small'><tt>{round(h['wind_speed'])} km/h</tt></span>")
            w_lbl.get_style_context().add_class("dim-label")

            col.pack_start(hh_lbl, False, False, 0)
            col.pack_start(icon_w, False, False, 0)
            col.pack_start(t_lbl, False, False, 0)
            col.pack_start(rain_bar, False, False, 0)
            col.pack_start(p_lbl, False, False, 0)
            col.pack_start(w_lbl, False, False, 0)
            h_strip.pack_start(col, False, False, 0)

        h_scroll.add(h_strip)
        h_panel.pack_start(h_scroll, True, True, 0)
        return h_panel

    def _build_daily_card(
        self, daily: list[dict[str, Any]], unit: str, row_cols: int
    ) -> Gtk.Box:
        sky_col = self._accent_hex("sky")

        d_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        d_panel.get_style_context().add_class("cn-panel")

        d_hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        d_hdr = Gtk.Label()
        d_hdr.set_markup("<small><b>7-TAGE-VORHERSAGE</b></small>")
        d_hdr.set_xalign(0.0)
        d_hdr.set_ellipsize(Pango.EllipsizeMode.END)
        d_hdr.get_style_context().add_class("dim-label")
        d_hdr_row.pack_start(d_hdr, True, True, 0)
        d_hdr_row.pack_end(self._make_drag_handle(), False, False, 0)
        if row_cols <= 2:
            d_hint = Gtk.Label()
            d_hint.set_markup(
                "<small>Tag anklicken für stündliche Details</small>"
                if row_cols == 1
                else "<small>Tag anklicken</small>"
            )
            d_hint.set_ellipsize(Pango.EllipsizeMode.END)
            d_hint.get_style_context().add_class("dim-label")
            d_hdr_row.pack_end(d_hint, False, False, 0)
        d_panel.pack_start(d_hdr_row, False, False, 2)

        week_min = min((float(d["temp_min"]) for d in daily), default=0.0)
        week_max = max((float(d["temp_max"]) for d in daily), default=20.0)

        rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for idx, day_item in enumerate(daily):
            if idx > 0:
                rows_box.pack_start(
                    Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0
                )

            d_iso = day_item["date"]
            dwmo = get_wmo_meta(day_item["weather_code"], True)
            is_sel = self._focus_date_iso == d_iso
            row_btn = Gtk.Button()
            row_btn.set_relief(Gtk.ReliefStyle.NONE)
            row_btn.get_style_context().add_class("cn-weather-day-row")
            if is_sel:
                row_btn.get_style_context().add_class("cn-weather-day-row-selected")

            day_title, short_date = _format_day_row_labels(d_iso)
            day_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            day_col.set_valign(Gtk.Align.CENTER)
            dt_l = Gtk.Label()
            dt_l.set_markup(f"<b>{GLib.markup_escape_text(day_title)}</b>")
            dt_l.set_xalign(0.0)
            dt_l.set_ellipsize(Pango.EllipsizeMode.END)
            ds_l = Gtk.Label()
            ds_l.set_markup(
                f"<small>{GLib.markup_escape_text(short_date)} · {GLib.markup_escape_text(dwmo['label'])}</small>"
            )
            ds_l.set_xalign(0.0)
            ds_l.set_ellipsize(Pango.EllipsizeMode.END)
            ds_l.get_style_context().add_class("dim-label")
            day_col.pack_start(dt_l, False, False, 0)
            day_col.pack_start(ds_l, False, False, 0)

            icon_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            icon_box.set_valign(Gtk.Align.CENTER)
            icon_box.pack_start(
                WeatherIconWidget(dwmo["icon_key"], size=32 if row_cols <= 2 else 28),
                True,
                False,
                0,
            )

            temp_box = Gtk.Box(
                orientation=Gtk.Orientation.HORIZONTAL,
                spacing=8 if row_cols <= 2 else 4,
            )
            temp_box.set_valign(Gtk.Align.CENTER)
            tmin_l = Gtk.Label()
            tmin_l.set_markup(
                f"<small><tt>{GLib.markup_escape_text(format_temp(day_item['temp_min'], unit, False))}</tt></small>"
            )
            tmin_l.set_xalign(1.0)
            tmin_l.set_width_chars(4)
            tmin_l.get_style_context().add_class("dim-label")

            tmax_l = Gtk.Label()
            tmax_l.set_markup(
                f"<small><b><tt>{GLib.markup_escape_text(format_temp(day_item['temp_max'], unit, False))}</tt></b></small>"
            )
            tmax_l.set_xalign(0.0)
            tmax_l.set_width_chars(4)

            temp_box.pack_start(tmin_l, False, False, 0)
            if row_cols <= 2:
                range_bar = TempRangeBarWidget(
                    float(day_item["temp_min"]),
                    float(day_item["temp_max"]),
                    week_min,
                    week_max,
                )
                range_bar.set_size_request(60 if row_cols == 1 else 44, 7)
                temp_box.pack_start(range_bar, True, True, 0)
            temp_box.pack_start(tmax_l, False, False, 0)

            if row_cols <= 2:
                r_grid = Gtk.Grid(column_spacing=10)
                r_grid.set_column_homogeneous(True)

                rain_prob = int(day_item["precipitation_probability_max"])
                rain_sum = float(day_item["precipitation_sum"])
                rain_suffix = (
                    f" <span alpha='65%'>· {rain_sum:.1f} mm</span>"
                    if (rain_sum >= 0.1 and row_cols == 1)
                    else ""
                )
                rain_l = Gtk.Label()
                rain_l.set_markup(
                    f"<small><span foreground='{sky_col}'><tt>{rain_prob}%</tt></span>{rain_suffix}</small>"
                )
                rain_l.set_xalign(0.0)
                rain_l.set_valign(Gtk.Align.CENTER)
                rain_l.set_ellipsize(Pango.EllipsizeMode.END)

                if row_cols == 1:
                    wind_l = Gtk.Label()
                    wind_l.set_markup(
                        f"<small><tt>{round(day_item['wind_gusts_max'])} km/h</tt></small>"
                    )
                    wind_l.set_xalign(0.0)
                    wind_l.set_valign(Gtk.Align.CENTER)
                    wind_l.get_style_context().add_class("dim-label")

                    r_grid.attach(day_col, 0, 0, 3, 1)
                    r_grid.attach(icon_box, 3, 0, 1, 1)
                    r_grid.attach(rain_l, 4, 0, 2, 1)
                    r_grid.attach(wind_l, 6, 0, 2, 1)
                    r_grid.attach(temp_box, 8, 0, 4, 1)
                else:
                    r_grid.attach(day_col, 0, 0, 4, 1)
                    r_grid.attach(icon_box, 4, 0, 1, 1)
                    r_grid.attach(rain_l, 5, 0, 2, 1)
                    r_grid.attach(temp_box, 7, 0, 5, 1)

                row_btn.add(r_grid)
            else:
                r_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                r_box.pack_start(day_col, True, True, 0)
                r_box.pack_start(icon_box, False, False, 0)
                r_box.pack_end(temp_box, False, False, 0)
                row_btn.add(r_box)

            row_btn.connect("clicked", self._on_select_day_row, d_iso)
            rows_box.pack_start(row_btn, False, False, 0)

        d_panel.pack_start(rows_box, True, True, 0)
        return d_panel

    def refresh(self) -> None:
        if not self._alive:
            return
        store = self._get_store()
        settings = store.get("settings", {})
        unit = str(settings.get("weather_unit", "celsius"))
        locs = self._get_locations()
        active_loc = self.get_active_location()
        layout = self._get_weather_layout()

        self._cancel_drop_clear()
        if not is_default_weather_layout(layout):
            self._reset_layout_btn.set_no_show_all(False)
            self._reset_layout_btn.show_all()
            self._reset_layout_btn.set_no_show_all(True)
        else:
            self._reset_layout_btn.hide()
        self._dragging_widget_id = None
        self._active_drop_target = None
        self._row_placeholder_widgets = []
        self._col_placeholder_widgets = {}
        self._stack_placeholder_widgets = {}
        self._current_layout = layout
        self._row_size_groups = []

        # Vertikale Orts-Liste in der Seitenleiste aktualisieren
        for ch in self._loc_buttons_box.get_children():
            self._loc_buttons_box.remove(ch)

        star_size_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        for loc in locs:
            lid = loc["id"]
            is_act = active_loc is not None and active_loc["id"] == lid
            is_def = bool(loc.get("is_default"))
            loc_snap = self._snapshots.get(lid)
            has_alerts = bool(loc_snap and loc_snap.get("alerts"))

            chip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
            chip.get_style_context().add_class(
                "cn-weather-loc-chip-active" if is_act else "cn-weather-loc-chip"
            )

            main_btn = Gtk.Button()
            main_btn.set_relief(Gtk.ReliefStyle.NONE)
            main_btn.get_style_context().add_class("cn-weather-chip-btn")
            main_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            name_lbl = Gtk.Label()
            name_lbl.set_markup(
                f"<b>{GLib.markup_escape_text(loc['name'])}</b>"
                if is_act
                else GLib.markup_escape_text(loc["name"])
            )
            name_lbl.set_xalign(0.0)
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            main_row.pack_start(name_lbl, True, True, 0)

            right_parts: list[str] = []
            if has_alerts:
                right_parts.append(f"<span foreground='{self._accent_hex('amber')}'>⚠</span>")
            if loc_snap and loc_snap.get("current"):
                right_parts.append(
                    f"<span alpha='75%'><tt>{GLib.markup_escape_text(format_temp(loc_snap['current']['temperature'], unit, with_unit=False))}</tt></span>"
                )
            if right_parts:
                meta_lbl = Gtk.Label()
                meta_lbl.set_markup(" ".join(right_parts))
                main_row.pack_end(meta_lbl, False, False, 0)

            main_btn.add(main_row)
            main_btn.connect("clicked", self._on_select_location, lid)
            chip.pack_start(main_btn, True, True, 0)

            # Einheitliche Stern-Spalte rechts fuer Standardort (farbig) und alle weiteren Orte
            star_btn = Gtk.Button()
            star_btn.set_relief(Gtk.ReliefStyle.NONE)
            star_btn.get_style_context().add_class("cn-weather-chip-btn")
            star_lbl = Gtk.Label()
            if is_def:
                star_lbl.set_markup("<span foreground='#F59E0B'>★</span>")
                star_btn.set_tooltip_text(f"{loc['name']} ist dein Standard-Standort")
            else:
                star_lbl.set_text("☆")
                star_btn.set_tooltip_text(f"{loc['name']} als Standard-Standort festlegen")
                star_btn.connect("clicked", self._on_set_default_location, lid)
            star_btn.add(star_lbl)
            star_size_group.add_widget(star_btn)
            chip.pack_start(star_btn, False, False, 0)

            if len(locs) > 1:
                rm_btn = Gtk.Button.new_with_label("×")
                rm_btn.set_relief(Gtk.ReliefStyle.NONE)
                rm_btn.get_style_context().add_class("cn-weather-chip-btn")
                rm_btn.set_tooltip_text(f"{loc['name']} entfernen")
                rm_btn.connect("clicked", self._on_remove_location, lid)
                chip.pack_start(rm_btn, False, False, 0)

            self._loc_buttons_box.pack_start(chip, False, False, 0)

        self._loc_buttons_box.show_all()

        # Hauptbereich neu aufbauen
        for ch in self._body.get_children():
            self._body.remove(ch)

        if active_loc is None:
            self._stand_lbl.set_text("")
            self._refresh_btn.set_sensitive(False)
            empty_lbl = Gtk.Label(
                label="Noch kein Wetter-Standort gespeichert. Klicke links auf „+ Ort hinzufügen“, um eine Stadt zu suchen."
            )
            empty_lbl.set_xalign(0.0)
            empty_lbl.set_line_wrap(True)
            self._body.pack_start(empty_lbl, False, False, 0)
            self._body.show_all()
            return

        lid = active_loc["id"]
        snap = self._snapshots.get(lid)
        is_loading = lid in self._loading_ids
        err = self._errors.get(lid)

        self._refresh_btn.set_sensitive(not is_loading)
        self._refresh_btn.set_label("Lädt…" if is_loading else "Aktualisieren")
        fetched_short = str(snap.get("fetched_at", ""))[11:16] if snap else ""
        self._stand_lbl.set_text(f"Stand {fetched_short} Uhr" if fetched_short else "")

        if err:
            err_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            err_box.get_style_context().add_class("cn-panel")
            err_box.set_border_width(8)
            e_lbl = Gtk.Label()
            e_lbl.set_markup(
                f"<span foreground='#DC2626'><b>Wetterdaten konnten nicht geladen werden:</b></span> "
                f"{GLib.markup_escape_text(err)}"
                + (" (Zwischengespeicherte Daten werden angezeigt.)" if snap else "")
            )
            e_lbl.set_xalign(0.0)
            e_lbl.set_line_wrap(True)
            err_box.pack_start(e_lbl, True, True, 0)
            self._body.pack_start(err_box, False, False, 0)

        if snap is None:
            loading_lbl = Gtk.Label(
                label=f"Lade Wetterdaten für {active_loc['name']}…"
                if is_loading
                else f"Keine Wetterdaten für {active_loc['name']} geladen. Klicke auf „Aktualisieren“."
            )
            loading_lbl.set_xalign(0.0)
            loading_lbl.get_style_context().add_class("dim-label")
            self._body.pack_start(loading_lbl, False, False, 0)
            self._body.show_all()
            return

        # 1. Aktive Unwetterwarnungen (falls vorhanden)
        alerts = snap.get("alerts") or []
        if alerts:
            for al in alerts:
                raw_sev = str(al.get("severity", "moderate") or "moderate").lower()
                sev_lbl, _sev_color_raw = get_alert_severity_meta(raw_sev)
                if raw_sev in ("severe", "extreme"):
                    banner_cls = "cn-weather-alert-severe"
                    badge_col = self._accent_hex("red")
                elif raw_sev == "moderate":
                    banner_cls = "cn-weather-alert-moderate"
                    badge_col = self._accent_hex("orange")
                else:
                    banner_cls = "cn-weather-alert-info"
                    badge_col = self._accent_hex("amber")
                exp = Gtk.Expander()
                exp.get_style_context().add_class(banner_cls)
                hdr = Gtk.Label()
                hdr.set_markup(
                    f"<span foreground='{badge_col}'><b>⚠ [{GLib.markup_escape_text(sev_lbl)}]</b></span> "
                    f"<b>{GLib.markup_escape_text(str(al.get('headline') or 'Wetterwarnung'))}</b>"
                )
                hdr.set_xalign(0.0)
                hdr.set_line_wrap(True)
                exp.set_label_widget(hdr)

                detail_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                detail_box.set_margin_start(14)
                detail_box.set_margin_end(12)
                detail_box.set_margin_top(6)
                detail_box.set_margin_bottom(10)
                if al.get("onset") or al.get("expires"):
                    t_lbl = Gtk.Label()
                    t_lbl.set_markup(
                        f"<small>Zeitraum: {GLib.markup_escape_text(str(al.get('onset', ''))[:16].replace('T', ' '))} – "
                        f"{GLib.markup_escape_text(str(al.get('expires', ''))[:16].replace('T', ' '))}</small>"
                    )
                    t_lbl.set_xalign(0.0)
                    t_lbl.get_style_context().add_class("dim-label")
                    detail_box.pack_start(t_lbl, False, False, 0)
                if al.get("description"):
                    d_lbl = Gtk.Label(label=str(al["description"]))
                    d_lbl.set_xalign(0.0)
                    d_lbl.set_line_wrap(True)
                    detail_box.pack_start(d_lbl, False, False, 0)
                if al.get("instruction"):
                    i_lbl = Gtk.Label()
                    i_lbl.set_markup(
                        f"<b>Hinweis:</b> {GLib.markup_escape_text(str(al['instruction']))}"
                    )
                    i_lbl.set_xalign(0.0)
                    i_lbl.set_line_wrap(True)
                    detail_box.pack_start(i_lbl, False, False, 0)
                exp.add(detail_box)
                self._body.pack_start(exp, False, False, 0)

        # 2. Frei verschiebbares Zeilen- und Spaltenraster mit expliziten row-gaps & column-gaps
        cur = snap["current"]
        daily = snap.get("daily") or []
        today_daily = daily[0] if daily else {}
        if self._focus_date_iso:
            focused_daily = next((d for d in daily if d.get("date") == self._focus_date_iso), today_daily)
        else:
            focused_daily = today_daily
        wmo = get_wmo_meta(cur.get("weather_code", 0), cur.get("is_day", True))

        def _build_card_for_id(wid: str, row_cols: int) -> Gtk.Box:
            if wid == "current":
                return self._build_current_card(active_loc, snap, cur, today_daily, wmo, unit, row_cols)
            if wid == "sun_uv":
                return self._build_sun_uv_card(active_loc, snap, cur, focused_daily)
            if wid == "air_quality":
                return self._build_air_quality_card(snap, row_cols)
            if wid == "hourly":
                return self._build_hourly_card(snap, unit)
            if wid == "radar":
                return WeatherRadarCardWidget(
                    latitude=float(active_loc["latitude"]),
                    longitude=float(active_loc["longitude"]),
                    location_name=str(active_loc["name"]),
                    row_cols=row_cols,
                    emerald_hex=self._accent_hex("emerald"),
                    drag_handle=self._make_drag_handle(),
                )
            return self._build_daily_card(daily, unit, row_cols)

        grid_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        grid_box.pack_start(self._build_row_placeholder(0), False, False, 0)

        for r_idx, row_cols_list in enumerate(layout):
            row_cols = len(row_cols_list)
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row_box.set_homogeneous(False)
            row_size_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
            self._row_size_groups.append(row_size_group)

            row_box.pack_start(self._build_col_placeholder(r_idx, 0), False, False, 0)
            for c_idx, col_items in enumerate(row_cols_list):
                col_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
                col_box.set_hexpand(True)
                col_box.set_vexpand(True)
                col_box.pack_start(self._build_stack_placeholder(r_idx, c_idx, 0), False, False, 0)

                col_len = len(col_items)
                for i_idx, wid in enumerate(col_items):
                    panel = _build_card_for_id(wid, row_cols)
                    wrapped = self._wrap_draggable_card(wid, panel, r_idx, c_idx, i_idx, col_len)
                    col_box.pack_start(wrapped, True, True, 0)
                    col_box.pack_start(
                        self._build_stack_placeholder(r_idx, c_idx, i_idx + 1),
                        False,
                        False,
                        0,
                    )

                row_size_group.add_widget(col_box)
                row_box.pack_start(col_box, True, True, 0)
                row_box.pack_start(
                    self._build_col_placeholder(r_idx, c_idx + 1),
                    False,
                    False,
                    0,
                )

            grid_box.pack_start(row_box, False, False, 0)
            grid_box.pack_start(self._build_row_placeholder(r_idx + 1), False, False, 0)

        self._body.pack_start(grid_box, False, False, 0)
        self._body.show_all()

    def _on_select_day_row(self, _btn: Gtk.Button, date_iso: str) -> None:
        self._focus_date_iso = None if self._focus_date_iso == date_iso else date_iso
        self.refresh()

    def _on_clear_focus_date(self, *_args: Any) -> None:
        self._focus_date_iso = None
        self.refresh()
