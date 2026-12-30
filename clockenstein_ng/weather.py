"""Wettermodul (Open-Meteo DWD ICON, Luftqualitaet/Pollen, Bright Sky DWD-Warnungen) & GTK3-Ansicht."""

from __future__ import annotations

import json
import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from .storage import GERMAN_MONTHS, GERMAN_WEEKDAYS_FULL

USER_AGENT = "clockenstein-ng/1.0 (+https://clockenstein.local)"

SEVERITY_RANK: dict[str, int] = {
    "minor": 1,
    "moderate": 2,
    "severe": 3,
    "extreme": 4,
}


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


def _http_get_json(url: str, timeout: float = 10.0) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def get_wmo_meta(code: int, is_day: bool = True) -> dict[str, str]:
    c = int(code or 0)
    if c == 0:
        return {"label": "Klar" if is_day else "Klare Nacht", "emoji": "☀️" if is_day else "🌙"}
    if c == 1:
        return {"label": "Überwiegend klar", "emoji": "🌤️" if is_day else "🌙"}
    if c == 2:
        return {"label": "Teilweise bewölkt", "emoji": "⛅" if is_day else "☁️"}
    if c == 3:
        return {"label": "Bedeckt", "emoji": "☁️"}
    if c in (45, 48):
        return {"label": "Nebel" if c == 45 else "Nebel mit Reif", "emoji": "🌫️"}
    if c in (51, 53, 55):
        labels = {51: "Leichter Nieselregen", 53: "Nieselregen", 55: "Starker Nieselregen"}
        return {"label": labels[c], "emoji": "🌦️"}
    if c in (56, 57, 66, 67):
        return {"label": "Gefrierender Regen", "emoji": "🌧️"}
    if c in (61, 63, 65):
        labels = {61: "Leichter Regen", 63: "Regen", 65: "Starker Regen"}
        return {"label": labels[c], "emoji": "🌧️"}
    if c in (71, 73, 75, 77):
        labels = {71: "Leichter Schneefall", 73: "Schneefall", 75: "Starker Schneefall", 77: "Schneegriesel"}
        return {"label": labels[c], "emoji": "❄️"}
    if c in (80, 81, 82):
        labels = {80: "Leichte Regenschauer", 81: "Regenschauer", 82: "Heftige Regenschauer"}
        return {"label": labels[c], "emoji": "🌦️"}
    if c in (85, 86):
        return {"label": "Schneeschauer", "emoji": "🌨️"}
    if c == 95:
        return {"label": "Gewitter", "emoji": "⛈️"}
    if c in (96, 99):
        return {"label": "Schweres Gewitter mit Hagel", "emoji": "⛈️"}
    return {"label": "Wechselhaft", "emoji": "⛅"}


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
        return ("Gut", "#1E8E5A")
    if val <= 40:
        return ("Zufriedenstellend", "#16A34A")
    if val <= 60:
        return ("Mäßig", "#D97706")
    if val <= 80:
        return ("Schlecht", "#EA580C")
    if val <= 100:
        return ("Sehr schlecht", "#DC2626")
    return ("Extrem schlecht", "#7C3AED")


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

    # Bevorzugt DWD ICON Seamless, automatischer Fallback auf Open-Meteo best_match
    model_used = "DWD ICON (Open-Meteo)"
    forecast_data: dict[str, Any]
    try:
        icon_params = dict(base_params)
        icon_params["models"] = "icon_seamless"
        url_icon = f"https://api.open-meteo.com/v1/forecast?{urllib.parse.urlencode(icon_params)}"
        forecast_data = _http_get_json(url_icon, timeout=10.0)
        if not forecast_data.get("current") or not forecast_data.get("daily"):
            raise ValueError("Incomplete ICON payload")
    except Exception:
        model_used = "Open-Meteo"
        url_best = f"https://api.open-meteo.com/v1/forecast?{urllib.parse.urlencode(base_params)}"
        forecast_data = _http_get_json(url_best, timeout=10.0)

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

    # Aktuelle UV-Schaetzung aus Air-Quality oder stündlicher Vorhersage
    cur_uv = aq_cur.get("uv_index")
    if cur_uv is None and hourly:
        now_prefix = datetime.now().strftime("%Y-%m-%dT%H")
        match_h = next((h for h in hourly if h["time"].startswith(now_prefix)), hourly[0])
        cur_uv = match_h.get("uv_index", 0.0)

    # DWD-Warnungen (Bright Sky) in DE + WMO-Fallback
    alerts = _fetch_brightsky_alerts(lat, lon)
    if not alerts:
        alerts = _synthesize_wmo_alerts(location, daily)

    return {
        "location_id": location["id"],
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "model": model_used,
        "current": {
            "temperature": float(cur.get("temperature_2m", 0.0) or 0.0),
            "apparent_temperature": float(
                cur.get("apparent_temperature", cur.get("temperature_2m", 0.0)) or 0.0
            ),
            "humidity": int(round(float(cur.get("relative_humidity_2m", 0) or 0))),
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
        return f"Heute · {wd}, {d.day}. {GERMAN_MONTHS[d.month - 1]}"
    if (d - today).days == 1:
        return f"Morgen · {wd}, {d.day}. {GERMAN_MONTHS[d.month - 1]}"
    return f"{wd}, {d.day}. {GERMAN_MONTHS[d.month - 1]}"


class WeatherPage(Gtk.Box):
    """Nativer GTK3-Arbeitsbereich fuer das Wettermodul (1:1 zur Web-Vorschau)."""

    def __init__(
        self,
        get_store: Callable[[], dict[str, Any]],
        on_mutate: Callable[[], None],
        on_snapshot_updated: Callable[[str, dict[str, Any]], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._get_store = get_store
        self._on_mutate = on_mutate
        self._on_snapshot_updated = on_snapshot_updated

        self._snapshots: dict[str, dict[str, Any]] = load_weather_cache()
        self._loading_ids: set[str] = set()
        self._errors: dict[str, str] = {}
        self._active_location_id: str | None = None
        self._focus_date_iso: str | None = None
        self._alive = True
        self._search_visible = False
        self._search_results: list[dict[str, Any]] = []
        self._last_fetch_ts: dict[str, float] = {}

        self.connect("destroy", self._on_destroy)

        # Obere Standort- & Aktionsleiste
        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top_bar.set_margin_start(18)
        top_bar.set_margin_end(18)
        top_bar.set_margin_top(14)
        top_bar.set_margin_bottom(10)

        self._loc_buttons_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        loc_scroll = Gtk.ScrolledWindow()
        loc_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        loc_scroll.set_hexpand(True)
        loc_scroll.add(self._loc_buttons_box)
        top_bar.pack_start(loc_scroll, True, True, 0)

        self._add_loc_btn = Gtk.Button.new_with_label("+ Ort")
        self._add_loc_btn.connect("clicked", self._on_toggle_search)
        top_bar.pack_end(self._add_loc_btn, False, False, 0)

        self._refresh_btn = Gtk.Button.new_with_label("Aktualisieren")
        self._refresh_btn.connect("clicked", lambda *_: self.refresh_active_location(force=True))
        top_bar.pack_end(self._refresh_btn, False, False, 0)

        self.pack_start(top_bar, False, False, 0)

        # Inline-Ortssuche (Open-Meteo Geocoding)
        self._search_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._search_panel.get_style_context().add_class("cn-panel")
        self._search_panel.set_margin_start(18)
        self._search_panel.set_margin_end(18)
        self._search_panel.set_margin_bottom(10)
        self._search_panel.set_no_show_all(True)

        s_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        s_row.set_border_width(8)
        self._search_entry = Gtk.Entry()
        self._search_entry.set_placeholder_text("Stadt oder Ort suchen (z. B. Hamburg, München, Wien)…")
        self._search_entry.connect("activate", self._on_run_search)
        s_go = Gtk.Button.new_with_label("Suchen")
        s_go.get_style_context().add_class("cn-primary-btn")
        s_go.connect("clicked", self._on_run_search)
        s_close = Gtk.Button.new_with_label("Schließen")
        s_close.connect("clicked", self._on_toggle_search)
        s_row.pack_start(self._search_entry, True, True, 0)
        s_row.pack_start(s_go, False, False, 0)
        s_row.pack_start(s_close, False, False, 0)
        self._search_panel.pack_start(s_row, False, False, 0)

        self._search_status_lbl = Gtk.Label()
        self._search_status_lbl.set_xalign(0.0)
        self._search_status_lbl.set_margin_start(10)
        self._search_status_lbl.set_margin_end(10)
        self._search_status_lbl.get_style_context().add_class("dim-label")
        self._search_panel.pack_start(self._search_status_lbl, False, False, 0)

        self._search_results_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._search_results_box.set_margin_start(8)
        self._search_results_box.set_margin_end(8)
        self._search_results_box.set_margin_bottom(8)
        self._search_panel.pack_start(self._search_results_box, False, False, 0)
        self.pack_start(self._search_panel, False, False, 0)

        self.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        # Scrollbarer Hauptinhalt
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_overlay_scrolling(False)
        self._body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self._body.set_margin_start(18)
        self._body.set_margin_end(18)
        self._body.set_margin_top(16)
        self._body.set_margin_bottom(24)
        scrolled.add(self._body)
        self.pack_start(scrolled, True, True, 0)

    def _on_destroy(self, *_args: Any) -> None:
        self._alive = False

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
        if not force and loc_id in self._snapshots and (now_ts - self._last_fetch_ts.get(loc_id, 0.0)) < 600:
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

        threading.Thread(target=_worker, daemon=True, name=f"clockenstein-weather-{loc_id}").start()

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
        self._search_panel.set_visible(self._search_visible)
        if self._search_visible:
            self._search_panel.show_all()
            self._search_entry.grab_focus()
        else:
            self._search_results = []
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
                    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                    sub = ", ".join(p for p in [item.get("admin1"), item.get("country")] if p)
                    lbl = Gtk.Label()
                    lbl.set_markup(
                        f"<b>{GLib.markup_escape_text(item['name'])}</b>"
                        + (f"  <small>{GLib.markup_escape_text(sub)}</small>" if sub else "")
                    )
                    lbl.set_xalign(0.0)
                    add_b = Gtk.Button.new_with_label("Hinzufügen")
                    add_b.connect("clicked", self._on_add_location_hit, item)
                    row.pack_start(lbl, True, True, 0)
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
        self._search_panel.set_visible(False)
        self._search_entry.set_text("")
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

    def refresh(self) -> None:
        if not self._alive:
            return
        store = self._get_store()
        settings = store.get("settings", {})
        unit = str(settings.get("weather_unit", "celsius"))
        locs = self._get_locations()
        active_loc = self.get_active_location()

        # Standort-Leiste aktualisieren
        for ch in self._loc_buttons_box.get_children():
            self._loc_buttons_box.remove(ch)

        for loc in locs:
            lid = loc["id"]
            is_act = active_loc is not None and active_loc["id"] == lid
            snap = self._snapshots.get(lid)
            star = "★ " if loc.get("is_default") else ""
            temp_txt = (
                f" · {format_temp(snap['current']['temperature'], unit, with_unit=False)}"
                if snap and snap.get("current")
                else ""
            )
            btn = Gtk.Button.new_with_label(f"{star}{loc['name']}{temp_txt}")
            if is_act:
                btn.get_style_context().add_class("cn-primary-btn")
            btn.connect("clicked", self._on_select_location, lid)
            self._loc_buttons_box.pack_start(btn, False, False, 0)
        self._loc_buttons_box.show_all()

        # Hauptbereich neu aufbauen
        for ch in self._body.get_children():
            self._body.remove(ch)

        if active_loc is None:
            empty_lbl = Gtk.Label(
                label="Noch kein Wetter-Standort gespeichert. Klicke oben auf „+ Ort“, um eine Stadt hinzuzufügen."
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

        if err:
            err_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            err_box.get_style_context().add_class("cn-panel")
            err_box.set_border_width(10)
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
                sev_lbl, sev_color = get_alert_severity_meta(al.get("severity", "moderate"))
                exp = Gtk.Expander()
                exp.get_style_context().add_class("cn-panel")
                hdr = Gtk.Label()
                hdr.set_markup(
                    f"<span foreground='{sev_color}'><b>⚠ [{GLib.markup_escape_text(sev_lbl)}] "
                    f"{GLib.markup_escape_text(str(al.get('headline') or 'Wetterwarnung'))}</b></span>"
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

        # 2. Aktuelles Wetter (Hero-Karte + 4 Kennzahlen)
        cur = snap["current"]
        daily = snap.get("daily") or []
        today_daily = daily[0] if daily else {}
        wmo = get_wmo_meta(cur.get("weather_code", 0), cur.get("is_day", True))

        hero_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        hero_panel.get_style_context().add_class("cn-panel")
        hero_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        hero_inner.set_border_width(14)

        hero_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        loc_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        sub_place = ", ".join(p for p in [active_loc.get("admin1"), active_loc.get("country")] if p)
        title_lbl = Gtk.Label()
        title_lbl.set_markup(
            f"<big><b>{GLib.markup_escape_text(active_loc['name'])}</b></big>"
            + (f"  <span alpha='70%'>{GLib.markup_escape_text(sub_place)}</span>" if sub_place else "")
        )
        title_lbl.set_xalign(0.0)
        meta_lbl = Gtk.Label()
        fetched_short = str(snap.get("fetched_at", ""))[11:16]
        meta_lbl.set_markup(
            f"<small>{GLib.markup_escape_text(str(snap.get('model', 'Open-Meteo')))} · "
            f"Stand {GLib.markup_escape_text(fetched_short or '—')} Uhr</small>"
        )
        meta_lbl.set_xalign(0.0)
        meta_lbl.get_style_context().add_class("dim-label")
        loc_info.pack_start(title_lbl, False, False, 0)
        loc_info.pack_start(meta_lbl, False, False, 0)
        hero_top.pack_start(loc_info, True, True, 0)

        if not active_loc.get("is_default"):
            def_btn = Gtk.Button.new_with_label("★ Als Standard festlegen")
            def_btn.set_valign(Gtk.Align.START)
            def_btn.connect("clicked", self._on_set_default_location, lid)
            hero_top.pack_end(def_btn, False, False, 0)
        else:
            def_tag = Gtk.Label()
            def_tag.set_markup("<small><b>★ Standard-Standort</b></small>")
            def_tag.set_valign(Gtk.Align.START)
            def_tag.get_style_context().add_class("dim-label")
            hero_top.pack_end(def_tag, False, False, 0)

        hero_inner.pack_start(hero_top, False, False, 0)

        temp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        big_temp = Gtk.Label()
        big_temp.set_markup(
            f"<span size='xx-large'><b>{wmo['emoji']}  {GLib.markup_escape_text(format_temp(cur['temperature'], unit))}</b></span>"
        )
        big_temp.set_xalign(0.0)
        temp_row.pack_start(big_temp, False, False, 0)

        cond_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        cond_box.set_valign(Gtk.Align.CENTER)
        cond_l = Gtk.Label()
        cond_l.set_markup(f"<b>{GLib.markup_escape_text(wmo['label'])}</b>")
        cond_l.set_xalign(0.0)
        hl_txt = ""
        if today_daily:
            hl_txt = (
                f" · H: {format_temp(today_daily['temp_max'], unit, False)} / "
                f"T: {format_temp(today_daily['temp_min'], unit, False)}"
            )
        feel_l = Gtk.Label(
            label=f"Gefühlt wie {format_temp(cur['apparent_temperature'], unit)}{hl_txt}"
        )
        feel_l.set_xalign(0.0)
        feel_l.get_style_context().add_class("dim-label")
        cond_box.pack_start(cond_l, False, False, 0)
        cond_box.pack_start(feel_l, False, False, 0)
        temp_row.pack_start(cond_box, True, True, 0)
        hero_inner.pack_start(temp_row, False, False, 0)

        # 4-Kennzahlen-Leiste
        metrics_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        metrics_grid.set_homogeneous(True)
        rain_prob_today = today_daily.get("precipitation_probability_max", 0) if today_daily else 0
        metrics_data = [
            (
                "Niederschlag",
                f"{cur['precipitation']:.1f} mm",
                f"Regenwahrsch. heute: {rain_prob_today}%",
            ),
            (
                "Wind & Böen",
                f"{round(cur['wind_speed'])} km/h {format_wind_dir(cur.get('wind_direction'))}",
                f"Böen bis {round(cur['wind_gusts'])} km/h",
            ),
            (
                "Luftfeuchtigkeit",
                f"{cur['humidity']}%",
                "Relative Luftfeuchte",
            ),
            (
                "Luftdruck",
                f"{round(cur['pressure'])} hPa",
                "Auf Meereshöhe",
            ),
        ]
        for m_title, m_val, m_sub in metrics_data:
            m_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            m_card.set_border_width(8)
            mt = Gtk.Label()
            mt.set_markup(f"<small>{GLib.markup_escape_text(m_title)}</small>")
            mt.set_xalign(0.0)
            mt.get_style_context().add_class("dim-label")
            mv = Gtk.Label()
            mv.set_markup(f"<b>{GLib.markup_escape_text(m_val)}</b>")
            mv.set_xalign(0.0)
            ms = Gtk.Label()
            ms.set_markup(f"<small>{GLib.markup_escape_text(m_sub)}</small>")
            ms.set_xalign(0.0)
            ms.get_style_context().add_class("dim-label")
            m_card.pack_start(mt, False, False, 0)
            m_card.pack_start(mv, False, False, 0)
            m_card.pack_start(ms, False, False, 0)
            metrics_grid.pack_start(m_card, True, True, 0)

        hero_inner.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)
        hero_inner.pack_start(metrics_grid, False, False, 0)
        hero_panel.pack_start(hero_inner, False, False, 0)
        self._body.pack_start(hero_panel, False, False, 0)

        # 3. Stündliche Vorhersage (24h ab jetzt ODER gewählter Tag)
        hourly_all = snap.get("hourly") or []
        if self._focus_date_iso:
            hourly_slice = [h for h in hourly_all if h["time"].startswith(self._focus_date_iso)]
            h_heading = f"Stündlicher Verlauf · {_format_german_day_header(self._focus_date_iso)}"
        else:
            now_key = datetime.now().strftime("%Y-%m-%dT%H:00")
            start_i = next((i for i, h in enumerate(hourly_all) if h["time"] >= now_key), 0)
            hourly_slice = hourly_all[start_i : start_i + 24]
            h_heading = "Stündliche Prognose (nächste 24 Stunden)"

        h_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        h_panel.get_style_context().add_class("cn-panel")
        h_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        h_inner.set_border_width(12)

        h_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        h_lbl = Gtk.Label()
        h_lbl.set_markup(f"<b>{GLib.markup_escape_text(h_heading)}</b>")
        h_lbl.set_xalign(0.0)
        h_top.pack_start(h_lbl, True, True, 0)
        if self._focus_date_iso:
            reset_h_btn = Gtk.Button.new_with_label("Zurück zu 24 Std.")
            reset_h_btn.connect("clicked", self._on_clear_focus_date)
            h_top.pack_end(reset_h_btn, False, False, 0)
        h_inner.pack_start(h_top, False, False, 0)

        h_scroll = Gtk.ScrolledWindow()
        h_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        h_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for h in hourly_slice:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            col.set_size_request(70, -1)
            col.set_border_width(6)
            hh_lbl = Gtk.Label(label=h["time"][11:16])
            hh_lbl.get_style_context().add_class("cn-mono")
            hh_lbl.get_style_context().add_class("dim-label")
            hwmo = get_wmo_meta(h["weather_code"], h["is_day"])
            ic_lbl = Gtk.Label(label=hwmo["emoji"])
            t_lbl = Gtk.Label()
            t_lbl.set_markup(f"<b>{GLib.markup_escape_text(format_temp(h['temperature'], unit, False))}</b>")
            p_lbl = Gtk.Label()
            p_lbl.set_markup(f"<small>💧 {h['precipitation_probability']}%</small>")
            p_lbl.get_style_context().add_class("dim-label")
            w_lbl = Gtk.Label()
            w_lbl.set_markup(f"<small>{round(h['wind_speed'])} km/h</small>")
            w_lbl.get_style_context().add_class("dim-label")
            col.pack_start(hh_lbl, False, False, 0)
            col.pack_start(ic_lbl, False, False, 0)
            col.pack_start(t_lbl, False, False, 0)
            col.pack_start(p_lbl, False, False, 0)
            col.pack_start(w_lbl, False, False, 0)
            h_strip.pack_start(col, False, False, 0)
        h_scroll.add(h_strip)
        h_inner.pack_start(h_scroll, False, False, 0)
        h_panel.pack_start(h_inner, False, False, 0)
        self._body.pack_start(h_panel, False, False, 0)

        # 4. 7-Tage-Vorhersage
        d_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        d_panel.get_style_context().add_class("cn-panel")
        d_hdr = Gtk.Label()
        d_hdr.set_markup("<b>7-Tage-Vorhersage</b>  <small>(Klick auf einen Tag zeigt dessen Stundenverlauf)</small>")
        d_hdr.set_xalign(0.0)
        d_hdr.set_margin_start(12)
        d_hdr.set_margin_end(12)
        d_hdr.set_margin_top(12)
        d_hdr.set_margin_bottom(8)
        d_panel.pack_start(d_hdr, False, False, 0)

        for day_item in daily:
            d_iso = day_item["date"]
            dwmo = get_wmo_meta(day_item["weather_code"], True)
            is_sel = self._focus_date_iso == d_iso
            row_btn = Gtk.Button()
            row_btn.set_relief(Gtk.ReliefStyle.NONE)
            if is_sel:
                row_btn.get_style_context().add_class("cn-primary-btn")
            r_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            r_box.set_border_width(4)

            day_l = Gtk.Label()
            day_l.set_markup(f"<b>{GLib.markup_escape_text(_format_german_day_header(d_iso))}</b>")
            day_l.set_xalign(0.0)
            day_l.set_size_request(210, -1)

            cond_l = Gtk.Label(label=f"{dwmo['emoji']}  {dwmo['label']}")
            cond_l.set_xalign(0.0)
            cond_l.set_ellipsize(Pango.EllipsizeMode.END)

            rain_l = Gtk.Label(
                label=f"💧 {day_item['precipitation_probability_max']}% ({day_item['precipitation_sum']:.1f} mm)"
            )
            rain_l.get_style_context().add_class("cn-mono")
            rain_l.set_width_chars(16)

            wind_l = Gtk.Label(label=f"💨 {round(day_item['wind_gusts_max'])} km/h")
            wind_l.get_style_context().add_class("cn-mono")
            wind_l.set_width_chars(12)

            temp_l = Gtk.Label()
            temp_l.set_markup(
                f"<b>{GLib.markup_escape_text(format_temp(day_item['temp_max'], unit, False))}</b> / "
                f"<span alpha='70%'>{GLib.markup_escape_text(format_temp(day_item['temp_min'], unit, False))}</span>"
            )
            temp_l.get_style_context().add_class("cn-mono")
            temp_l.set_xalign(1.0)
            temp_l.set_width_chars(10)

            r_box.pack_start(day_l, False, False, 0)
            r_box.pack_start(cond_l, True, True, 0)
            r_box.pack_start(rain_l, False, False, 0)
            r_box.pack_start(wind_l, False, False, 0)
            r_box.pack_end(temp_l, False, False, 0)
            row_btn.add(r_box)
            row_btn.connect("clicked", self._on_select_day_row, d_iso)
            d_panel.pack_start(row_btn, False, False, 0)

        self._body.pack_start(d_panel, False, False, 0)

        # 5. Untere 2-Spalten-Zeile: Sonne & UV-Index | Luftqualität & Pollenflug
        bottom_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        bottom_grid.set_homogeneous(True)

        # Links: Sonne & UV
        sun_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sun_panel.get_style_context().add_class("cn-panel")
        sun_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sun_inner.set_border_width(12)
        sun_hdr = Gtk.Label()
        sun_hdr.set_markup("<b>Sonne &amp; UV-Index</b>")
        sun_hdr.set_xalign(0.0)
        sun_inner.pack_start(sun_hdr, False, False, 0)

        sunrise_raw = str(today_daily.get("sunrise", "")) if today_daily else ""
        sunset_raw = str(today_daily.get("sunset", "")) if today_daily else ""
        sr_hhmm = sunrise_raw[11:16] if len(sunrise_raw) >= 16 else "—"
        ss_hhmm = sunset_raw[11:16] if len(sunset_raw) >= 16 else "—"

        sun_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        sr_l = Gtk.Label()
        sr_l.set_markup(f"🌅 Aufgang: <b>{GLib.markup_escape_text(sr_hhmm)} Uhr</b>")
        sr_l.set_xalign(0.0)
        ss_l = Gtk.Label()
        ss_l.set_markup(f"🌇 Untergang: <b>{GLib.markup_escape_text(ss_hhmm)} Uhr</b>")
        ss_l.set_xalign(1.0)
        sun_row.pack_start(sr_l, True, True, 0)
        sun_row.pack_end(ss_l, False, False, 0)
        sun_inner.pack_start(sun_row, False, False, 0)

        # Tageslicht-Fortschritt
        daylight_bar = Gtk.ProgressBar()
        daylight_txt = ""
        try:
            sr_dt = datetime.fromisoformat(sunrise_raw)
            ss_dt = datetime.fromisoformat(sunset_raw)
            total_s = max(1.0, (ss_dt - sr_dt).total_seconds())
            elapsed_s = (datetime.now() - sr_dt).total_seconds()
            frac = max(0.0, min(1.0, elapsed_s / total_s))
            daylight_bar.set_fraction(frac)
            hrs, rem = divmod(int(total_s // 60), 60)
            daylight_txt = f"Tageslichtdauer: {hrs} Std. {rem:02d} Min."
        except ValueError:
            daylight_bar.set_fraction(0.0)
        sun_inner.pack_start(daylight_bar, False, False, 0)
        if daylight_txt:
            dl_l = Gtk.Label(label=daylight_txt)
            dl_l.set_xalign(0.0)
            dl_l.get_style_context().add_class("dim-label")
            sun_inner.pack_start(dl_l, False, False, 0)

        sun_inner.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)
        uv_now = float(cur.get("uv_index", 0.0))
        uv_max = float(today_daily.get("uv_index_max", uv_now)) if today_daily else uv_now
        uv_lvl, uv_col, uv_tip = get_uv_meta(uv_max)
        uv_l = Gtk.Label()
        uv_l.set_markup(
            f"UV-Index aktuell: <b>{uv_now:.1f}</b> · Tagesmax: <b>{uv_max:.1f}</b> "
            f"(<span foreground='{uv_col}'><b>{GLib.markup_escape_text(uv_lvl)}</b></span>)"
        )
        uv_l.set_xalign(0.0)
        uv_l.set_line_wrap(True)
        uv_tip_l = Gtk.Label(label=uv_tip)
        uv_tip_l.set_xalign(0.0)
        uv_tip_l.set_line_wrap(True)
        uv_tip_l.get_style_context().add_class("dim-label")
        sun_inner.pack_start(uv_l, False, False, 0)
        sun_inner.pack_start(uv_tip_l, False, False, 0)
        sun_panel.pack_start(sun_inner, False, False, 0)

        # Rechts: Luftqualität & Pollenflug
        aq_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        aq_panel.get_style_context().add_class("cn-panel")
        aq_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        aq_inner.set_border_width(12)
        aq_hdr = Gtk.Label()
        aq_hdr.set_markup("<b>Luftqualität &amp; Pollenflug</b>")
        aq_hdr.set_xalign(0.0)
        aq_inner.pack_start(aq_hdr, False, False, 0)

        aq = snap.get("air_quality") or {}
        eaqi = aq.get("european_aqi")
        eaqi_lbl, eaqi_col = get_eaqi_meta(eaqi)
        eaqi_l = Gtk.Label()
        eaqi_val_txt = str(round(float(eaqi))) if eaqi is not None else "—"
        eaqi_l.set_markup(
            f"Europäischer AQI: <b>{eaqi_val_txt}</b> · "
            f"<span foreground='{eaqi_col}'><b>{GLib.markup_escape_text(eaqi_lbl)}</b></span>"
        )
        eaqi_l.set_xalign(0.0)
        aq_inner.pack_start(eaqi_l, False, False, 0)

        def _fmt_ug(val: Any) -> str:
            return f"{float(val):.1f} µg/m³" if val is not None else "—"

        pollutants_l = Gtk.Label()
        pollutants_l.set_markup(
            f"<small>PM2.5: <b>{_fmt_ug(aq.get('pm2_5'))}</b> · "
            f"PM10: <b>{_fmt_ug(aq.get('pm10'))}</b> · "
            f"O₃: <b>{_fmt_ug(aq.get('ozone'))}</b> · "
            f"NO₂: <b>{_fmt_ug(aq.get('nitrogen_dioxide'))}</b></small>"
        )
        pollutants_l.set_xalign(0.0)
        pollutants_l.set_line_wrap(True)
        aq_inner.pack_start(pollutants_l, False, False, 0)

        aq_inner.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 2)

        pollen_map = aq.get("pollen") or {}
        pollen_defs = [
            ("alder", "Erle"),
            ("birch", "Birke"),
            ("grass", "Gräser"),
            ("mugwort", "Beifuß"),
            ("olive", "Olive"),
            ("ragweed", "Ambrosia"),
        ]
        pollen_grid = Gtk.Grid(column_spacing=12, row_spacing=4)
        pollen_grid.set_column_homogeneous(True)
        for idx, (pkey, plabel) in enumerate(pollen_defs):
            pval = pollen_map.get(pkey)
            p_txt, p_col = get_pollen_meta(pval)
            pl = Gtk.Label()
            pl.set_markup(
                f"<small>{GLib.markup_escape_text(plabel)}: "
                f"<span foreground='{p_col}'><b>{GLib.markup_escape_text(p_txt)}</b></span></small>"
            )
            pl.set_xalign(0.0)
            pollen_grid.attach(pl, idx % 2, idx // 2, 1, 1)
        aq_inner.pack_start(pollen_grid, False, False, 0)
        aq_panel.pack_start(aq_inner, False, False, 0)

        bottom_grid.pack_start(sun_panel, True, True, 0)
        bottom_grid.pack_start(aq_panel, True, True, 0)
        self._body.pack_start(bottom_grid, False, False, 0)

        self._body.show_all()

    def _on_select_day_row(self, _btn: Gtk.Button, date_iso: str) -> None:
        self._focus_date_iso = None if self._focus_date_iso == date_iso else date_iso
        self.refresh()

    def _on_clear_focus_date(self, *_args: Any) -> None:
        self._focus_date_iso = None
        self.refresh()
