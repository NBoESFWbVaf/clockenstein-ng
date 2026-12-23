"""Vollstaendige RFC-5545 iCalendar (.ics) Implementierung fuer clockenstein-ng.

Unterstuetzt:
- RFC 5545 Zeilenfaltung/-entfaltung (75 Oktette UTF-8) & Parameter-Quoting
- VTIMEZONE + IANA/Windows-TZID + UTC ('Z') + VALUE=DATE + DURATION
- Vollstaendiges RRULE (FREQ, INTERVAL, UNTIL, COUNT, WKST, BYDAY inkl. Ordinalzahlen,
  BYMONTHDAY inkl. negativ, BYMONTH, BYYEARDAY, BYWEEKNO, BYSETPOS)
- EXDATE (mehrfach & kommagetrennt), RDATE, RECURRENCE-ID (ueberschriebene/abgesagte Einzelinstanzen)
- STATUS:CANCELLED (Ausfilterung abgesagter Termine/Instanzen)
- VALARM TRIGGER-Dauer (Erinnerungsminuten)
"""

from __future__ import annotations

import calendar
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .storage import parse_dt

_WEEKDAY_TO_NUM = {
    "MO": 0,
    "TU": 1,
    "WE": 2,
    "TH": 3,
    "FR": 4,
    "SA": 5,
    "SU": 6,
}
_BYDAY_RE = re.compile(r"^([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)$")
_DURATION_RE = re.compile(
    r"^([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$"
)
_TZOFFSET_RE = re.compile(r"^([+-])(\d{2})(\d{2})(\d{2})?$")

# Haeufige Windows-/Exchange-TZIDs (z. B. aus Nextcloud/Outlook-Einladungen)
_WINDOWS_TZ_ALIASES: dict[str, str] = {
    "W. Europe Standard Time": "Europe/Berlin",
    "Central Europe Standard Time": "Europe/Budapest",
    "Central European Standard Time": "Europe/Warsaw",
    "Romance Standard Time": "Europe/Paris",
    "GMT Standard Time": "Europe/London",
    "Greenwich Standard Time": "Atlantic/Reykjavik",
    "UTC": "UTC",
    "Coordinated Universal Time": "UTC",
    "Eastern Standard Time": "America/New_York",
    "Central Standard Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver",
    "Pacific Standard Time": "America/Los_Angeles",
    "E. Europe Standard Time": "Europe/Bucharest",
    "FLE Standard Time": "Europe/Kiev",
    "GTB Standard Time": "Europe/Athens",
    "Russian Standard Time": "Europe/Moscow",
    "Tokyo Standard Time": "Asia/Tokyo",
    "China Standard Time": "Asia/Shanghai",
    "India Standard Time": "Asia/Kolkata",
    "AUS Eastern Standard Time": "Australia/Sydney",
}

_SIMPLE_RRULE_MAP = {
    "daily": "FREQ=DAILY",
    "weekdays": "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
    "weekly": "FREQ=WEEKLY",
    "monthly": "FREQ=MONTHLY",
    "yearly": "FREQ=YEARLY",
}


# ----------------------------------------------------------------------
# ESCAPING & 75-OKTETT-ZEILENFALTUNG (RFC 5545 §3.1 & §3.3.11)
# ----------------------------------------------------------------------
def _escape(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return (
        normalized.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _unescape(text: str) -> str:
    # Zeichenweise parsen, damit \\n zu \ + n wird und nicht zu Zeilenumbruch
    out: list[str] = []
    idx = 0
    length = len(text)
    while idx < length:
        ch = text[idx]
        if ch == "\\" and idx + 1 < length:
            nxt = text[idx + 1]
            if nxt in ("n", "N"):
                out.append("\n")
                idx += 2
                continue
            if nxt in (",", ";", "\\"):
                out.append(nxt)
                idx += 2
                continue
        out.append(ch)
        idx += 1
    return "".join(out)


def _fold_ics_line(line: str) -> str:
    """Faltet eine RFC-5545-Inhaltszeile sicher auf <= 75 UTF-8-Oktette."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts: list[str] = []
    current_chars: list[str] = []
    current_bytes = 0
    limit = 75
    for ch in line:
        ch_len = len(ch.encode("utf-8"))
        if current_bytes + ch_len > limit and current_chars:
            parts.append("".join(current_chars))
            current_chars = [ch]
            current_bytes = ch_len
            limit = 74  # Fuehrendes Leerzeichen belegt 1 Oktett
        else:
            current_chars.append(ch)
            current_bytes += ch_len
    if current_chars:
        parts.append("".join(current_chars))
    return "\r\n ".join(parts)


def _split_content_line(line: str) -> tuple[str, dict[str, str], str] | None:
    """Parst 'NAME;PARAM="a:b":VALUE' unter Beachtung von Anfuehrungszeichen (RFC 5545 §3.1)."""
    in_quotes = False
    colon_idx = -1
    for idx, ch in enumerate(line):
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == ":" and not in_quotes:
            colon_idx = idx
            break
    if colon_idx <= 0:
        return None

    head = line[:colon_idx]
    value = line[colon_idx + 1 :]

    # Parameter anhand von ';' ausserhalb von Anfuehrungszeichen trennen
    tokens: list[str] = []
    buf: list[str] = []
    in_quotes = False
    for ch in head:
        if ch == '"':
            in_quotes = not in_quotes
            buf.append(ch)
        elif ch == ";" and not in_quotes:
            tokens.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    tokens.append("".join(buf))

    name = tokens[0].strip().upper()
    params: dict[str, str] = {}
    for tok in tokens[1:]:
        if "=" not in tok:
            continue
        pk, pv = tok.split("=", 1)
        params[pk.strip().upper()] = pv.strip().strip('"')
    return name, params, value


# ----------------------------------------------------------------------
# ZEITZONEN, DATUM & DURATION (RFC 5545 §3.3.4 - §3.3.6)
# ----------------------------------------------------------------------
def _parse_tzoffset(raw: str) -> timezone | None:
    m = _TZOFFSET_RE.match(raw.strip())
    if not m:
        return None
    sign = 1 if m.group(1) == "+" else -1
    hours = int(m.group(2))
    minutes = int(m.group(3))
    seconds = int(m.group(4) or 0)
    return timezone(timedelta(seconds=sign * (hours * 3600 + minutes * 60 + seconds)))


def _resolve_tz(tzid: str | None, vtimezones: dict[str, timezone] | None = None) -> Any | None:
    if not tzid:
        return None
    clean = tzid.strip().strip('"')
    if clean.startswith("/"):
        # Manche Clients liefern /freeassociation.sourceforge.net/Europe/Berlin
        parts = clean.split("/")
        if len(parts) >= 3:
            candidate = "/".join(parts[-2:])
            try:
                return ZoneInfo(candidate)
            except (ZoneInfoNotFoundError, ValueError, OSError):
                pass
    mapped = _WINDOWS_TZ_ALIASES.get(clean, clean)
    try:
        return ZoneInfo(mapped)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        pass
    if vtimezones and clean in vtimezones:
        return vtimezones[clean]
    return None


def _parse_ics_dt(
    raw: str,
    tzid: str | None = None,
    vtimezones: dict[str, timezone] | None = None,
) -> tuple[datetime, bool] | None:
    val = raw.strip()
    if len(val) == 8 and val.isdigit():
        try:
            return datetime.strptime(val, "%Y%m%d"), True
        except ValueError:
            return None

    if val.endswith("Z"):
        for fmt in ("%Y%m%dT%H%M%SZ", "%Y%m%dT%H%MZ"):
            try:
                utc_dt = datetime.strptime(val, fmt).replace(tzinfo=timezone.utc)
                local_dt = utc_dt.astimezone().replace(tzinfo=None)
                return local_dt, False
            except ValueError:
                continue
        return None

    for fmt in ("%Y%m%dT%H%M%S", "%Y%m%dT%H%M"):
        try:
            naive_dt = datetime.strptime(val, fmt)
            tz_obj = _resolve_tz(tzid, vtimezones)
            if tz_obj is not None:
                local_dt = naive_dt.replace(tzinfo=tz_obj).astimezone().replace(tzinfo=None)
                return local_dt, False
            return naive_dt, False
        except ValueError:
            continue
    return None


def parse_ics_duration(raw: str) -> timedelta | None:
    m = _DURATION_RE.match(raw.strip().upper())
    if not m:
        return None
    sign = -1 if m.group(1) == "-" else 1
    weeks = int(m.group(2) or 0)
    days = int(m.group(3) or 0)
    hours = int(m.group(4) or 0)
    minutes = int(m.group(5) or 0)
    seconds = int(m.group(6) or 0)
    delta = timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds)
    return delta * sign


def _format_local_to_utc_ics(dt: datetime) -> str:
    local_tz = datetime.now().astimezone().tzinfo
    aware = dt.replace(tzinfo=local_tz) if dt.tzinfo is None else dt
    return aware.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


# ----------------------------------------------------------------------
# RFC 5545 RRULE PARSER & VOLLSTAENDIGER EVALUATOR (§3.3.10)
# ----------------------------------------------------------------------
def parse_rrule(rrule_str: str) -> dict[str, Any] | None:
    """Parst eine RFC-5545-RRULE-Zeichenkette in eine strukturierte Darstellung."""
    clean = rrule_str.strip()
    if clean.upper().startswith("RRULE:"):
        clean = clean[6:].strip()
    if not clean:
        return None

    parts: dict[str, str] = {}
    for item in clean.split(";"):
        if "=" not in item:
            continue
        k, v = item.split("=", 1)
        parts[k.strip().upper()] = v.strip().upper()

    freq = parts.get("FREQ")
    if freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY", "HOURLY", "MINUTELY", "SECONDLY"):
        return None

    parsed: dict[str, Any] = {
        "freq": freq,
        "interval": 1,
        "wkst": _WEEKDAY_TO_NUM.get(parts.get("WKST", "MO"), 0),
    }

    if "INTERVAL" in parts:
        try:
            parsed["interval"] = max(1, int(parts["INTERVAL"]))
        except ValueError:
            parsed["interval"] = 1

    if "COUNT" in parts:
        try:
            parsed["count"] = max(0, int(parts["COUNT"]))
        except ValueError:
            pass

    if "UNTIL" in parts:
        dt_info = _parse_ics_dt(parts["UNTIL"])
        if dt_info is not None:
            u_dt, u_all_day = dt_info
            if u_all_day:
                u_dt = u_dt.replace(hour=23, minute=59, second=59)
            parsed["until"] = u_dt

    if "BYDAY" in parts:
        byday: list[tuple[int | None, int]] = []
        for token in parts["BYDAY"].split(","):
            m = _BYDAY_RE.match(token.strip())
            if m:
                ordinal = int(m.group(1)) if m.group(1) else None
                wd = _WEEKDAY_TO_NUM[m.group(2)]
                byday.append((ordinal, wd))
        if byday:
            parsed["byday"] = byday

    for list_key in ("BYMONTH", "BYMONTHDAY", "BYYEARDAY", "BYWEEKNO", "BYSETPOS"):
        if list_key in parts:
            vals: list[int] = []
            for tok in parts[list_key].split(","):
                try:
                    vals.append(int(tok.strip()))
                except ValueError:
                    continue
            if vals:
                parsed[list_key.lower()] = vals

    return parsed


def _rrule_to_simple_frequency(parsed_rrule: dict[str, Any] | None) -> str:
    if not parsed_rrule:
        return "none"
    freq = parsed_rrule.get("freq", "")
    if freq == "DAILY":
        return "daily"
    if freq == "WEEKLY":
        byday = parsed_rrule.get("byday")
        if byday and {wd for _ord, wd in byday} == {0, 1, 2, 3, 4} and parsed_rrule.get("interval", 1) == 1:
            return "weekdays"
        return "weekly"
    if freq == "MONTHLY":
        return "monthly"
    if freq == "YEARLY":
        return "yearly"
    return "none"


def _apply_bysetpos(candidates: list[date], bysetpos: list[int] | None) -> list[date]:
    if not bysetpos or not candidates:
        return candidates
    ordered = sorted(set(candidates))
    total = len(ordered)
    selected: list[date] = []
    for pos in bysetpos:
        if pos > 0 and pos <= total:
            selected.append(ordered[pos - 1])
        elif pos < 0 and abs(pos) <= total:
            selected.append(ordered[total + pos])
    return sorted(set(selected))


def _month_candidates(
    year: int,
    month: int,
    start_day: int,
    byday: list[tuple[int | None, int]] | None,
    bymonthday: list[int] | None,
    bysetpos: list[int] | None,
) -> list[date]:
    days_in_month = calendar.monthrange(year, month)[1]
    all_days = [date(year, month, d) for d in range(1, days_in_month + 1)]

    if bymonthday is not None:
        md_set: set[date] = set()
        for md in bymonthday:
            actual = md if md > 0 else days_in_month + 1 + md
            if 1 <= actual <= days_in_month:
                md_set.add(date(year, month, actual))
        candidates = sorted(md_set)
        if byday is not None:
            valid_wds = {wd for _ord, wd in byday}
            candidates = [d for d in candidates if d.weekday() in valid_wds]
    elif byday is not None:
        matched: set[date] = set()
        for ordinal, wd in byday:
            wd_days = [d for d in all_days if d.weekday() == wd]
            if ordinal is None:
                matched.update(wd_days)
            elif ordinal > 0 and ordinal <= len(wd_days):
                matched.add(wd_days[ordinal - 1])
            elif ordinal < 0 and abs(ordinal) <= len(wd_days):
                matched.add(wd_days[len(wd_days) + ordinal])
        candidates = sorted(matched)
    else:
        if start_day <= days_in_month:
            candidates = [date(year, month, start_day)]
        else:
            candidates = []

    return _apply_bysetpos(candidates, bysetpos)


def _year_candidates(
    year: int,
    start_date: date,
    bymonth: list[int] | None,
    bymonthday: list[int] | None,
    byday: list[tuple[int | None, int]] | None,
    byyearday: list[int] | None,
    byweekno: list[int] | None,
    bysetpos: list[int] | None,
) -> list[date]:
    is_leap = calendar.isleap(year)
    total_days = 366 if is_leap else 365
    jan1 = date(year, 1, 1)

    if byyearday is not None:
        cands: set[date] = set()
        for yd in byyearday:
            actual = yd if yd > 0 else total_days + 1 + yd
            if 1 <= actual <= total_days:
                cands.add(jan1 + timedelta(days=actual - 1))
        days = sorted(cands)
        if bymonth is not None:
            mset = set(bymonth)
            days = [d for d in days if d.month in mset]
        if byday is not None:
            wset = {wd for _ord, wd in byday}
            days = [d for d in days if d.weekday() in wset]
        return _apply_bysetpos(days, bysetpos)

    if byweekno is not None:
        cands = set()
        last_iso_week = date(year, 12, 28).isocalendar().week
        for wn in byweekno:
            actual_w = wn if wn > 0 else last_iso_week + 1 + wn
            if 1 <= actual_w <= last_iso_week:
                target_wds = {wd for _ord, wd in byday} if byday else {start_date.weekday()}
                for wd in target_wds:
                    try:
                        d = date.fromisocalendar(year, actual_w, wd + 1)
                        cands.add(d)
                    except ValueError:
                        continue
        days = sorted(cands)
        if bymonth is not None:
            mset = set(bymonth)
            days = [d for d in days if d.month in mset]
        return _apply_bysetpos(days, bysetpos)

    if bymonth is not None:
        cands = set()
        for month in sorted(set(m for m in bymonth if 1 <= m <= 12)):
            for d in _month_candidates(year, month, start_date.day, byday, bymonthday, None):
                cands.add(d)
        return _apply_bysetpos(sorted(cands), bysetpos)

    if byday is not None and bymonthday is None:
        # BYDAY innerhalb des gesamten Jahres (z. B. 20MO oder -1FR im Jahr)
        all_year = [jan1 + timedelta(days=i) for i in range(total_days)]
        matched: set[date] = set()
        for ordinal, wd in byday:
            wd_days = [d for d in all_year if d.weekday() == wd]
            if ordinal is None:
                matched.update(wd_days)
            elif ordinal > 0 and ordinal <= len(wd_days):
                matched.add(wd_days[ordinal - 1])
            elif ordinal < 0 and abs(ordinal) <= len(wd_days):
                matched.add(wd_days[len(wd_days) + ordinal])
        return _apply_bysetpos(sorted(matched), bysetpos)

    if bymonthday is not None:
        cands = set()
        for d in _month_candidates(year, start_date.month, start_date.day, byday, bymonthday, None):
            cands.add(d)
        return _apply_bysetpos(sorted(cands), bysetpos)

    days_in_m = calendar.monthrange(year, start_date.month)[1]
    if start_date.day <= days_in_m:
        return [date(year, start_date.month, start_date.day)]
    return []


def _week_start_for_wkst(d: date, wkst: int) -> date:
    diff = (d.weekday() - wkst) % 7
    return d - timedelta(days=diff)


def _iter_rrule_dates(
    start_dt: datetime,
    rule: dict[str, Any],
    window_start: date,
    window_end: date,
) -> list[date]:
    """Erzeugt alle RFC-5545-RRULE-Datumswerte innerhalb [window_start, window_end]."""
    freq = rule["freq"]
    interval = max(1, int(rule.get("interval", 1)))
    wkst = int(rule.get("wkst", 0))
    count = rule.get("count")
    until_dt: datetime | None = rule.get("until")
    byday = rule.get("byday")
    bymonth = rule.get("bymonth")
    bymonthday = rule.get("bymonthday")
    byyearday = rule.get("byyearday")
    byweekno = rule.get("byweekno")
    bysetpos = rule.get("bysetpos")

    start_date = start_dt.date()
    start_time = start_dt.time()

    if until_dt is not None:
        if until_dt < start_dt:
            return []
        effective_end = min(window_end, until_dt.date())
    else:
        effective_end = window_end

    if effective_end < start_date:
        return []

    if count is not None and count == 0:
        return []

    has_count = count is not None
    results: list[date] = []
    emitted_count = 0

    def _accept_day(cand_day: date) -> bool:
        """Prueft Start-/Until-/Count-Grenzen; gibt False zurueck, wenn Iteration beendet werden kann."""
        nonlocal emitted_count
        if cand_day < start_date:
            return True
        cand_dt = datetime.combine(cand_day, start_time)
        if until_dt is not None and cand_dt > until_dt:
            return False
        if cand_day > effective_end:
            return False
        emitted_count += 1
        if window_start <= cand_day <= effective_end:
            results.append(cand_day)
        if has_count and emitted_count >= count:
            return False
        return True

    if freq == "DAILY":
        if not has_count and window_start > start_date:
            delta_days = (window_start - start_date).days
            skip = (delta_days // interval) * interval
            cur = start_date + timedelta(days=skip)
        else:
            cur = start_date
        bymonth_set = set(bymonth) if bymonth else None
        byday_set = {wd for _ord, wd in byday} if byday else None
        while cur <= effective_end:
            ok = True
            if bymonth_set and cur.month not in bymonth_set:
                ok = False
            if ok and byday_set and cur.weekday() not in byday_set:
                ok = False
            if ok and bymonthday:
                dim = calendar.monthrange(cur.year, cur.month)[1]
                valid_days = {md if md > 0 else dim + 1 + md for md in bymonthday}
                if cur.day not in valid_days:
                    ok = False
            if ok:
                if not _accept_day(cur):
                    break
            cur += timedelta(days=interval)
        return results

    if freq == "WEEKLY":
        base_ws = _week_start_for_wkst(start_date, wkst)
        target_wds = sorted({wd for _ord, wd in byday}) if byday else [start_date.weekday()]
        bymonth_set = set(bymonth) if bymonth else None
        if not has_count and window_start > start_date:
            win_ws = _week_start_for_wkst(window_start, wkst)
            weeks_diff = max(0, (win_ws - base_ws).days // 7)
            skip_weeks = (weeks_diff // interval) * interval
            cur_ws = base_ws + timedelta(weeks=skip_weeks)
        else:
            cur_ws = base_ws

        while cur_ws <= effective_end:
            week_cands: list[date] = []
            for offset in range(7):
                d = cur_ws + timedelta(days=offset)
                if d.weekday() not in target_wds:
                    continue
                if bymonth_set and d.month not in bymonth_set:
                    continue
                week_cands.append(d)
            week_cands = _apply_bysetpos(week_cands, bysetpos)
            stop = False
            for d in week_cands:
                if not _accept_day(d):
                    stop = True
                    break
            if stop:
                break
            cur_ws += timedelta(weeks=interval)
        return results

    if freq == "MONTHLY":
        start_ym = start_date.year * 12 + (start_date.month - 1)
        end_ym = effective_end.year * 12 + (effective_end.month - 1)
        if not has_count and window_start > start_date:
            win_ym = window_start.year * 12 + (window_start.month - 1)
            skip_m = ((win_ym - start_ym) // interval) * interval
            cur_ym = start_ym + max(0, skip_m)
        else:
            cur_ym = start_ym

        bymonth_set = set(bymonth) if bymonth else None
        while cur_ym <= end_ym:
            y, m0 = divmod(cur_ym, 12)
            m = m0 + 1
            if not bymonth_set or m in bymonth_set:
                cands = _month_candidates(y, m, start_date.day, byday, bymonthday, bysetpos)
                stop = False
                for d in cands:
                    if not _accept_day(d):
                        stop = True
                        break
                if stop:
                    break
            cur_ym += interval
        return results

    if freq == "YEARLY":
        start_y = start_date.year
        end_y = effective_end.year + (1 if byweekno is not None else 0)
        if not has_count and window_start > start_date:
            ref_y = window_start.year - (1 if byweekno is not None else 0)
            skip_y = max(0, ((ref_y - start_y) // interval) * interval)
            cur_y = start_y + skip_y
        else:
            cur_y = start_y

        while cur_y <= end_y:
            cands = _year_candidates(
                cur_y,
                start_date,
                bymonth,
                bymonthday,
                byday,
                byyearday,
                byweekno,
                bysetpos,
            )
            stop = False
            for d in cands:
                if not _accept_day(d):
                    stop = True
                    break
            if stop:
                break
            cur_y += interval
        return results

    return results


def _build_exdate_sets(exdates: list[str] | None) -> tuple[set[str], set[str]]:
    ex_days: set[str] = set()
    ex_datetimes: set[str] = set()
    for raw in exdates or []:
        val = str(raw).strip()
        if not val:
            continue
        if len(val) == 10:
            ex_days.add(val)
        else:
            ex_datetimes.add(val[:16])
            ex_days.add(val[:10])
    return ex_days, ex_datetimes


def event_occurs_on_date_rfc5545(event: dict[str, Any], target_day: date) -> tuple[datetime, datetime] | None:
    """RFC-5545-konforme Pruefung, ob ein Termin (inkl. RRULE, UNTIL, COUNT, EXDATE, RDATE, mehrtaegig) am target_day liegt."""
    if str(event.get("status", "")).upper() == "CANCELLED":
        return None

    start = parse_dt(event["start"])
    end = parse_dt(event["end"])
    duration = max(timedelta(minutes=15), end - start)
    span_days = max(0, (end.date() - start.date()).days)

    rrule_raw = str(event.get("rrule") or "").strip()
    if not rrule_raw:
        simple_freq = str(event.get("recurrence") or "none").lower()
        rrule_raw = _SIMPLE_RRULE_MAP.get(simple_freq, "")

    ex_days, ex_datetimes = _build_exdate_sets(event.get("exdates"))
    rdates_raw = event.get("rdates") or []

    def _is_excluded(occ_start: datetime) -> bool:
        d_iso = occ_start.strftime("%Y-%m-%d")
        dt_iso = occ_start.strftime("%Y-%m-%dT%H:%M")
        return dt_iso in ex_datetimes or d_iso in ex_days

    if not rrule_raw and not rdates_raw:
        if start.date() <= target_day <= end.date():
            if _is_excluded(start):
                return None
            return start, end
        return None

    # Zeitfenster fuer moegliche Startdaten einer Instanz, die target_day ueberlappt (bei Mehrtagestiteln)
    window_start = target_day - timedelta(days=span_days)
    window_end = target_day

    candidate_starts: list[datetime] = []
    if rrule_raw:
        parsed = parse_rrule(rrule_raw)
        if parsed is not None:
            for d in _iter_rrule_dates(start, parsed, window_start, window_end):
                candidate_starts.append(datetime.combine(d, start.time()))
        elif start.date() <= target_day <= end.date():
            candidate_starts.append(start)
    elif window_start <= start.date() <= window_end:
        candidate_starts.append(start)

    for r_raw in rdates_raw:
        try:
            r_dt = parse_dt(str(r_raw))
            if len(str(r_raw).strip()) == 10:
                r_dt = datetime.combine(r_dt.date(), start.time())
            if window_start <= r_dt.date() <= window_end:
                candidate_starts.append(r_dt)
        except ValueError:
            continue

    for occ_start in sorted(set(candidate_starts)):
        if _is_excluded(occ_start):
            continue
        occ_end = occ_start + duration
        if occ_start.date() <= target_day <= occ_end.date():
            return occ_start, occ_end

    return None


def is_custom_rrule(rrule_str: str | None) -> bool:
    """Prueft, ob eine RRULE ueber die 5 einfachen UI-Presets hinausgeht (z. B. INTERVAL, COUNT, UNTIL, BYDAY)."""
    clean = str(rrule_str or "").strip()
    if not clean:
        return False
    if clean.upper().startswith("RRULE:"):
        clean = clean[6:].strip()
    parsed = parse_rrule(clean)
    if not parsed:
        return True
    if parsed.get("interval", 1) != 1:
        return True
    if parsed.get("count") is not None or parsed.get("until") is not None:
        return True
    for extra_k in ("bymonth", "bymonthday", "byyearday", "byweekno", "bysetpos"):
        if parsed.get(extra_k):
            return True
    freq = parsed.get("freq")
    byday = parsed.get("byday")
    if freq == "WEEKLY" and byday:
        if any(ord_v is not None for ord_v, _wd in byday):
            return True
        if {wd for _ord, wd in byday} != {0, 1, 2, 3, 4}:
            return True
    elif byday:
        return True
    return freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")


def format_task_recurrence_label(task: dict[str, Any]) -> str:
    """Liefert eine kompakte deutsche Beschreibung der Aufgaben-Wiederholung."""
    rrule_raw = str(task.get("rrule") or "").strip()
    simple = str(task.get("recurrence") or "none").strip().lower()
    if not rrule_raw and simple in ("", "none"):
        rdates = [str(x).strip() for x in (task.get("rdates") or []) if str(x).strip()]
        return "Zusatztermine" if rdates else ""

    if rrule_raw:
        parsed = parse_rrule(rrule_raw)
        if parsed:
            freq = parsed.get("freq", "")
            interval = int(parsed.get("interval", 1))
            byday = parsed.get("byday")
            if freq == "DAILY":
                base = "Täglich" if interval == 1 else f"Alle {interval} Tage"
            elif freq == "WEEKLY":
                if (
                    interval == 1
                    and byday
                    and all(o is None for o, _w in byday)
                    and {w for _o, w in byday} == {0, 1, 2, 3, 4}
                ):
                    base = "Werktags"
                else:
                    base = "Wöchentlich" if interval == 1 else f"Alle {interval} Wochen"
            elif freq == "MONTHLY":
                base = "Monatlich" if interval == 1 else f"Alle {interval} Monate"
            elif freq == "YEARLY":
                base = "Jährlich" if interval == 1 else f"Alle {interval} Jahre"
            else:
                base = "Wiederkehrend"
            if parsed.get("count") is not None:
                base += f" ({parsed['count']}×)"
            elif parsed.get("until") is not None:
                base += f" (bis {parsed['until'].strftime('%d.%m.%Y')})"
            return base
        return "Wiederkehrend"

    labels = {
        "daily": "Täglich",
        "weekdays": "Werktags",
        "weekly": "Wöchentlich",
        "monthly": "Monatlich",
        "yearly": "Jährlich",
    }
    return labels.get(simple, "")


def advance_recurring_task(
    task: dict[str, Any],
    today_date: date | None = None,
) -> tuple[bool, str | None]:
    """Schreibt eine wiederkehrende Aufgabe beim Abhaken auf das naechste Faelligkeits-/Startdatum fort.

    Gibt (True, next_iso_date) zurueck, wenn eine naechste Instanz existiert und die Aufgabe
    weiterlaeuft; sonst (False, None), sodass die Aufgabe regulaer als COMPLETED markiert wird.
    """
    rrule_raw = str(task.get("rrule") or "").strip()
    simple = str(task.get("recurrence") or "none").strip().lower()
    if not rrule_raw and simple in _SIMPLE_RRULE_MAP:
        rrule_raw = _SIMPLE_RRULE_MAP[simple]
    rdates_raw = [str(x).strip() for x in (task.get("rdates") or []) if str(x).strip()]
    if not rrule_raw and not rdates_raw:
        return False, None

    today = today_date or date.today()
    start_str = str(task.get("start_date") or "").strip()
    due_str = str(task.get("due_date") or "").strip()
    has_start = bool(start_str)
    due_delta: timedelta | None = None

    if has_start:
        start_time = str(task.get("start_time") or "").strip()
        try:
            anchor_dt = (
                parse_dt(f"{start_str[:10]}T{start_time[:5]}")
                if start_time and not task.get("start_all_day", True)
                else parse_dt(start_str[:10])
            )
        except ValueError:
            anchor_dt = datetime.combine(today, datetime.min.time())
        if due_str:
            try:
                due_delta = parse_dt(due_str[:10]).date() - anchor_dt.date()
            except ValueError:
                due_delta = None
    elif due_str:
        due_time = str(task.get("due_time") or "").strip()
        try:
            anchor_dt = (
                parse_dt(f"{due_str[:10]}T{due_time[:5]}")
                if due_time and not task.get("due_all_day", True)
                else parse_dt(due_str[:10])
            )
        except ValueError:
            anchor_dt = datetime.combine(today, datetime.min.time())
    else:
        anchor_dt = datetime.combine(today, datetime.min.time())

    anchor_day = anchor_dt.date()
    ex_days, ex_datetimes = _build_exdate_sets(task.get("exdates"))

    def _is_excluded(d: date) -> bool:
        d_iso = d.isoformat()
        dt_iso = datetime.combine(d, anchor_dt.time()).strftime("%Y-%m-%dT%H:%M")
        return d_iso in ex_days or dt_iso in ex_datetimes

    parsed_rule = parse_rrule(rrule_raw) if rrule_raw else None
    rrule_dates: list[date] = []
    if parsed_rule is not None:
        rule_count = parsed_rule.get("count")
        if rule_count is None or rule_count > 1:
            interval = max(1, int(parsed_rule.get("interval", 1)))
            horizon_years = max(5, min(25, interval * 4))
            win_start = anchor_day + timedelta(days=1)
            win_end = anchor_day + timedelta(days=366 * horizon_years)
            rrule_dates = _iter_rrule_dates(anchor_dt, parsed_rule, win_start, win_end)

    cand_days: set[date] = {d for d in rrule_dates if d > anchor_day and not _is_excluded(d)}
    for r_val in rdates_raw:
        try:
            r_day = parse_dt(r_val).date()
            if r_day > anchor_day and not _is_excluded(r_day):
                cand_days.add(r_day)
        except ValueError:
            continue

    if not cand_days:
        return False, None

    next_day = min(cand_days)
    next_iso = next_day.isoformat()

    if has_start:
        task["start_date"] = next_iso
        if due_delta is not None:
            task["due_date"] = (next_day + due_delta).isoformat()
    else:
        task["due_date"] = next_iso

    # COUNT in RRULE entsprechend der verbrauchten Wiederholungen dekrementieren
    if parsed_rule is not None and parsed_rule.get("count") is not None:
        old_count = int(parsed_rule["count"])
        skipped_before = sum(1 for d in rrule_dates if d < next_day)
        consumed = 1 + skipped_before
        new_count = max(1, old_count - consumed)
        base_rrule = rrule_raw[6:].strip() if rrule_raw.upper().startswith("RRULE:") else rrule_raw
        task["rrule"] = re.sub(r"(?i)\bCOUNT=\d+", f"COUNT={new_count}", base_rrule)

    # Vergangene EXDATEs und verbrauchte RDATEs bereinigen
    if task.get("exdates"):
        kept_ex = []
        for ex in task["exdates"]:
            try:
                if parse_dt(str(ex)).date() > anchor_day:
                    kept_ex.append(ex)
            except ValueError:
                kept_ex.append(ex)
        if kept_ex:
            task["exdates"] = kept_ex
        else:
            task.pop("exdates", None)

    if task.get("rdates"):
        kept_r = []
        for rd in task["rdates"]:
            try:
                if parse_dt(str(rd)).date() > next_day:
                    kept_r.append(rd)
            except ValueError:
                kept_r.append(rd)
        if kept_r:
            task["rdates"] = kept_r
        else:
            task.pop("rdates", None)

    task["completed"] = False
    task["status"] = "NEEDS-ACTION"
    task["percent_complete"] = 0
    task.pop("completed_at", None)
    task.pop("scheduled_event_id", None)

    return True, next_iso


# ----------------------------------------------------------------------
# RFC 5545 EXPORT (inkl. RRULE, EXDATE, RDATE, Round-Trip-Puffer, 75-Oktett-Faltung)
# ----------------------------------------------------------------------
_MANAGED_VEVENT_PROPS = frozenset(
    {
        "UID",
        "DTSTAMP",
        "SUMMARY",
        "LOCATION",
        "DESCRIPTION",
        "STATUS",
        "DTSTART",
        "DTEND",
        "DURATION",
        "RRULE",
        "RECURRENCE-ID",
        "EXDATE",
        "RDATE",
    }
)

_MANAGED_VTODO_PROPS = frozenset(
    {
        "UID",
        "DTSTAMP",
        "SUMMARY",
        "DESCRIPTION",
        "PRIORITY",
        "STATUS",
        "PERCENT-COMPLETE",
        "COMPLETED",
        "DTSTART",
        "DUE",
        "DURATION",
        "RRULE",
        "EXDATE",
        "RDATE",
    }
)

_SIMPLE_VALARM_PROPS = frozenset({"ACTION", "TRIGGER", "DESCRIPTION", "SUMMARY"})


def _sanitize_raw_ics_line(raw_line: str) -> str | None:
    """Bereinigt eine entfaltete RFC-5545-Zeile gegen CR/LF-Injektion und prueft Grundstruktur."""
    if not isinstance(raw_line, str):
        return None
    clean = raw_line.replace("\r", "").replace("\n", "").strip()
    if not clean:
        return None
    parsed = _split_content_line(clean)
    if not parsed or not parsed[0]:
        return None
    return clean


def _append_extra_ics_lines(
    lines: list[str],
    extra_lines: Any,
    managed_props: frozenset[str],
    *,
    skip_parent_related_to: bool = False,
) -> None:
    if not isinstance(extra_lines, list):
        return
    for raw in extra_lines:
        clean = _sanitize_raw_ics_line(raw)
        if not clean:
            continue
        parsed = _split_content_line(clean)
        if not parsed:
            continue
        prop_name, params, _pval = parsed
        if prop_name in ("BEGIN", "END") or prop_name in managed_props:
            continue
        if (
            skip_parent_related_to
            and prop_name == "RELATED-TO"
            and params.get("RELTYPE", "PARENT").upper() == "PARENT"
        ):
            continue
        lines.append(_fold_ics_line(clean))


def _append_extra_ics_blocks(lines: list[str], blocks: Any) -> None:
    if not isinstance(blocks, list):
        return
    for block in blocks:
        if not isinstance(block, list) or len(block) < 2:
            continue
        cleaned_block: list[str] = []
        for raw in block:
            clean = _sanitize_raw_ics_line(raw)
            if clean:
                cleaned_block.append(clean)
        if (
            len(cleaned_block) >= 2
            and cleaned_block[0].upper().startswith("BEGIN:")
            and cleaned_block[-1].upper().startswith("END:")
        ):
            for cl in cleaned_block:
                lines.append(_fold_ics_line(cl))


def _try_extract_simple_valarm_minutes(block: list[str]) -> int | None:
    """Prueft, ob ein VALARM verlustfrei auf reminder_minutes abbildbar ist."""
    if len(block) < 3:
        return None
    if block[0].upper() != "BEGIN:VALARM" or block[-1].upper() != "END:VALARM":
        return None

    action = ""
    trigger_minutes: int | None = None
    for raw in block[1:-1]:
        parsed = _split_content_line(raw)
        if not parsed:
            return None
        pname, params, pval = parsed
        if pname in ("BEGIN", "END") or pname not in _SIMPLE_VALARM_PROPS:
            return None
        if pname == "ACTION":
            action = pval.strip().upper()
            if action != "DISPLAY":
                return None
        elif pname == "TRIGGER":
            if trigger_minutes is not None:
                return None
            val_type = params.get("VALUE", "").upper()
            related = params.get("RELATED", "").upper()
            if val_type not in ("", "DURATION") or related not in ("", "START"):
                return None
            dur = parse_ics_duration(pval)
            if dur is None or dur.total_seconds() > 0:
                return None
            trigger_minutes = int(abs(dur.total_seconds()) // 60)

    if action not in ("", "DISPLAY"):
        return None
    return trigger_minutes


def _append_vevent_lines(lines: list[str], ev: dict[str, Any], stamp: str, use_utc: bool = False) -> None:
    start = parse_dt(ev["start"])
    end = parse_dt(ev["end"])
    uid = str(ev.get("remote_uid") or f"{ev['id']}@clockenstein-ng.local").strip()
    lines.append("BEGIN:VEVENT")
    lines.append(_fold_ics_line(f"UID:{uid}"))
    lines.append(f"DTSTAMP:{stamp}")

    if ev.get("recurrence_id"):
        rec_dt = parse_dt(str(ev["recurrence_id"]))
        if ev.get("all_day"):
            lines.append(f"RECURRENCE-ID;VALUE=DATE:{rec_dt.strftime('%Y%m%d')}")
        elif use_utc:
            lines.append(f"RECURRENCE-ID:{_format_local_to_utc_ics(rec_dt)}")
        else:
            lines.append(f"RECURRENCE-ID:{rec_dt.strftime('%Y%m%dT%H%M%S')}")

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

    lines.append(_fold_ics_line(f"SUMMARY:{_escape(str(ev.get('title', 'Termin')))}"))
    if ev.get("location"):
        lines.append(_fold_ics_line(f"LOCATION:{_escape(str(ev['location']))}"))
    if ev.get("description"):
        lines.append(_fold_ics_line(f"DESCRIPTION:{_escape(str(ev['description']))}"))
    status_val = str(ev.get("status") or "").strip().upper()
    if status_val:
        lines.append(f"STATUS:{status_val}")

    rrule_out = str(ev.get("rrule") or "").strip()
    if not rrule_out:
        rrule_out = _SIMPLE_RRULE_MAP.get(str(ev.get("recurrence", "none")), "")
    if rrule_out:
        clean_rrule = rrule_out[6:] if rrule_out.upper().startswith("RRULE:") else rrule_out
        lines.append(_fold_ics_line(f"RRULE:{clean_rrule}"))

    def _resolve_ex_or_r_dt(raw_val: str) -> datetime:
        parsed_val = parse_dt(raw_val)
        if len(raw_val) == 10 and not ev.get("all_day"):
            return datetime.combine(parsed_val.date(), start.time())
        return parsed_val

    exdates = [str(x).strip() for x in (ev.get("exdates") or []) if str(x).strip()]
    if exdates:
        if ev.get("all_day"):
            formatted = [parse_dt(x).strftime("%Y%m%d") for x in exdates]
            lines.append(_fold_ics_line(f"EXDATE;VALUE=DATE:{','.join(formatted)}"))
        else:
            formatted = [
                _format_local_to_utc_ics(_resolve_ex_or_r_dt(x))
                if use_utc
                else _resolve_ex_or_r_dt(x).strftime("%Y%m%dT%H%M%S")
                for x in exdates
            ]
            lines.append(_fold_ics_line(f"EXDATE:{','.join(formatted)}"))

    rdates = [str(x).strip() for x in (ev.get("rdates") or []) if str(x).strip()]
    if rdates:
        if ev.get("all_day"):
            formatted = [parse_dt(x).strftime("%Y%m%d") for x in rdates]
            lines.append(_fold_ics_line(f"RDATE;VALUE=DATE:{','.join(formatted)}"))
        else:
            formatted = [
                _format_local_to_utc_ics(_resolve_ex_or_r_dt(x))
                if use_utc
                else _resolve_ex_or_r_dt(x).strftime("%Y%m%dT%H%M%S")
                for x in rdates
            ]
            lines.append(_fold_ics_line(f"RDATE:{','.join(formatted)}"))

    _append_extra_ics_lines(lines, ev.get("extra_ics_lines"), _MANAGED_VEVENT_PROPS)

    reminder_minutes = ev.get("reminder_minutes")
    if isinstance(reminder_minutes, int) and not isinstance(reminder_minutes, bool) and reminder_minutes >= 0:
        lines.append("BEGIN:VALARM")
        lines.append("ACTION:DISPLAY")
        lines.append(_fold_ics_line(f"DESCRIPTION:{_escape(str(ev.get('title', 'Erinnerung')))}"))
        lines.append(f"TRIGGER:-PT{reminder_minutes}M")
        lines.append("END:VALARM")

    _append_extra_ics_blocks(lines, ev.get("extra_ics_subcomponents"))
    lines.append("END:VEVENT")


_TASK_PRIORITY_TO_ICS = {"high": 1, "medium": 5, "low": 9}


def _ics_priority_to_task(raw: str) -> str:
    try:
        val = int(raw.strip())
    except ValueError:
        return "medium"
    if 1 <= val <= 4:
        return "high"
    if val == 5 or val == 0:
        return "medium"
    if 6 <= val <= 9:
        return "low"
    return "medium"


def _append_vtodo_lines(
    lines: list[str],
    task: dict[str, Any],
    stamp: str,
    use_utc: bool = False,
) -> None:
    uid = str(task.get("remote_uid") or f"{task['id']}@clockenstein-ng.local").strip()
    lines.append("BEGIN:VTODO")
    lines.append(_fold_ics_line(f"UID:{uid}"))
    lines.append(f"DTSTAMP:{stamp}")
    lines.append(_fold_ics_line(f"SUMMARY:{_escape(str(task.get('title', 'Aufgabe')))}"))

    notes = str(task.get("notes") or "").strip()
    if notes:
        lines.append(_fold_ics_line(f"DESCRIPTION:{_escape(notes)}"))

    prio_num = _TASK_PRIORITY_TO_ICS.get(str(task.get("priority") or "medium").lower(), 5)
    lines.append(f"PRIORITY:{prio_num}")

    completed = bool(task.get("completed", False))
    raw_status = str(task.get("status") or "").strip().upper()
    if completed or raw_status == "COMPLETED":
        lines.append("STATUS:COMPLETED")
        lines.append("PERCENT-COMPLETE:100")
        comp_raw = str(task.get("completed_at") or "").strip()
        if comp_raw and re.fullmatch(r"\d{8}T\d{6}Z", comp_raw):
            lines.append(f"COMPLETED:{comp_raw}")
        else:
            lines.append(f"COMPLETED:{stamp}")
    elif raw_status == "IN-PROCESS":
        lines.append("STATUS:IN-PROCESS")
        pct = task.get("percent_complete")
        pct_val = int(pct) if isinstance(pct, int) and 1 <= pct <= 99 else 50
        lines.append(f"PERCENT-COMPLETE:{pct_val}")
    else:
        lines.append("STATUS:NEEDS-ACTION")
        lines.append("PERCENT-COMPLETE:0")

    start_raw = str(task.get("start_date") or "").strip()
    if start_raw:
        start_time = str(task.get("start_time") or "").strip()
        try:
            if start_time and not task.get("start_all_day", True):
                start_dt = parse_dt(f"{start_raw[:10]}T{start_time[:5]}")
                if use_utc:
                    lines.append(f"DTSTART:{_format_local_to_utc_ics(start_dt)}")
                else:
                    lines.append(f"DTSTART:{start_dt.strftime('%Y%m%dT%H%M%S')}")
            else:
                start_dt = parse_dt(start_raw[:10])
                lines.append(f"DTSTART;VALUE=DATE:{start_dt.strftime('%Y%m%d')}")
        except Exception:
            pass

    due_raw = str(task.get("due_date") or "").strip()
    if due_raw:
        due_time = str(task.get("due_time") or "").strip()
        try:
            if due_time and not task.get("due_all_day", True):
                due_dt = parse_dt(f"{due_raw[:10]}T{due_time[:5]}")
                if use_utc:
                    lines.append(f"DUE:{_format_local_to_utc_ics(due_dt)}")
                else:
                    lines.append(f"DUE:{due_dt.strftime('%Y%m%dT%H%M%S')}")
            else:
                due_dt = parse_dt(due_raw[:10])
                lines.append(f"DUE;VALUE=DATE:{due_dt.strftime('%Y%m%d')}")
        except Exception:
            pass

    parent_uid = str(task.get("parent_uid") or "").strip()
    if parent_uid:
        lines.append(_fold_ics_line(f"RELATED-TO;RELTYPE=PARENT:{parent_uid}"))

    dur_mins = task.get("duration_minutes")
    if isinstance(dur_mins, int) and dur_mins > 0 and task.get("has_explicit_duration"):
        lines.append(f"DURATION:PT{dur_mins}M")

    rrule_out = str(task.get("rrule") or "").strip()
    if not rrule_out:
        rrule_out = _SIMPLE_RRULE_MAP.get(str(task.get("recurrence") or "none").lower(), "")
    if rrule_out:
        clean_rrule = rrule_out[6:].strip() if rrule_out.upper().startswith("RRULE:") else rrule_out
        if clean_rrule:
            lines.append(_fold_ics_line(f"RRULE:{clean_rrule}"))

    # Anker-Uhrzeit fuer EXDATE/RDATE bestimmen (falls DTSTART/DUE eine Uhrzeit besitzt)
    anchor_all_day = True
    anchor_time = datetime.min.time()
    if start_raw and task.get("start_time") and not task.get("start_all_day", True):
        anchor_all_day = False
        try:
            anchor_time = parse_dt(f"{start_raw[:10]}T{str(task['start_time'])[:5]}").time()
        except ValueError:
            anchor_all_day = True
    elif not start_raw and due_raw and task.get("due_time") and not task.get("due_all_day", True):
        anchor_all_day = False
        try:
            anchor_time = parse_dt(f"{due_raw[:10]}T{str(task['due_time'])[:5]}").time()
        except ValueError:
            anchor_all_day = True

    def _format_task_date_list(prop_name: str, raw_list: Any) -> None:
        items = [str(x).strip() for x in (raw_list or []) if str(x).strip()]
        if not items:
            return
        date_only: list[str] = []
        date_times: list[str] = []
        for raw_val in items:
            try:
                parsed_val = parse_dt(raw_val)
            except ValueError:
                continue
            if len(raw_val) == 10 and anchor_all_day:
                date_only.append(parsed_val.strftime("%Y%m%d"))
            else:
                dt_val = (
                    datetime.combine(parsed_val.date(), anchor_time)
                    if len(raw_val) == 10
                    else parsed_val
                )
                date_times.append(
                    _format_local_to_utc_ics(dt_val)
                    if use_utc
                    else dt_val.strftime("%Y%m%dT%H%M%S")
                )
        if date_only:
            lines.append(_fold_ics_line(f"{prop_name};VALUE=DATE:{','.join(date_only)}"))
        if date_times:
            lines.append(_fold_ics_line(f"{prop_name}:{','.join(date_times)}"))

    _format_task_date_list("EXDATE", task.get("exdates"))
    _format_task_date_list("RDATE", task.get("rdates"))

    _append_extra_ics_lines(
        lines,
        task.get("extra_ics_lines"),
        _MANAGED_VTODO_PROPS,
        skip_parent_related_to=True,
    )
    _append_extra_ics_blocks(lines, task.get("extra_ics_subcomponents"))
    lines.append("END:VTODO")


def export_ics(
    events: list[dict[str, Any]],
    cal_name: str = "clockenstein-ng",
    tasks: list[dict[str, Any]] | None = None,
) -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//clockenstein-ng//XApp GTK3 Calendar//DE",
        "CALSCALE:GREGORIAN",
        _fold_ics_line(f"X-WR-CALNAME:{_escape(cal_name)}"),
    ]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    for ev in events:
        if str(ev.get("status", "")).upper() == "CANCELLED":
            continue
        _append_vevent_lines(lines, ev, stamp, use_utc=False)
        _append_extra_ics_blocks(lines, ev.get("extra_ics_siblings"))

    for task in tasks or []:
        if str(task.get("status", "")).upper() == "CANCELLED":
            continue
        _append_vtodo_lines(lines, task, stamp, use_utc=False)

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def export_single_event_ics(
    ev: dict[str, Any], related_events: list[dict[str, Any]] | None = None
) -> str:
    """Exportiert einen Termin (inkl. zugehoeriger RECURRENCE-ID-Geschwister) RFC-5545-konform fuer CalDAV PUT."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//clockenstein-ng//XApp GTK3 Calendar//DE",
        "CALSCALE:GREGORIAN",
    ]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    bundle: list[dict[str, Any]] = [ev]
    seen_ids = {ev.get("id")}
    for rel in related_events or []:
        if rel.get("id") in seen_ids:
            continue
        seen_ids.add(rel.get("id"))
        bundle.append(rel)

    # Master-VEVENT (ohne recurrence_id) stets vor RECURRENCE-ID-Ausnahmen ausgeben
    bundle.sort(key=lambda item: (1 if item.get("recurrence_id") else 0, str(item.get("recurrence_id") or "")))

    emitted_siblings: set[tuple[str, ...]] = set()
    for item in bundle:
        _append_vevent_lines(lines, item, stamp, use_utc=True)
        for sib in item.get("extra_ics_siblings") or []:
            if isinstance(sib, list):
                key = tuple(str(x) for x in sib)
                if key not in emitted_siblings:
                    emitted_siblings.add(key)
                    _append_extra_ics_blocks(lines, [sib])

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def export_single_task_ics(task: dict[str, Any]) -> str:
    """Exportiert eine einzelne Aufgabe als RFC-5545-VTODO fuer CalDAV PUT (Nextcloud Tasks)."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//clockenstein-ng//XApp GTK3 Calendar//DE",
        "CALSCALE:GREGORIAN",
    ]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    _append_vtodo_lines(lines, task, stamp, use_utc=True)
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ----------------------------------------------------------------------
# RFC 5545 IMPORT (VTIMEZONE, VEVENT, VTODO, VALARM, EXDATE, RDATE, RECURRENCE-ID, Round-Trip)
# ----------------------------------------------------------------------
def import_ics_components(
    ics_text: str, target_calendar_id: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parst RFC-5545-iCalendar-Daten in (events, tasks) inkl. verlustfreiem Round-Trip-Puffer."""
    unfolded = re.sub(r"\r?\n[ \t]", "", ics_text)
    raw_lines = unfolded.splitlines()

    # Pass 1: VTIMEZONE-Definitionen einsammeln (Fallback fuer unbekannte TZIDs)
    vtimezones: dict[str, timezone] = {}
    comp_stack: list[str] = []
    cur_tzid: str | None = None
    for raw_line in raw_lines:
        line = raw_line.strip()
        if not line:
            continue
        upper = line.upper()
        if upper.startswith("BEGIN:"):
            comp = upper[6:].strip()
            comp_stack.append(comp)
            if comp == "VTIMEZONE":
                cur_tzid = None
            continue
        if upper.startswith("END:"):
            if comp_stack:
                ended = comp_stack.pop()
                if ended == "VTIMEZONE":
                    cur_tzid = None
            continue
        if "VTIMEZONE" in comp_stack:
            parsed_line = _split_content_line(line)
            if not parsed_line:
                continue
            pname, _params, pval = parsed_line
            if pname == "TZID":
                cur_tzid = pval.strip().strip('"')
            elif pname == "TZOFFSETTO" and cur_tzid and cur_tzid not in vtimezones:
                tz_obj = _parse_tzoffset(pval)
                if tz_obj is not None:
                    vtimezones[cur_tzid] = tz_obj

    # Pass 2: Alle VEVENTs und VTODOs parsen inkl. unbekannter Properties & Subkomponenten
    comp_stack = []
    raw_events: list[dict[str, Any]] = []
    raw_tasks: list[dict[str, Any]] = []
    current_event: dict[str, Any] = {}
    current_task: dict[str, Any] = {}
    subcomp_buffer: list[str] | None = None
    subcomp_parent_comp: str = ""
    subcomp_parent_depth: int = 0

    for raw_line in raw_lines:
        line = raw_line.strip()
        if not line:
            continue
        upper = line.upper()
        if upper.startswith("BEGIN:"):
            comp = upper[6:].strip()
            if subcomp_buffer is not None:
                comp_stack.append(comp)
                subcomp_buffer.append(line)
                if subcomp_parent_comp == "VEVENT" and current_event:
                    current_event["raw_block_lines"].append(line)
                continue

            parent_comp = comp_stack[-1] if comp_stack else ""
            comp_stack.append(comp)
            if parent_comp in ("VEVENT", "VTODO"):
                subcomp_buffer = [line]
                subcomp_parent_comp = parent_comp
                subcomp_parent_depth = len(comp_stack) - 1
                if parent_comp == "VEVENT" and current_event:
                    current_event["raw_block_lines"].append(line)
                continue

            if comp == "VEVENT":
                current_event = {
                    "recurrence": "none",
                    "rrule": "",
                    "all_day": False,
                    "reminder_minutes": None,
                    "has_mapped_alarm": False,
                    "exdates": [],
                    "rdates": [],
                    "status": "",
                    "extra_ics_lines": [],
                    "extra_ics_subcomponents": [],
                    "raw_block_lines": [line],
                }
            elif comp == "VTODO":
                current_task = {
                    "title": "",
                    "notes": "",
                    "priority": "medium",
                    "duration_minutes": 30,
                    "has_explicit_duration": False,
                    "start_date": "",
                    "start_all_day": True,
                    "due_date": "",
                    "due_all_day": True,
                    "completed": False,
                    "status": "",
                    "percent_complete": None,
                    "parent_uid": "",
                    "recurrence": "none",
                    "rrule": "",
                    "exdates": [],
                    "rdates": [],
                    "extra_ics_lines": [],
                    "extra_ics_subcomponents": [],
                }
            continue

        if upper.startswith("END:"):
            ended = comp_stack.pop() if comp_stack else ""
            if subcomp_buffer is not None:
                subcomp_buffer.append(line)
                if subcomp_parent_comp == "VEVENT" and current_event:
                    current_event["raw_block_lines"].append(line)
                if len(comp_stack) == subcomp_parent_depth:
                    finished_block = subcomp_buffer
                    parent_kind = subcomp_parent_comp
                    subcomp_buffer = None
                    subcomp_parent_comp = ""
                    subcomp_parent_depth = 0
                    if parent_kind == "VTODO" and current_task:
                        current_task["extra_ics_subcomponents"].append(finished_block)
                    elif parent_kind == "VEVENT" and current_event:
                        mapped_mins = (
                            _try_extract_simple_valarm_minutes(finished_block)
                            if not current_event.get("has_mapped_alarm")
                            else None
                        )
                        if mapped_mins is not None:
                            current_event["reminder_minutes"] = mapped_mins
                            current_event["has_mapped_alarm"] = True
                        else:
                            current_event["extra_ics_subcomponents"].append(finished_block)
                continue

            if ended == "VEVENT":
                if current_event:
                    current_event["raw_block_lines"].append(line)
                if "start" in current_event or (
                    current_event.get("status") == "CANCELLED" and current_event.get("recurrence_id")
                ):
                    if "start" in current_event and "end" not in current_event:
                        s_dt = parse_dt(current_event["start"])
                        dur = current_event.get("duration")
                        if isinstance(dur, timedelta) and dur > timedelta(0):
                            e_dt = s_dt + dur
                            if current_event["all_day"]:
                                e_dt = e_dt - timedelta(minutes=1)
                        else:
                            e_dt = s_dt + (
                                timedelta(hours=23, minutes=59)
                                if current_event["all_day"]
                                else timedelta(hours=1)
                            )
                        current_event["end"] = e_dt.strftime("%Y-%m-%dT%H:%M")
                    raw_events.append(current_event)
                current_event = {}
            elif ended == "VTODO":
                if current_task.get("title") or current_task.get("remote_uid"):
                    raw_tasks.append(current_task)
                current_task = {}
            continue

        if subcomp_buffer is not None:
            subcomp_buffer.append(line)
            if subcomp_parent_comp == "VEVENT" and current_event:
                current_event["raw_block_lines"].append(line)
            continue

        if not comp_stack:
            continue

        active_comp = comp_stack[-1]
        if active_comp not in ("VEVENT", "VTODO"):
            continue

        if active_comp == "VEVENT" and current_event:
            current_event["raw_block_lines"].append(line)

        parsed_line = _split_content_line(line)
        if not parsed_line:
            continue
        base_key, params, val = parsed_line
        tzid = params.get("TZID")
        val_type = params.get("VALUE", "").upper()

        if active_comp == "VEVENT":
            if base_key == "UID":
                current_event["remote_uid"] = val.strip()
            elif base_key == "SUMMARY":
                current_event["title"] = _unescape(val)
            elif base_key == "LOCATION":
                current_event["location"] = _unescape(val)
            elif base_key == "DESCRIPTION":
                current_event["description"] = _unescape(val)
            elif base_key == "STATUS":
                current_event["status"] = val.strip().upper()
            elif base_key == "DTSTART":
                parsed = _parse_ics_dt(val, tzid, vtimezones)
                if parsed:
                    dt, is_all_day = parsed
                    current_event["start"] = dt.strftime("%Y-%m-%dT%H:%M")
                    current_event["all_day"] = is_all_day or (val_type == "DATE")
            elif base_key == "DTEND":
                parsed = _parse_ics_dt(val, tzid, vtimezones)
                if parsed:
                    dt, is_all_day = parsed
                    if current_event.get("all_day") or is_all_day or val_type == "DATE":
                        dt = dt - timedelta(minutes=1)
                    current_event["end"] = dt.strftime("%Y-%m-%dT%H:%M")
            elif base_key == "DURATION":
                dur = parse_ics_duration(val)
                if dur is not None:
                    current_event["duration"] = dur
            elif base_key == "RRULE":
                clean_rule = val.strip()
                parsed_rule = parse_rrule(clean_rule)
                if parsed_rule is not None:
                    current_event["rrule"] = clean_rule
                    current_event["recurrence"] = _rrule_to_simple_frequency(parsed_rule)
            elif base_key == "RECURRENCE-ID":
                parsed = _parse_ics_dt(val, tzid, vtimezones)
                if parsed:
                    dt, is_all_day = parsed
                    current_event["recurrence_id"] = (
                        dt.strftime("%Y-%m-%d")
                        if (is_all_day or val_type == "DATE")
                        else dt.strftime("%Y-%m-%dT%H:%M")
                    )
            elif base_key == "EXDATE":
                for item in val.split(","):
                    parsed = _parse_ics_dt(item, tzid, vtimezones)
                    if parsed:
                        dt, is_all_day = parsed
                        formatted = (
                            dt.strftime("%Y-%m-%d")
                            if (is_all_day or val_type == "DATE")
                            else dt.strftime("%Y-%m-%dT%H:%M")
                        )
                        if formatted not in current_event["exdates"]:
                            current_event["exdates"].append(formatted)
            elif base_key == "RDATE":
                for item in val.split(","):
                    parsed = _parse_ics_dt(item, tzid, vtimezones)
                    if parsed:
                        dt, is_all_day = parsed
                        formatted = (
                            dt.strftime("%Y-%m-%d")
                            if (is_all_day or val_type == "DATE")
                            else dt.strftime("%Y-%m-%dT%H:%M")
                        )
                        if formatted not in current_event["rdates"]:
                            current_event["rdates"].append(formatted)
            elif base_key not in _MANAGED_VEVENT_PROPS:
                clean = _sanitize_raw_ics_line(line)
                if clean:
                    current_event["extra_ics_lines"].append(clean)
        else:
            # VTODO (RFC 5545 Abschnitt 3.6.2)
            if base_key == "UID":
                current_task["remote_uid"] = val.strip()
            elif base_key == "SUMMARY":
                current_task["title"] = _unescape(val)
            elif base_key == "DESCRIPTION":
                current_task["notes"] = _unescape(val)
            elif base_key == "PRIORITY":
                current_task["priority"] = _ics_priority_to_task(val)
            elif base_key == "STATUS":
                st = val.strip().upper()
                current_task["status"] = st
                if st == "COMPLETED":
                    current_task["completed"] = True
            elif base_key == "PERCENT-COMPLETE":
                try:
                    pct_val = max(0, min(100, int(val.strip())))
                    current_task["percent_complete"] = pct_val
                    if pct_val >= 100:
                        current_task["completed"] = True
                except ValueError:
                    pass
            elif base_key == "COMPLETED":
                comp_clean = val.strip()
                if comp_clean:
                    current_task["completed"] = True
                    current_task["completed_at"] = comp_clean
            elif base_key == "DTSTART":
                parsed = _parse_ics_dt(val, tzid, vtimezones)
                if parsed:
                    dt, is_all_day = parsed
                    current_task["start_date"] = dt.strftime("%Y-%m-%d")
                    start_is_all_day = is_all_day or (val_type == "DATE")
                    current_task["start_all_day"] = start_is_all_day
                    if not start_is_all_day:
                        current_task["start_time"] = dt.strftime("%H:%M")
            elif base_key == "DUE":
                parsed = _parse_ics_dt(val, tzid, vtimezones)
                if parsed:
                    dt, is_all_day = parsed
                    current_task["due_date"] = dt.strftime("%Y-%m-%d")
                    due_is_all_day = is_all_day or (val_type == "DATE")
                    current_task["due_all_day"] = due_is_all_day
                    if not due_is_all_day:
                        current_task["due_time"] = dt.strftime("%H:%M")
            elif base_key == "RELATED-TO":
                reltype = params.get("RELTYPE", "PARENT").upper()
                rel_val = val.strip()
                if reltype == "PARENT" and rel_val and not current_task.get("parent_uid"):
                    current_task["parent_uid"] = rel_val
                else:
                    clean = _sanitize_raw_ics_line(line)
                    if clean:
                        current_task["extra_ics_lines"].append(clean)
            elif base_key == "DURATION":
                dur = parse_ics_duration(val)
                if dur is not None and dur.total_seconds() > 0:
                    mins = max(5, int(round(dur.total_seconds() / 60)))
                    current_task["duration_minutes"] = mins
                    current_task["has_explicit_duration"] = True
            elif base_key == "RRULE":
                rrule_clean = val.strip()
                if rrule_clean:
                    current_task["rrule"] = rrule_clean
                    current_task["recurrence"] = _rrule_to_simple_frequency(parse_rrule(rrule_clean))
            elif base_key == "EXDATE":
                for item in val.split(","):
                    parsed = _parse_ics_dt(item, tzid, vtimezones)
                    if parsed:
                        dt, is_all_day = parsed
                        formatted = (
                            dt.strftime("%Y-%m-%d")
                            if (is_all_day or val_type == "DATE")
                            else dt.strftime("%Y-%m-%dT%H:%M")
                        )
                        if formatted not in current_task["exdates"]:
                            current_task["exdates"].append(formatted)
            elif base_key == "RDATE":
                for item in val.split(","):
                    parsed = _parse_ics_dt(item, tzid, vtimezones)
                    if parsed:
                        dt, is_all_day = parsed
                        formatted = (
                            dt.strftime("%Y-%m-%d")
                            if (is_all_day or val_type == "DATE")
                            else dt.strftime("%Y-%m-%dT%H:%M")
                        )
                        if formatted not in current_task["rdates"]:
                            current_task["rdates"].append(formatted)
            elif base_key not in _MANAGED_VTODO_PROPS:
                clean = _sanitize_raw_ics_line(line)
                if clean:
                    current_task["extra_ics_lines"].append(clean)

    # Pass 3: RECURRENCE-ID-Overrides mit Master-Serien zusammenfuehren & STATUS:CANCELLED-Geschwister sichern
    overrides_by_uid: dict[str, list[str]] = {}
    cancelled_siblings_by_uid: dict[str, list[list[str]]] = {}
    for item in raw_events:
        uid = item.get("remote_uid")
        rec_id = item.get("recurrence_id")
        if uid and rec_id:
            overrides_by_uid.setdefault(uid, []).append(rec_id)
            if item.get("status") == "CANCELLED" and item.get("raw_block_lines"):
                cancelled_siblings_by_uid.setdefault(uid, []).append(list(item["raw_block_lines"]))

    imported_events: list[dict[str, Any]] = []
    for item in raw_events:
        if item.get("status") == "CANCELLED" or "start" not in item:
            continue

        exdates = list(item.get("exdates") or [])
        uid = item.get("remote_uid")
        is_master = bool(uid and not item.get("recurrence_id"))
        if is_master and uid in overrides_by_uid:
            for rec_id in overrides_by_uid[uid]:
                if rec_id not in exdates:
                    exdates.append(rec_id)

        event_record: dict[str, Any] = {
            "id": f"ics_{uuid.uuid4().hex[:8]}",
            "calendar_id": target_calendar_id,
            "title": item.get("title", "Importierter Termin"),
            "location": item.get("location", ""),
            "description": item.get("description", ""),
            "start": item["start"],
            "end": item["end"],
            "all_day": bool(item.get("all_day", False)),
            "reminder_minutes": item.get("reminder_minutes"),
            "recurrence": item.get("recurrence", "none"),
        }
        if item.get("status"):
            event_record["status"] = item["status"]
        if item.get("rrule"):
            event_record["rrule"] = item["rrule"]
        if exdates:
            event_record["exdates"] = exdates
        if item.get("rdates"):
            event_record["rdates"] = list(item["rdates"])
        if uid:
            event_record["remote_uid"] = uid
        if item.get("recurrence_id"):
            event_record["recurrence_id"] = item["recurrence_id"]
        if item.get("extra_ics_lines"):
            event_record["extra_ics_lines"] = list(item["extra_ics_lines"])
        if item.get("extra_ics_subcomponents"):
            event_record["extra_ics_subcomponents"] = [
                list(blk) for blk in item["extra_ics_subcomponents"]
            ]
        if is_master and uid in cancelled_siblings_by_uid:
            event_record["extra_ics_siblings"] = [
                list(blk) for blk in cancelled_siblings_by_uid[uid]
            ]
        imported_events.append(event_record)

    imported_tasks: list[dict[str, Any]] = []
    for t_item in raw_tasks:
        if t_item.get("status") == "CANCELLED":
            continue
        is_completed = bool(t_item.get("completed", False))
        raw_st = str(t_item.get("status") or "").upper()
        pct = t_item.get("percent_complete")
        if is_completed or raw_st == "COMPLETED":
            norm_status = "COMPLETED"
            is_completed = True
        elif raw_st == "IN-PROCESS" or (isinstance(pct, int) and 1 <= pct < 100 and not raw_st):
            norm_status = "IN-PROCESS"
        else:
            norm_status = "NEEDS-ACTION"

        task_record: dict[str, Any] = {
            "id": f"task_{uuid.uuid4().hex[:8]}",
            "title": t_item.get("title") or "Importierte Aufgabe",
            "notes": t_item.get("notes", ""),
            "priority": t_item.get("priority", "medium"),
            "duration_minutes": int(t_item.get("duration_minutes", 30)),
            "due_date": t_item.get("due_date", ""),
            "calendar_id": target_calendar_id,
            "completed": is_completed,
            "status": norm_status,
        }
        if t_item.get("start_date"):
            task_record["start_date"] = t_item["start_date"]
        if t_item.get("start_time"):
            task_record["start_time"] = t_item["start_time"]
            task_record["start_all_day"] = False
        if t_item.get("remote_uid"):
            task_record["remote_uid"] = t_item["remote_uid"]
        if t_item.get("parent_uid"):
            task_record["parent_uid"] = t_item["parent_uid"]
        if isinstance(pct, int):
            task_record["percent_complete"] = pct
        if t_item.get("completed_at"):
            task_record["completed_at"] = t_item["completed_at"]
        if t_item.get("due_time"):
            task_record["due_time"] = t_item["due_time"]
            task_record["due_all_day"] = False
        if t_item.get("has_explicit_duration"):
            task_record["has_explicit_duration"] = True
        if t_item.get("recurrence") and t_item["recurrence"] != "none":
            task_record["recurrence"] = t_item["recurrence"]
        if t_item.get("rrule"):
            task_record["rrule"] = t_item["rrule"]
        if t_item.get("exdates"):
            task_record["exdates"] = list(t_item["exdates"])
        if t_item.get("rdates"):
            task_record["rdates"] = list(t_item["rdates"])
        if t_item.get("extra_ics_lines"):
            task_record["extra_ics_lines"] = list(t_item["extra_ics_lines"])
        if t_item.get("extra_ics_subcomponents"):
            task_record["extra_ics_subcomponents"] = [
                list(blk) for blk in t_item["extra_ics_subcomponents"]
            ]
        imported_tasks.append(task_record)

    return imported_events, imported_tasks


def import_ics(ics_text: str, target_calendar_id: str) -> list[dict[str, Any]]:
    events, _tasks = import_ics_components(ics_text, target_calendar_id)
    return events


def import_ics_tasks(ics_text: str, target_calendar_id: str) -> list[dict[str, Any]]:
    _events, tasks = import_ics_components(ics_text, target_calendar_id)
    return tasks
