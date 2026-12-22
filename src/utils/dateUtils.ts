import { CalendarEvent, ExpandedEventInstance, RecurrenceRule } from '../types/clockenstein';

export const GERMAN_MONTHS = [
  'Januar',
  'Februar',
  'März',
  'April',
  'Mai',
  'Juni',
  'Juli',
  'August',
  'September',
  'Oktober',
  'November',
  'Dezember',
];

export const GERMAN_WEEKDAYS_SHORT = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'];
export const GERMAN_WEEKDAYS_FULL = [
  'Montag',
  'Dienstag',
  'Mittwoch',
  'Donnerstag',
  'Freitag',
  'Samstag',
  'Sonntag',
];

export function pad2(n: number): string {
  return String(n).padStart(2, '0');
}

export function toDateKey(date: Date): string {
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
}

export function toLocalDateTimeInput(date: Date): string {
  return `${toDateKey(date)}T${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
}

export function parseLocalDateTime(value: string): Date {
  if (!value) return new Date();
  if (value.length === 10) {
    const [y, m, d] = value.split('-').map(Number);
    return new Date(y, m - 1, d, 0, 0, 0, 0);
  }
  const clean = value.replace('Z', '');
  const [datePart, timePart = '00:00'] = clean.split('T');
  const [y, m, d] = datePart.split('-').map(Number);
  const [hh, mm, ss = 0] = timePart.split(':').map(Number);
  return new Date(y, m - 1, d, hh || 0, mm || 0, ss || 0, 0);
}

export function startOfDay(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate(), 0, 0, 0, 0);
}

export function endOfDay(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate(), 23, 59, 59, 999);
}

export function addDays(date: Date, days: number): Date {
  const result = new Date(date);
  result.setDate(result.getDate() + days);
  return result;
}

export function addMonths(date: Date, months: number): Date {
  const result = new Date(date);
  const day = result.getDate();
  result.setDate(1);
  result.setMonth(result.getMonth() + months);
  const maxDay = new Date(result.getFullYear(), result.getMonth() + 1, 0).getDate();
  result.setDate(Math.min(day, maxDay));
  return result;
}

export function isSameDay(a: Date, b: Date): boolean {
  return (
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate()
  );
}

/** ISO day of week: 1 = Monday .. 7 = Sunday */
export function getIsoWeekday(date: Date): number {
  const d = date.getDay();
  return d === 0 ? 7 : d;
}

export function startOfWeek(date: Date, weekStartsOnMonday = true): Date {
  const d = startOfDay(date);
  if (weekStartsOnMonday) {
    const diff = getIsoWeekday(d) - 1;
    return addDays(d, -diff);
  }
  return addDays(d, -d.getDay());
}

export function getIsoWeekNumber(date: Date): number {
  const target = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()));
  const dayNum = target.getUTCDay() || 7;
  target.setUTCDate(target.getUTCDate() + 4 - dayNum);
  const yearStart = new Date(Date.UTC(target.getUTCFullYear(), 0, 1));
  return Math.ceil(((target.getTime() - yearStart.getTime()) / 86400000 + 1) / 7);
}

export function getIsoWeekYear(date: Date): number {
  const target = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()));
  const dayNum = target.getUTCDay() || 7;
  target.setUTCDate(target.getUTCDate() + 4 - dayNum);
  return target.getUTCFullYear();
}

export function formatIsoWeekWithYear(date: Date): string {
  return `KW ${pad2(getIsoWeekNumber(date))}/${getIsoWeekYear(date)}`;
}

export function getMonthGridDays(year: number, month: number, weekStartsOnMonday = true): Date[] {
  const firstDayOfMonth = new Date(year, month, 1);
  const lastDayOfMonth = new Date(year, month + 1, 0);
  const gridStart = startOfWeek(firstDayOfMonth, weekStartsOnMonday);
  const lastWeekStart = startOfWeek(lastDayOfMonth, weekStartsOnMonday);
  const gridEnd = addDays(lastWeekStart, 6);
  const days: Date[] = [];
  let cur = new Date(gridStart);
  while (cur <= gridEnd) {
    days.push(new Date(cur));
    cur = addDays(cur, 1);
  }
  return days;
}

export function formatTime(date: Date): string {
  return `${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
}

export function formatGermanDate(date: Date, includeWeekday = true): string {
  const weekday = GERMAN_WEEKDAYS_FULL[getIsoWeekday(date) - 1];
  const dayStr = `${date.getDate()}. ${GERMAN_MONTHS[date.getMonth()]} ${date.getFullYear()}`;
  return includeWeekday ? `${weekday}, ${dayStr}` : dayStr;
}

export function formatShortGermanDate(date: Date): string {
  const wd = GERMAN_WEEKDAYS_SHORT[getIsoWeekday(date) - 1];
  return `${wd}, ${pad2(date.getDate())}.${pad2(date.getMonth() + 1)}.`;
}

export function formatDuration(start: Date, end: Date, allDay: boolean): string {
  if (allDay) return 'Ganztägig';
  const diffMin = Math.max(1, Math.round((end.getTime() - start.getTime()) / 60000));
  if (diffMin < 60) return `${diffMin} Min.`;
  const h = Math.floor(diffMin / 60);
  const m = diffMin % 60;
  return m === 0 ? `${h} Std.` : `${h} Std. ${m} Min.`;
}

export function formatRecurrenceLabel(rule?: RecurrenceRule): string {
  if (!rule || rule.frequency === 'none') return 'Einmalig';
  switch (rule.frequency) {
    case 'daily':
      return 'Täglich';
    case 'weekdays':
      return 'Werktags (Mo–Fr)';
    case 'weekly':
      return 'Wöchentlich';
    case 'monthly':
      return 'Monatlich';
    case 'yearly':
      return 'Jährlich';
    default:
      return 'Einmalig';
  }
}

export function formatReminderLabel(minutes?: number): string {
  if (minutes === undefined || minutes === null) return 'Keine Erinnerung';
  if (minutes === 0) return 'Zum Startzeitpunkt';
  if (minutes < 60) return `${minutes} Min. vorher`;
  if (minutes === 60) return '1 Stunde vorher';
  if (minutes === 1440) return '1 Tag vorher';
  return `${Math.round(minutes / 60)} Std. vorher`;
}

/**
 * Expands base events + recurring events into concrete instances intersecting [rangeStart, rangeEnd].
 */
export function expandEventsInRange(
  events: CalendarEvent[],
  visibleCalendarIds: Set<string>,
  rangeStart: Date,
  rangeEnd: Date
): ExpandedEventInstance[] {
  const instances: ExpandedEventInstance[] = [];
  const rStartMs = rangeStart.getTime();
  const rEndMs = rangeEnd.getTime();

  for (const ev of events) {
    if (!visibleCalendarIds.has(ev.calendarId)) continue;
    const baseStart = parseLocalDateTime(ev.start);
    const baseEnd = parseLocalDateTime(ev.end);
    const durationMs = Math.max(15 * 60000, baseEnd.getTime() - baseStart.getTime());
    const freq = ev.recurrence?.frequency || 'none';

    if (freq === 'none') {
      if (baseEnd.getTime() >= rStartMs && baseStart.getTime() <= rEndMs) {
        instances.push({
          instanceId: ev.id,
          eventId: ev.id,
          calendarId: ev.calendarId,
          title: ev.title,
          description: ev.description,
          location: ev.location,
          start: baseStart,
          end: baseEnd,
          allDay: ev.allDay,
          reminderMinutes: ev.reminderMinutes,
          isRecurring: false,
          recurrence: ev.recurrence,
          linkedTaskId: ev.linkedTaskId,
        });
      }
      continue;
    }

    const untilDate = ev.recurrence?.until
      ? endOfDay(parseLocalDateTime(ev.recurrence.until))
      : null;
    const maxCount = ev.recurrence?.count ?? 180;
    const interval = Math.max(1, ev.recurrence?.interval ?? 1);

    let cursor = new Date(baseStart);
    let generated = 0;
    let safety = 0;

    while (generated < maxCount && safety < 400) {
      safety++;
      if (untilDate && cursor.getTime() > untilDate.getTime()) break;
      if (cursor.getTime() > rEndMs) break;

      const instEnd = new Date(cursor.getTime() + durationMs);
      const isWeekdayValid =
        freq !== 'weekdays' || (getIsoWeekday(cursor) >= 1 && getIsoWeekday(cursor) <= 5);

      if (isWeekdayValid) {
        generated++;
        if (instEnd.getTime() >= rStartMs && cursor.getTime() <= rEndMs) {
          instances.push({
            instanceId: `${ev.id}_${toDateKey(cursor)}`,
            eventId: ev.id,
            calendarId: ev.calendarId,
            title: ev.title,
            description: ev.description,
            location: ev.location,
            start: new Date(cursor),
            end: instEnd,
            allDay: ev.allDay,
            reminderMinutes: ev.reminderMinutes,
            isRecurring: true,
            recurrence: ev.recurrence,
            linkedTaskId: ev.linkedTaskId,
          });
        }
      }

      if (freq === 'daily') {
        cursor = addDays(cursor, interval);
      } else if (freq === 'weekdays') {
        cursor = addDays(cursor, 1);
      } else if (freq === 'weekly') {
        cursor = addDays(cursor, 7 * interval);
      } else if (freq === 'monthly') {
        cursor = addMonths(cursor, interval);
      } else if (freq === 'yearly') {
        cursor = addMonths(cursor, 12 * interval);
      }
    }
  }

  return instances.sort((a, b) => a.start.getTime() - b.start.getTime());
}

/**
 * Finds conflicting timed events for a proposed time window.
 */
export function findConflictingEvents(
  instances: ExpandedEventInstance[],
  start: Date,
  end: Date,
  excludeEventId?: string
): ExpandedEventInstance[] {
  const s = start.getTime();
  const e = end.getTime();
  return instances.filter((inst) => {
    if (inst.allDay) return false;
    if (excludeEventId && inst.eventId === excludeEventId) return false;
    return inst.start.getTime() < e && inst.end.getTime() > s;
  });
}

export interface FreeSlot {
  start: Date;
  end: Date;
}

/**
 * Finds up to `maxSlots` available time slots of `durationMinutes` starting from `searchStartDate`
 * within working hours [workdayStartHour, workdayEndHour].
 */
export function findNextFreeSlots(
  events: CalendarEvent[],
  visibleCalendarIds: Set<string>,
  durationMinutes: number,
  workdayStartHour = 8,
  workdayEndHour = 18,
  searchStartDate = new Date(),
  maxSlots = 5
): FreeSlot[] {
  const rangeStart = startOfDay(searchStartDate);
  const rangeEnd = endOfDay(addDays(rangeStart, 10));
  const instances = expandEventsInRange(events, visibleCalendarIds, rangeStart, rangeEnd).filter(
    (e) => !e.allDay
  );

  const slots: FreeSlot[] = [];
  const durationMs = durationMinutes * 60000;
  const nowMs = Date.now();

  for (let dayOffset = 0; dayOffset < 10 && slots.length < maxSlots; dayOffset++) {
    const day = addDays(rangeStart, dayOffset);
    const dayStart = new Date(day.getFullYear(), day.getMonth(), day.getDate(), workdayStartHour, 0);
    const dayEnd = new Date(day.getFullYear(), day.getMonth(), day.getDate(), workdayEndHour, 0);

    // Round current time up to next 15-minute slot if today
    let cursorMs = dayStart.getTime();
    if (isSameDay(day, new Date()) && nowMs > cursorMs) {
      const rem = nowMs % (15 * 60000);
      cursorMs = rem === 0 ? nowMs : nowMs + (15 * 60000 - rem);
    }

    const dayBusy = instances
      .filter((inst) => inst.start < dayEnd && inst.end > dayStart)
      .sort((a, b) => a.start.getTime() - b.start.getTime());

    for (const busy of dayBusy) {
      if (busy.start.getTime() - cursorMs >= durationMs && cursorMs + durationMs <= dayEnd.getTime()) {
        slots.push({
          start: new Date(cursorMs),
          end: new Date(cursorMs + durationMs),
        });
        if (slots.length >= maxSlots) break;
      }
      if (busy.end.getTime() > cursorMs) {
        cursorMs = busy.end.getTime();
      }
    }

    if (slots.length < maxSlots && dayEnd.getTime() - cursorMs >= durationMs) {
      slots.push({
        start: new Date(cursorMs),
        end: new Date(cursorMs + durationMs),
      });
    }
  }

  return slots;
}

export interface ParsedQuickAdd {
  title: string;
  start: Date;
  end: Date;
  allDay: boolean;
  location?: string;
}

/**
 * Parses natural German quick-add inputs such as:
 * "Team-Sync morgen 10:00 1h @Büro"
 * "Zahnarzt 24.12. 14:30 45m"
 * "Projektabgabe übermorgen"
 */
export function parseGermanQuickAdd(raw: string, baseDate = new Date()): ParsedQuickAdd | null {
  const input = raw.trim();
  if (!input) return null;

  let text = input;
  let targetDate = startOfDay(baseDate);
  let location: string | undefined;

  // Extract @Ort
  const locMatch = text.match(/@([^\s,;]+(?:\s+[^\s,;]+)?)/);
  if (locMatch) {
    location = locMatch[1].trim();
    text = text.replace(locMatch[0], '').trim();
  }

  // Relative German day keywords
  if (/\bübermorgen\b/i.test(text)) {
    targetDate = addDays(targetDate, 2);
    text = text.replace(/\bübermorgen\b/i, '').trim();
  } else if (/\bmorgen\b/i.test(text)) {
    targetDate = addDays(targetDate, 1);
    text = text.replace(/\bmorgen\b/i, '').trim();
  } else if (/\bheute\b/i.test(text)) {
    text = text.replace(/\bheute\b/i, '').trim();
  }

  // Explicit German date DD.MM. or DD.MM.YYYY
  const dateMatch = text.match(/\b(\d{1,2})\.(\d{1,2})\.(\d{4})?\b/);
  if (dateMatch) {
    const day = Number(dateMatch[1]);
    const month = Number(dateMatch[2]) - 1;
    const year = dateMatch[3] ? Number(dateMatch[3]) : targetDate.getFullYear();
    if (month >= 0 && month <= 11 && day >= 1 && day <= 31) {
      targetDate = new Date(year, month, day, 0, 0, 0, 0);
      text = text.replace(dateMatch[0], '').trim();
    }
  }

  // Time HH:mm or HH Uhr
  let hasTime = false;
  let hours = 9;
  let minutes = 0;

  const timeMatch = text.match(/\b(\d{1,2}):(\d{2})\b/);
  if (timeMatch) {
    hours = Math.min(23, Number(timeMatch[1]));
    minutes = Math.min(59, Number(timeMatch[2]));
    hasTime = true;
    text = text.replace(timeMatch[0], '').trim();
  } else {
    const uhrMatch = text.match(/\b(\d{1,2})\s*uhr\b/i);
    if (uhrMatch) {
      hours = Math.min(23, Number(uhrMatch[1]));
      minutes = 0;
      hasTime = true;
      text = text.replace(uhrMatch[0], '').trim();
    }
  }

  // Duration e.g. 90m, 45min, 2h, 1.5h, 2std
  let durationMinutes = 60;
  const durMinMatch = text.match(/\b(\d{1,3})\s*(?:min|m)\b/i);
  const durHourMatch = text.match(/\b(\d+(?:[.,]\d+)?)\s*(?:std|h)\b/i);
  if (durMinMatch) {
    durationMinutes = Math.max(15, Number(durMinMatch[1]));
    text = text.replace(durMinMatch[0], '').trim();
  } else if (durHourMatch) {
    const val = Number(durHourMatch[1].replace(',', '.'));
    durationMinutes = Math.max(15, Math.round(val * 60));
    text = text.replace(durHourMatch[0], '').trim();
  }

  const title = text.replace(/\s{2,}/g, ' ').trim() || 'Neuer Termin';

  if (!hasTime) {
    return {
      title,
      start: startOfDay(targetDate),
      end: endOfDay(targetDate),
      allDay: true,
      location,
    };
  }

  const start = new Date(
    targetDate.getFullYear(),
    targetDate.getMonth(),
    targetDate.getDate(),
    hours,
    minutes,
    0,
    0
  );
  const end = new Date(start.getTime() + durationMinutes * 60000);

  return {
    title,
    start,
    end,
    allDay: false,
    location,
  };
}
