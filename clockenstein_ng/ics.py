"""RFC-5545 iCalendar (.ics) Export und Import fuer clockenstein-ng."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .storage import parse_dt


def _escape(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return (
        normalized.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _unescape(text: str) -> str:
    return (
        text.replace("\\n", "\n")
        .replace("\\N", "\n")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
    )


def _format_local_to_utc_ics(dt: datetime) -> str:
    local_tz = datetime.now().astimezone().tzinfo
    aware = dt.replace(tzinfo=local_tz) if dt.tzinfo is None else dt
    return aware.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _append_vevent_lines(lines: list[str], ev: dict[str, Any], stamp: str, use_utc: bool = False) -> None:
    rrule_map = {
        "daily": "FREQ=DAILY",
        "weekdays": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
        "weekly": "FREQ=WEEKLY",
        "monthly": "FREQ=MONTHLY",
        "yearly": "FREQ=YEARLY",
    }

    start = parse_dt(ev["start"])
    end = parse_dt(ev["end"])
    uid = str(ev.get("remote_uid") or f"{ev['id']}@clockenstein-ng.local").strip()
    lines.append("BEGIN:VEVENT")
    lines.append(f"UID:{uid}")
    lines.append(f"DTSTAMP:{stamp}")
    if ev.get("all_day"):
        lines.append(f"DTSTART;VALUE=DATE:{start.strftime('%Y%m%d')}")
        end_date = end.date() + timedelta(days=1)
        lines.append(f"DTEND;VALUE=DATE:{end_date.strftime('%Y%m%d')}")
    elif use_utc:
        lines.append(f"DTSTART:{_format_local_to_utc_ics(start)}")
        lines.append(f"DTEND:{_format_local_to_utc_ics(end)}")
    else:
        lines.append(f"DTSTART:{start.strftime('%Y%m%dT%H%M%S')}")
        lines.append(f"DTEND:{end.strftime('%Y%m%dT%H%M%S')}")
    lines.append(f"SUMMARY:{_escape(str(ev.get('title', 'Termin')))}")
    if ev.get("location"):
        lines.append(f"LOCATION:{_escape(str(ev['location']))}")
    if ev.get("description"):
        lines.append(f"DESCRIPTION:{_escape(str(ev['description']))}")
    rrule = rrule_map.get(str(ev.get("recurrence", "none")))
    if rrule:
        lines.append(f"RRULE:{rrule}")
    reminder_minutes = ev.get("reminder_minutes")
    if isinstance(reminder_minutes, int) and reminder_minutes >= 0:
        lines.append("BEGIN:VALARM")
        lines.append("ACTION:DISPLAY")
        lines.append(f"DESCRIPTION:{_escape(str(ev.get('title', 'Erinnerung')))}")
        lines.append(f"TRIGGER:-PT{reminder_minutes}M")
        lines.append("END:VALARM")
    lines.append("END:VEVENT")


def export_ics(events: list[dict[str, Any]], cal_name: str = "clockenstein-ng") -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//clockenstein-ng//XApp GTK3 Calendar//DE",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{_escape(cal_name)}",
    ]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    for ev in events:
        _append_vevent_lines(lines, ev, stamp, use_utc=False)

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def export_single_event_ics(ev: dict[str, Any]) -> str:
    """Exportiert einen einzelnen Termin RFC-5545-konform fuer CalDAV PUT (UTC fuer Zeitstempel)."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//clockenstein-ng//XApp GTK3 Calendar//DE",
        "CALSCALE:GREGORIAN",
    ]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    _append_vevent_lines(lines, ev, stamp, use_utc=True)
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def _extract_tzid(key_part: str) -> str | None:
    for param in key_part.split(";")[1:]:
        if "=" not in param:
            continue
        p_key, p_val = param.split("=", 1)
        if p_key.strip().upper() == "TZID":
            return p_val.strip().strip('"')
    return None


def _parse_ics_dt(raw: str, tzid: str | None = None) -> tuple[datetime, bool] | None:
    val = raw.strip()
    if len(val) == 8 and val.isdigit():
        try:
            return datetime.strptime(val, "%Y%m%d"), True
        except ValueError:
            return None

    if val.endswith("Z"):
        try:
            utc_dt = datetime.strptime(val, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            local_dt = utc_dt.astimezone().replace(tzinfo=None)
            return local_dt, False
        except ValueError:
            return None

    for fmt in ("%Y%m%dT%H%M%S", "%Y%m%dT%H%M"):
        try:
            naive_dt = datetime.strptime(val, fmt)
            if tzid:
                try:
                    source_tz = ZoneInfo(tzid)
                    local_dt = naive_dt.replace(tzinfo=source_tz).astimezone().replace(tzinfo=None)
                    return local_dt, False
                except (ZoneInfoNotFoundError, ValueError, OSError):
                    pass
            return naive_dt, False
        except ValueError:
            continue
    return None


def import_ics(ics_text: str, target_calendar_id: str) -> list[dict[str, Any]]:
    unfolded = ics_text.replace("\r\n ", "").replace("\r\n\t", "").replace("\n ", "").replace("\n\t", "")
    imported: list[dict[str, Any]] = []
    in_event = False
    in_alarm = False
    current: dict[str, Any] = {}

    for raw_line in unfolded.splitlines():
        line = raw_line.strip()
        if line == "BEGIN:VEVENT":
            in_event = True
            in_alarm = False
            current = {"recurrence": "none", "all_day": False, "reminder_minutes": 15}
            continue
        if line == "END:VEVENT" and in_event:
            in_event = False
            in_alarm = False
            if "start" in current:
                if "end" not in current:
                    s_dt = parse_dt(current["start"])
                    e_dt = s_dt + (timedelta(hours=23, minutes=59) if current["all_day"] else timedelta(hours=1))
                    current["end"] = e_dt.strftime("%Y-%m-%dT%H:%M")
                event_record: dict[str, Any] = {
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
                if current.get("remote_uid"):
                    event_record["remote_uid"] = current["remote_uid"]
                imported.append(event_record)
            continue
        if not in_event:
            continue
        if line == "BEGIN:VALARM":
            in_alarm = True
            continue
        if line == "END:VALARM":
            in_alarm = False
            continue
        if ":" not in line:
            continue

        key_part, val = line.split(":", 1)
        base_key = key_part.split(";")[0].upper()
        if in_alarm:
            continue
        if base_key == "UID":
            current["remote_uid"] = val.strip()
        elif base_key == "SUMMARY":
            current["title"] = _unescape(val)
        elif base_key == "LOCATION":
            current["location"] = _unescape(val)
        elif base_key == "DESCRIPTION":
            current["description"] = _unescape(val)
        elif base_key == "DTSTART":
            parsed = _parse_ics_dt(val, _extract_tzid(key_part))
            if parsed:
                dt, is_all_day = parsed
                current["start"] = dt.strftime("%Y-%m-%dT%H:%M")
                current["all_day"] = is_all_day or ("VALUE=DATE" in key_part.upper())
        elif base_key == "DTEND":
            parsed = _parse_ics_dt(val, _extract_tzid(key_part))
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
