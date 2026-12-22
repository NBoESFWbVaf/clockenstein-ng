"""Lokale XDG-Datenhaltung, Serientermine, Konflikterkennung und Freie-Zeit-Suche."""

from __future__ import annotations

import json
import os
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


def get_data_path() -> Path:
    xdg_data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    data_dir = Path(xdg_data) / "clockenstein-ng"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "store.json"


def default_store() -> dict[str, Any]:
    today = date.today()
    today_iso = today.isoformat()
    tomorrow_iso = (today + timedelta(days=1)).isoformat()
    return {
        "settings": {
            "theme": "system",
            "prefer_gtk3_theme": True,
            "workday_start_hour": 8,
            "workday_end_hour": 18,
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
                "id": "cal_holidays",
                "name": "Feiertage DE (WebCal)",
                "provider": "webcal",
                "color": "#475569",
                "visible": True,
                "read_only": True,
                "sync_status": "synced",
            },
        ],
        "events": [
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_work",
                "title": "Entwickler-Standup",
                "location": "Jitsi #clockenstein-ng",
                "description": "Abgleich zu GTK3-Release und CalDAV-Sync.",
                "start": f"{today_iso}T09:30",
                "end": f"{today_iso}T10:00",
                "all_day": False,
                "reminder_minutes": 10,
                "recurrence": "weekdays",
            },
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_personal",
                "title": "Fokusblock: Planung",
                "location": "",
                "description": "",
                "start": f"{today_iso}T14:00",
                "end": f"{today_iso}T15:30",
                "all_day": False,
                "reminder_minutes": 15,
                "recurrence": "none",
            },
            {
                "id": f"ev_{uuid.uuid4().hex[:8]}",
                "calendar_id": "cal_personal",
                "title": "Zahnarzt-Termin",
                "location": "Hauptstraße 14",
                "description": "",
                "start": f"{tomorrow_iso}T15:00",
                "end": f"{tomorrow_iso}T16:00",
                "all_day": False,
                "reminder_minutes": 30,
                "recurrence": "none",
            },
        ],
        "tasks": [
            {
                "id": f"task_{uuid.uuid4().hex[:8]}",
                "title": "CalDAV-Offline-Cache testen",
                "priority": "high",
                "duration_minutes": 45,
                "due_date": today_iso,
                "calendar_id": "cal_work",
                "completed": False,
            },
            {
                "id": f"task_{uuid.uuid4().hex[:8]}",
                "title": "Kalender als .ics sichern",
                "priority": "medium",
                "duration_minutes": 30,
                "due_date": tomorrow_iso,
                "calendar_id": "cal_personal",
                "completed": False,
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
            }
        ],
        "world_clocks": [
            {"city": "Berlin", "time_zone": "Europe/Berlin"},
            {"city": "London", "time_zone": "Europe/London"},
            {"city": "New York", "time_zone": "America/New_York"},
            {"city": "Tokio", "time_zone": "Asia/Tokyo"},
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


def find_next_free_slot(
    store: dict[str, Any],
    duration_minutes: int,
    start_day: date | None = None,
) -> tuple[datetime, datetime]:
    """Findet das naechste konfliktfreie Zeitfenster innerhalb der Arbeitszeiten."""
    day = start_day or date.today()
    work_start = int(store["settings"].get("workday_start_hour", 8))
    work_end = int(store["settings"].get("workday_end_hour", 18))
    delta = timedelta(minutes=max(15, duration_minutes))
    now = datetime.now()

    for offset in range(14):
        cur_day = day + timedelta(days=offset)
        slot_start = datetime(cur_day.year, cur_day.month, cur_day.day, work_start, 0)
        day_end = datetime(cur_day.year, cur_day.month, cur_day.day, work_end, 0)

        if cur_day == now.date() and now > slot_start:
            rem = now.minute % 15
            bump = 0 if rem == 0 else (15 - rem)
            slot_start = (now + timedelta(minutes=bump)).replace(second=0, microsecond=0)

        busy: list[tuple[datetime, datetime]] = []
        for ev in store.get("events", []):
            if ev.get("all_day"):
                continue
            occ = event_occurs_on_date(ev, cur_day)
            if occ:
                busy.append(occ)
        busy.sort(key=lambda pair: pair[0])

        cursor = slot_start
        for b_start, b_end in busy:
            if b_start - cursor >= delta and cursor + delta <= day_end:
                return cursor, cursor + delta
            if b_end > cursor:
                cursor = b_end

        if day_end - cursor >= delta:
            return cursor, cursor + delta

    fallback = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    return fallback, fallback + delta
