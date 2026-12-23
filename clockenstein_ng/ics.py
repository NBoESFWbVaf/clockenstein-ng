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


# ----------------------------------------------------------------------
# RFC 5545 EXPORT (inkl. RRULE, EXDATE, RDATE, 75-Oktett-Faltung)
# ----------------------------------------------------------------------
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

    reminder_minutes = ev.get("reminder_minutes")
    if isinstance(reminder_minutes, int) and reminder_minutes >= 0:
        lines.append("BEGIN:VALARM")
        lines.append("ACTION:DISPLAY")
        lines.append(_fold_ics_line(f"DESCRIPTION:{_escape(str(ev.get('title', 'Erinnerung')))}"))
        lines.append(f"TRIGGER:-PT{reminder_minutes}M")
        lines.append("END:VALARM")
    lines.append("END:VEVENT")


def export_ics(events: list[dict[str, Any]], cal_name: str = "clockenstein-ng") -> str:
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


# ----------------------------------------------------------------------
# RFC 5545 IMPORT (VTIMEZONE, VEVENT, VALARM, EXDATE, RDATE, RECURRENCE-ID, CANCELLED)
# ----------------------------------------------------------------------
def import_ics(ics_text: str, target_calendar_id: str) -> list[dict[str, Any]]:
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

    # Pass 2: Alle VEVENTs parsen (VTODO/VJOURNAL/VFREEBUSY/VTIMEZONE werden ignoriert)
    comp_stack = []
    raw_events: list[dict[str, Any]] = []
    current: dict[str, Any] = {}

    for raw_line in raw_lines:
        line = raw_line.strip()
        if not line:
            continue
        upper = line.upper()
        if upper.startswith("BEGIN:"):
            comp = upper[6:].strip()
            comp_stack.append(comp)
            if comp == "VEVENT":
                current = {
                    "recurrence": "none",
                    "rrule": "",
                    "all_day": False,
                    "reminder_minutes": 15,
                    "exdates": [],
                    "rdates": [],
                    "status": "",
                }
            continue
        if upper.startswith("END:"):
            ended = comp_stack.pop() if comp_stack else ""
            if ended == "VEVENT":
                if "start" in current:
                    if "end" not in current:
                        s_dt = parse_dt(current["start"])
                        dur = current.get("duration")
                        if isinstance(dur, timedelta) and dur > timedelta(0):
                            e_dt = s_dt + dur
                            if current["all_day"]:
                                e_dt = e_dt - timedelta(minutes=1)
                        else:
                            e_dt = s_dt + (
                                timedelta(hours=23, minutes=59) if current["all_day"] else timedelta(hours=1)
                            )
                        current["end"] = e_dt.strftime("%Y-%m-%dT%H:%M")
                    raw_events.append(current)
                current = {}
            continue

        if not comp_stack:
            continue

        # VALARM-Trigger innerhalb eines VEVENT verarbeiten
        if len(comp_stack) >= 2 and comp_stack[-1] == "VALARM" and comp_stack[-2] == "VEVENT":
            parsed_line = _split_content_line(line)
            if parsed_line and parsed_line[0] == "TRIGGER":
                dur = parse_ics_duration(parsed_line[2])
                if dur is not None and dur.total_seconds() <= 0:
                    current["reminder_minutes"] = int(abs(dur.total_seconds()) // 60)
            continue

        if comp_stack[-1] != "VEVENT":
            continue

        parsed_line = _split_content_line(line)
        if not parsed_line:
            continue
        base_key, params, val = parsed_line
        tzid = params.get("TZID")
        val_type = params.get("VALUE", "").upper()

        if base_key == "UID":
            current["remote_uid"] = val.strip()
        elif base_key == "SUMMARY":
            current["title"] = _unescape(val)
        elif base_key == "LOCATION":
            current["location"] = _unescape(val)
        elif base_key == "DESCRIPTION":
            current["description"] = _unescape(val)
        elif base_key == "STATUS":
            current["status"] = val.strip().upper()
        elif base_key == "DTSTART":
            parsed = _parse_ics_dt(val, tzid, vtimezones)
            if parsed:
                dt, is_all_day = parsed
                current["start"] = dt.strftime("%Y-%m-%dT%H:%M")
                current["all_day"] = is_all_day or (val_type == "DATE")
        elif base_key == "DTEND":
            parsed = _parse_ics_dt(val, tzid, vtimezones)
            if parsed:
                dt, is_all_day = parsed
                if current.get("all_day") or is_all_day or val_type == "DATE":
                    dt = dt - timedelta(minutes=1)
                current["end"] = dt.strftime("%Y-%m-%dT%H:%M")
        elif base_key == "DURATION":
            dur = parse_ics_duration(val)
            if dur is not None:
                current["duration"] = dur
        elif base_key == "RRULE":
            clean_rule = val.strip()
            parsed_rule = parse_rrule(clean_rule)
            if parsed_rule is not None:
                current["rrule"] = clean_rule
                current["recurrence"] = _rrule_to_simple_frequency(parsed_rule)
        elif base_key == "RECURRENCE-ID":
            parsed = _parse_ics_dt(val, tzid, vtimezones)
            if parsed:
                dt, is_all_day = parsed
                current["recurrence_id"] = (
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
                    if formatted not in current["exdates"]:
                        current["exdates"].append(formatted)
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
                    if formatted not in current["rdates"]:
                        current["rdates"].append(formatted)

    # Pass 3: RECURRENCE-ID-Overrides mit Master-Serien zusammenfuehren & STATUS:CANCELLED herausfiltern
    overrides_by_uid: dict[str, list[str]] = {}
    for item in raw_events:
        uid = item.get("remote_uid")
        rec_id = item.get("recurrence_id")
        if uid and rec_id:
            overrides_by_uid.setdefault(uid, []).append(rec_id)

    imported: list[dict[str, Any]] = []
    for item in raw_events:
        if item.get("status") == "CANCELLED":
            # Abgesagte Einzeltermine oder abgesagte RECURRENCE-ID-Instanzen (bereits in overrides_by_uid erfasst) auslassen
            continue

        exdates = list(item.get("exdates") or [])
        uid = item.get("remote_uid")
        if uid and not item.get("recurrence_id") and uid in overrides_by_uid:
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
            "reminder_minutes": item.get("reminder_minutes", 15),
            "recurrence": item.get("recurrence", "none"),
        }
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
        imported.append(event_record)

    return imported
