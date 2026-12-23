import { CalendarEvent, CalendarSource, RecurrenceFrequency, RecurrenceRule } from '../types/clockenstein';
import { pad2, parseLocalDateTime, parseRruleString, toDateKey, toLocalDateTimeInput } from './dateUtils';

const WINDOWS_TZ_ALIASES: Record<string, string> = {
  'W. Europe Standard Time': 'Europe/Berlin',
  'Central Europe Standard Time': 'Europe/Budapest',
  'Central European Standard Time': 'Europe/Warsaw',
  'Romance Standard Time': 'Europe/Paris',
  'GMT Standard Time': 'Europe/London',
  'Greenwich Standard Time': 'Atlantic/Reykjavik',
  UTC: 'UTC',
  'Coordinated Universal Time': 'UTC',
  'Eastern Standard Time': 'America/New_York',
  'Central Standard Time': 'America/Chicago',
  'Mountain Standard Time': 'America/Denver',
  'Pacific Standard Time': 'America/Los_Angeles',
  'E. Europe Standard Time': 'Europe/Bucharest',
  'FLE Standard Time': 'Europe/Kiev',
  'GTB Standard Time': 'Europe/Athens',
  'Russian Standard Time': 'Europe/Moscow',
  'Tokyo Standard Time': 'Asia/Tokyo',
  'China Standard Time': 'Asia/Shanghai',
  'India Standard Time': 'Asia/Kolkata',
  'AUS Eastern Standard Time': 'Australia/Sydney',
};

const DURATION_RE = /^([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$/;
const TZOFFSET_RE = /^([+-])(\d{2})(\d{2})(\d{2})?$/;

function escapeIcsText(text: string): string {
  return text
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .replace(/\\/g, '\\\\')
    .replace(/;/g, '\\;')
    .replace(/,/g, '\\,')
    .replace(/\n/g, '\\n');
}

function unescapeIcsText(text: string): string {
  let out = '';
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (ch === '\\' && i + 1 < text.length) {
      const nxt = text[i + 1];
      if (nxt === 'n' || nxt === 'N') {
        out += '\n';
        i++;
        continue;
      }
      if (nxt === ',' || nxt === ';' || nxt === '\\') {
        out += nxt;
        i++;
        continue;
      }
    }
    out += ch;
  }
  return out;
}

function foldIcsLine(line: string): string {
  const encoder = new TextEncoder();
  if (encoder.encode(line).length <= 75) return line;
  const parts: string[] = [];
  let buf = '';
  let bufBytes = 0;
  let limit = 75;
  for (const ch of line) {
    const chBytes = encoder.encode(ch).length;
    if (bufBytes + chBytes > limit && buf.length > 0) {
      parts.push(buf);
      buf = ch;
      bufBytes = chBytes;
      limit = 74;
    } else {
      buf += ch;
      bufBytes += chBytes;
    }
  }
  if (buf.length > 0) parts.push(buf);
  return parts.join('\r\n ');
}

function splitContentLine(line: string): { name: string; params: Record<string, string>; value: string } | null {
  let inQuotes = false;
  let colonIdx = -1;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') inQuotes = !inQuotes;
    else if (ch === ':' && !inQuotes) {
      colonIdx = i;
      break;
    }
  }
  if (colonIdx <= 0) return null;

  const head = line.slice(0, colonIdx);
  const value = line.slice(colonIdx + 1);
  const tokens: string[] = [];
  let buf = '';
  inQuotes = false;
  for (const ch of head) {
    if (ch === '"') {
      inQuotes = !inQuotes;
      buf += ch;
    } else if (ch === ';' && !inQuotes) {
      tokens.push(buf);
      buf = '';
    } else {
      buf += ch;
    }
  }
  tokens.push(buf);

  const name = tokens[0].trim().toUpperCase();
  const params: Record<string, string> = {};
  for (let i = 1; i < tokens.length; i++) {
    const eq = tokens[i].indexOf('=');
    if (eq === -1) continue;
    const pk = tokens[i].slice(0, eq).trim().toUpperCase();
    const pv = tokens[i].slice(eq + 1).trim().replace(/^"|"$/g, '');
    params[pk] = pv;
  }
  return { name, params, value };
}

function formatIcsDateTime(date: Date, allDay: boolean): string {
  const y = date.getFullYear();
  const m = pad2(date.getMonth() + 1);
  const d = pad2(date.getDate());
  if (allDay) return `${y}${m}${d}`;
  return `${y}${m}${d}T${pad2(date.getHours())}${pad2(date.getMinutes())}${pad2(date.getSeconds())}`;
}

function formatUtcIcsDateTime(date: Date): string {
  return (
    `${date.getUTCFullYear()}${pad2(date.getUTCMonth() + 1)}${pad2(date.getUTCDate())}` +
    `T${pad2(date.getUTCHours())}${pad2(date.getUTCMinutes())}${pad2(date.getUTCSeconds())}Z`
  );
}

function buildRrule(rec?: RecurrenceRule): string | null {
  if (!rec) return null;
  if (rec.rrule) {
    const cleaned = rec.rrule.trim();
    return cleaned.toUpperCase().startsWith('RRULE:') ? cleaned.slice(6).trim() : cleaned;
  }
  if (!rec.frequency || rec.frequency === 'none') return null;
  let base = '';
  switch (rec.frequency) {
    case 'daily':
      base = 'FREQ=DAILY';
      break;
    case 'weekdays':
      base = 'FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR';
      break;
    case 'weekly':
      base = 'FREQ=WEEKLY';
      break;
    case 'monthly':
      base = 'FREQ=MONTHLY';
      break;
    case 'yearly':
      base = 'FREQ=YEARLY';
      break;
  }
  if (rec.interval && rec.interval > 1) {
    base += `;INTERVAL=${rec.interval}`;
  }
  if (rec.count !== undefined) {
    base += `;COUNT=${rec.count}`;
  } else if (rec.until) {
    const cleanUntil = rec.until.slice(0, 10).replace(/-/g, '') + 'T235959Z';
    base += `;UNTIL=${cleanUntil}`;
  }
  return base;
}

export function exportEventsToIcs(
  events: CalendarEvent[],
  calendarName = 'Clockenstein Export',
  sources?: CalendarSource[]
): string {
  const sourceMap = new Map((sources || []).map((s) => [s.id, s.name]));
  const lines: string[] = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//clockenstein-ng//XApp Calendar Web//DE',
    'CALSCALE:GREGORIAN',
    foldIcsLine(`X-WR-CALNAME:${escapeIcsText(calendarName)}`),
  ];

  const stamp = formatUtcIcsDateTime(new Date());

  for (const ev of events) {
    if (ev.status && ev.status.toUpperCase() === 'CANCELLED') continue;
    const start = parseLocalDateTime(ev.start);
    const end = parseLocalDateTime(ev.end);
    lines.push('BEGIN:VEVENT');
    lines.push(foldIcsLine(`UID:${ev.remoteUid || `${ev.id}@clockenstein-ng.local`}`));
    lines.push(`DTSTAMP:${stamp}`);
    if (ev.recurrenceId) {
      const recDt = parseLocalDateTime(ev.recurrenceId);
      if (ev.allDay) {
        lines.push(`RECURRENCE-ID;VALUE=DATE:${formatIcsDateTime(recDt, true)}`);
      } else {
        lines.push(`RECURRENCE-ID:${formatIcsDateTime(recDt, false)}`);
      }
    }
    if (ev.allDay) {
      lines.push(`DTSTART;VALUE=DATE:${formatIcsDateTime(start, true)}`);
      const nextDay = new Date(end);
      nextDay.setDate(nextDay.getDate() + 1);
      lines.push(`DTEND;VALUE=DATE:${formatIcsDateTime(nextDay, true)}`);
    } else {
      lines.push(`DTSTART:${formatIcsDateTime(start, false)}`);
      lines.push(`DTEND:${formatIcsDateTime(end, false)}`);
    }
    lines.push(foldIcsLine(`SUMMARY:${escapeIcsText(ev.title)}`));
    if (ev.description) {
      lines.push(foldIcsLine(`DESCRIPTION:${escapeIcsText(ev.description)}`));
    }
    if (ev.location) {
      lines.push(foldIcsLine(`LOCATION:${escapeIcsText(ev.location)}`));
    }
    const calLabel = sourceMap.get(ev.calendarId);
    if (calLabel) {
      lines.push(foldIcsLine(`CATEGORIES:${escapeIcsText(calLabel)}`));
    }
    const rrule = buildRrule(ev.recurrence);
    if (rrule) {
      lines.push(foldIcsLine(`RRULE:${rrule}`));
    }
    if (ev.exdates && ev.exdates.length > 0) {
      if (ev.allDay) {
        const vals = ev.exdates.map((x) => formatIcsDateTime(parseLocalDateTime(x), true));
        lines.push(foldIcsLine(`EXDATE;VALUE=DATE:${vals.join(',')}`));
      } else {
        const vals = ev.exdates.map((x) => formatIcsDateTime(parseLocalDateTime(x), false));
        lines.push(foldIcsLine(`EXDATE:${vals.join(',')}`));
      }
    }
    if (ev.rdates && ev.rdates.length > 0) {
      if (ev.allDay) {
        const vals = ev.rdates.map((x) => formatIcsDateTime(parseLocalDateTime(x), true));
        lines.push(foldIcsLine(`RDATE;VALUE=DATE:${vals.join(',')}`));
      } else {
        const vals = ev.rdates.map((x) => formatIcsDateTime(parseLocalDateTime(x), false));
        lines.push(foldIcsLine(`RDATE:${vals.join(',')}`));
      }
    }
    if (ev.reminderMinutes !== undefined) {
      lines.push('BEGIN:VALARM');
      lines.push('ACTION:DISPLAY');
      lines.push(foldIcsLine(`DESCRIPTION:${escapeIcsText(ev.title)}`));
      lines.push(`TRIGGER:-PT${ev.reminderMinutes}M`);
      lines.push('END:VALARM');
    }
    lines.push('END:VEVENT');
  }

  lines.push('END:VCALENDAR');
  return lines.join('\r\n') + '\r\n';
}

function parseTzOffsetMs(raw: string): number | null {
  const m = raw.trim().match(TZOFFSET_RE);
  if (!m) return null;
  const sign = m[1] === '+' ? 1 : -1;
  return sign * (Number(m[2]) * 3600 + Number(m[3]) * 60 + Number(m[4] || 0)) * 1000;
}

function resolveZonedWallTimeToDate(
  y: number,
  m0: number,
  d: number,
  hh: number,
  mm: number,
  ss: number,
  tzid: string | undefined,
  vtimezones: Map<string, number>
): Date {
  if (!tzid) return new Date(y, m0, d, hh, mm, ss);
  let cleanTz = tzid.trim().replace(/^"|"$/g, '');
  if (cleanTz.startsWith('/')) {
    const parts = cleanTz.split('/');
    if (parts.length >= 3) cleanTz = `${parts[parts.length - 2]}/${parts[parts.length - 1]}`;
  }
  const iana = WINDOWS_TZ_ALIASES[cleanTz] || cleanTz;

  try {
    const utcGuess = Date.UTC(y, m0, d, hh, mm, ss);
    const fmt = new Intl.DateTimeFormat('en-US', {
      timeZone: iana,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hourCycle: 'h23',
    });
    const parts = Object.fromEntries(
      fmt.formatToParts(new Date(utcGuess)).map((p) => [p.type, p.value])
    );
    const zonedAsUtc = Date.UTC(
      Number(parts.year),
      Number(parts.month) - 1,
      Number(parts.day),
      Number(parts.hour),
      Number(parts.minute),
      Number(parts.second)
    );
    const offsetMs = zonedAsUtc - utcGuess;
    return new Date(utcGuess - offsetMs);
  } catch {
    const fallbackOffset = vtimezones.get(cleanTz);
    if (fallbackOffset !== undefined) {
      return new Date(Date.UTC(y, m0, d, hh, mm, ss) - fallbackOffset);
    }
    return new Date(y, m0, d, hh, mm, ss);
  }
}

function parseIcsDate(
  rawVal: string,
  tzid: string | undefined,
  vtimezones: Map<string, number>
): { date: Date; allDay: boolean } | null {
  const clean = rawVal.trim();
  if (/^\d{8}$/.test(clean)) {
    const y = Number(clean.slice(0, 4));
    const m = Number(clean.slice(4, 6)) - 1;
    const d = Number(clean.slice(6, 8));
    return { date: new Date(y, m, d, 0, 0, 0), allDay: true };
  }
  const match = clean.match(/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})?(Z)?$/);
  if (match) {
    const y = Number(match[1]);
    const m = Number(match[2]) - 1;
    const d = Number(match[3]);
    const hh = Number(match[4]);
    const mm = Number(match[5]);
    const ss = Number(match[6] || 0);
    if (match[7] === 'Z') {
      return { date: new Date(Date.UTC(y, m, d, hh, mm, ss)), allDay: false };
    }
    return {
      date: resolveZonedWallTimeToDate(y, m, d, hh, mm, ss, tzid, vtimezones),
      allDay: false,
    };
  }
  return null;
}

function parseIcsDurationMs(raw: string): number | null {
  const m = raw.trim().toUpperCase().match(DURATION_RE);
  if (!m) return null;
  const sign = m[1] === '-' ? -1 : 1;
  const weeks = Number(m[2] || 0);
  const days = Number(m[3] || 0);
  const hours = Number(m[4] || 0);
  const minutes = Number(m[5] || 0);
  const seconds = Number(m[6] || 0);
  return sign * ((((weeks * 7 + days) * 24 + hours) * 60 + minutes) * 60 + seconds) * 1000;
}

function mapRruleToSimpleFrequency(rawRrule: string): RecurrenceRule | undefined {
  const parsed = parseRruleString(rawRrule);
  if (!parsed) return undefined;

  let frequency: RecurrenceFrequency = 'none';
  if (parsed.freq === 'DAILY') frequency = 'daily';
  else if (parsed.freq === 'WEEKLY') {
    const wdSet = new Set((parsed.byday || []).map((b) => b.weekday));
    if (
      parsed.interval === 1 &&
      wdSet.size === 5 &&
      [1, 2, 3, 4, 5].every((w) => wdSet.has(w))
    ) {
      frequency = 'weekdays';
    } else {
      frequency = 'weekly';
    }
  } else if (parsed.freq === 'MONTHLY') frequency = 'monthly';
  else if (parsed.freq === 'YEARLY') frequency = 'yearly';

  return {
    frequency,
    interval: parsed.interval,
    until: parsed.until ? toLocalDateTimeInput(parsed.until) : undefined,
    count: parsed.count,
    rrule: rawRrule.trim(),
  };
}

interface RawParsedVEvent {
  uid?: string;
  summary: string;
  description: string;
  location: string;
  status: string;
  startDate: Date | null;
  endDate: Date | null;
  durationMs: number | null;
  allDay: boolean;
  reminderMinutes?: number;
  recurrence?: RecurrenceRule;
  recurrenceId?: string;
  exdates: string[];
  rdates: string[];
}

export function parseIcsToEvents(icsText: string, targetCalendarId: string): CalendarEvent[] {
  const unfolded = icsText.replace(/\r?\n[ \t]/g, '');
  const lines = unfolded.split(/\r?\n/);

  // Pass 1: Collect VTIMEZONE offsets
  const vtimezones = new Map<string, number>();
  let stack: string[] = [];
  let curTzId: string | null = null;
  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) continue;
    const upper = line.toUpperCase();
    if (upper.startsWith('BEGIN:')) {
      const comp = upper.slice(6).trim();
      stack.push(comp);
      if (comp === 'VTIMEZONE') curTzId = null;
      continue;
    }
    if (upper.startsWith('END:')) {
      const ended = stack.pop();
      if (ended === 'VTIMEZONE') curTzId = null;
      continue;
    }
    if (stack.includes('VTIMEZONE')) {
      const parsed = splitContentLine(line);
      if (!parsed) continue;
      if (parsed.name === 'TZID') curTzId = parsed.value.trim().replace(/^"|"$/g, '');
      else if (parsed.name === 'TZOFFSETTO' && curTzId && !vtimezones.has(curTzId)) {
        const off = parseTzOffsetMs(parsed.value);
        if (off !== null) vtimezones.set(curTzId, off);
      }
    }
  }

  // Pass 2: Parse VEVENTs (ignoring VTODO/VJOURNAL/VFREEBUSY/VTIMEZONE)
  stack = [];
  const rawEvents: RawParsedVEvent[] = [];
  let cur: RawParsedVEvent | null = null;

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) continue;
    const upper = line.toUpperCase();

    if (upper.startsWith('BEGIN:')) {
      const comp = upper.slice(6).trim();
      stack.push(comp);
      if (comp === 'VEVENT') {
        cur = {
          summary: '',
          description: '',
          location: '',
          status: '',
          startDate: null,
          endDate: null,
          durationMs: null,
          allDay: false,
          reminderMinutes: 15,
          exdates: [],
          rdates: [],
        };
      }
      continue;
    }

    if (upper.startsWith('END:')) {
      const ended = stack.pop();
      if (ended === 'VEVENT' && cur) {
        if (cur.startDate) rawEvents.push(cur);
        cur = null;
      }
      continue;
    }

    if (!cur || stack.length === 0) continue;

    // Extract VALARM TRIGGER without clobbering VEVENT SUMMARY/DESCRIPTION
    if (stack.length >= 2 && stack[stack.length - 1] === 'VALARM' && stack[stack.length - 2] === 'VEVENT') {
      const parsed = splitContentLine(line);
      if (parsed && parsed.name === 'TRIGGER') {
        const durMs = parseIcsDurationMs(parsed.value);
        if (durMs !== null && durMs <= 0) {
          cur.reminderMinutes = Math.floor(Math.abs(durMs) / 60000);
        }
      }
      continue;
    }

    if (stack[stack.length - 1] !== 'VEVENT') continue;

    const parsedLine = splitContentLine(line);
    if (!parsedLine) continue;
    const { name, params, value } = parsedLine;
    const tzid = params.TZID;
    const valType = (params.VALUE || '').toUpperCase();

    if (name === 'UID') {
      cur.uid = value.trim();
    } else if (name === 'SUMMARY') {
      cur.summary = unescapeIcsText(value);
    } else if (name === 'DESCRIPTION') {
      cur.description = unescapeIcsText(value);
    } else if (name === 'LOCATION') {
      cur.location = unescapeIcsText(value);
    } else if (name === 'STATUS') {
      cur.status = value.trim().toUpperCase();
    } else if (name === 'DTSTART') {
      const parsed = parseIcsDate(value, tzid, vtimezones);
      if (parsed) {
        cur.startDate = parsed.date;
        cur.allDay = parsed.allDay || valType === 'DATE';
      }
    } else if (name === 'DTEND') {
      const parsed = parseIcsDate(value, tzid, vtimezones);
      if (parsed) {
        let endDt = parsed.date;
        if (cur.allDay || parsed.allDay || valType === 'DATE') {
          endDt = new Date(endDt.getTime() - 1000);
        }
        cur.endDate = endDt;
      }
    } else if (name === 'DURATION') {
      const durMs = parseIcsDurationMs(value);
      if (durMs !== null) cur.durationMs = durMs;
    } else if (name === 'RRULE') {
      cur.recurrence = mapRruleToSimpleFrequency(value);
    } else if (name === 'RECURRENCE-ID') {
      const parsed = parseIcsDate(value, tzid, vtimezones);
      if (parsed) {
        cur.recurrenceId =
          parsed.allDay || valType === 'DATE'
            ? toDateKey(parsed.date)
            : toLocalDateTimeInput(parsed.date);
      }
    } else if (name === 'EXDATE') {
      for (const part of value.split(',')) {
        const parsed = parseIcsDate(part, tzid, vtimezones);
        if (parsed) {
          const fmt =
            parsed.allDay || valType === 'DATE'
              ? toDateKey(parsed.date)
              : toLocalDateTimeInput(parsed.date);
          if (!cur.exdates.includes(fmt)) cur.exdates.push(fmt);
        }
      }
    } else if (name === 'RDATE') {
      for (const part of value.split(',')) {
        const parsed = parseIcsDate(part, tzid, vtimezones);
        if (parsed) {
          const fmt =
            parsed.allDay || valType === 'DATE'
              ? toDateKey(parsed.date)
              : toLocalDateTimeInput(parsed.date);
          if (!cur.rdates.includes(fmt)) cur.rdates.push(fmt);
        }
      }
    }
  }

  // Pass 3: Merge RECURRENCE-ID overrides into master exdates and filter STATUS:CANCELLED
  const overridesByUid = new Map<string, string[]>();
  for (const item of rawEvents) {
    if (item.uid && item.recurrenceId) {
      const list = overridesByUid.get(item.uid) || [];
      list.push(item.recurrenceId);
      overridesByUid.set(item.uid, list);
    }
  }

  const imported: CalendarEvent[] = [];
  for (const item of rawEvents) {
    if (item.status === 'CANCELLED') continue;
    if (!item.startDate) continue;

    let finalEnd = item.endDate;
    if (!finalEnd || finalEnd.getTime() < item.startDate.getTime()) {
      if (item.durationMs && item.durationMs > 0) {
        finalEnd = new Date(item.startDate.getTime() + item.durationMs - (item.allDay ? 1000 : 0));
      } else {
        finalEnd = new Date(item.startDate.getTime() + (item.allDay ? 86399000 : 3600000));
      }
    }

    const exdates = [...item.exdates];
    if (item.uid && !item.recurrenceId && overridesByUid.has(item.uid)) {
      for (const recId of overridesByUid.get(item.uid) || []) {
        if (!exdates.includes(recId)) exdates.push(recId);
      }
    }

    imported.push({
      id: `ics_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      calendarId: targetCalendarId,
      title: item.summary || 'Importierter Termin',
      description: item.description || undefined,
      location: item.location || undefined,
      start: toLocalDateTimeInput(item.startDate),
      end: toLocalDateTimeInput(finalEnd),
      allDay: item.allDay,
      reminderMinutes: item.reminderMinutes,
      recurrence: item.recurrence,
      exdates: exdates.length > 0 ? exdates : undefined,
      rdates: item.rdates.length > 0 ? item.rdates : undefined,
      remoteUid: item.uid,
      recurrenceId: item.recurrenceId,
    });
  }

  return imported;
}

export function triggerFileDownload(filename: string, content: string, mimeType = 'text/calendar;charset=utf-8'): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
