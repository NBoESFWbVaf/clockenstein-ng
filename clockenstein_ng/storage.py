"""Lokale XDG-Datenhaltung, Serientermine, Konflikterkennung, Freie-Zeit-Suche und Schnelleingabe."""

from __future__ import annotations

import calendar
import json
import os
import re
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

GERMAN_MONTHS = [
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
]

GERMAN_WEEKDAYS_SHORT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
GERMAN_WEEKDAYS_FULL = [
    "Montag",
    "Dienstag",
    "Mittwoch",
    "Donnerstag",
    "Freitag",
    "Samstag",
    "Sonntag",
]

CALENDAR_PALETTE = [
    ("Smaragd (Mint)", "#1E8E5A"),
    ("Kobaltblau", "#2563EB"),
    ("Bernstein", "#D97706"),
    ("Violett", "#7C3AED"),
    ("Karmesin", "#DC2626"),
    ("Petrol", "#0891B2"),
    ("Graphit", "#475569"),
]

WORLD_CLOCK_DIRECTORY = [
    ("Berlin", "Deutschland", "Europe/Berlin"),
    ("Zürich", "Schweiz", "Europe/Zurich"),
    ("Wien", "Österreich", "Europe/Vienna"),
    ("London", "Vereinigtes Königreich", "Europe/London"),
    ("Paris", "Frankreich", "Europe/Paris"),
    ("New York", "USA", "America/New_York"),
    ("San Francisco", "USA", "America/Los_Angeles"),
    ("Chicago", "USA", "America/Chicago"),
    ("Toronto", "Kanada", "America/Toronto"),
    ("São Paulo", "Brasilien", "America/Sao_Paulo"),
    ("Dubai", "VAE", "Asia/Dubai"),
    ("Bengaluru", "Indien", "Asia/Kolkata"),
    ("Singapur", "Singapur", "Asia/Singapore"),
    ("Tokio", "Japan", "Asia/Tokyo"),
    ("Sydney", "Australien", "Australia/Sydney"),
    ("Auckland", "Neuseeland", "Pacific/Auckland"),
]


def get_data_path() -> Path:
    xdg_data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    data_dir = Path(xdg_data) / "clockenstein-ng"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "store.json"


def format_german_date(d: date, include_weekday: bool = True) -> str:
    base = f"{d.day}. {GERMAN_MONTHS[d.month - 1]} {d.year}"
    if include_weekday:
        return f"{GERMAN_WEEKDAYS_FULL[d.isoweekday() - 1]}, {base}"
    return base


def start_of_week(d: date) -> date:
    return d - timedelta(days=d.isoweekday() - 1)


def get_month_grid_days(year: int, month: int) -> list[date]:
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    grid_start = start_of_week(first)
    grid_end = start_of_week(last) + timedelta(days=6)
    total_days = (grid_end - grid_start).days + 1
    return [grid_start + timedelta(days=i) for i in range(total_days)]


def default_store() -> dict[str, Any]:
    today = date.today()
    yesterday_iso = (today - timedelta(days=1)).isoformat()
    today_iso = today.isoformat()
    tomorrow_iso = (today + timedelta(days=1)).isoformat()
    in_two_iso = (today + timedelta(days=2)).isoformat()
    in_three_iso = (today + timedelta(days=3)).isoformat()
    return {
        "settings": {
            "theme": "system",
            "prefer_gtk3_theme": True,
            "workday_start_hour": 8,
            "workday_end_hour": 18,
            "collapse_off_hours": False,
            "show_description_day": True,
            "show_description_week": False,
            "show_description_agenda": True,
            "sidebar_calendar_count": 3,
            "sidebar_width": 272,
            "modules": {
                "tasks": True,
                "clocks": True,
                "worldclock": True,
            },
        },
        "sources": [
            {
                "id": "cal_personal",
                "name": "Persönlich",
                "provider": "local",
                "color": "#1E8E5A",
                "visible": True,
                "read_only": False,
                "sync_status": "local",
            },
            {
                "id": "cal_work",
                "name": "Arbeit & Projekte",
                "provider": "caldav",
                "color": "#2563EB",
                "visible": True,
                "read_only": False,
                "sync_status": "synced",
                "remote_url": "https://cloud.example.de/remote.php/dav/calendars/team/",
            },
            {
                "id": "cal_family",
                "name": "Familie (Google)",
                "provider": "google",
                "color": "#D97706",
                "visible": True,
                "read_only": False,
                "sync_status": "synced",
                "account_email": "familie@gmail.com",
            },
            {
                "id": "cal_holidays",
                "name": "Feiertage DE (WebCal)",
                "provider": "webcal",
                "color": "#475569",
                "visible": True,
                "read_only": True,
                "sync_status": "synced",
                "remote_url": "webcal://feiertage.example.de/deutschland.ics",
            },
        ],
        "events": [
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_work",
                "title": "Tägliches Entwickler-Standup",
                "location": "Jitsi #clockenstein-ng",
                "description": "Kurzer Abgleich zu GTK3-Release, CalDAV-Sync und offenen PRs.",
                "start": f"{yesterday_iso}T09:30",
                "end": f"{yesterday_iso}T10:00",
                "all_day": False,
                "reminder_minutes": 10,
                "recurrence": "weekdays",
            },
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_work",
                "title": "clockenstein-ng Feature-Review",
                "location": "Konferenzraum Nord",
                "description": "Review: Wochenraster, Aufgaben-Zeitblockung und ICS-Export.",
                "start": f"{today_iso}T11:00",
                "end": f"{today_iso}T12:15",
                "all_day": False,
                "reminder_minutes": 15,
                "recurrence": "none",
            },
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_personal",
                "title": "Fokusblock: Dokumentation & Tests",
                "location": "",
                "description": "Ungestörte Arbeitszeit für Testfälle.",
                "start": f"{today_iso}T14:00",
                "end": f"{today_iso}T15:30",
                "all_day": False,
                "reminder_minutes": 5,
                "recurrence": "none",
            },
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_personal",
                "title": "Zahnarzt-Vorsorge",
                "location": "Praxis Dr. Weber, Hauptstraße 14",
                "description": "",
                "start": f"{tomorrow_iso}T15:00",
                "end": f"{tomorrow_iso}T16:00",
                "all_day": False,
                "reminder_minutes": 30,
                "recurrence": "none",
            },
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_family",
                "title": "Abendessen mit der Familie",
                "location": "Zuhause",
                "description": "",
                "start": f"{in_two_iso}T18:30",
                "end": f"{in_two_iso}T20:30",
                "all_day": False,
                "reminder_minutes": 60,
                "recurrence": "none",
            },
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_work",
                "title": "Meilenstein: Beta-Freigabe",
                "location": "",
                "description": "Abschluss der Paketierung und Upload der Release-Notes.",
                "start": f"{in_three_iso}T00:00",
                "end": f"{in_three_iso}T23:59",
                "all_day": True,
                "reminder_minutes": 1440,
                "recurrence": "none",
            },
        ],
        "tasks": [
            {
                "id": f"task_{uuid.uuid4().hex[:8]}",
                "title": "CalDAV-Offline-Modus mit Nextcloud prüfen",
                "notes": "Verifizieren, dass schreibgeschützte Cache-Einträge sauber markiert werden.",
                "priority": "high",
                "duration_minutes": 45,
                "due_date": today_iso,
                "calendar_id": "cal_work",
                "completed": False,
            },
            {
                "id": f"task_{uuid.uuid4().hex[:8]}",
                "title": "Jahreskalender als .ics-Backup exportieren",
                "notes": "Monatliche Sicherung der lokalen Termine.",
                "priority": "medium",
                "duration_minutes": 30,
                "due_date": in_two_iso,
                "calendar_id": "cal_personal",
                "completed": False,
            },
            {
                "id": f"task_{uuid.uuid4().hex[:8]}",
                "title": "Wochenplanung & Erinnerungen abgleichen",
                "notes": "",
                "priority": "low",
                "duration_minutes": 20,
                "due_date": yesterday_iso,
                "calendar_id": "cal_personal",
                "completed": True,
            },
        ],
        "alarms": [
            {
                "id": f"alarm_{uuid.uuid4().hex[:8]}",
                "label": "Aufstehen (Werktags)",
                "time": "07:00",
                "days": [1, 2, 3, 4, 5],
                "enabled": True,
                "snooze_minutes": 10,
            },
            {
                "id": f"alarm_{uuid.uuid4().hex[:8]}",
                "label": "Vorbereitung Standup",
                "time": "09:20",
                "days": [1, 2, 3, 4, 5],
                "enabled": False,
                "snooze_minutes": 5,
            },
        ],
        "world_clocks": [
            {"city": "Berlin", "country": "Deutschland", "time_zone": "Europe/Berlin"},
            {"city": "London", "country": "Vereinigtes Königreich", "time_zone": "Europe/London"},
            {"city": "New York", "country": "USA", "time_zone": "America/New_York"},
            {"city": "Tokio", "country": "Japan", "time_zone": "Asia/Tokyo"},
        ],
    }


def load_store() -> dict[str, Any]:
    path = get_data_path()
    if not path.is_file():
        data = default_store()
        save_store(data)
        return data
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        defaults = default_store()
        for key, value in defaults.items():
            data.setdefault(key, value)
        # Verschachtelte Settings- & Modul-Defaults bei bestehenden store.json-Dateien ergaenzen
        settings = data.setdefault("settings", {})
        for s_key, s_val in defaults["settings"].items():
            settings.setdefault(s_key, s_val)
        modules = settings.setdefault("modules", {})
        for m_key, m_val in defaults["settings"]["modules"].items():
            modules.setdefault(m_key, m_val)
        return data
    except (OSError, json.JSONDecodeError):
        return default_store()


def save_store(data: dict[str, Any]) -> None:
    path = get_data_path()
    tmp_path = path.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def parse_dt(value: str) -> datetime:
    clean = value.strip().replace("Z", "")
    if len(clean) == 10:
        return datetime.strptime(clean, "%Y-%m-%d")
    try:
        return datetime.fromisoformat(clean)
    except ValueError:
        return datetime.strptime(clean[:16], "%Y-%m-%dT%H:%M")


def event_occurs_on_date(event: dict[str, Any], target_day: date) -> tuple[datetime, datetime] | None:
    """Prueft, ob ein Termin (inkl. Serientermin) am target_day stattfindet."""
    start = parse_dt(event["start"])
    end = parse_dt(event["end"])
    duration = max(timedelta(minutes=15), end - start)
    freq = event.get("recurrence", "none")

    if target_day < start.date():
        return None

    if freq == "none":
        if start.date() <= target_day <= end.date():
            return start, end
        return None

    matches = False
    if freq == "daily":
        matches = True
    elif freq == "weekdays":
        matches = target_day.isoweekday() <= 5
    elif freq == "weekly":
        matches = target_day.isoweekday() == start.isoweekday()
    elif freq == "monthly":
        matches = target_day.day == start.day
    elif freq == "yearly":
        matches = target_day.month == start.month and target_day.day == start.day

    if not matches:
        return None

    inst_start = datetime.combine(target_day, start.time())
    return inst_start, inst_start + duration


def get_day_instances(
    store: dict[str, Any],
    target_day: date,
    only_visible: bool = True,
) -> list[tuple[datetime, datetime, dict[str, Any]]]:
    visible_ids = {
        s["id"] for s in store.get("sources", []) if (not only_visible or s.get("visible", True))
    }
    items: list[tuple[datetime, datetime, dict[str, Any]]] = []
    for ev in store.get("events", []):
        if ev.get("calendar_id") not in visible_ids:
            continue
        occ = event_occurs_on_date(ev, target_day)
        if occ:
            items.append((occ[0], occ[1], ev))
    items.sort(key=lambda pair: (0 if pair[2].get("all_day") else 1, pair[0]))
    return items


def find_conflicts(
    store: dict[str, Any],
    start_dt: datetime,
    end_dt: datetime,
    exclude_event_id: str | None = None,
) -> list[tuple[datetime, datetime, dict[str, Any]]]:
    conflicts: list[tuple[datetime, datetime, dict[str, Any]]] = []
    for inst_start, inst_end, ev in get_day_instances(store, start_dt.date(), only_visible=False):
        if ev.get("all_day"):
            continue
        if exclude_event_id and ev.get("id") == exclude_event_id:
            continue
        if inst_start < end_dt and inst_end > start_dt:
            conflicts.append((inst_start, inst_end, ev))
    return conflicts


def find_next_free_slots(
    store: dict[str, Any],
    duration_minutes: int,
    start_day: date | None = None,
    max_slots: int = 4,
) -> list[tuple[datetime, datetime]]:
    """Findet bis zu max_slots konfliktfreie Zeitfenster innerhalb der Arbeitszeiten."""
    day = start_day or date.today()
    work_start = int(store["settings"].get("workday_start_hour", 8))
    work_end = int(store["settings"].get("workday_end_hour", 18))
    delta = timedelta(minutes=max(15, duration_minutes))
    now = datetime.now()
    results: list[tuple[datetime, datetime]] = []

    for offset in range(14):
        if len(results) >= max_slots:
            break
        cur_day = day + timedelta(days=offset)
        slot_start = datetime(cur_day.year, cur_day.month, cur_day.day, work_start, 0)
        day_end = datetime(cur_day.year, cur_day.month, cur_day.day, work_end, 0)

        if cur_day == now.date() and now > slot_start:
            rem = now.minute % 15
            bump = 0 if rem == 0 else (15 - rem)
            slot_start = (now + timedelta(minutes=bump)).replace(second=0, microsecond=0)

        busy = [
            (s, e)
            for s, e, ev in get_day_instances(store, cur_day, only_visible=True)
            if not ev.get("all_day")
        ]
        busy.sort(key=lambda pair: pair[0])

        cursor = slot_start
        for b_start, b_end in busy:
            if b_start - cursor >= delta and cursor + delta <= day_end:
                results.append((cursor, cursor + delta))
                if len(results) >= max_slots:
                    break
            if b_end > cursor:
                cursor = b_end

        if len(results) < max_slots and day_end - cursor >= delta:
            results.append((cursor, cursor + delta))

    return results


def find_next_free_slot(
    store: dict[str, Any],
    duration_minutes: int,
    start_day: date | None = None,
) -> tuple[datetime, datetime]:
    slots = find_next_free_slots(store, duration_minutes, start_day=start_day, max_slots=1)
    if slots:
        return slots[0]
    now = datetime.now()
    fallback = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    return fallback, fallback + timedelta(minutes=max(15, duration_minutes))


def parse_german_quick_add(raw: str, base_day: date | None = None) -> dict[str, Any] | None:
    """Parst deutsche Kurzeingaben wie 'Team-Sync morgen 10:00 1h @Büro'."""
    text = raw.strip()
    if not text:
        return None

    target_day = base_day or date.today()
    location = ""

    loc_match = re.search(r"@([^\s,;]+(?:\s+[^\s,;]+)?)", text)
    if loc_match:
        location = loc_match.group(1).strip()
        text = text.replace(loc_match.group(0), "").strip()

    if re.search(r"\bübermorgen\b", text, re.IGNORECASE):
        target_day = target_day + timedelta(days=2)
        text = re.sub(r"\bübermorgen\b", "", text, flags=re.IGNORECASE).strip()
    elif re.search(r"\bmorgen\b", text, re.IGNORECASE):
        target_day = target_day + timedelta(days=1)
        text = re.sub(r"\bmorgen\b", "", text, flags=re.IGNORECASE).strip()
    elif re.search(r"\bheute\b", text, re.IGNORECASE):
        text = re.sub(r"\bheute\b", "", text, flags=re.IGNORECASE).strip()

    date_match = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})?\b", text)
    if date_match:
        d_num = int(date_match.group(1))
        m_num = int(date_match.group(2))
        y_num = int(date_match.group(3)) if date_match.group(3) else target_day.year
        try:
            target_day = date(y_num, m_num, d_num)
            text = text.replace(date_match.group(0), "").strip()
        except ValueError:
            pass

    has_time = False
    hour = 9
    minute = 0
    time_match = re.search(r"\b(\d{1,2}):(\d{2})\b", text)
    if time_match:
        hour = min(23, int(time_match.group(1)))
        minute = min(59, int(time_match.group(2)))
        has_time = True
        text = text.replace(time_match.group(0), "").strip()
    else:
        uhr_match = re.search(r"\b(\d{1,2})\s*uhr\b", text, re.IGNORECASE)
        if uhr_match:
            hour = min(23, int(uhr_match.group(1)))
            minute = 0
            has_time = True
            text = text.replace(uhr_match.group(0), "").strip()

    duration_minutes = 60
    dur_min = re.search(r"\b(\d{1,3})\s*(?:min|m)\b", text, re.IGNORECASE)
    dur_hr = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(?:std|h)\b", text, re.IGNORECASE)
    if dur_min:
        duration_minutes = max(15, int(dur_min.group(1)))
        text = text.replace(dur_min.group(0), "").strip()
    elif dur_hr:
        val = float(dur_hr.group(1).replace(",", "."))
        duration_minutes = max(15, int(round(val * 60)))
        text = text.replace(dur_hr.group(0), "").strip()

    title = re.sub(r"\s{2,}", " ", text).strip() or "Neuer Termin"

    if not has_time:
        return {
            "title": title,
            "location": location,
            "start": datetime.combine(target_day, datetime.min.time()),
            "end": datetime.combine(target_day, datetime.max.time().replace(microsecond=0)),
            "all_day": True,
        }

    start_dt = datetime(target_day.year, target_day.month, target_day.day, hour, minute)
    end_dt = start_dt + timedelta(minutes=duration_minutes)
    return {
        "title": title,
        "location": location,
        "start": start_dt,
        "end": end_dt,
        "all_day": False,
    }
