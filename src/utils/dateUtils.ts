import {
  CalendarAlarm,
  CalendarEvent,
  ExpandedEventInstance,
  RecurrenceRule,
  TaskItem,
} from '../types/clockenstein';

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

export function formatAlarmSummary(alarm: CalendarAlarm, isTask = false): string {
  const prefix =
    alarm.action === 'EMAIL' ? 'E-Mail · ' : alarm.action === 'AUDIO' ? 'Ton · ' : '';
  let base = '';
  if (alarm.triggerType === 'absolute') {
    const raw = (alarm.absoluteAt || '').trim();
    if (raw) {
      const dt = parseLocalDateTime(raw);
      base = Number.isNaN(dt.getTime())
        ? `Fest: ${raw}`
        : `Am ${pad2(dt.getDate())}.${pad2(dt.getMonth() + 1)}.${dt.getFullYear()} um ${formatTime(dt)}`;
    } else {
      base = 'Fester Zeitpunkt';
    }
  } else {
    const off = typeof alarm.offsetMinutes === 'number' ? Math.round(alarm.offsetMinutes) : -15;
    const rel = alarm.related === 'END' ? 'END' : 'START';
    const anchor = rel === 'END' ? (isTask ? 'Fälligkeit' : 'Ende') : 'Beginn';
    if (off === 0) {
      base = isTask && rel === 'END' ? `Zur ${anchor}` : `Zum ${anchor}`;
    } else {
      const dir = off < 0 ? 'vor' : 'nach';
      const mins = Math.abs(off);
      let amt = `${mins} Min.`;
      if (mins % 1440 === 0) {
        const dCnt = mins / 1440;
        amt = dCnt === 1 ? '1 Tag' : `${dCnt} Tagen`;
      } else if (mins % 60 === 0) {
        amt = `${mins / 60} Std.`;
      }
      base = `${amt} ${dir} ${anchor}`;
    }
  }
  if (
    typeof alarm.repeat === 'number' &&
    alarm.repeat >= 1 &&
    typeof alarm.repeatDurationMinutes === 'number' &&
    alarm.repeatDurationMinutes >= 1
  ) {
    base += ` · ${alarm.repeat + 1}× alle ${alarm.repeatDurationMinutes} Min.`;
  }
  return `${prefix}${base}`;
}

export function computeAlarmFireTimes(
  alarm: CalendarAlarm,
  startDt: Date | null,
  endDt: Date | null
): Array<{ fireAt: Date; repeatIndex: number }> {
  if (alarm.action === 'EMAIL') {
    return [];
  }

  let baseDt: Date | null = null;
  if (alarm.triggerType === 'absolute') {
    const raw = (alarm.absoluteAt || '').trim();
    if (raw) {
      const parsed = parseLocalDateTime(raw);
      if (!Number.isNaN(parsed.getTime())) baseDt = parsed;
    }
  } else {
    const anchor = alarm.related === 'END' ? endDt || startDt : startDt || endDt;
    if (anchor) {
      const off = typeof alarm.offsetMinutes === 'number' ? Math.round(alarm.offsetMinutes) : -15;
      baseDt = new Date(anchor.getTime() + off * 60000);
    }
  }

  if (!baseDt) return [];

  const results: Array<{ fireAt: Date; repeatIndex: number }> = [
    { fireAt: baseDt, repeatIndex: 0 },
  ];
  if (
    typeof alarm.repeat === 'number' &&
    alarm.repeat >= 1 &&
    typeof alarm.repeatDurationMinutes === 'number' &&
    alarm.repeatDurationMinutes >= 1
  ) {
    const count = Math.min(Math.round(alarm.repeat), 20);
    const stepMs = Math.round(alarm.repeatDurationMinutes) * 60000;
    for (let idx = 1; idx <= count; idx++) {
      results.push({ fireAt: new Date(baseDt.getTime() + stepMs * idx), repeatIndex: idx });
    }
  }
  return results;
}

const WEEKDAY_MAP: Record<string, number> = {
  MO: 1,
  TU: 2,
  WE: 3,
  TH: 4,
  FR: 5,
  SA: 6,
  SU: 7,
};

const BYDAY_TOKEN_RE = /^([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)$/;

export interface ParsedRrule {
  freq: 'DAILY' | 'WEEKLY' | 'MONTHLY' | 'YEARLY';
  interval: number;
  wkst: number; // 1=MO .. 7=SU
  count?: number;
  until?: Date;
  byday?: { ordinal: number | null; weekday: number }[];
  bymonth?: number[];
  bymonthday?: number[];
  byyearday?: number[];
  byweekno?: number[];
  bysetpos?: number[];
}

function parseRruleUntil(raw: string): Date | null {
  const val = raw.trim();
  if (/^\d{8}$/.test(val)) {
    return new Date(
      Number(val.slice(0, 4)),
      Number(val.slice(4, 6)) - 1,
      Number(val.slice(6, 8)),
      23,
      59,
      59,
      999
    );
  }
  const m = val.match(/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})?(Z)?$/);
  if (m) {
    const y = Number(m[1]);
    const mo = Number(m[2]) - 1;
    const d = Number(m[3]);
    const hh = Number(m[4]);
    const mm = Number(m[5]);
    const ss = Number(m[6] || 0);
    return m[7] === 'Z'
      ? new Date(Date.UTC(y, mo, d, hh, mm, ss))
      : new Date(y, mo, d, hh, mm, ss);
  }
  return null;
}

export function parseRruleString(rruleRaw: string): ParsedRrule | null {
  let clean = rruleRaw.trim();
  if (clean.toUpperCase().startsWith('RRULE:')) {
    clean = clean.slice(6).trim();
  }
  if (!clean) return null;

  const parts: Record<string, string> = {};
  for (const seg of clean.split(';')) {
    const eq = seg.indexOf('=');
    if (eq === -1) continue;
    parts[seg.slice(0, eq).trim().toUpperCase()] = seg.slice(eq + 1).trim().toUpperCase();
  }

  const freq = parts.FREQ;
  if (freq !== 'DAILY' && freq !== 'WEEKLY' && freq !== 'MONTHLY' && freq !== 'YEARLY') {
    return null;
  }

  const rule: ParsedRrule = {
    freq,
    interval: Math.max(1, Number.parseInt(parts.INTERVAL || '1', 10) || 1),
    wkst: WEEKDAY_MAP[parts.WKST || 'MO'] || 1,
  };

  if (parts.COUNT !== undefined) {
    const c = Number.parseInt(parts.COUNT, 10);
    if (!Number.isNaN(c) && c >= 0) rule.count = c;
  }

  if (parts.UNTIL) {
    const u = parseRruleUntil(parts.UNTIL);
    if (u) rule.until = u;
  }

  if (parts.BYDAY) {
    const byday: { ordinal: number | null; weekday: number }[] = [];
    for (const tok of parts.BYDAY.split(',')) {
      const m = tok.trim().match(BYDAY_TOKEN_RE);
      if (m) {
        byday.push({
          ordinal: m[1] ? Number.parseInt(m[1], 10) : null,
          weekday: WEEKDAY_MAP[m[2]],
        });
      }
    }
    if (byday.length > 0) rule.byday = byday;
  }

  const parseIntList = (raw?: string): number[] | undefined => {
    if (!raw) return undefined;
    const nums = raw
      .split(',')
      .map((t) => Number.parseInt(t.trim(), 10))
      .filter((n) => !Number.isNaN(n));
    return nums.length > 0 ? nums : undefined;
  };

  rule.bymonth = parseIntList(parts.BYMONTH);
  rule.bymonthday = parseIntList(parts.BYMONTHDAY);
  rule.byyearday = parseIntList(parts.BYYEARDAY);
  rule.byweekno = parseIntList(parts.BYWEEKNO);
  rule.bysetpos = parseIntList(parts.BYSETPOS);

  return rule;
}

function dedupeSortDates(dates: Date[]): Date[] {
  const seen = new Set<string>();
  const out: Date[] = [];
  for (const d of dates) {
    const k = toDateKey(d);
    if (!seen.has(k)) {
      seen.add(k);
      out.push(d);
    }
  }
  return out.sort((a, b) => a.getTime() - b.getTime());
}

function applyBySetPos(dates: Date[], bysetpos?: number[]): Date[] {
  const ordered = dedupeSortDates(dates);
  if (!bysetpos || bysetpos.length === 0 || ordered.length === 0) return ordered;
  const total = ordered.length;
  const picked: Date[] = [];
  for (const pos of bysetpos) {
    if (pos > 0 && pos <= total) picked.push(ordered[pos - 1]);
    else if (pos < 0 && Math.abs(pos) <= total) picked.push(ordered[total + pos]);
  }
  return dedupeSortDates(picked);
}

function daysInMonth(year: number, month1: number): number {
  return new Date(year, month1, 0).getDate();
}

export function isLeapYear(year: number): boolean {
  return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
}

function getMonthCandidates(
  year: number,
  month1: number,
  startDay: number,
  byday?: { ordinal: number | null; weekday: number }[],
  bymonthday?: number[],
  bysetpos?: number[]
): Date[] {
  const dim = daysInMonth(year, month1);
  const allDays: Date[] = [];
  for (let d = 1; d <= dim; d++) {
    allDays.push(new Date(year, month1 - 1, d, 0, 0, 0, 0));
  }

  let candidates: Date[] = [];
  if (bymonthday && bymonthday.length > 0) {
    const mdDates: Date[] = [];
    for (const md of bymonthday) {
      const actual = md > 0 ? md : dim + 1 + md;
      if (actual >= 1 && actual <= dim) {
        mdDates.push(new Date(year, month1 - 1, actual, 0, 0, 0, 0));
      }
    }
    candidates = dedupeSortDates(mdDates);
    if (byday && byday.length > 0) {
      const validWds = new Set(byday.map((b) => b.weekday));
      candidates = candidates.filter((d) => validWds.has(getIsoWeekday(d)));
    }
  } else if (byday && byday.length > 0) {
    const matched: Date[] = [];
    for (const { ordinal, weekday } of byday) {
      const wdDays = allDays.filter((d) => getIsoWeekday(d) === weekday);
      if (ordinal === null) {
        matched.push(...wdDays);
      } else if (ordinal > 0 && ordinal <= wdDays.length) {
        matched.push(wdDays[ordinal - 1]);
      } else if (ordinal < 0 && Math.abs(ordinal) <= wdDays.length) {
        matched.push(wdDays[wdDays.length + ordinal]);
      }
    }
    candidates = dedupeSortDates(matched);
  } else if (startDay <= dim) {
    candidates = [new Date(year, month1 - 1, startDay, 0, 0, 0, 0)];
  }

  return applyBySetPos(candidates, bysetpos);
}

function getYearCandidates(
  year: number,
  startDate: Date,
  rule: ParsedRrule
): Date[] {
  const totalDays = isLeapYear(year) ? 366 : 365;
  const jan1 = new Date(year, 0, 1, 0, 0, 0, 0);

  if (rule.byyearday && rule.byyearday.length > 0) {
    let days: Date[] = [];
    for (const yd of rule.byyearday) {
      const actual = yd > 0 ? yd : totalDays + 1 + yd;
      if (actual >= 1 && actual <= totalDays) {
        days.push(addDays(jan1, actual - 1));
      }
    }
    days = dedupeSortDates(days);
    if (rule.bymonth) {
      const mset = new Set(rule.bymonth);
      days = days.filter((d) => mset.has(d.getMonth() + 1));
    }
    if (rule.byday) {
      const wset = new Set(rule.byday.map((b) => b.weekday));
      days = days.filter((d) => wset.has(getIsoWeekday(d)));
    }
    return applyBySetPos(days, rule.bysetpos);
  }

  if (rule.byweekno && rule.byweekno.length > 0) {
    const lastIsoWeek = getIsoWeekNumber(new Date(year, 11, 28));
    const targetWds = rule.byday
      ? new Set(rule.byday.map((b) => b.weekday))
      : new Set([getIsoWeekday(startDate)]);
    const days: Date[] = [];
    const jan4 = new Date(year, 0, 4, 0, 0, 0, 0);
    const week1Monday = addDays(jan4, -(getIsoWeekday(jan4) - 1));
    for (const wn of rule.byweekno) {
      const actualW = wn > 0 ? wn : lastIsoWeek + 1 + wn;
      if (actualW >= 1 && actualW <= lastIsoWeek) {
        const wMon = addDays(week1Monday, (actualW - 1) * 7);
        for (let off = 0; off < 7; off++) {
          const d = addDays(wMon, off);
          if (targetWds.has(getIsoWeekday(d))) {
            days.push(d);
          }
        }
      }
    }
    let filtered = dedupeSortDates(days);
    if (rule.bymonth) {
      const mset = new Set(rule.bymonth);
      filtered = filtered.filter((d) => mset.has(d.getMonth() + 1));
    }
    return applyBySetPos(filtered, rule.bysetpos);
  }

  if (rule.bymonth && rule.bymonth.length > 0) {
    const collected: Date[] = [];
    const months = Array.from(new Set(rule.bymonth.filter((m) => m >= 1 && m <= 12))).sort(
      (a, b) => a - b
    );
    for (const m of months) {
      collected.push(
        ...getMonthCandidates(year, m, startDate.getDate(), rule.byday, rule.bymonthday)
      );
    }
    return applyBySetPos(collected, rule.bysetpos);
  }

  if (rule.byday && rule.byday.length > 0 && !rule.bymonthday) {
    const allYear: Date[] = [];
    for (let i = 0; i < totalDays; i++) allYear.push(addDays(jan1, i));
    const matched: Date[] = [];
    for (const { ordinal, weekday } of rule.byday) {
      const wdDays = allYear.filter((d) => getIsoWeekday(d) === weekday);
      if (ordinal === null) matched.push(...wdDays);
      else if (ordinal > 0 && ordinal <= wdDays.length) matched.push(wdDays[ordinal - 1]);
      else if (ordinal < 0 && Math.abs(ordinal) <= wdDays.length) {
        matched.push(wdDays[wdDays.length + ordinal]);
      }
    }
    return applyBySetPos(matched, rule.bysetpos);
  }

  if (rule.bymonthday && rule.bymonthday.length > 0) {
    return applyBySetPos(
      getMonthCandidates(year, startDate.getMonth() + 1, startDate.getDate(), rule.byday, rule.bymonthday),
      rule.bysetpos
    );
  }

  const dim = daysInMonth(year, startDate.getMonth() + 1);
  if (startDate.getDate() <= dim) {
    return [new Date(year, startDate.getMonth(), startDate.getDate(), 0, 0, 0, 0)];
  }
  return [];
}

function weekStartForWkst(d: Date, wkst: number): Date {
  const day = startOfDay(d);
  const diff = (getIsoWeekday(day) - wkst + 7) % 7;
  return addDays(day, -diff);
}

function buildEffectiveParsedRrule(item: { recurrence?: RecurrenceRule }): ParsedRrule | null {
  const rec = item.recurrence;
  if (!rec) return null;
  if (rec.rrule) {
    const parsed = parseRruleString(rec.rrule);
    if (parsed) return parsed;
  }
  if (!rec.frequency || rec.frequency === 'none') return null;

  const freqMap: Record<string, 'DAILY' | 'WEEKLY' | 'MONTHLY' | 'YEARLY'> = {
    daily: 'DAILY',
    weekdays: 'WEEKLY',
    weekly: 'WEEKLY',
    monthly: 'MONTHLY',
    yearly: 'YEARLY',
  };
  const freq = freqMap[rec.frequency];
  if (!freq) return null;

  const parsed: ParsedRrule = {
    freq,
    interval: Math.max(1, rec.interval ?? 1),
    wkst: 1,
  };
  if (rec.frequency === 'weekdays') {
    parsed.byday = [1, 2, 3, 4, 5].map((wd) => ({ ordinal: null, weekday: wd }));
  }
  if (rec.count !== undefined) {
    parsed.count = Math.max(0, rec.count);
  }
  if (rec.until) {
    parsed.until =
      rec.until.length === 10 ? endOfDay(parseLocalDateTime(rec.until)) : parseLocalDateTime(rec.until);
  }
  return parsed;
}

const MAX_RRULE_ITERATIONS = 10000;
const MAX_RRULE_COUNT = 10000;

function generateRruleStartDates(
  baseStart: Date,
  rule: ParsedRrule,
  windowStartDay: Date,
  windowEndDay: Date
): Date[] {
  const startDay = startOfDay(baseStart);
  const untilMs = rule.until ? rule.until.getTime() : null;
  const effectiveEndDay = rule.until
    ? new Date(Math.min(windowEndDay.getTime(), startOfDay(rule.until).getTime()))
    : windowEndDay;

  if (effectiveEndDay.getTime() < startDay.getTime()) return [];
  if (rule.count !== undefined && rule.count === 0) return [];

  const hasCount = rule.count !== undefined;
  const maxCount = hasCount ? Math.min(Math.max(0, rule.count!), MAX_RRULE_COUNT) : Infinity;
  const results: Date[] = [];
  let emittedCount = 0;

  const acceptDay = (candDay: Date): boolean => {
    if (candDay.getTime() < startDay.getTime()) return true;
    const candDt = new Date(
      candDay.getFullYear(),
      candDay.getMonth(),
      candDay.getDate(),
      baseStart.getHours(),
      baseStart.getMinutes(),
      baseStart.getSeconds(),
      0
    );
    if (untilMs !== null && candDt.getTime() > untilMs) return false;
    if (candDay.getTime() > effectiveEndDay.getTime()) return false;
    emittedCount++;
    if (candDay.getTime() >= windowStartDay.getTime() && candDay.getTime() <= effectiveEndDay.getTime()) {
      results.push(candDt);
    }
    if (hasCount && emittedCount >= maxCount) return false;
    return true;
  };

  const dayDiff = (a: Date, b: Date): number =>
    Math.round(
      (Date.UTC(a.getFullYear(), a.getMonth(), a.getDate()) -
        Date.UTC(b.getFullYear(), b.getMonth(), b.getDate())) /
        86400000
    );

  if (rule.freq === 'DAILY') {
    let cur = new Date(startDay);
    if (!hasCount && windowStartDay.getTime() > startDay.getTime()) {
      const skip = Math.floor(dayDiff(windowStartDay, startDay) / rule.interval) * rule.interval;
      cur = addDays(startDay, Math.max(0, skip));
    }
    const bymonthSet = rule.bymonth ? new Set(rule.bymonth) : null;
    const bydaySet = rule.byday ? new Set(rule.byday.map((b) => b.weekday)) : null;

    let iterations = 0;
    while (
      !Number.isNaN(cur.getTime()) &&
      cur.getTime() <= effectiveEndDay.getTime() &&
      iterations < MAX_RRULE_ITERATIONS
    ) {
      iterations++;
      let ok = true;
      if (bymonthSet && !bymonthSet.has(cur.getMonth() + 1)) ok = false;
      if (ok && bydaySet && !bydaySet.has(getIsoWeekday(cur))) ok = false;
      if (ok && rule.bymonthday) {
        const dim = daysInMonth(cur.getFullYear(), cur.getMonth() + 1);
        const validDays = new Set(rule.bymonthday.map((md) => (md > 0 ? md : dim + 1 + md)));
        if (!validDays.has(cur.getDate())) ok = false;
      }
      if (ok && !acceptDay(cur)) break;
      cur = addDays(cur, rule.interval);
    }
    return results;
  }

  if (rule.freq === 'WEEKLY') {
    const baseWs = weekStartForWkst(startDay, rule.wkst);
    const targetWds = new Set(
      rule.byday && rule.byday.length > 0
        ? rule.byday.map((b) => b.weekday)
        : [getIsoWeekday(startDay)]
    );
    const bymonthSet = rule.bymonth ? new Set(rule.bymonth) : null;

    let curWs = baseWs;
    if (!hasCount && windowStartDay.getTime() > startDay.getTime()) {
      const winWs = weekStartForWkst(windowStartDay, rule.wkst);
      const weeksDiff = Math.max(0, Math.floor(dayDiff(winWs, baseWs) / 7));
      const skipWeeks = Math.floor(weeksDiff / rule.interval) * rule.interval;
      curWs = addDays(baseWs, skipWeeks * 7);
    }

    let iterations = 0;
    while (
      !Number.isNaN(curWs.getTime()) &&
      curWs.getTime() <= effectiveEndDay.getTime() &&
      iterations < MAX_RRULE_ITERATIONS
    ) {
      iterations++;
      let weekCands: Date[] = [];
      for (let off = 0; off < 7; off++) {
        const d = addDays(curWs, off);
        if (Number.isNaN(d.getTime())) continue;
        if (!targetWds.has(getIsoWeekday(d))) continue;
        if (bymonthSet && !bymonthSet.has(d.getMonth() + 1)) continue;
        weekCands.push(d);
      }
      weekCands = applyBySetPos(weekCands, rule.bysetpos);
      let stop = false;
      for (const d of weekCands) {
        if (!acceptDay(d)) {
          stop = true;
          break;
        }
      }
      if (stop) break;
      curWs = addDays(curWs, 7 * rule.interval);
    }
    return results;
  }

  if (rule.freq === 'MONTHLY') {
    const startYm = startDay.getFullYear() * 12 + startDay.getMonth();
    const endYm = Math.min(effectiveEndDay.getFullYear() * 12 + effectiveEndDay.getMonth(), 9999 * 12 + 11);
    let curYm = startYm;
    if (!hasCount && windowStartDay.getTime() > startDay.getTime()) {
      const winYm = windowStartDay.getFullYear() * 12 + windowStartDay.getMonth();
      const skipM = Math.floor((winYm - startYm) / rule.interval) * rule.interval;
      curYm = startYm + Math.max(0, skipM);
    }
    const bymonthSet = rule.bymonth ? new Set(rule.bymonth) : null;

    let iterations = 0;
    while (curYm <= endYm && iterations < MAX_RRULE_ITERATIONS) {
      iterations++;
      const y = Math.floor(curYm / 12);
      const m1 = (curYm % 12) + 1;
      if (y < 1 || y > 9999) break;
      if (!bymonthSet || bymonthSet.has(m1)) {
        const cands = getMonthCandidates(
          y,
          m1,
          startDay.getDate(),
          rule.byday,
          rule.bymonthday,
          rule.bysetpos
        );
        let stop = false;
        for (const d of cands) {
          if (!acceptDay(d)) {
            stop = true;
            break;
          }
        }
        if (stop) break;
      }
      curYm += rule.interval;
    }
    return results;
  }

  if (rule.freq === 'YEARLY') {
    const startY = startDay.getFullYear();
    const hasByWeekNo = Boolean(rule.byweekno && rule.byweekno.length > 0);
    const endY = Math.min(effectiveEndDay.getFullYear() + (hasByWeekNo ? 1 : 0), 9999);
    let curY = startY;
    if (!hasCount && windowStartDay.getTime() > startDay.getTime()) {
      const refY = windowStartDay.getFullYear() - (hasByWeekNo ? 1 : 0);
      const skipY = Math.max(0, Math.floor((refY - startY) / rule.interval) * rule.interval);
      curY = startY + skipY;
    }

    let iterations = 0;
    while (curY <= endY && iterations < MAX_RRULE_ITERATIONS) {
      iterations++;
      if (curY < 1 || curY > 9999) break;
      const cands = getYearCandidates(curY, startDay, rule);
      let stop = false;
      for (const d of cands) {
        if (!acceptDay(d)) {
          stop = true;
          break;
        }
      }
      if (stop) break;
      curY += rule.interval;
    }
    return results;
  }

  return results;
}

/**
 * Expands base events + RFC 5545 recurring events (RRULE, EXDATE, RDATE, STATUS) into concrete instances intersecting [rangeStart, rangeEnd].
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
    if (ev.status && ev.status.toUpperCase() === 'CANCELLED') continue;

    const baseStart = parseLocalDateTime(ev.start);
    const baseEnd = parseLocalDateTime(ev.end);
    const durationMs = Math.max(15 * 60000, baseEnd.getTime() - baseStart.getTime());
    const spanDays = Math.max(
      0,
      Math.round(
        (startOfDay(baseEnd).getTime() - startOfDay(baseStart).getTime()) / 86400000
      )
    );

    const exDays = new Set<string>();
    const exDateTimes = new Set<string>();
    for (const rawEx of ev.exdates || []) {
      const val = rawEx.trim();
      if (!val) continue;
      if (val.length === 10) exDays.add(val);
      else {
        exDateTimes.add(val.slice(0, 16));
        exDays.add(val.slice(0, 10));
      }
    }
    const isExcluded = (dt: Date): boolean =>
      exDateTimes.has(toLocalDateTimeInput(dt)) || exDays.has(toDateKey(dt));

    const parsedRule = buildEffectiveParsedRrule(ev);
    const hasRdates = Boolean(ev.rdates && ev.rdates.length > 0);

    if (!parsedRule && !hasRdates) {
      if (baseEnd.getTime() >= rStartMs && baseStart.getTime() <= rEndMs && !isExcluded(baseStart)) {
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
          alarms: ev.alarms,
          isRecurring: false,
          recurrence: ev.recurrence,
          transp: ev.transp,
          categories: ev.categories,
          classification: ev.classification,
          url: ev.url,
          linkedTaskId: ev.linkedTaskId,
        });
      }
      continue;
    }

    const windowStartDay = addDays(startOfDay(rangeStart), -spanDays);
    const windowEndDay = startOfDay(rangeEnd);

    const occStarts: Date[] = [];
    if (parsedRule) {
      occStarts.push(...generateRruleStartDates(baseStart, parsedRule, windowStartDay, windowEndDay));
    } else if (
      startOfDay(baseStart).getTime() >= windowStartDay.getTime() &&
      startOfDay(baseStart).getTime() <= windowEndDay.getTime()
    ) {
      occStarts.push(baseStart);
    }

    for (const rawR of ev.rdates || []) {
      const val = rawR.trim();
      if (!val) continue;
      let rDt = parseLocalDateTime(val);
      if (val.length === 10) {
        rDt = new Date(
          rDt.getFullYear(),
          rDt.getMonth(),
          rDt.getDate(),
          baseStart.getHours(),
          baseStart.getMinutes(),
          0,
          0
        );
      }
      if (
        startOfDay(rDt).getTime() >= windowStartDay.getTime() &&
        startOfDay(rDt).getTime() <= windowEndDay.getTime()
      ) {
        occStarts.push(rDt);
      }
    }

    const seenStarts = new Set<string>();
    for (const occStart of occStarts.sort((a, b) => a.getTime() - b.getTime())) {
      const startKey = toLocalDateTimeInput(occStart);
      if (seenStarts.has(startKey) || isExcluded(occStart)) continue;
      seenStarts.add(startKey);
      const instEnd = new Date(occStart.getTime() + durationMs);
      if (instEnd.getTime() >= rStartMs && occStart.getTime() <= rEndMs) {
        instances.push({
          instanceId: `${ev.id}_${toDateKey(occStart)}`,
          eventId: ev.id,
          calendarId: ev.calendarId,
          title: ev.title,
          description: ev.description,
          location: ev.location,
          start: occStart,
          end: instEnd,
          allDay: ev.allDay,
          reminderMinutes: ev.reminderMinutes,
          alarms: ev.alarms,
          isRecurring: true,
          recurrence: ev.recurrence,
          transp: ev.transp,
          categories: ev.categories,
          classification: ev.classification,
          url: ev.url,
          linkedTaskId: ev.linkedTaskId,
        });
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
    if (inst.transp === 'TRANSPARENT') return false;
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
    (e) => !e.allDay && e.transp !== 'TRANSPARENT'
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

export function isCustomTaskRrule(rec?: RecurrenceRule): boolean {
  if (!rec) return false;
  if (rec.interval && rec.interval > 1) return true;
  if (rec.count !== undefined || rec.until) return true;
  if (!rec.rrule) return false;
  const parsed = parseRruleString(rec.rrule);
  if (!parsed) return true;
  if (parsed.interval !== 1) return true;
  if (parsed.count !== undefined || parsed.until !== undefined) return true;
  if (
    parsed.bymonth?.length ||
    parsed.bymonthday?.length ||
    parsed.byyearday?.length ||
    parsed.byweekno?.length ||
    parsed.bysetpos?.length
  ) {
    return true;
  }
  if (parsed.freq === 'WEEKLY' && parsed.byday?.length) {
    if (parsed.byday.some((b) => b.ordinal !== null)) return true;
    const wds = new Set(parsed.byday.map((b) => b.weekday));
    if (wds.size !== 5 || ![1, 2, 3, 4, 5].every((d) => wds.has(d))) return true;
  } else if (parsed.byday?.length) {
    return true;
  }
  return false;
}

export function formatTaskRecurrenceLabel(task: TaskItem): string {
  const rec = task.recurrence;
  const hasRrule = Boolean(rec?.rrule && rec.rrule.trim());
  const simple = rec?.frequency || 'none';
  if (!hasRrule && simple === 'none') {
    return task.rdates && task.rdates.length > 0 ? 'Zusatztermine' : '';
  }

  const parsed = buildEffectiveParsedRrule(task);
  if (parsed) {
    let base = 'Wiederkehrend';
    if (parsed.freq === 'DAILY') {
      base = parsed.interval === 1 ? 'Täglich' : `Alle ${parsed.interval} Tage`;
    } else if (parsed.freq === 'WEEKLY') {
      const isWeekdays =
        parsed.interval === 1 &&
        Boolean(parsed.byday?.length) &&
        parsed.byday!.every((b) => b.ordinal === null) &&
        new Set(parsed.byday!.map((b) => b.weekday)).size === 5 &&
        [1, 2, 3, 4, 5].every((d) => parsed.byday!.some((b) => b.weekday === d));
      base = isWeekdays
        ? 'Werktags'
        : parsed.interval === 1
          ? 'Wöchentlich'
          : `Alle ${parsed.interval} Wochen`;
    } else if (parsed.freq === 'MONTHLY') {
      base = parsed.interval === 1 ? 'Monatlich' : `Alle ${parsed.interval} Monate`;
    } else if (parsed.freq === 'YEARLY') {
      base = parsed.interval === 1 ? 'Jährlich' : `Alle ${parsed.interval} Jahre`;
    }
    if (parsed.count !== undefined) {
      base += ` (${parsed.count}×)`;
    } else if (parsed.until) {
      base += ` (bis ${pad2(parsed.until.getDate())}.${pad2(parsed.until.getMonth() + 1)}.${parsed.until.getFullYear()})`;
    }
    return base;
  }

  const labels: Record<string, string> = {
    daily: 'Täglich',
    weekdays: 'Werktags',
    weekly: 'Wöchentlich',
    monthly: 'Monatlich',
    yearly: 'Jährlich',
  };
  return labels[simple] || '';
}

export function advanceRecurringTask(
  task: TaskItem,
  todayDate: Date = new Date()
): { advanced: boolean; nextDate?: string; updatedTask: TaskItem } {
  const parsedRule = buildEffectiveParsedRrule(task);
  const rdatesRaw = (task.rdates || []).map((r) => r.trim()).filter(Boolean);
  if (!parsedRule && rdatesRaw.length === 0) {
    return { advanced: false, updatedTask: task };
  }

  const hasStart = Boolean(task.startDate && task.startDate.trim());
  const hasDue = Boolean(task.dueDate && task.dueDate.trim());
  let anchorDay: Date;
  let dueDeltaDays: number | null = null;

  if (hasStart) {
    anchorDay = startOfDay(parseLocalDateTime(task.startDate!.trim()));
    if (hasDue) {
      const dueDay = startOfDay(parseLocalDateTime(task.dueDate!.trim()));
      dueDeltaDays = Math.round((dueDay.getTime() - anchorDay.getTime()) / 86400000);
    }
  } else if (hasDue) {
    anchorDay = startOfDay(parseLocalDateTime(task.dueDate!.trim()));
  } else {
    anchorDay = startOfDay(todayDate);
  }

  const exDays = new Set<string>();
  for (const ex of task.exdates || []) {
    const clean = ex.trim();
    if (clean) exDays.add(clean.slice(0, 10));
  }

  const anchorMs = anchorDay.getTime();
  let rruleDates: Date[] = [];
  if (parsedRule && (parsedRule.count === undefined || parsedRule.count > 1)) {
    const horizonYears = Math.max(5, Math.min(25, parsedRule.interval * 4));
    const winStart = addDays(anchorDay, 1);
    const winEnd = addDays(anchorDay, 366 * horizonYears);
    rruleDates = generateRruleStartDates(anchorDay, parsedRule, winStart, winEnd).map((d) =>
      startOfDay(d)
    );
  }

  const candMap = new Map<string, Date>();
  for (const d of rruleDates) {
    const key = toDateKey(d);
    if (d.getTime() > anchorMs && !exDays.has(key)) {
      candMap.set(key, d);
    }
  }
  for (const rRaw of rdatesRaw) {
    const rDay = startOfDay(parseLocalDateTime(rRaw));
    const key = toDateKey(rDay);
    if (rDay.getTime() > anchorMs && !exDays.has(key)) {
      candMap.set(key, rDay);
    }
  }

  if (candMap.size === 0) {
    return { advanced: false, updatedTask: task };
  }

  const nextDay = Array.from(candMap.values()).sort((a, b) => a.getTime() - b.getTime())[0];
  const nextIso = toDateKey(nextDay);
  const nextMs = nextDay.getTime();

  let nextRecurrence = task.recurrence ? { ...task.recurrence } : undefined;
  if (parsedRule && parsedRule.count !== undefined && nextRecurrence) {
    const skippedBefore = rruleDates.filter((d) => d.getTime() < nextMs).length;
    const newCount = Math.max(1, parsedRule.count - (1 + skippedBefore));
    nextRecurrence.count = newCount;
    if (nextRecurrence.rrule) {
      nextRecurrence.rrule = nextRecurrence.rrule.replace(/\bCOUNT=\d+/i, `COUNT=${newCount}`);
    }
  }

  const keptEx = (task.exdates || []).filter(
    (ex) => startOfDay(parseLocalDateTime(ex.trim())).getTime() > anchorMs
  );
  const keptR = rdatesRaw.filter(
    (rd) => startOfDay(parseLocalDateTime(rd)).getTime() > nextMs
  );

  const updatedTask: TaskItem = {
    ...task,
    startDate: hasStart ? nextIso : task.startDate,
    dueDate: hasStart
      ? dueDeltaDays !== null
        ? toDateKey(addDays(nextDay, dueDeltaDays))
        : task.dueDate
      : nextIso,
    recurrence: nextRecurrence,
    exdates: keptEx.length > 0 ? keptEx : undefined,
    rdates: keptR.length > 0 ? keptR : undefined,
    completed: false,
    status: 'NEEDS-ACTION',
    percentComplete: 0,
    completedAt: undefined,
    scheduledEventId: undefined,
  };

  return { advanced: true, nextDate: nextIso, updatedTask };
}

/* ==================== LEAP YEAR, DST & ASTRONOMICAL SEASONS ==================== */

export interface CalendarSpecialMarker {
  dateKey: string;
  date: Date;
  kind: 'dst' | 'season';
  subkind: 'dst_summer' | 'dst_winter' | 'spring' | 'summer' | 'autumn' | 'winter';
  shortLabel: string;
  label: string;
  timeStr: string;
  detail: string;
  color: string;
}

const MEEUS_SEASON_PERIODIC: ReadonlyArray<readonly [number, number, number]> = [
  [485, 324.96, 1934.136],
  [203, 337.23, 32964.467],
  [199, 342.08, 20.186],
  [182, 27.85, 445267.112],
  [156, 73.14, 45036.886],
  [136, 171.52, 22518.443],
  [77, 222.54, 65928.934],
  [74, 296.72, 3034.906],
  [70, 243.58, 9037.513],
  [58, 119.81, 33718.147],
  [52, 297.17, 150.678],
  [50, 21.02, 2281.226],
  [45, 247.54, 29929.562],
  [44, 325.15, 31555.956],
  [29, 60.93, 4443.417],
  [18, 155.12, 67555.328],
  [17, 288.79, 4562.452],
  [16, 198.04, 62894.029],
  [14, 199.76, 31436.921],
  [12, 95.39, 14577.848],
  [12, 287.11, 31931.756],
  [12, 320.81, 34777.259],
  [9, 227.73, 1222.114],
  [8, 15.45, 16859.074],
];

const seasonMarkerCache = new Map<string, CalendarSpecialMarker[]>();
const dstMarkerCache = new Map<number, CalendarSpecialMarker[]>();

function computeMeeusSeasonUtcDate(year: number, seasonIdx: number): Date {
  const y = (year - 2000) / 1000;
  let jde0: number;
  if (seasonIdx === 0) {
    jde0 = 2451623.80984 + 365242.37404 * y + 0.05169 * y ** 2 - 0.00411 * y ** 3 - 0.00057 * y ** 4;
  } else if (seasonIdx === 1) {
    jde0 = 2451716.56767 + 365241.62603 * y + 0.00325 * y ** 2 + 0.00888 * y ** 3 - 0.0003 * y ** 4;
  } else if (seasonIdx === 2) {
    jde0 = 2451810.21715 + 365242.01767 * y - 0.11575 * y ** 2 + 0.00337 * y ** 3 + 0.00078 * y ** 4;
  } else {
    jde0 = 2451900.05952 + 365242.74049 * y - 0.06223 * y ** 2 - 0.00823 * y ** 3 + 0.00032 * y ** 4;
  }
  const t = (jde0 - 2451545.0) / 36525.0;
  const w = 35999.373 * t - 2.47;
  const toRad = Math.PI / 180;
  const deltaL = 1 + 0.0334 * Math.cos(w * toRad) + 0.0007 * Math.cos(2 * w * toRad);
  let sSum = 0;
  for (const [amp, bDeg, cDeg] of MEEUS_SEASON_PERIODIC) {
    sSum += amp * Math.cos((bDeg + cDeg * t) * toRad);
  }
  const jde = jde0 + (0.00001 * sSum) / deltaL;
  const unixMs = ((jde - 2440587.5) * 86400 - 69.2) * 1000;
  return new Date(unixMs);
}

export function getSeasonsForYear(
  year: number,
  southernHemisphere = false
): CalendarSpecialMarker[] {
  const cacheKey = `${year}_${southernHemisphere ? 'S' : 'N'}`;
  const cached = seasonMarkerCache.get(cacheKey);
  if (cached) return cached;

  const defs: Array<{
    subkind: 'spring' | 'summer' | 'autumn' | 'winter';
    shortLabel: string;
    label: string;
    color: string;
  }> = southernHemisphere
    ? [
        { subkind: 'autumn', shortLabel: 'Herbst', label: 'Herbstanfang', color: '#EA580C' },
        { subkind: 'winter', shortLabel: 'Winter', label: 'Winteranfang', color: '#0284C7' },
        { subkind: 'spring', shortLabel: 'Frühling', label: 'Frühlingsanfang', color: '#16A34A' },
        { subkind: 'summer', shortLabel: 'Sommer', label: 'Sommeranfang', color: '#D97706' },
      ]
    : [
        { subkind: 'spring', shortLabel: 'Frühling', label: 'Frühlingsanfang', color: '#16A34A' },
        { subkind: 'summer', shortLabel: 'Sommer', label: 'Sommeranfang', color: '#D97706' },
        { subkind: 'autumn', shortLabel: 'Herbst', label: 'Herbstanfang', color: '#EA580C' },
        { subkind: 'winter', shortLabel: 'Winter', label: 'Winteranfang', color: '#0284C7' },
      ];

  const out: CalendarSpecialMarker[] = defs.map((def, idx) => {
    const dt = computeMeeusSeasonUtcDate(year, idx);
    const localDay = new Date(dt.getFullYear(), dt.getMonth(), dt.getDate());
    const hhmm = `${pad2(dt.getHours())}:${pad2(dt.getMinutes())}`;
    return {
      dateKey: toDateKey(localDay),
      date: localDay,
      kind: 'season',
      subkind: def.subkind,
      shortLabel: def.shortLabel,
      label: def.label,
      timeStr: `${hhmm} Uhr`,
      detail: `Astronomischer ${def.label} (${hhmm} Uhr)`,
      color: def.color,
    };
  });

  seasonMarkerCache.set(cacheKey, out);
  return out;
}

function getLastSundayOfMonth(year: number, monthIndex: number): Date {
  const lastDay = new Date(year, monthIndex + 1, 0);
  const diff = lastDay.getDay(); // 0 = Sunday
  return new Date(year, monthIndex, lastDay.getDate() - diff);
}

export function getDstTransitionsForYear(year: number): CalendarSpecialMarker[] {
  const cached = dstMarkerCache.get(year);
  if (cached) return cached;

  const out: CalendarSpecialMarker[] = [];
  const totalDays = isLeapYear(year) ? 366 : 365;
  let prevOffset = new Date(year, 0, 1, 0, 0, 0, 0).getTimezoneOffset();

  for (let i = 0; i < totalDays; i++) {
    const curDay = new Date(year, 0, 1 + i, 0, 0, 0, 0);
    const nextDay = new Date(year, 0, 2 + i, 0, 0, 0, 0);
    const nextOffset = nextDay.getTimezoneOffset();
    if (nextOffset !== prevOffset) {
      // Positive deltaMin = clocks moved forward (Sommerzeit)
      const deltaMin = prevOffset - nextOffset;
      const startMs = curDay.getTime();
      let beforeHhmm = '';
      let afterHhmm = '';
      for (let m = 0; m <= 26 * 60; m += 15) {
        const probe = new Date(startMs + m * 60000);
        if (probe.getTimezoneOffset() === nextOffset) {
          const prev = new Date(probe.getTime() - 60000);
          const beforeMin = (prev.getHours() * 60 + prev.getMinutes() + 1) % (24 * 60);
          beforeHhmm = `${pad2(Math.floor(beforeMin / 60))}:${pad2(beforeMin % 60)}`;
          afterHhmm = `${pad2(probe.getHours())}:${pad2(probe.getMinutes())}`;
          break;
        }
      }
      const absMin = Math.abs(deltaMin);
      const hrs = Math.floor(absMin / 60);
      const rem = absMin % 60;
      const shiftTxt = rem === 0 ? `${hrs} Std.` : `${hrs} Std. ${rem} Min.`;
      const timeSpan = beforeHhmm && afterHhmm ? `${beforeHhmm} → ${afterHhmm} Uhr, ` : '';

      if (deltaMin > 0) {
        out.push({
          dateKey: toDateKey(curDay),
          date: curDay,
          kind: 'dst',
          subkind: 'dst_summer',
          shortLabel: 'Sommerzeit',
          label: `Zeitumstellung · Sommerzeit (+${shiftTxt})`,
          timeStr: `+${shiftTxt}`,
          detail: `Zeitumstellung auf Sommerzeit (${timeSpan}+${shiftTxt} vorstellen)`,
          color: '#6366F1',
        });
      } else {
        out.push({
          dateKey: toDateKey(curDay),
          date: curDay,
          kind: 'dst',
          subkind: 'dst_winter',
          shortLabel: 'Winterzeit',
          label: `Zeitumstellung · Winterzeit (−${shiftTxt})`,
          timeStr: `−${shiftTxt}`,
          detail: `Zeitumstellung auf Winterzeit (${timeSpan}−${shiftTxt} zurückstellen)`,
          color: '#6366F1',
        });
      }
    }
    prevOffset = nextOffset;
  }

  // Fallback fuer UTC/Zeitzonen ohne DST: EU/MEZ-MESZ-Regel (letzter Sonntag im Maerz/Oktober)
  if (out.length === 0) {
    const springDay = getLastSundayOfMonth(year, 2);
    const autumnDay = getLastSundayOfMonth(year, 9);
    out.push(
      {
        dateKey: toDateKey(springDay),
        date: springDay,
        kind: 'dst',
        subkind: 'dst_summer',
        shortLabel: 'Sommerzeit',
        label: 'Zeitumstellung · Sommerzeit (+1 Std.)',
        timeStr: '+1 Std.',
        detail: 'Zeitumstellung auf Sommerzeit (02:00 → 03:00 Uhr, +1 Std. vorstellen)',
        color: '#6366F1',
      },
      {
        dateKey: toDateKey(autumnDay),
        date: autumnDay,
        kind: 'dst',
        subkind: 'dst_winter',
        shortLabel: 'Winterzeit',
        label: 'Zeitumstellung · Winterzeit (−1 Std.)',
        timeStr: '−1 Std.',
        detail: 'Zeitumstellung auf Winterzeit (03:00 → 02:00 Uhr, −1 Std. zurückstellen)',
        color: '#6366F1',
      }
    );
  }

  dstMarkerCache.set(year, out);
  return out;
}

export function getCalendarMarkersByDateKey(
  years: number[],
  showDst: boolean,
  showSeasons: boolean,
  southernHemisphere = false
): Map<string, CalendarSpecialMarker[]> {
  const byKey = new Map<string, CalendarSpecialMarker[]>();
  if (!showDst && !showSeasons) return byKey;
  const uniqueYears = Array.from(new Set(years)).sort((a, b) => a - b);
  for (const yr of uniqueYears) {
    if (showDst) {
      for (const m of getDstTransitionsForYear(yr)) {
        const list = byKey.get(m.dateKey) || [];
        list.push(m);
        byKey.set(m.dateKey, list);
      }
    }
    if (showSeasons) {
      for (const m of getSeasonsForYear(yr, southernHemisphere)) {
        const list = byKey.get(m.dateKey) || [];
        list.push(m);
        byKey.set(m.dateKey, list);
      }
    }
  }
  return byKey;
}

