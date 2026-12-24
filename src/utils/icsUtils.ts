import {
  AlarmAction,
  AttendeePartstat,
  AttendeeRole,
  CalendarAlarm,
  CalendarAttachment,
  CalendarEvent,
  CalendarSource,
  EventAttendee,
  EventOrganizer,
  EventTransparency,
  RecurrenceFrequency,
  RecurrenceRule,
  TaskItem,
  TaskPriority,
  TaskStatus,
} from '../types/clockenstein';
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

const TASK_PRIORITY_TO_ICS: Record<TaskPriority, number> = {
  high: 1,
  medium: 5,
  low: 9,
};

function icsPriorityToTask(raw: string): TaskPriority {
  const num = Number.parseInt(raw.trim(), 10);
  if (Number.isNaN(num) || num === 0 || num === 5) return 'medium';
  if (num >= 1 && num <= 4) return 'high';
  if (num >= 6 && num <= 9) return 'low';
  return 'medium';
}

const MANAGED_VEVENT_PROPS = new Set([
  'UID',
  'DTSTAMP',
  'SUMMARY',
  'LOCATION',
  'DESCRIPTION',
  'STATUS',
  'DTSTART',
  'DTEND',
  'DURATION',
  'RRULE',
  'RECURRENCE-ID',
  'EXDATE',
  'RDATE',
  'CATEGORIES',
  'CLASS',
  'TRANSP',
  'URL',
  'RESOURCES',
  'SEQUENCE',
  'CREATED',
  'LAST-MODIFIED',
  'ORGANIZER',
  'ATTENDEE',
  'ATTACH',
]);

const MANAGED_VTODO_PROPS = new Set([
  'UID',
  'DTSTAMP',
  'SUMMARY',
  'DESCRIPTION',
  'PRIORITY',
  'STATUS',
  'PERCENT-COMPLETE',
  'COMPLETED',
  'DTSTART',
  'DUE',
  'DURATION',
  'RRULE',
  'EXDATE',
  'RDATE',
  'CATEGORIES',
  'CLASS',
  'URL',
  'RESOURCES',
  'SEQUENCE',
  'CREATED',
  'LAST-MODIFIED',
  'ORGANIZER',
  'ATTENDEE',
  'ATTACH',
]);

const MANAGED_VALARM_PROPS = new Set([
  'ACTION',
  'TRIGGER',
  'DESCRIPTION',
  'SUMMARY',
  'ATTENDEE',
  'REPEAT',
  'DURATION',
]);

export function nowUtcIcsStamp(): string {
  return formatUtcIcsDateTime(new Date());
}

export function toUtcIcsStamp(raw?: string): string | undefined {
  const clean = (raw || '').trim();
  if (!clean) return undefined;
  if (/^\d{8}T\d{6}Z$/.test(clean)) return clean;
  if (/^\d{8}T\d{6}$/.test(clean)) return `${clean}Z`;
  const parsed = new Date(clean);
  if (!Number.isNaN(parsed.getTime())) {
    return formatUtcIcsDateTime(parsed);
  }
  return undefined;
}

export function splitEscapedList(raw: string): string[] {
  const parts: string[] = [];
  let buf = '';
  let i = 0;
  while (i < raw.length) {
    const ch = raw[i];
    if (ch === '\\' && i + 1 < raw.length) {
      buf += ch + raw[i + 1];
      i += 2;
      continue;
    }
    if (ch === ',') {
      parts.push(buf);
      buf = '';
      i += 1;
      continue;
    }
    buf += ch;
    i += 1;
  }
  parts.push(buf);

  const out: string[] = [];
  const seen = new Set<string>();
  for (const part of parts) {
    const clean = unescapeIcsText(part).trim();
    if (!clean) continue;
    const key = clean.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      out.push(clean);
    }
  }
  return out;
}

export function parseTagListInput(raw: string): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  for (const tok of raw.split(/[,;]/)) {
    const clean = tok.trim();
    if (!clean) continue;
    const key = clean.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      out.push(clean);
    }
  }
  return out;
}

export function isSafeHttpUrl(raw?: string): boolean {
  const clean = (raw || '').trim();
  if (!clean) return false;
  try {
    const parsed = new URL(clean);
    return (parsed.protocol === 'http:' || parsed.protocol === 'https:') && Boolean(parsed.hostname);
  } catch {
    return false;
  }
}

const VALID_PARTSTATS = new Set<AttendeePartstat>([
  'NEEDS-ACTION',
  'ACCEPTED',
  'DECLINED',
  'TENTATIVE',
  'DELEGATED',
]);

const VALID_ROLES = new Set<AttendeeRole>([
  'CHAIR',
  'REQ-PARTICIPANT',
  'OPT-PARTICIPANT',
  'NON-PARTICIPANT',
]);

function formatIcsParamValue(raw: string): string {
  const clean = raw.replace(/[\r\n]/g, '').replace(/"/g, "'").trim();
  if (/[:;,\s]/.test(clean)) return `"${clean}"`;
  return clean;
}

function stripMailto(uri: string): string {
  const clean = uri.trim();
  return clean.toLowerCase().startsWith('mailto:') ? clean.slice(7).trim() : clean;
}

function ensureMailtoUri(addrOrUri: string): string {
  const clean = addrOrUri.replace(/[\r\n]/g, '').trim();
  if (!clean) return '';
  if (clean.includes(':') && !clean.startsWith('@')) return clean;
  return `mailto:${clean}`;
}

export function parseOrganizerLine(
  params: Record<string, string>,
  value: string
): EventOrganizer | null {
  const rawUri = value.trim();
  if (!rawUri) return null;
  const email = stripMailto(rawUri);
  const org: EventOrganizer = { email, uri: rawUri };
  if (params.CN && params.CN.trim()) org.cn = params.CN.trim();
  const extra: Record<string, string> = {};
  for (const [k, v] of Object.entries(params)) {
    if (k !== 'CN' && v !== '') extra[k] = v;
  }
  if (Object.keys(extra).length > 0) org.extraParams = extra;
  return org;
}

export function parseAttendeeLine(
  params: Record<string, string>,
  value: string
): EventAttendee | null {
  const rawUri = value.trim();
  if (!rawUri) return null;
  const email = stripMailto(rawUri);
  const rawPs = (params.PARTSTAT || '').trim().toUpperCase() as AttendeePartstat;
  const rawRole = (params.ROLE || '').trim().toUpperCase() as AttendeeRole;
  const att: EventAttendee = {
    email,
    uri: rawUri,
    partstat: VALID_PARTSTATS.has(rawPs) ? rawPs : 'NEEDS-ACTION',
    role: VALID_ROLES.has(rawRole) ? rawRole : 'REQ-PARTICIPANT',
  };
  if (params.CN && params.CN.trim()) att.cn = params.CN.trim();
  const rsvpRaw = (params.RSVP || '').trim().toUpperCase();
  if (rsvpRaw === 'TRUE') att.rsvp = true;
  else if (rsvpRaw === 'FALSE') att.rsvp = false;
  if (params.CUTYPE && params.CUTYPE.trim()) att.cutype = params.CUTYPE.trim().toUpperCase();
  const managed = new Set(['CN', 'PARTSTAT', 'ROLE', 'RSVP', 'CUTYPE']);
  const extra: Record<string, string> = {};
  for (const [k, v] of Object.entries(params)) {
    if (!managed.has(k) && v !== '') extra[k] = v;
  }
  if (Object.keys(extra).length > 0) att.extraParams = extra;
  return att;
}

export function parseAttachLine(
  params: Record<string, string>,
  value: string,
  rawLine: string
): CalendarAttachment | null {
  const val = value.trim();
  if (!val) return null;
  const valType = (params.VALUE || '').trim().toUpperCase();
  const encoding = (params.ENCODING || '').trim().toUpperCase();
  const fmttype = (params.FMTTYPE || '').trim();
  const filename = (params.FILENAME || params['X-APPLE-FILENAME'] || '').trim();
  const isBinary = valType === 'BINARY' || encoding === 'BASE64';

  const att: CalendarAttachment = {
    id: `att_${Math.random().toString(36).slice(2, 8)}`,
  };
  if (filename) att.filename = filename;
  if (fmttype) att.fmttype = fmttype;
  if (isBinary) {
    att.isBinary = true;
    const cleanRaw = sanitizeRawIcsLine(rawLine);
    if (cleanRaw) att.rawLine = cleanRaw;
  } else {
    att.uri = val;
    const extra: Record<string, string> = {};
    for (const [k, v] of Object.entries(params)) {
      if (k !== 'FMTTYPE' && k !== 'FILENAME' && v !== '') extra[k] = v;
    }
    if (Object.keys(extra).length > 0) att.extraParams = extra;
  }
  return att;
}

function formatOrganizerLine(org: EventOrganizer): string | null {
  const uri = ensureMailtoUri(org.uri || org.email || '');
  if (!uri) return null;
  const paramParts: string[] = [];
  if (org.cn && org.cn.trim()) {
    paramParts.push(`CN=${formatIcsParamValue(org.cn)}`);
  }
  if (org.extraParams) {
    for (const [k, v] of Object.entries(org.extraParams)) {
      const kn = k.trim().toUpperCase();
      if (kn && kn !== 'CN' && v.trim()) {
        paramParts.push(`${kn}=${formatIcsParamValue(v)}`);
      }
    }
  }
  const head = paramParts.length > 0 ? `ORGANIZER;${paramParts.join(';')}` : 'ORGANIZER';
  return `${head}:${uri}`;
}

function formatAttendeeLine(att: EventAttendee): string | null {
  const uri = ensureMailtoUri(att.uri || att.email || '');
  if (!uri) return null;
  const paramParts: string[] = [];
  const cutype = (att.cutype || 'INDIVIDUAL').trim().toUpperCase();
  if (cutype) paramParts.push(`CUTYPE=${formatIcsParamValue(cutype)}`);
  const role: AttendeeRole = att.role && VALID_ROLES.has(att.role) ? att.role : 'REQ-PARTICIPANT';
  paramParts.push(`ROLE=${role}`);
  const ps: AttendeePartstat =
    att.partstat && VALID_PARTSTATS.has(att.partstat) ? att.partstat : 'NEEDS-ACTION';
  paramParts.push(`PARTSTAT=${ps}`);
  if (typeof att.rsvp === 'boolean') {
    paramParts.push(`RSVP=${att.rsvp ? 'TRUE' : 'FALSE'}`);
  }
  if (att.cn && att.cn.trim()) {
    paramParts.push(`CN=${formatIcsParamValue(att.cn)}`);
  }
  if (att.extraParams) {
    const managed = new Set(['CN', 'PARTSTAT', 'ROLE', 'RSVP', 'CUTYPE']);
    for (const [k, v] of Object.entries(att.extraParams)) {
      const kn = k.trim().toUpperCase();
      if (kn && !managed.has(kn) && v.trim()) {
        paramParts.push(`${kn}=${formatIcsParamValue(v)}`);
      }
    }
  }
  return `ATTENDEE;${paramParts.join(';')}:${uri}`;
}

function formatAttachLine(attach: CalendarAttachment): string | null {
  if (attach.isBinary) {
    return attach.rawLine ? sanitizeRawIcsLine(attach.rawLine) : null;
  }
  const uri = (attach.uri || '').replace(/[\r\n]/g, '').trim();
  if (!uri) return null;
  const paramParts: string[] = [];
  if (attach.fmttype && attach.fmttype.trim()) {
    paramParts.push(`FMTTYPE=${formatIcsParamValue(attach.fmttype)}`);
  }
  if (attach.filename && attach.filename.trim()) {
    paramParts.push(`FILENAME=${formatIcsParamValue(attach.filename)}`);
  }
  if (attach.extraParams) {
    for (const [k, v] of Object.entries(attach.extraParams)) {
      const kn = k.trim().toUpperCase();
      if (kn && kn !== 'FMTTYPE' && kn !== 'FILENAME' && v.trim()) {
        paramParts.push(`${kn}=${formatIcsParamValue(v)}`);
      }
    }
  }
  const head = paramParts.length > 0 ? `ATTACH;${paramParts.join(';')}` : 'ATTACH';
  return `${head}:${uri}`;
}

export function parsePersonInput(raw: string): { cn: string; email: string } | null {
  const text = (raw || '').trim();
  if (!text) return null;
  const m = text.match(/^(.*?)\s*<([^<>\s]+@[^<>\s]+)>$/);
  if (m) {
    return { cn: m[1].trim().replace(/^"|"$/g, ''), email: m[2].trim() };
  }
  const clean = stripMailto(text);
  if (clean.includes('@') && !/\s/.test(clean)) {
    return { cn: '', email: clean };
  }
  return null;
}

export function deriveAttachmentLabel(attach: CalendarAttachment): string {
  if (attach.filename && attach.filename.trim()) return attach.filename.trim();
  if (attach.isBinary) {
    return attach.fmttype ? `Eingebettete Datei (${attach.fmttype})` : 'Eingebettete Datei';
  }
  const uri = (attach.uri || '').trim();
  if (uri) {
    const cleanPath = uri.split('?')[0].split('#')[0].replace(/\/+$/, '');
    const last = cleanPath.split('/').pop() || '';
    if (last && last !== 'http:' && last !== 'https:') return last;
    return uri;
  }
  return 'Anhang';
}

export function getEffectiveInvitations(item: {
  organizer?: EventOrganizer;
  attendees?: EventAttendee[];
  extraIcsLines?: string[];
}): { organizer?: EventOrganizer; attendees: EventAttendee[] } {
  const hasNativeOrg = item.organizer !== undefined;
  let organizer: EventOrganizer | undefined = item.organizer ? { ...item.organizer } : undefined;
  const hasNativeAtt = Array.isArray(item.attendees);
  const attendees: EventAttendee[] = hasNativeAtt
    ? (item.attendees || []).map((a) => ({ ...a }))
    : [];

  if (!hasNativeOrg || !hasNativeAtt) {
    for (const raw of item.extraIcsLines || []) {
      const parsed = splitContentLine(raw);
      if (!parsed) continue;
      if (parsed.name === 'ORGANIZER' && !hasNativeOrg && !organizer) {
        const parsedOrg = parseOrganizerLine(parsed.params, parsed.value);
        if (parsedOrg) organizer = parsedOrg;
      } else if (parsed.name === 'ATTENDEE' && !hasNativeAtt) {
        const parsedAtt = parseAttendeeLine(parsed.params, parsed.value);
        if (parsedAtt) attendees.push(parsedAtt);
      }
    }
  }
  return { organizer, attendees };
}

export function getEffectiveAttachments(item: {
  attachments?: CalendarAttachment[];
  extraIcsLines?: string[];
}): CalendarAttachment[] {
  if (Array.isArray(item.attachments)) {
    return item.attachments.map((a) => ({ ...a }));
  }
  const out: CalendarAttachment[] = [];
  for (const raw of item.extraIcsLines || []) {
    const parsed = splitContentLine(raw);
    if (!parsed || parsed.name !== 'ATTACH') continue;
    const att = parseAttachLine(parsed.params, parsed.value, raw);
    if (att) out.push(att);
  }
  return out;
}

export function findSelfAttendeeIndex(
  attendees: EventAttendee[],
  source?: CalendarSource
): number {
  if (!attendees.length || !source) return -1;
  const candidates = new Set<string>();
  for (const raw of [source.accountEmail, source.username]) {
    const clean = (raw || '').trim().toLowerCase();
    if (clean && clean.includes('@')) candidates.add(clean);
  }
  if (candidates.size === 0) return -1;
  return attendees.findIndex((a) => candidates.has((a.email || '').trim().toLowerCase()));
}

export function stripManagedExtraLines(
  extraLines?: string[],
  isTask = false
): string[] | undefined {
  if (!extraLines || extraLines.length === 0) return undefined;
  const managed = isTask ? MANAGED_VTODO_PROPS : MANAGED_VEVENT_PROPS;
  const kept: string[] = [];
  for (const raw of extraLines) {
    const clean = sanitizeRawIcsLine(raw);
    if (!clean) continue;
    const parsed = splitContentLine(clean);
    if (parsed && managed.has(parsed.name)) continue;
    kept.push(clean);
  }
  return kept.length > 0 ? kept : undefined;
}

export interface EffectiveItemMetadata {
  categories: string[];
  classification: string;
  transp: EventTransparency;
  url: string;
  resources: string[];
  sequence?: number;
  createdAt?: string;
  lastModified?: string;
}

export function getEffectiveMetadata(
  item: {
    categories?: string[];
    classification?: string;
    transp?: EventTransparency;
    url?: string;
    resources?: string[];
    sequence?: number;
    createdAt?: string;
    lastModified?: string;
    extraIcsLines?: string[];
  },
  isTask = false
): EffectiveItemMetadata {
  const cats: string[] = [];
  const seenCats = new Set<string>();
  const addCat = (val: string) => {
    const clean = val.trim();
    if (!clean) return;
    const k = clean.toLowerCase();
    if (!seenCats.has(k)) {
      seenCats.add(k);
      cats.push(clean);
    }
  };
  for (const c of item.categories || []) addCat(c);

  const res: string[] = [];
  const seenRes = new Set<string>();
  const addRes = (val: string) => {
    const clean = val.trim();
    if (!clean) return;
    const k = clean.toLowerCase();
    if (!seenRes.has(k)) {
      seenRes.add(k);
      res.push(clean);
    }
  };
  for (const r of item.resources || []) addRes(r);

  let classification = (item.classification || '').trim().toUpperCase();
  let transp: EventTransparency = item.transp === 'TRANSPARENT' ? 'TRANSPARENT' : 'OPAQUE';
  let hasExplicitTransp = Boolean(item.transp);
  let url = (item.url || '').trim();
  let sequence = typeof item.sequence === 'number' && item.sequence >= 0 ? Math.floor(item.sequence) : undefined;
  let createdAt = toUtcIcsStamp(item.createdAt);
  let lastModified = toUtcIcsStamp(item.lastModified);

  for (const raw of item.extraIcsLines || []) {
    const parsed = splitContentLine(raw);
    if (!parsed) continue;
    const { name, value } = parsed;
    if (name === 'CATEGORIES' && item.categories === undefined) {
      for (const c of splitEscapedList(value)) addCat(c);
    } else if (name === 'RESOURCES' && item.resources === undefined) {
      for (const r of splitEscapedList(value)) addRes(r);
    } else if (name === 'CLASS' && !classification) {
      classification = value.trim().toUpperCase();
    } else if (!isTask && name === 'TRANSP' && !hasExplicitTransp) {
      const tv = value.trim().toUpperCase();
      if (tv === 'TRANSPARENT' || tv === 'OPAQUE') {
        transp = tv;
        hasExplicitTransp = true;
      }
    } else if (name === 'URL' && !url) {
      url = value.trim();
    } else if (name === 'SEQUENCE' && sequence === undefined) {
      const n = Number.parseInt(value.trim(), 10);
      if (!Number.isNaN(n) && n >= 0) sequence = n;
    } else if (name === 'CREATED' && !createdAt) {
      createdAt = toUtcIcsStamp(value);
    } else if (name === 'LAST-MODIFIED' && !lastModified) {
      lastModified = toUtcIcsStamp(value);
    }
  }

  return {
    categories: cats,
    classification,
    transp,
    url,
    resources: res,
    sequence,
    createdAt,
    lastModified,
  };
}

export function touchSyncMetadata<
  T extends {
    sequence?: number;
    createdAt?: string;
    lastModified?: string;
    extraIcsLines?: string[];
  },
>(
  item: T,
  options: { isNew?: boolean; prev?: Partial<T>; isTask?: boolean } = {}
): T {
  const { isNew = false, prev, isTask = false } = options;
  const stamp = nowUtcIcsStamp();
  const prevMeta = prev ? getEffectiveMetadata(prev, isTask) : undefined;
  const curMeta = getEffectiveMetadata(item, isTask);

  let nextSeq: number;
  if (isNew) {
    nextSeq = 0;
  } else {
    const baseSeq = prevMeta?.sequence ?? curMeta.sequence ?? 0;
    nextSeq = baseSeq + 1;
  }

  const preservedCreated = prev?.createdAt || item.createdAt || prevMeta?.createdAt || curMeta.createdAt;
  const nextCreated = preservedCreated || (isTask ? new Date().toISOString() : stamp);

  return {
    ...item,
    sequence: nextSeq,
    createdAt: nextCreated,
    lastModified: stamp,
    extraIcsLines: stripManagedExtraLines(item.extraIcsLines, isTask),
  };
}

function sanitizeRawIcsLine(rawLine: string): string | null {
  if (typeof rawLine !== 'string') return null;
  const clean = rawLine.replace(/[\r\n]/g, '').trim();
  if (!clean) return null;
  const parsed = splitContentLine(clean);
  if (!parsed || !parsed.name) return null;
  return clean;
}

function appendExtraIcsLines(
  lines: string[],
  extraLines: string[] | undefined,
  managedProps: Set<string>,
  skipParentRelatedTo = false
): void {
  if (!extraLines || extraLines.length === 0) return;
  for (const raw of extraLines) {
    const clean = sanitizeRawIcsLine(raw);
    if (!clean) continue;
    const parsed = splitContentLine(clean);
    if (!parsed) continue;
    if (parsed.name === 'BEGIN' || parsed.name === 'END' || managedProps.has(parsed.name)) {
      continue;
    }
    if (
      skipParentRelatedTo &&
      parsed.name === 'RELATED-TO' &&
      (parsed.params.RELTYPE || 'PARENT').toUpperCase() === 'PARENT'
    ) {
      continue;
    }
    lines.push(foldIcsLine(clean));
  }
}

function appendExtraIcsBlocks(
  lines: string[],
  blocks: string[][] | undefined,
  skipValarm = false
): void {
  if (!blocks || blocks.length === 0) return;
  for (const block of blocks) {
    if (!Array.isArray(block) || block.length < 2) continue;
    const cleaned: string[] = [];
    for (const raw of block) {
      const clean = sanitizeRawIcsLine(raw);
      if (clean) cleaned.push(clean);
    }
    if (
      cleaned.length >= 2 &&
      cleaned[0].toUpperCase().startsWith('BEGIN:') &&
      cleaned[cleaned.length - 1].toUpperCase().startsWith('END:')
    ) {
      if (skipValarm && cleaned[0].toUpperCase() === 'BEGIN:VALARM') {
        continue;
      }
      for (const cl of cleaned) {
        lines.push(foldIcsLine(cl));
      }
    }
  }
}

export function formatIcsDurationMinutes(offsetMinutes: number): string {
  if (offsetMinutes === 0) return 'PT0S';
  const sign = offsetMinutes < 0 ? '-' : '';
  const total = Math.abs(Math.round(offsetMinutes));
  if (total % 1440 === 0) return `${sign}P${total / 1440}D`;
  if (total % 60 === 0) return `${sign}PT${total / 60}H`;
  return `${sign}PT${total}M`;
}

export function parseValarmBlock(
  block: string[],
  vtimezones: Map<string, number> = new Map()
): CalendarAlarm | null {
  if (block.length < 3) return null;
  if (block[0].toUpperCase() !== 'BEGIN:VALARM' || block[block.length - 1].toUpperCase() !== 'END:VALARM') {
    return null;
  }

  let action: AlarmAction = 'DISPLAY';
  let triggerType: 'relative' | 'absolute' = 'relative';
  let offsetMinutes = 0;
  let related: 'START' | 'END' = 'START';
  let absoluteAt = '';
  let hasTrigger = false;
  let description = '';
  let summary = '';
  const attendees: string[] = [];
  let repeatVal: number | undefined;
  let repeatDurMins: number | undefined;
  const extraLines: string[] = [];

  for (let i = 1; i < block.length - 1; i++) {
    const raw = block[i];
    const parsed = splitContentLine(raw);
    if (!parsed) continue;
    const { name, params, value } = parsed;
    if (name === 'BEGIN' || name === 'END') continue;

    if (name === 'ACTION') {
      const act = value.trim().toUpperCase();
      if (act === 'DISPLAY' || act === 'EMAIL' || act === 'AUDIO') {
        action = act;
      }
    } else if (name === 'TRIGGER') {
      const valType = (params.VALUE || '').toUpperCase();
      const relParam = (params.RELATED || '').toUpperCase();
      const trimmedVal = value.trim();
      if (
        valType === 'DATE-TIME' ||
        (!trimmedVal.toUpperCase().startsWith('-') &&
          !trimmedVal.toUpperCase().startsWith('+') &&
          !trimmedVal.toUpperCase().startsWith('P') &&
          /^\d{8}T\d{6}/.test(trimmedVal))
      ) {
        const dtParsed = parseIcsDate(trimmedVal, params.TZID, vtimezones);
        if (dtParsed) {
          triggerType = 'absolute';
          absoluteAt = toLocalDateTimeInput(dtParsed.date);
          hasTrigger = true;
        }
      } else {
        const durMs = parseIcsDurationMs(trimmedVal);
        if (durMs !== null) {
          triggerType = 'relative';
          offsetMinutes = Math.round(durMs / 60000);
          related = relParam === 'END' ? 'END' : 'START';
          hasTrigger = true;
        }
      }
    } else if (name === 'DESCRIPTION') {
      description = unescapeIcsText(value);
    } else if (name === 'SUMMARY') {
      summary = unescapeIcsText(value);
    } else if (name === 'ATTENDEE') {
      if (Object.keys(params).length > 0) {
        const cleanAtt = sanitizeRawIcsLine(raw);
        if (cleanAtt) attendees.push(cleanAtt);
      } else if (value.trim()) {
        attendees.push(value.trim());
      }
    } else if (name === 'REPEAT') {
      const rv = Number.parseInt(value.trim(), 10);
      if (!Number.isNaN(rv) && rv >= 1) repeatVal = rv;
    } else if (name === 'DURATION') {
      const durMs = parseIcsDurationMs(value);
      if (durMs !== null && durMs > 0) {
        repeatDurMins = Math.max(1, Math.round(durMs / 60000));
      }
    } else {
      const clean = sanitizeRawIcsLine(raw);
      if (clean) extraLines.push(clean);
    }
  }

  if (!hasTrigger) return null;

  const alarm: CalendarAlarm = {
    id: `al_${Math.random().toString(36).slice(2, 8)}`,
    action,
    triggerType,
  };
  if (triggerType === 'absolute') {
    alarm.absoluteAt = absoluteAt;
  } else {
    alarm.offsetMinutes = offsetMinutes;
    alarm.related = related;
  }
  if (description) alarm.description = description;
  if (summary) alarm.summary = summary;
  if (attendees.length > 0) alarm.attendees = attendees;
  if (repeatVal !== undefined && repeatDurMins !== undefined) {
    alarm.repeat = repeatVal;
    alarm.repeatDurationMinutes = repeatDurMins;
  }
  if (extraLines.length > 0) alarm.extraLines = extraLines;
  return alarm;
}

export function deriveLegacyReminderMinutes(alarms: CalendarAlarm[]): number | undefined {
  for (const al of alarms) {
    if (
      al.action === 'DISPLAY' &&
      al.triggerType === 'relative' &&
      (al.related || 'START') === 'START' &&
      typeof al.offsetMinutes === 'number' &&
      al.offsetMinutes <= 0
    ) {
      return Math.abs(al.offsetMinutes);
    }
  }
  return undefined;
}

export function getEffectiveAlarms(
  item: {
    alarms?: CalendarAlarm[];
    reminderMinutes?: number;
    extraIcsSubcomponents?: string[][];
  },
  isTask = false
): CalendarAlarm[] {
  if (Array.isArray(item.alarms)) {
    return item.alarms.map((a) => ({ ...a }));
  }
  const derived: CalendarAlarm[] = [];
  if (!isTask && typeof item.reminderMinutes === 'number' && item.reminderMinutes >= 0) {
    derived.push({
      id: `al_leg_${item.reminderMinutes}`,
      action: 'DISPLAY',
      triggerType: 'relative',
      offsetMinutes: -Math.round(item.reminderMinutes),
      related: 'START',
    });
  }
  for (const blk of item.extraIcsSubcomponents || []) {
    if (Array.isArray(blk) && blk.length > 0 && blk[0].trim().toUpperCase() === 'BEGIN:VALARM') {
      const parsed = parseValarmBlock(blk);
      if (parsed) derived.push(parsed);
    }
  }
  return derived;
}

export function stripValarmSubcomponents(blocks?: string[][]): string[][] | undefined {
  if (!blocks || blocks.length === 0) return undefined;
  const kept = blocks.filter(
    (blk) => !(Array.isArray(blk) && blk.length > 0 && blk[0].trim().toUpperCase() === 'BEGIN:VALARM')
  );
  return kept.length > 0 ? kept : undefined;
}

function appendValarmLines(lines: string[], alarm: CalendarAlarm, fallbackTitle: string): void {
  const action: AlarmAction =
    alarm.action === 'EMAIL' || alarm.action === 'AUDIO' ? alarm.action : 'DISPLAY';

  let triggerLine = '';
  if (alarm.triggerType === 'absolute') {
    if (!alarm.absoluteAt || !alarm.absoluteAt.trim()) return;
    const absDt = parseLocalDateTime(alarm.absoluteAt.trim());
    if (Number.isNaN(absDt.getTime())) return;
    triggerLine = `TRIGGER;VALUE=DATE-TIME:${formatUtcIcsDateTime(absDt)}`;
  } else {
    const offsetMins = typeof alarm.offsetMinutes === 'number' ? Math.round(alarm.offsetMinutes) : -15;
    const durStr = formatIcsDurationMinutes(offsetMins);
    triggerLine = alarm.related === 'END' ? `TRIGGER;RELATED=END:${durStr}` : `TRIGGER:${durStr}`;
  }

  lines.push('BEGIN:VALARM');
  lines.push(`ACTION:${action}`);
  lines.push(triggerLine);

  const desc = (alarm.description || '').trim();
  if (action === 'DISPLAY' || action === 'EMAIL') {
    lines.push(foldIcsLine(`DESCRIPTION:${escapeIcsText(desc || fallbackTitle || 'Erinnerung')}`));
  } else if (desc) {
    lines.push(foldIcsLine(`DESCRIPTION:${escapeIcsText(desc)}`));
  }

  if (action === 'EMAIL') {
    const summ = (alarm.summary || '').trim() || fallbackTitle || 'Erinnerung';
    lines.push(foldIcsLine(`SUMMARY:${escapeIcsText(summ)}`));
    for (const att of alarm.attendees || []) {
      const attStr = att.trim();
      if (!attStr) continue;
      if (attStr.toUpperCase().startsWith('ATTENDEE')) {
        const cleanAtt = sanitizeRawIcsLine(attStr);
        if (cleanAtt) lines.push(foldIcsLine(cleanAtt));
      } else {
        const uri = attStr.includes(':') ? attStr : `mailto:${attStr}`;
        lines.push(foldIcsLine(`ATTENDEE:${uri}`));
      }
    }
  }

  if (
    typeof alarm.repeat === 'number' &&
    alarm.repeat >= 1 &&
    typeof alarm.repeatDurationMinutes === 'number' &&
    alarm.repeatDurationMinutes >= 1
  ) {
    lines.push(`REPEAT:${Math.round(alarm.repeat)}`);
    lines.push(`DURATION:${formatIcsDurationMinutes(Math.round(alarm.repeatDurationMinutes))}`);
  }

  appendExtraIcsLines(lines, alarm.extraLines, MANAGED_VALARM_PROPS);
  lines.push('END:VALARM');
}

export function exportEventsToIcs(
  events: CalendarEvent[],
  calendarName = 'Clockenstein Export',
  _sources?: CalendarSource[],
  tasks?: TaskItem[]
): string {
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
    const meta = getEffectiveMetadata(ev, false);
    lines.push('BEGIN:VEVENT');
    lines.push(foldIcsLine(`UID:${ev.remoteUid || `${ev.id}@clockenstein-ng.local`}`));
    lines.push(`DTSTAMP:${stamp}`);
    if (meta.createdAt) {
      lines.push(`CREATED:${meta.createdAt}`);
    }
    if (meta.lastModified) {
      lines.push(`LAST-MODIFIED:${meta.lastModified}`);
    }
    if (meta.sequence !== undefined) {
      lines.push(`SEQUENCE:${meta.sequence}`);
    }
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
    if (ev.status && ev.status.trim()) {
      lines.push(`STATUS:${ev.status.trim().toUpperCase()}`);
    }
    if (meta.classification) {
      lines.push(`CLASS:${meta.classification}`);
    }
    lines.push(`TRANSP:${meta.transp}`);
    if (meta.categories.length > 0) {
      lines.push(foldIcsLine(`CATEGORIES:${meta.categories.map(escapeIcsText).join(',')}`));
    }
    if (meta.resources.length > 0) {
      lines.push(foldIcsLine(`RESOURCES:${meta.resources.map(escapeIcsText).join(',')}`));
    }
    if (meta.url) {
      lines.push(foldIcsLine(`URL:${meta.url}`));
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
    const { organizer: evOrg, attendees: evAtts } = getEffectiveInvitations(ev);
    if (evOrg) {
      const orgLine = formatOrganizerLine(evOrg);
      if (orgLine) lines.push(foldIcsLine(orgLine));
    }
    for (const att of evAtts) {
      const attLine = formatAttendeeLine(att);
      if (attLine) lines.push(foldIcsLine(attLine));
    }
    for (const attach of getEffectiveAttachments(ev)) {
      const attachLine = formatAttachLine(attach);
      if (attachLine) lines.push(foldIcsLine(attachLine));
    }
    appendExtraIcsLines(lines, ev.extraIcsLines, MANAGED_VEVENT_PROPS);
    for (const al of getEffectiveAlarms(ev, false)) {
      appendValarmLines(lines, al, ev.title);
    }
    appendExtraIcsBlocks(lines, ev.extraIcsSubcomponents, true);
    lines.push('END:VEVENT');
    appendExtraIcsBlocks(lines, ev.extraIcsSiblings);
  }

  for (const task of tasks || []) {
    const taskMeta = getEffectiveMetadata(task, true);
    lines.push('BEGIN:VTODO');
    lines.push(foldIcsLine(`UID:${task.remoteUid || `${task.id}@clockenstein-ng.local`}`));
    lines.push(`DTSTAMP:${stamp}`);
    if (taskMeta.createdAt) {
      lines.push(`CREATED:${taskMeta.createdAt}`);
    }
    if (taskMeta.lastModified) {
      lines.push(`LAST-MODIFIED:${taskMeta.lastModified}`);
    }
    if (taskMeta.sequence !== undefined) {
      lines.push(`SEQUENCE:${taskMeta.sequence}`);
    }
    lines.push(foldIcsLine(`SUMMARY:${escapeIcsText(task.title)}`));
    if (task.notes) {
      lines.push(foldIcsLine(`DESCRIPTION:${escapeIcsText(task.notes)}`));
    }
    lines.push(`PRIORITY:${TASK_PRIORITY_TO_ICS[task.priority] ?? 5}`);
    if (task.completed || task.status === 'COMPLETED') {
      lines.push('STATUS:COMPLETED');
      lines.push('PERCENT-COMPLETE:100');
      lines.push(
        `COMPLETED:${task.completedAt && /^\d{8}T\d{6}Z$/.test(task.completedAt) ? task.completedAt : stamp}`
      );
    } else if (task.status === 'IN-PROCESS') {
      lines.push('STATUS:IN-PROCESS');
      const pct =
        typeof task.percentComplete === 'number' && task.percentComplete >= 1 && task.percentComplete <= 99
          ? Math.round(task.percentComplete)
          : 50;
      lines.push(`PERCENT-COMPLETE:${pct}`);
    } else {
      lines.push('STATUS:NEEDS-ACTION');
      lines.push('PERCENT-COMPLETE:0');
    }
    if (task.startDate) {
      const startDt = parseLocalDateTime(task.startDate);
      lines.push(`DTSTART;VALUE=DATE:${formatIcsDateTime(startDt, true)}`);
    }
    if (task.dueDate) {
      const dueDt = parseLocalDateTime(task.dueDate);
      lines.push(`DUE;VALUE=DATE:${formatIcsDateTime(dueDt, true)}`);
    }
    if (task.parentUid && task.parentUid.trim()) {
      lines.push(foldIcsLine(`RELATED-TO;RELTYPE=PARENT:${task.parentUid.trim()}`));
    }
    if (task.durationMinutes > 0) {
      lines.push(`DURATION:PT${task.durationMinutes}M`);
    }
    const taskRrule = buildRrule(task.recurrence);
    if (taskRrule) {
      lines.push(foldIcsLine(`RRULE:${taskRrule}`));
    }
    const formatTaskDateList = (propName: 'EXDATE' | 'RDATE', rawList?: string[]) => {
      if (!rawList || rawList.length === 0) return;
      const dateOnly: string[] = [];
      const dateTimes: string[] = [];
      for (const rawItem of rawList) {
        const clean = rawItem.trim();
        if (!clean) continue;
        const dt = parseLocalDateTime(clean);
        if (clean.length === 10) {
          dateOnly.push(formatIcsDateTime(dt, true));
        } else {
          dateTimes.push(formatIcsDateTime(dt, false));
        }
      }
      if (dateOnly.length > 0) {
        lines.push(foldIcsLine(`${propName};VALUE=DATE:${dateOnly.join(',')}`));
      }
      if (dateTimes.length > 0) {
        lines.push(foldIcsLine(`${propName}:${dateTimes.join(',')}`));
      }
    };
    formatTaskDateList('EXDATE', task.exdates);
    formatTaskDateList('RDATE', task.rdates);
    if (taskMeta.classification) {
      lines.push(`CLASS:${taskMeta.classification}`);
    }
    if (taskMeta.categories.length > 0) {
      lines.push(foldIcsLine(`CATEGORIES:${taskMeta.categories.map(escapeIcsText).join(',')}`));
    }
    if (taskMeta.resources.length > 0) {
      lines.push(foldIcsLine(`RESOURCES:${taskMeta.resources.map(escapeIcsText).join(',')}`));
    }
    if (taskMeta.url) {
      lines.push(foldIcsLine(`URL:${taskMeta.url}`));
    }
    const { organizer: tOrg, attendees: tAtts } = getEffectiveInvitations(task);
    if (tOrg) {
      const orgLine = formatOrganizerLine(tOrg);
      if (orgLine) lines.push(foldIcsLine(orgLine));
    }
    for (const att of tAtts) {
      const attLine = formatAttendeeLine(att);
      if (attLine) lines.push(foldIcsLine(attLine));
    }
    for (const attach of getEffectiveAttachments(task)) {
      const attachLine = formatAttachLine(attach);
      if (attachLine) lines.push(foldIcsLine(attachLine));
    }
    appendExtraIcsLines(lines, task.extraIcsLines, MANAGED_VTODO_PROPS, true);
    for (const al of getEffectiveAlarms(task, true)) {
      appendValarmLines(lines, al, task.title);
    }
    appendExtraIcsBlocks(lines, task.extraIcsSubcomponents, true);
    lines.push('END:VTODO');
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
  categories: string[];
  classification?: string;
  transp?: EventTransparency;
  url?: string;
  resources: string[];
  sequence?: number;
  createdAt?: string;
  lastModified?: string;
  organizer?: EventOrganizer;
  attendees: EventAttendee[];
  attachments: CalendarAttachment[];
  startDate: Date | null;
  endDate: Date | null;
  durationMs: number | null;
  allDay: boolean;
  alarms: CalendarAlarm[];
  recurrence?: RecurrenceRule;
  recurrenceId?: string;
  exdates: string[];
  rdates: string[];
  extraIcsLines: string[];
  extraIcsSubcomponents: string[][];
  rawBlockLines: string[];
}

interface RawParsedVTodo {
  uid?: string;
  summary: string;
  notes: string;
  priority: TaskPriority;
  startDate?: string;
  dueDate?: string;
  durationMinutes: number;
  completed: boolean;
  completedAt?: string;
  status: string;
  percentComplete?: number;
  parentUid?: string;
  categories: string[];
  classification?: string;
  url?: string;
  resources: string[];
  sequence?: number;
  createdAt?: string;
  lastModified?: string;
  organizer?: EventOrganizer;
  attendees: EventAttendee[];
  attachments: CalendarAttachment[];
  recurrence?: RecurrenceRule;
  exdates: string[];
  rdates: string[];
  alarms: CalendarAlarm[];
  extraIcsLines: string[];
  extraIcsSubcomponents: string[][];
}

export function parseIcsComponents(
  icsText: string,
  targetCalendarId: string
): { events: CalendarEvent[]; tasks: TaskItem[] } {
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

  // Pass 2: Parse VEVENTs and VTODOs including lossless buffers for unmanaged lines & subcomponents
  stack = [];
  const rawEvents: RawParsedVEvent[] = [];
  const rawTasks: RawParsedVTodo[] = [];
  let curEvent: RawParsedVEvent | null = null;
  let curTask: RawParsedVTodo | null = null;
  let subcompBuffer: string[] | null = null;
  let subcompParentComp = '';
  let subcompParentDepth = 0;

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) continue;
    const upper = line.toUpperCase();

    if (upper.startsWith('BEGIN:')) {
      const comp = upper.slice(6).trim();
      if (subcompBuffer !== null) {
        stack.push(comp);
        subcompBuffer.push(line);
        if (subcompParentComp === 'VEVENT' && curEvent) curEvent.rawBlockLines.push(line);
        continue;
      }

      const parentComp = stack.length > 0 ? stack[stack.length - 1] : '';
      stack.push(comp);
      if (parentComp === 'VEVENT' || parentComp === 'VTODO') {
        subcompBuffer = [line];
        subcompParentComp = parentComp;
        subcompParentDepth = stack.length - 1;
        if (parentComp === 'VEVENT' && curEvent) curEvent.rawBlockLines.push(line);
        continue;
      }

      if (comp === 'VEVENT') {
        curEvent = {
          summary: '',
          description: '',
          location: '',
          status: '',
          categories: [],
          resources: [],
          attendees: [],
          attachments: [],
          startDate: null,
          endDate: null,
          durationMs: null,
          allDay: false,
          alarms: [],
          exdates: [],
          rdates: [],
          extraIcsLines: [],
          extraIcsSubcomponents: [],
          rawBlockLines: [line],
        };
      } else if (comp === 'VTODO') {
        curTask = {
          summary: '',
          notes: '',
          priority: 'medium',
          durationMinutes: 30,
          completed: false,
          status: '',
          categories: [],
          resources: [],
          attendees: [],
          attachments: [],
          exdates: [],
          rdates: [],
          alarms: [],
          extraIcsLines: [],
          extraIcsSubcomponents: [],
        };
      }
      continue;
    }

    if (upper.startsWith('END:')) {
      const ended = stack.pop();
      if (subcompBuffer !== null) {
        subcompBuffer.push(line);
        if (subcompParentComp === 'VEVENT' && curEvent) curEvent.rawBlockLines.push(line);
        if (stack.length === subcompParentDepth) {
          const finishedBlock = subcompBuffer;
          const parentKind = subcompParentComp;
          subcompBuffer = null;
          subcompParentComp = '';
          subcompParentDepth = 0;
          const isValarm =
            finishedBlock.length > 0 && finishedBlock[0].toUpperCase() === 'BEGIN:VALARM';
          const parsedAlarm = isValarm ? parseValarmBlock(finishedBlock, vtimezones) : null;
          if (parentKind === 'VTODO' && curTask) {
            if (parsedAlarm) curTask.alarms.push(parsedAlarm);
            else curTask.extraIcsSubcomponents.push(finishedBlock);
          } else if (parentKind === 'VEVENT' && curEvent) {
            if (parsedAlarm) curEvent.alarms.push(parsedAlarm);
            else curEvent.extraIcsSubcomponents.push(finishedBlock);
          }
        }
        continue;
      }

      if (ended === 'VEVENT' && curEvent) {
        curEvent.rawBlockLines.push(line);
        if (curEvent.startDate || (curEvent.status === 'CANCELLED' && curEvent.recurrenceId)) {
          rawEvents.push(curEvent);
        }
        curEvent = null;
      } else if (ended === 'VTODO' && curTask) {
        if (curTask.summary || curTask.uid) rawTasks.push(curTask);
        curTask = null;
      }
      continue;
    }

    if (subcompBuffer !== null) {
      subcompBuffer.push(line);
      if (subcompParentComp === 'VEVENT' && curEvent) curEvent.rawBlockLines.push(line);
      continue;
    }

    if (stack.length === 0) continue;

    const activeComp = stack[stack.length - 1];
    if (activeComp !== 'VEVENT' && activeComp !== 'VTODO') continue;

    if (activeComp === 'VEVENT' && curEvent) {
      curEvent.rawBlockLines.push(line);
    }

    const parsedLine = splitContentLine(line);
    if (!parsedLine) continue;
    const { name, params, value } = parsedLine;
    const tzid = params.TZID;
    const valType = (params.VALUE || '').toUpperCase();

    if (activeComp === 'VEVENT' && curEvent) {
      if (name === 'UID') {
        curEvent.uid = value.trim();
      } else if (name === 'SUMMARY') {
        curEvent.summary = unescapeIcsText(value);
      } else if (name === 'DESCRIPTION') {
        curEvent.description = unescapeIcsText(value);
      } else if (name === 'LOCATION') {
        curEvent.location = unescapeIcsText(value);
      } else if (name === 'STATUS') {
        curEvent.status = value.trim().toUpperCase();
      } else if (name === 'DTSTART') {
        const parsed = parseIcsDate(value, tzid, vtimezones);
        if (parsed) {
          curEvent.startDate = parsed.date;
          curEvent.allDay = parsed.allDay || valType === 'DATE';
        }
      } else if (name === 'DTEND') {
        const parsed = parseIcsDate(value, tzid, vtimezones);
        if (parsed) {
          let endDt = parsed.date;
          if (curEvent.allDay || parsed.allDay || valType === 'DATE') {
            endDt = new Date(endDt.getTime() - 1000);
          }
          curEvent.endDate = endDt;
        }
      } else if (name === 'DURATION') {
        const durMs = parseIcsDurationMs(value);
        if (durMs !== null) curEvent.durationMs = durMs;
      } else if (name === 'RRULE') {
        curEvent.recurrence = mapRruleToSimpleFrequency(value);
      } else if (name === 'RECURRENCE-ID') {
        const parsed = parseIcsDate(value, tzid, vtimezones);
        if (parsed) {
          curEvent.recurrenceId =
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
            if (!curEvent.exdates.includes(fmt)) curEvent.exdates.push(fmt);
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
            if (!curEvent.rdates.includes(fmt)) curEvent.rdates.push(fmt);
          }
        }
      } else if (name === 'CATEGORIES') {
        for (const c of splitEscapedList(value)) {
          if (!curEvent.categories.some((x) => x.toLowerCase() === c.toLowerCase())) {
            curEvent.categories.push(c);
          }
        }
      } else if (name === 'RESOURCES') {
        for (const r of splitEscapedList(value)) {
          if (!curEvent.resources.some((x) => x.toLowerCase() === r.toLowerCase())) {
            curEvent.resources.push(r);
          }
        }
      } else if (name === 'CLASS') {
        const cls = value.trim().toUpperCase();
        if (cls) curEvent.classification = cls;
      } else if (name === 'TRANSP') {
        const tr = value.trim().toUpperCase();
        if (tr === 'TRANSPARENT' || tr === 'OPAQUE') curEvent.transp = tr;
      } else if (name === 'URL') {
        const u = value.trim();
        if (u) curEvent.url = u;
      } else if (name === 'SEQUENCE') {
        const seq = Number.parseInt(value.trim(), 10);
        if (!Number.isNaN(seq) && seq >= 0) curEvent.sequence = seq;
      } else if (name === 'CREATED') {
        const stampVal = toUtcIcsStamp(value);
        if (stampVal) curEvent.createdAt = stampVal;
      } else if (name === 'LAST-MODIFIED') {
        const stampVal = toUtcIcsStamp(value);
        if (stampVal) curEvent.lastModified = stampVal;
      } else if (name === 'ORGANIZER') {
        const parsedOrg = parseOrganizerLine(params, value);
        if (parsedOrg) curEvent.organizer = parsedOrg;
      } else if (name === 'ATTENDEE') {
        const parsedAtt = parseAttendeeLine(params, value);
        if (parsedAtt) curEvent.attendees.push(parsedAtt);
      } else if (name === 'ATTACH') {
        const parsedAttach = parseAttachLine(params, value, line);
        if (parsedAttach) curEvent.attachments.push(parsedAttach);
      } else if (!MANAGED_VEVENT_PROPS.has(name)) {
        const clean = sanitizeRawIcsLine(line);
        if (clean) curEvent.extraIcsLines.push(clean);
      }
    } else if (activeComp === 'VTODO' && curTask) {
      if (name === 'UID') {
        curTask.uid = value.trim();
      } else if (name === 'SUMMARY') {
        curTask.summary = unescapeIcsText(value);
      } else if (name === 'DESCRIPTION') {
        curTask.notes = unescapeIcsText(value);
      } else if (name === 'PRIORITY') {
        curTask.priority = icsPriorityToTask(value);
      } else if (name === 'STATUS') {
        const st = value.trim().toUpperCase();
        curTask.status = st;
        if (st === 'COMPLETED') curTask.completed = true;
      } else if (name === 'PERCENT-COMPLETE') {
        const pct = Number.parseInt(value.trim(), 10);
        if (!Number.isNaN(pct)) {
          const clamped = Math.max(0, Math.min(100, pct));
          curTask.percentComplete = clamped;
          if (clamped >= 100) curTask.completed = true;
        }
      } else if (name === 'COMPLETED') {
        const clean = value.trim();
        if (clean) {
          curTask.completed = true;
          curTask.completedAt = clean;
        }
      } else if (name === 'DTSTART') {
        const parsed = parseIcsDate(value, tzid, vtimezones);
        if (parsed) {
          curTask.startDate = toDateKey(parsed.date);
        }
      } else if (name === 'DUE') {
        const parsed = parseIcsDate(value, tzid, vtimezones);
        if (parsed) {
          curTask.dueDate = toDateKey(parsed.date);
        }
      } else if (name === 'RELATED-TO') {
        const reltype = (params.RELTYPE || 'PARENT').toUpperCase();
        const relVal = value.trim();
        if (reltype === 'PARENT' && relVal && !curTask.parentUid) {
          curTask.parentUid = relVal;
        } else {
          const clean = sanitizeRawIcsLine(line);
          if (clean) curTask.extraIcsLines.push(clean);
        }
      } else if (name === 'DURATION') {
        const durMs = parseIcsDurationMs(value);
        if (durMs !== null && durMs > 0) {
          curTask.durationMinutes = Math.max(5, Math.round(durMs / 60000));
        }
      } else if (name === 'RRULE') {
        curTask.recurrence = mapRruleToSimpleFrequency(value);
      } else if (name === 'EXDATE') {
        for (const part of value.split(',')) {
          const parsed = parseIcsDate(part, tzid, vtimezones);
          if (parsed) {
            const fmt =
              parsed.allDay || valType === 'DATE'
                ? toDateKey(parsed.date)
                : toLocalDateTimeInput(parsed.date);
            if (!curTask.exdates.includes(fmt)) curTask.exdates.push(fmt);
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
            if (!curTask.rdates.includes(fmt)) curTask.rdates.push(fmt);
          }
        }
      } else if (name === 'CATEGORIES') {
        for (const c of splitEscapedList(value)) {
          if (!curTask.categories.some((x) => x.toLowerCase() === c.toLowerCase())) {
            curTask.categories.push(c);
          }
        }
      } else if (name === 'RESOURCES') {
        for (const r of splitEscapedList(value)) {
          if (!curTask.resources.some((x) => x.toLowerCase() === r.toLowerCase())) {
            curTask.resources.push(r);
          }
        }
      } else if (name === 'CLASS') {
        const cls = value.trim().toUpperCase();
        if (cls) curTask.classification = cls;
      } else if (name === 'URL') {
        const u = value.trim();
        if (u) curTask.url = u;
      } else if (name === 'SEQUENCE') {
        const seq = Number.parseInt(value.trim(), 10);
        if (!Number.isNaN(seq) && seq >= 0) curTask.sequence = seq;
      } else if (name === 'CREATED') {
        const stampVal = toUtcIcsStamp(value);
        if (stampVal) curTask.createdAt = stampVal;
      } else if (name === 'LAST-MODIFIED') {
        const stampVal = toUtcIcsStamp(value);
        if (stampVal) curTask.lastModified = stampVal;
      } else if (name === 'ORGANIZER') {
        const parsedOrg = parseOrganizerLine(params, value);
        if (parsedOrg) curTask.organizer = parsedOrg;
      } else if (name === 'ATTENDEE') {
        const parsedAtt = parseAttendeeLine(params, value);
        if (parsedAtt) curTask.attendees.push(parsedAtt);
      } else if (name === 'ATTACH') {
        const parsedAttach = parseAttachLine(params, value, line);
        if (parsedAttach) curTask.attachments.push(parsedAttach);
      } else if (!MANAGED_VTODO_PROPS.has(name)) {
        const clean = sanitizeRawIcsLine(line);
        if (clean) curTask.extraIcsLines.push(clean);
      }
    }
  }

  // Pass 3: Merge RECURRENCE-ID overrides into master exdates and preserve STATUS:CANCELLED siblings
  const overridesByUid = new Map<string, string[]>();
  const cancelledSiblingsByUid = new Map<string, string[][]>();
  for (const item of rawEvents) {
    if (item.uid && item.recurrenceId) {
      const list = overridesByUid.get(item.uid) || [];
      list.push(item.recurrenceId);
      overridesByUid.set(item.uid, list);
      if (item.status === 'CANCELLED' && item.rawBlockLines.length > 0) {
        const sibs = cancelledSiblingsByUid.get(item.uid) || [];
        sibs.push([...item.rawBlockLines]);
        cancelledSiblingsByUid.set(item.uid, sibs);
      }
    }
  }

  const importedEvents: CalendarEvent[] = [];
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
    const isMaster = Boolean(item.uid && !item.recurrenceId);
    if (isMaster && item.uid && overridesByUid.has(item.uid)) {
      for (const recId of overridesByUid.get(item.uid) || []) {
        if (!exdates.includes(recId)) exdates.push(recId);
      }
    }

    const cancelledSibs =
      isMaster && item.uid ? cancelledSiblingsByUid.get(item.uid) : undefined;

    importedEvents.push({
      id: `ics_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      calendarId: targetCalendarId,
      title: item.summary || 'Importierter Termin',
      description: item.description || undefined,
      location: item.location || undefined,
      start: toLocalDateTimeInput(item.startDate),
      end: toLocalDateTimeInput(finalEnd),
      allDay: item.allDay,
      reminderMinutes: deriveLegacyReminderMinutes(item.alarms),
      alarms: item.alarms.length > 0 ? item.alarms.map((a) => ({ ...a })) : [],
      recurrence: item.recurrence,
      exdates: exdates.length > 0 ? exdates : undefined,
      rdates: item.rdates.length > 0 ? item.rdates : undefined,
      remoteUid: item.uid,
      recurrenceId: item.recurrenceId,
      status: item.status || undefined,
      categories: item.categories.length > 0 ? [...item.categories] : undefined,
      classification: item.classification,
      transp: item.transp,
      url: item.url,
      resources: item.resources.length > 0 ? [...item.resources] : undefined,
      sequence: item.sequence,
      createdAt: item.createdAt,
      lastModified: item.lastModified,
      organizer: item.organizer ? { ...item.organizer } : undefined,
      attendees: item.attendees.length > 0 ? item.attendees.map((a) => ({ ...a })) : undefined,
      attachments:
        item.attachments.length > 0 ? item.attachments.map((a) => ({ ...a })) : undefined,
      extraIcsLines: item.extraIcsLines.length > 0 ? [...item.extraIcsLines] : undefined,
      extraIcsSubcomponents:
        item.extraIcsSubcomponents.length > 0
          ? item.extraIcsSubcomponents.map((blk) => [...blk])
          : undefined,
      extraIcsSiblings:
        cancelledSibs && cancelledSibs.length > 0
          ? cancelledSibs.map((blk) => [...blk])
          : undefined,
    });
  }

  const nowIso = new Date().toISOString();
  const importedTasks: TaskItem[] = [];
  for (const t of rawTasks) {
    if (t.status === 'CANCELLED') continue;
    let isCompleted = t.completed;
    let normStatus: TaskStatus = 'NEEDS-ACTION';
    if (isCompleted || t.status === 'COMPLETED') {
      normStatus = 'COMPLETED';
      isCompleted = true;
    } else if (
      t.status === 'IN-PROCESS' ||
      (t.percentComplete !== undefined && t.percentComplete >= 1 && t.percentComplete < 100 && !t.status)
    ) {
      normStatus = 'IN-PROCESS';
    }
    importedTasks.push({
      id: `task_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      title: t.summary || 'Importierte Aufgabe',
      notes: t.notes || undefined,
      completed: isCompleted,
      status: normStatus,
      percentComplete: t.percentComplete,
      priority: t.priority,
      startDate: t.startDate,
      dueDate: t.dueDate,
      durationMinutes: t.durationMinutes,
      calendarId: targetCalendarId,
      createdAt: t.createdAt || nowIso,
      remoteUid: t.uid,
      parentUid: t.parentUid,
      completedAt: t.completedAt,
      recurrence: t.recurrence,
      exdates: t.exdates.length > 0 ? [...t.exdates] : undefined,
      rdates: t.rdates.length > 0 ? [...t.rdates] : undefined,
      alarms: t.alarms.length > 0 ? t.alarms.map((a) => ({ ...a })) : [],
      categories: t.categories.length > 0 ? [...t.categories] : undefined,
      classification: t.classification,
      url: t.url,
      resources: t.resources.length > 0 ? [...t.resources] : undefined,
      sequence: t.sequence,
      lastModified: t.lastModified,
      organizer: t.organizer ? { ...t.organizer } : undefined,
      attendees: t.attendees.length > 0 ? t.attendees.map((a) => ({ ...a })) : undefined,
      attachments: t.attachments.length > 0 ? t.attachments.map((a) => ({ ...a })) : undefined,
      extraIcsLines: t.extraIcsLines.length > 0 ? [...t.extraIcsLines] : undefined,
      extraIcsSubcomponents:
        t.extraIcsSubcomponents.length > 0
          ? t.extraIcsSubcomponents.map((blk) => [...blk])
          : undefined,
    });
  }

  return { events: importedEvents, tasks: importedTasks };
}

export function parseIcsToEvents(icsText: string, targetCalendarId: string): CalendarEvent[] {
  return parseIcsComponents(icsText, targetCalendarId).events;
}

export function parseIcsToTasks(icsText: string, targetCalendarId: string): TaskItem[] {
  return parseIcsComponents(icsText, targetCalendarId).tasks;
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
