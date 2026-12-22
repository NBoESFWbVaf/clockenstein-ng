"""RFC-5545 iCalendar (.ics) Export und Import fuer clockenstein-ng."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from .storage import parse_dt


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _unescape(text: str) -> str:
    return (
        text.replace("\\n", "\n")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
    )


def export_ics(events: list[dict[str, Any]], cal_name: str = "clockenstein-ng") -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//clockenstein-ng//XApp GTK3 Calendar//DE",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{_escape(cal_name)}",
    ]
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")

    rrule_map = {
        "daily": "FREQ=DAILY",
        "weekdays": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
        "weekly": "FREQ=WEEKLY",
        "monthly": "FREQ=MONTHLY",
        "yearly": "FREQ=YEARLY",
    }

    for ev in events:
        start = parse_dt(ev["start"])
        end = parse_dt(ev["end"])
        lines.append("BEGIN:VEVENT")
        lines.append(f"UID:{ev['id']}@clockenstein-ng.local")
        lines.append(f"DTSTAMP:{stamp}")
        if ev.get("all_day"):
            lines.append(f"DTSTART;VALUE=DATE:{start.strftime('%Y%m%d')}")
            lines.append(f"DTEND;VALUE=DATE:{(end + timedelta(days=1)).strftime('%Y%m%d')}")
        else:
            lines.append(f"DTSTART:{start.strftime('%Y%m%dT%H%M%S')}")
            lines.append(f"DTEND:{end.strftime('%Y%m%dT%H%M%S')}")
        lines.append(f"SUMMARY:{_escape(ev.get('title', 'Termin'))}")
        if ev.get("location"):
            lines.append(f"LOCATION:{_escape(ev['location'])}")
        if ev.get("description"):
            lines.append(f"DESCRIPTION:{_escape(ev['description'])}")
        rrule = rrule_map.get(ev.get("recurrence", "none"))
        if rrule:
            lines.append(f"RRULE:{rrule}")
        lines.append("END:VEVENT")

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def _parse_ics_dt(raw: str) -> tuple[datetime, bool] | None:
    val = raw.strip()
    if len(val) == 8 and val.isdigit():
        return datetime.strptime(val, "%Y%m%d"), True
    for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%M%S", "%Y%m%dT%H%M"):
        try:
            return datetime.strptime(val, fmt), False
        except ValueError:
            continue
    return None


def import_ics(ics_text: str, target_calendar_id: str) -> list[dict[str, Any]]:
    unfolded = ics_text.replace("\r\n ", "").replace("\r\n\t", "").replace("\n ", "").replace("\n\t", "")
    imported: list[dict[str, Any]] = []
    in_event = False
    current: dict[str, Any] = {}

    for raw_line in unfolded.splitlines():
        line = raw_line.strip()
        if line == "BEGIN:VEVENT":
            in_event = True
            current = {"recurrence": "none", "all_day": False, "reminder_minutes": 15}
            continue
        if line == "END:VEVENT" and in_event:
            in_event = False
            if "start" in current:
                if "end" not in current:
                    s_dt = parse_dt(current["start"])
                    e_dt = s_dt + (timedelta(hours=23, minutes=59) if current["all_day"] else timedelta(hours=1))
                    current["end"] = e_dt.strftime("%Y-%m-%dT%H:%M")
                imported.append(
                    {
                        "id": f"ics_{uuid.uuid4().hex[:8]}",
                        "calendar_id": target_calendar_id,
                        "title": current.get("title", "Importierter Termin"),
                        "location": current.get("location", ""),
                        "description": current.get("description", ""),
                        "start": current["start"],
                        "end": current["end"],
                        "all_day": current["all_day"],
                        "reminder_minutes": current["reminder_minutes"],
                        "recurrence": current["recurrence"],
                    }
                )
            continue
        if not in_event or ":" not in line:
            continue

        key_part, val = line.split(":", 1)
        base_key = key_part.split(";")[0].upper()
        if base_key == "SUMMARY":
            current["title"] = _unescape(val)
        elif base_key == "LOCATION":
            current["location"] = _unescape(val)
        elif base_key == "DESCRIPTION":
            current["description"] = _unescape(val)
        elif base_key == "DTSTART":
            parsed = _parse_ics_dt(val)
            if parsed:
                dt, is_all_day = parsed
                current["start"] = dt.strftime("%Y-%m-%dT%H:%M")
                current["all_day"] = is_all_day or ("VALUE=DATE" in key_part.upper())
        elif base_key == "DTEND":
            parsed = _parse_ics_dt(val)
            if parsed:
                dt, _ = parsed
                if current.get("all_day"):
                    dt = dt - timedelta(minutes=1)
                current["end"] = dt.strftime("%Y-%m-%dT%H:%M")
        elif base_key == "RRULE":
            if "BYDAY=MO,TU,WE,TH,FR" in val:
                current["recurrence"] = "weekdays"
            elif "FREQ=DAILY" in val:
                current["recurrence"] = "daily"
            elif "FREQ=WEEKLY" in val:
                current["recurrence"] = "weekly"
            elif "FREQ=MONTHLY" in val:
                current["recurrence"] = "monthly"
            elif "FREQ=YEARLY" in val:
                current["recurrence"] = "yearly"

    return imported
