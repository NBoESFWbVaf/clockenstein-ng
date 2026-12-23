import { CalendarEvent, CalendarSource, RecurrenceFrequency } from '../types/clockenstein';
import { pad2, parseLocalDateTime, toLocalDateTimeInput } from './dateUtils';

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
  return text
    .replace(/\\n/g, '\n')
    .replace(/\\,/g, ',')
    .replace(/\\;/g, ';')
    .replace(/\\\\/g, '\\');
}

function formatIcsDateTime(date: Date, allDay: boolean): string {
  const y = date.getFullYear();
  const m = pad2(date.getMonth() + 1);
  const d = pad2(date.getDate());
  if (allDay) {
    return `${y}${m}${d}`;
  }
  const hh = pad2(date.getHours());
  const mm = pad2(date.getMinutes());
  const ss = pad2(date.getSeconds());
  return `${y}${m}${d}T${hh}${mm}${ss}`;
}

function buildRrule(freq?: RecurrenceFrequency, until?: string): string | null {
  if (!freq || freq === 'none') return null;
  let base = '';
  switch (freq) {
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
  if (until) {
    const cleanUntil = until.replace(/-/g, '') + 'T235959Z';
    return `${base};UNTIL=${cleanUntil}`;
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
    'PRODID:-//Clockenstein Extended//XApp Calendar Web//DE',
    'CALSCALE:GREGORIAN',
    `X-WR-CALNAME:${escapeIcsText(calendarName)}`,
  ];

  const stamp = formatIcsDateTime(new Date(), false) + 'Z';

  for (const ev of events) {
    const start = parseLocalDateTime(ev.start);
    const end = parseLocalDateTime(ev.end);
    lines.push('BEGIN:VEVENT');
    lines.push(`UID:${ev.id}@clockenstein.local`);
    lines.push(`DTSTAMP:${stamp}`);
    if (ev.allDay) {
      lines.push(`DTSTART;VALUE=DATE:${formatIcsDateTime(start, true)}`);
      const nextDay = new Date(end);
      nextDay.setDate(nextDay.getDate() + 1);
      lines.push(`DTEND;VALUE=DATE:${formatIcsDateTime(nextDay, true)}`);
    } else {
      lines.push(`DTSTART:${formatIcsDateTime(start, false)}`);
      lines.push(`DTEND:${formatIcsDateTime(end, false)}`);
    }
    lines.push(`SUMMARY:${escapeIcsText(ev.title)}`);
    if (ev.description) {
      lines.push(`DESCRIPTION:${escapeIcsText(ev.description)}`);
    }
    if (ev.location) {
      lines.push(`LOCATION:${escapeIcsText(ev.location)}`);
    }
    const calLabel = sourceMap.get(ev.calendarId);
    if (calLabel) {
      lines.push(`CATEGORIES:${escapeIcsText(calLabel)}`);
    }
    const rrule = buildRrule(ev.recurrence?.frequency, ev.recurrence?.until);
    if (rrule) {
      lines.push(`RRULE:${rrule}`);
    }
    if (ev.reminderMinutes !== undefined) {
      lines.push('BEGIN:VALARM');
      lines.push('ACTION:DISPLAY');
      lines.push(`DESCRIPTION:${escapeIcsText(ev.title)}`);
      lines.push(`TRIGGER:-PT${ev.reminderMinutes}M`);
      lines.push('END:VALARM');
    }
    lines.push('END:VEVENT');
  }

  lines.push('END:VCALENDAR');
  return lines.join('\r\n');
}

function parseIcsDate(rawVal: string): { date: Date; allDay: boolean } | null {
  const clean = rawVal.trim();
  // YYYYMMDD
  if (/^\d{8}$/.test(clean)) {
    const y = Number(clean.slice(0, 4));
    const m = Number(clean.slice(4, 6)) - 1;
    const d = Number(clean.slice(6, 8));
    return { date: new Date(y, m, d, 0, 0, 0), allDay: true };
  }
  // YYYYMMDDTHHMMSS(Z)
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
    return { date: new Date(y, m, d, hh, mm, ss), allDay: false };
  }
  return null;
}

export function parseIcsToEvents(icsText: string, targetCalendarId: string): CalendarEvent[] {
  // Unfold RFC 5545 folded lines
  const unfolded = icsText.replace(/\r?\n[ \t]/g, '');
  const lines = unfolded.split(/\r?\n/);

  const imported: CalendarEvent[] = [];
  let inEvent = false;
  let summary = '';
  let description = '';
  let location = '';
  let startDate: Date | null = null;
  let endDate: Date | null = null;
  let allDay = false;
  let frequency: RecurrenceFrequency = 'none';
  let until: string | undefined;

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (line === 'BEGIN:VEVENT') {
      inEvent = true;
      summary = '';
      description = '';
      location = '';
      startDate = null;
      endDate = null;
      allDay = false;
      frequency = 'none';
      until = undefined;
      continue;
    }

    if (line === 'END:VEVENT' && inEvent) {
      inEvent = false;
      if (startDate) {
        const finalEnd =
          endDate && endDate.getTime() > startDate.getTime()
            ? endDate
            : new Date(startDate.getTime() + (allDay ? 86399000 : 3600000));
        imported.push({
          id: `ics_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
          calendarId: targetCalendarId,
          title: summary || 'Importierter Termin',
          description: description || undefined,
          location: location || undefined,
          start: toLocalDateTimeInput(startDate),
          end: toLocalDateTimeInput(finalEnd),
          allDay,
          reminderMinutes: 15,
          recurrence: frequency !== 'none' ? { frequency, until } : undefined,
        });
      }
      continue;
    }

    if (!inEvent) continue;

    const colonIdx = line.indexOf(':');
    if (colonIdx === -1) continue;
    const keyPart = line.slice(0, colonIdx).toUpperCase();
    const val = line.slice(colonIdx + 1);
    const baseKey = keyPart.split(';')[0];

    if (baseKey === 'SUMMARY') {
      summary = unescapeIcsText(val);
    } else if (baseKey === 'DESCRIPTION') {
      description = unescapeIcsText(val);
    } else if (baseKey === 'LOCATION') {
      location = unescapeIcsText(val);
    } else if (baseKey === 'DTSTART') {
      const parsed = parseIcsDate(val);
      if (parsed) {
        startDate = parsed.date;
        allDay = parsed.allDay || keyPart.includes('VALUE=DATE');
      }
    } else if (baseKey === 'DTEND') {
      const parsed = parseIcsDate(val);
      if (parsed) {
        endDate = parsed.date;
        if (allDay) {
          // ICS DTEND for all-day events is exclusive
          endDate = new Date(endDate.getTime() - 1000);
        }
      }
    } else if (baseKey === 'RRULE') {
      if (val.includes('BYDAY=MO,TU,WE,TH,FR')) {
        frequency = 'weekdays';
      } else if (val.includes('FREQ=DAILY')) {
        frequency = 'daily';
      } else if (val.includes('FREQ=WEEKLY')) {
        frequency = 'weekly';
      } else if (val.includes('FREQ=MONTHLY')) {
        frequency = 'monthly';
      } else if (val.includes('FREQ=YEARLY')) {
        frequency = 'yearly';
      }
      const untilMatch = val.match(/UNTIL=(\d{4})(\d{2})(\d{2})/);
      if (untilMatch) {
        until = `${untilMatch[1]}-${untilMatch[2]}-${untilMatch[3]}`;
      }
    }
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
