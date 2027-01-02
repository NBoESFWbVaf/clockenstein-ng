import type {
  ContactAddress,
  ContactEmail,
  ContactItem,
  ContactPhone,
  ContactSource,
  NoteItem,
  NoteSource,
} from '../types/clockenstein';
import { APP_VERSION } from '../version';

const MAX_IMPORT_CHARS = 10 * 1024 * 1024; // 10 MB Schutzgrenze
const CHECKBOX_RE = /^(\s*[-*+]\s+)\[([ xX])\](\s*.*)$/;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const COMPACT_DATE_RE = /^(\d{4})(\d{2})(\d{2})$/;

function generateId(prefix: string): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}_${crypto.randomUUID().replace(/-/g, '').slice(0, 10)}`;
  }
  return `${prefix}_${Math.random().toString(36).slice(2, 12)}`;
}

/**
 * Erlaubt ausschließlich sichere Link-Schemata (https, http, mailto).
 * Blockiert javascript:, data:, vbscript: und ungültige URLs.
 */
export function sanitizeSafeUrl(rawUrl: string | undefined | null): string {
  if (!rawUrl) return '';
  const cleaned = rawUrl.trim();
  if (!cleaned) return '';
  try {
    const parsed = new URL(cleaned);
    const protocol = parsed.protocol.toLowerCase();
    if (protocol === 'https:' || protocol === 'http:') {
      return parsed.hostname ? cleaned : '';
    }
    if (protocol === 'mailto:') {
      return cleaned.includes('@') ? cleaned : '';
    }
    return '';
  } catch {
    return '';
  }
}

// ---------------------------------------------------------------------------
// vCard 3.0 / 4.0 Parser & Exporter
// ---------------------------------------------------------------------------
function unfoldVcardLines(text: string): string[] {
  const normalized = text.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  const out: string[] = [];
  for (const line of normalized.split('\n')) {
    if ((line.startsWith(' ') || line.startsWith('\t')) && out.length > 0) {
      out[out.length - 1] += line.slice(1);
    } else {
      out.push(line);
    }
  }
  return out;
}

function unescapeVcardValue(val: string): string {
  let out = '';
  for (let i = 0; i < val.length; i++) {
    const ch = val[i];
    if (ch === '\\' && i + 1 < val.length) {
      const next = val[i + 1];
      if (next === 'n' || next === 'N') {
        out += '\n';
      } else {
        out += next;
      }
      i++;
    } else {
      out += ch;
    }
  }
  return out;
}

function escapeVcardValue(val: string): string {
  return val
    .replace(/\\/g, '\\\\')
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .replace(/\n/g, '\\n')
    .replace(/;/g, '\\;')
    .replace(/,/g, '\\,');
}

function splitVcardEscaped(val: string, sep: string): string[] {
  const parts: string[] = [];
  let buf = '';
  let escaped = false;
  for (const ch of val) {
    if (escaped) {
      buf += '\\' + ch;
      escaped = false;
    } else if (ch === '\\') {
      escaped = true;
    } else if (ch === sep) {
      parts.push(unescapeVcardValue(buf));
      buf = '';
    } else {
      buf += ch;
    }
  }
  if (escaped) buf += '\\';
  parts.push(unescapeVcardValue(buf));
  return parts;
}

function normalizeBirthday(raw: string): string {
  let cleaned = raw.trim();
  if (!cleaned) return '';
  if (cleaned.includes('T')) cleaned = cleaned.split('T')[0];
  if (ISO_DATE_RE.test(cleaned)) return cleaned;
  const match = COMPACT_DATE_RE.exec(cleaned);
  if (match) return `${match[1]}-${match[2]}-${match[3]}`;
  return '';
}

function parseVcardHeader(rawHeader: string): { prop: string; types: string[] } {
  const segments = rawHeader.split(';');
  let prop = segments[0].trim().toUpperCase();
  if (prop.includes('.')) {
    prop = prop.slice(prop.indexOf('.') + 1);
  }
  const types: string[] = [];
  for (const seg of segments.slice(1)) {
    const trimmed = seg.trim();
    if (!trimmed) continue;
    const eqIdx = trimmed.indexOf('=');
    if (eqIdx !== -1) {
      const key = trimmed.slice(0, eqIdx).trim().toUpperCase();
      const val = trimmed.slice(eqIdx + 1);
      if (key === 'TYPE') {
        for (const t of val.split(',')) {
          const clean = t.trim().replace(/^"|"$/g, '').toUpperCase();
          if (clean) types.push(clean);
        }
      }
    } else {
      types.push(trimmed.toUpperCase());
    }
  }
  return { prop, types };
}

function parseSingleVcard(lines: string[], sourceId: string): ContactItem | null {
  let uid = '';
  let firstName = '';
  let lastName = '';
  let displayName = '';
  let organization = '';
  let jobTitle = '';
  const emails: ContactEmail[] = [];
  const phones: ContactPhone[] = [];
  const addresses: ContactAddress[] = [];
  let birthday = '';
  let website = '';
  const groups: string[] = [];
  let notes = '';
  let favorite = false;

  for (const line of lines) {
    const colonIdx = line.indexOf(':');
    if (colonIdx === -1) continue;
    const { prop, types } = parseVcardHeader(line.slice(0, colonIdx));
    const value = line.slice(colonIdx + 1);

    if (prop === 'UID') {
      uid = unescapeVcardValue(value).trim();
    } else if (prop === 'FN') {
      displayName = unescapeVcardValue(value).trim();
    } else if (prop === 'N') {
      const parts = splitVcardEscaped(value, ';');
      if (parts[0]?.trim()) lastName = parts[0].trim();
      if (parts[1]?.trim()) firstName = parts[1].trim();
    } else if (prop === 'ORG') {
      const parts = splitVcardEscaped(value, ';')
        .map((p) => p.trim())
        .filter(Boolean);
      organization = parts.join(' – ');
    } else if (prop === 'TITLE') {
      jobTitle = unescapeVcardValue(value).trim();
    } else if (prop === 'EMAIL') {
      const val = unescapeVcardValue(value).trim();
      if (val) {
        const type: ContactEmail['type'] = types.includes('WORK')
          ? 'work'
          : types.includes('HOME')
          ? 'home'
          : 'other';
        emails.push({ type, value: val });
      }
    } else if (prop === 'TEL') {
      const val = unescapeVcardValue(value).trim();
      if (val) {
        const type: ContactPhone['type'] =
          types.includes('CELL') || types.includes('MOBILE')
            ? 'mobile'
            : types.includes('WORK')
            ? 'work'
            : types.includes('HOME')
            ? 'home'
            : 'other';
        phones.push({ type, value: val });
      }
    } else if (prop === 'ADR') {
      const parts = splitVcardEscaped(value, ';');
      const street = (parts[2] ?? '').trim();
      const city = (parts[3] ?? '').trim();
      const postalCode = (parts[5] ?? '').trim();
      const country = (parts[6] ?? '').trim();
      if (street || city || postalCode || country) {
        const type: ContactAddress['type'] = types.includes('WORK')
          ? 'work'
          : types.includes('HOME')
          ? 'home'
          : 'other';
        addresses.push({ type, street, postalCode, city, country });
      }
    } else if (prop === 'BDAY') {
      birthday = normalizeBirthday(unescapeVcardValue(value));
    } else if (prop === 'URL') {
      const safe = sanitizeSafeUrl(unescapeVcardValue(value));
      if (safe && !website) website = safe;
    } else if (prop === 'CATEGORIES') {
      for (const cat of splitVcardEscaped(value, ',')) {
        const cleaned = cat.trim();
        if (cleaned && !groups.includes(cleaned)) groups.push(cleaned);
      }
    } else if (prop === 'NOTE') {
      const noteVal = unescapeVcardValue(value).trim();
      if (noteVal) notes = notes ? `${notes}\n${noteVal}` : noteVal;
    } else if (prop === 'X-CLOCKENSTEIN-FAVORITE') {
      favorite = ['1', 'true', 'yes'].includes(value.trim().toLowerCase());
    }
  }

  if (!displayName) {
    displayName = `${firstName} ${lastName}`.trim() || organization || emails[0]?.value || '';
  }
  if (!displayName) return null;

  if (!firstName && !lastName) {
    const tokens = displayName.split(/\s+/);
    firstName = tokens[0] ?? displayName;
    lastName = tokens.slice(1).join(' ');
  }

  const nowIso = new Date().toISOString();
  return {
    id: generateId('cnt'),
    sourceId,
    uid: uid || `clockenstein-cnt-${generateId('u')}@local`,
    firstName,
    lastName,
    displayName,
    organization: organization || undefined,
    jobTitle: jobTitle || undefined,
    emails,
    phones,
    addresses,
    birthday: birthday || undefined,
    website: website || undefined,
    groups,
    notes: notes || undefined,
    favorite,
    createdAt: nowIso,
    updatedAt: nowIso,
  };
}

export function parseVcards(text: string, sourceId = 'csrc_local'): ContactItem[] {
  if (text.length > MAX_IMPORT_CHARS) {
    throw new Error('vCard-Datei überschreitet das Sicherheitslimit von 10 MB.');
  }
  const lines = unfoldVcardLines(text);
  const contacts: ContactItem[] = [];
  let inCard = false;
  let cardLines: string[] = [];

  for (const line of lines) {
    const upper = line.trim().toUpperCase();
    if (upper === 'BEGIN:VCARD') {
      inCard = true;
      cardLines = [];
      continue;
    }
    if (upper === 'END:VCARD' && inCard) {
      inCard = false;
      const parsed = parseSingleVcard(cardLines, sourceId);
      if (parsed) contacts.push(parsed);
      cardLines = [];
      continue;
    }
    if (inCard && line.trim()) {
      cardLines.push(line);
    }
  }
  return contacts;
}

export function exportContactVcard(contact: ContactItem): string {
  const uid = (contact.uid || `clockenstein-cnt-${contact.id}@local`).trim();
  const first = (contact.firstName || '').trim();
  const last = (contact.lastName || '').trim();
  const display = (contact.displayName || `${first} ${last}`.trim() || 'Kontakt').trim();

  const lines: string[] = [
    'BEGIN:VCARD',
    'VERSION:3.0',
    `PRODID:-//clockenstein-ng//${APP_VERSION}//DE`,
    `UID:${escapeVcardValue(uid)}`,
    `FN:${escapeVcardValue(display)}`,
    `N:${escapeVcardValue(last)};${escapeVcardValue(first)};;;`,
  ];

  if (contact.organization?.trim()) {
    lines.push(`ORG:${escapeVcardValue(contact.organization.trim())}`);
  }
  if (contact.jobTitle?.trim()) {
    lines.push(`TITLE:${escapeVcardValue(contact.jobTitle.trim())}`);
  }

  for (const email of contact.emails) {
    const val = email.value.trim();
    if (!val) continue;
    const typeStr =
      email.type === 'work' ? 'INTERNET,WORK' : email.type === 'home' ? 'INTERNET,HOME' : 'INTERNET';
    lines.push(`EMAIL;TYPE=${typeStr}:${escapeVcardValue(val)}`);
  }

  for (const phone of contact.phones) {
    const val = phone.value.trim();
    if (!val) continue;
    const typeStr =
      phone.type === 'mobile'
        ? 'CELL,VOICE'
        : phone.type === 'work'
        ? 'WORK,VOICE'
        : phone.type === 'home'
        ? 'HOME,VOICE'
        : 'VOICE';
    lines.push(`TEL;TYPE=${typeStr}:${escapeVcardValue(val)}`);
  }

  for (const addr of contact.addresses) {
    const street = addr.street.trim();
    const postal = addr.postalCode.trim();
    const city = addr.city.trim();
    const country = addr.country.trim();
    if (!street && !postal && !city && !country) continue;
    const typeStr = addr.type === 'work' ? 'WORK' : addr.type === 'home' ? 'HOME' : 'POSTAL';
    lines.push(
      `ADR;TYPE=${typeStr}:;;${escapeVcardValue(street)};${escapeVcardValue(city)};;${escapeVcardValue(postal)};${escapeVcardValue(country)}`
    );
  }

  const bday = contact.birthday ? normalizeBirthday(contact.birthday) : '';
  if (bday) lines.push(`BDAY:${bday}`);

  const safeWebsite = sanitizeSafeUrl(contact.website);
  if (safeWebsite) lines.push(`URL:${escapeVcardValue(safeWebsite)}`);

  const cleanGroups = contact.groups.map((g) => g.trim()).filter(Boolean);
  if (cleanGroups.length > 0) {
    lines.push(`CATEGORIES:${cleanGroups.map(escapeVcardValue).join(',')}`);
  }

  if (contact.notes?.trim()) {
    lines.push(`NOTE:${escapeVcardValue(contact.notes.trim())}`);
  }
  if (contact.favorite) {
    lines.push('X-CLOCKENSTEIN-FAVORITE:TRUE');
  }

  const rev = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z');
  lines.push(`REV:${rev}`);
  lines.push('END:VCARD');
  return lines.join('\r\n') + '\r\n';
}

export function exportContactsVcard(contacts: ContactItem[]): string {
  return contacts.map(exportContactVcard).join('');
}

// ---------------------------------------------------------------------------
// Markdown + Frontmatter Parser, Exporter, Checklist & Safe AST Renderer
// ---------------------------------------------------------------------------
export function parseMarkdownNote(
  rawText: string,
  fallbackTitle = 'Importierte Notiz',
  sourceId = 'nsrc_local'
): NoteItem {
  if (rawText.length > MAX_IMPORT_CHARS) {
    throw new Error('Markdown-Datei überschreitet das Sicherheitslimit von 10 MB.');
  }
  const normalized = rawText.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  let title = fallbackTitle.trim() || 'Importierte Notiz';
  let category = 'Allgemein';
  let tags: string[] = [];
  let journalDate: string | undefined;
  let linkedEventId: string | undefined;
  let pinned = false;
  let favorite = false;
  let body = normalized;

  if (normalized.startsWith('---\n')) {
    const endIdx = normalized.indexOf('\n---\n', 4);
    if (endIdx !== -1) {
      const fmBlock = normalized.slice(4, endIdx);
      body = normalized.slice(endIdx + 5).replace(/^\n+/, '');
      for (const line of fmBlock.split('\n')) {
        const colonIdx = line.indexOf(':');
        if (colonIdx === -1) continue;
        const key = line.slice(0, colonIdx).trim().toLowerCase();
        const rawVal = line.slice(colonIdx + 1).trim();
        const val = rawVal.replace(/^["']|["']$/g, '');
        if (key === 'title' && val) title = val;
        else if (key === 'category' && val) category = val;
        else if (key === 'tags') {
          tags = rawVal
            .replace(/^\[|\]$/g, '')
            .split(',')
            .map((t) => t.trim().replace(/^["']|["']$/g, ''))
            .filter(Boolean);
        } else if ((key === 'journal_date' || key === 'journaldate' || key === 'date') && ISO_DATE_RE.test(val)) {
          journalDate = val;
        } else if ((key === 'linked_event_id' || key === 'linkedeventid') && val) {
          linkedEventId = val;
        } else if (key === 'pinned') {
          pinned = ['true', '1', 'yes'].includes(val.toLowerCase());
        } else if (key === 'favorite') {
          favorite = ['true', '1', 'yes'].includes(val.toLowerCase());
        }
      }
    }
  }

  if (title === fallbackTitle) {
    for (const line of body.split('\n')) {
      const trimmed = line.trim();
      if (trimmed.startsWith('# ')) {
        const h1 = trimmed.slice(2).trim();
        if (h1) title = h1;
        break;
      }
    }
  }

  const nowIso = new Date().toISOString();
  return {
    id: generateId('note'),
    sourceId,
    title,
    content: body,
    category,
    tags,
    pinned,
    favorite,
    journalDate,
    linkedEventId,
    createdAt: nowIso,
    updatedAt: nowIso,
  };
}

export function exportMarkdownNote(note: NoteItem, includeFrontmatter = true): string {
  if (!includeFrontmatter) return note.content;
  const safeTitle = (note.title || 'Notiz').replace(/"/g, "'");
  const safeCategory = (note.category || 'Allgemein').replace(/"/g, "'");
  const fm: string[] = ['---', `title: "${safeTitle}"`, `category: "${safeCategory}"`];
  const cleanTags = note.tags.map((t) => t.trim()).filter(Boolean);
  if (cleanTags.length > 0) {
    fm.push(`tags: [${cleanTags.map((t) => `"${t.replace(/"/g, "'")}"`).join(', ')}]`);
  }
  if (note.journalDate) fm.push(`journal_date: "${note.journalDate}"`);
  if (note.pinned) fm.push('pinned: true');
  if (note.favorite) fm.push('favorite: true');
  fm.push('---');
  return `${fm.join('\n')}\n\n${note.content}`;
}

export function toggleMarkdownCheckboxAtLine(content: string, lineIndex: number): string {
  const lines = content.replace(/\r\n/g, '\n').split('\n');
  if (lineIndex < 0 || lineIndex >= lines.length) return content;
  const match = CHECKBOX_RE.exec(lines[lineIndex]);
  if (!match) return content;
  const nextState = match[2].toLowerCase() === 'x' ? ' ' : 'x';
  lines[lineIndex] = `${match[1]}[${nextState}]${match[3]}`;
  return lines.join('\n');
}

export function countMarkdownChecklist(content: string): { done: number; total: number } {
  let done = 0;
  let total = 0;
  for (const line of content.replace(/\r\n/g, '\n').split('\n')) {
    const match = CHECKBOX_RE.exec(line);
    if (match) {
      total++;
      if (match[2].toLowerCase() === 'x') done++;
    }
  }
  return { done, total };
}

export function sanitizeMarkdownLinkUrl(rawUrl: string | undefined | null): string {
  if (!rawUrl) return '';
  const cleaned = rawUrl.trim().replace(/^<|>$/g, '');
  if (!cleaned) return '';
  if (cleaned.startsWith('#') && /^#[A-Za-z0-9._\-äöüÄÖÜß]+$/.test(cleaned)) {
    return cleaned;
  }
  return sanitizeSafeUrl(cleaned);
}

export function sanitizeMarkdownImageUrl(rawUrl: string | undefined | null): string {
  if (!rawUrl) return '';
  const cleaned = rawUrl.trim().replace(/^<|>$/g, '');
  const safe = sanitizeSafeUrl(cleaned);
  if (safe.startsWith('https://') || safe.startsWith('http://')) {
    return safe;
  }
  return '';
}

export function slugifyHeading(text: string): string {
  return text
    .toLowerCase()
    .replace(/[`*_~=#[\]()]/g, '')
    .replace(/[^a-z0-9äöüß\s-]/g, '')
    .trim()
    .replace(/\s+/g, '-');
}

export function countMarkdownWords(content: string): number {
  if (!content || !content.trim()) return 0;
  const cleaned = content
    .replace(/\r\n/g, '\n')
    .replace(/^\s*(?:```|~~~)[^\n]*$/gm, ' ')
    .replace(/^\s*\[[^\]]+\]:\s+\S+.*$/gm, ' ')
    .replace(/^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$/gm, ' ')
    .replace(/^\s*>\s*\[!(?:NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*/gim, ' ')
    .replace(/^\s*[-*+]\s+\[[ xX]\]\s*/gm, ' ')
    .replace(/!\[([^\]]*)\]\([^)]+\)/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/\[\^[^\]]+\]:?/g, ' ')
    .replace(/<\/?(?:details|summary|mark|u|sup|sub|kbd|br)\s*\/?>/gi, ' ');
  return cleaned
    .trim()
    .split(/\s+/)
    .filter((tok) => /[\p{L}\p{N}]/u.test(tok)).length;
}

export type MarkdownTableAlignment = 'left' | 'center' | 'right';
export type MarkdownCalloutKind = 'note' | 'tip' | 'important' | 'warning' | 'caution';

export type MarkdownInlineToken =
  | { type: 'text'; value: string }
  | { type: 'br' }
  | { type: 'bold'; children: MarkdownInlineToken[] }
  | { type: 'italic'; children: MarkdownInlineToken[] }
  | { type: 'strike'; children: MarkdownInlineToken[] }
  | { type: 'underline'; children: MarkdownInlineToken[] }
  | { type: 'highlight'; children: MarkdownInlineToken[] }
  | { type: 'sup'; children: MarkdownInlineToken[] }
  | { type: 'sub'; children: MarkdownInlineToken[] }
  | { type: 'code'; value: string }
  | { type: 'kbd'; value: string }
  | { type: 'math'; value: string }
  | { type: 'link'; children: MarkdownInlineToken[]; href: string; title?: string }
  | { type: 'image'; alt: string; src: string; title?: string }
  | { type: 'footnote_ref'; id: string; index: number };

export type MarkdownBlock =
  | { type: 'heading'; level: 1 | 2 | 3 | 4 | 5 | 6; text: string; slug: string; lineIndex: number }
  | { type: 'checkbox'; checked: boolean; text: string; indent: number; lineIndex: number }
  | { type: 'bullet'; text: string; indent: number; lineIndex: number }
  | { type: 'ordered'; number: string; text: string; indent: number; lineIndex: number }
  | { type: 'blockquote'; lines: string[]; depth: number; lineIndex: number }
  | { type: 'callout'; kind: MarkdownCalloutKind; title?: string; lines: string[]; lineIndex: number }
  | { type: 'table'; headers: string[]; alignments: MarkdownTableAlignment[]; rows: string[][]; lineIndex: number }
  | { type: 'codeblock'; language: string; code: string; lineIndex: number }
  | { type: 'mathblock'; code: string; lineIndex: number }
  | { type: 'details'; summary: string; blocks: MarkdownBlock[]; lineIndex: number }
  | { type: 'image'; alt: string; src: string; title?: string; lineIndex: number }
  | { type: 'hr'; lineIndex: number }
  | { type: 'paragraph'; text: string; lineIndex: number };

export interface MarkdownLinkRef {
  href: string;
  title?: string;
}

export interface MarkdownFootnote {
  id: string;
  index: number;
  text: string;
}

export interface MarkdownParseContext {
  references?: Record<string, MarkdownLinkRef>;
  footnoteIndexById?: Record<string, number>;
}

export interface MarkdownDocument {
  blocks: MarkdownBlock[];
  references: Record<string, MarkdownLinkRef>;
  footnotes: MarkdownFootnote[];
  footnoteIndexById: Record<string, number>;
}

function splitHrefAndTitle(rawTarget: string): { url: string; title?: string } {
  const trimmed = rawTarget.trim();
  const titleMatch = /^(\S+)\s+(?:"([^"]*)"|'([^']*)')$/.exec(trimmed);
  if (titleMatch) {
    return { url: titleMatch[1], title: titleMatch[2] ?? titleMatch[3] };
  }
  return { url: trimmed };
}

function parseTableCells(line: string): string[] {
  let working = line.trim();
  if (working.startsWith('|')) working = working.slice(1);
  if (working.endsWith('|') && !working.endsWith('\\|')) working = working.slice(0, -1);

  const cells: string[] = [];
  let buf = '';
  let inCode = false;
  for (let i = 0; i < working.length; i++) {
    const ch = working[i];
    if (ch === '\\' && i + 1 < working.length && working[i + 1] === '|') {
      buf += '|';
      i++;
      continue;
    }
    if (ch === '`') {
      inCode = !inCode;
      buf += ch;
      continue;
    }
    if (ch === '|' && !inCode) {
      cells.push(buf.trim());
      buf = '';
      continue;
    }
    buf += ch;
  }
  cells.push(buf.trim());
  return cells;
}

function parseTableSeparatorRow(line: string): MarkdownTableAlignment[] | null {
  const trimmed = line.trim();
  if (!trimmed.includes('-')) return null;
  if (!trimmed.includes('|')) return null;
  const rawCells = parseTableCells(trimmed);
  if (rawCells.length === 0) return null;
  const alignments: MarkdownTableAlignment[] = [];
  for (const cell of rawCells) {
    if (!/^:?-{3,}:?$/.test(cell)) return null;
    const left = cell.startsWith(':');
    const right = cell.endsWith(':');
    if (left && right) alignments.push('center');
    else if (right) alignments.push('right');
    else alignments.push('left');
  }
  return alignments;
}

function computeIndentLevel(line: string): number {
  let spaces = 0;
  for (const ch of line) {
    if (ch === ' ') spaces += 1;
    else if (ch === '\t') spaces += 2;
    else break;
  }
  return Math.min(5, Math.floor(spaces / 2));
}

function isBlockStartLine(lines: string[], idx: number): boolean {
  const line = lines[idx];
  const trimmed = line.trim();
  if (!trimmed) return true;
  if (/^(?:```|~~~)/.test(trimmed)) return true;
  if (trimmed === '$$') return true;
  if (/^#{1,6}\s+/.test(trimmed)) return true;
  if (/^([-*_])(?:\s*\1){2,}$/.test(trimmed)) return true;
  if (CHECKBOX_RE.test(line)) return true;
  if (/^\s*[-*+]\s+/.test(line)) return true;
  if (/^\s*\d+[.)]\s+/.test(line)) return true;
  if (/^\s*>/.test(line)) return true;
  if (/^<details(?:\s+open)?\s*>$/i.test(trimmed)) return true;
  if (/^!\[[^\]]*\]\([^)]+\)$/.test(trimmed)) return true;
  if (trimmed.includes('|') && idx + 1 < lines.length && parseTableSeparatorRow(lines[idx + 1]) !== null) {
    return true;
  }
  return false;
}

export function parseInlineTokens(
  text: string,
  context: MarkdownParseContext = {},
  depth = 0
): MarkdownInlineToken[] {
  if (!text) return [];
  if (depth > 6) return [{ type: 'text', value: text }];

  const tokens: MarkdownInlineToken[] = [];
  const pushText = (val: string) => {
    if (!val) return;
    const prev = tokens[tokens.length - 1];
    if (prev && prev.type === 'text') {
      prev.value += val;
    } else {
      tokens.push({ type: 'text', value: val });
    }
  };

  let i = 0;
  const len = text.length;
  const refs = context.references ?? {};
  const fnMap = context.footnoteIndexById ?? {};

  while (i < len) {
    const ch = text[i];

    // 1. Backslash escape
    if (ch === '\\' && i + 1 < len) {
      const next = text[i + 1];
      if (next === '\n') {
        tokens.push({ type: 'br' });
        i += 2;
        continue;
      }
      if (/[\\`*_{}[\]()#+\-.!~=|<>^]/.test(next)) {
        pushText(next);
        i += 2;
        continue;
      }
    }

    // 2. Explicit newline inside paragraph
    if (ch === '\n') {
      tokens.push({ type: 'br' });
      i += 1;
      continue;
    }

    // 3. Inline code (`...` or ``...``)
    if (ch === '`') {
      const doubleTick = text[i + 1] === '`';
      const delim = doubleTick ? '``' : '`';
      const closeIdx = text.indexOf(delim, i + delim.length);
      if (closeIdx !== -1) {
        const inner = text.slice(i + delim.length, closeIdx);
        tokens.push({ type: 'code', value: doubleTick ? inner.trim() : inner });
        i = closeIdx + delim.length;
        continue;
      }
    }

    // 4. Safe HTML inline tags (<br>, <u>, <mark>, <sup>, <sub>, <kbd>) & Autolinks (<https://...>, <user@host>)
    if (ch === '<') {
      const brMatch = /^<br\s*\/?>/i.exec(text.slice(i));
      if (brMatch) {
        tokens.push({ type: 'br' });
        i += brMatch[0].length;
        continue;
      }

      const tagMatch = /^<(u|mark|sup|sub|kbd)>([\s\S]*?)<\/\1>/i.exec(text.slice(i));
      if (tagMatch) {
        const tag = tagMatch[1].toLowerCase();
        const inner = tagMatch[2];
        if (tag === 'kbd') {
          tokens.push({ type: 'kbd', value: inner });
        } else {
          const children = parseInlineTokens(inner, context, depth + 1);
          if (tag === 'u') tokens.push({ type: 'underline', children });
          else if (tag === 'mark') tokens.push({ type: 'highlight', children });
          else if (tag === 'sup') tokens.push({ type: 'sup', children });
          else if (tag === 'sub') tokens.push({ type: 'sub', children });
        }
        i += tagMatch[0].length;
        continue;
      }

      const autoLinkMatch = /^<((?:https?:\/\/|mailto:)[^>\s]+)>/.exec(text.slice(i));
      if (autoLinkMatch) {
        const href = sanitizeSafeUrl(autoLinkMatch[1]);
        if (href) {
          tokens.push({
            type: 'link',
            href,
            children: [{ type: 'text', value: autoLinkMatch[1].replace(/^mailto:/i, '') }],
          });
          i += autoLinkMatch[0].length;
          continue;
        }
      }

      const autoMailMatch = /^<([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})>/.exec(text.slice(i));
      if (autoMailMatch) {
        const href = sanitizeSafeUrl(`mailto:${autoMailMatch[1]}`);
        if (href) {
          tokens.push({
            type: 'link',
            href,
            children: [{ type: 'text', value: autoMailMatch[1] }],
          });
          i += autoMailMatch[0].length;
          continue;
        }
      }
    }

    // 5. Inline image ![alt](url "title")
    if (ch === '!' && text[i + 1] === '[') {
      const imgMatch = /^!\[([^\]]*)\]\(([^)\n]+)\)/.exec(text.slice(i));
      if (imgMatch) {
        const { url, title } = splitHrefAndTitle(imgMatch[2]);
        const safeSrc = sanitizeMarkdownImageUrl(url);
        if (safeSrc) {
          tokens.push({ type: 'image', alt: imgMatch[1], src: safeSrc, title });
        } else {
          pushText(imgMatch[1] || imgMatch[0]);
        }
        i += imgMatch[0].length;
        continue;
      }
    }

    // 6. Footnote reference [^id]
    if (ch === '[' && text[i + 1] === '^') {
      const fnMatch = /^\[\^([A-Za-z0-9_-]+)\]/.exec(text.slice(i));
      if (fnMatch) {
        const fnId = fnMatch[1];
        const fnIdx = fnMap[fnId];
        if (fnIdx !== undefined) {
          tokens.push({ type: 'footnote_ref', id: fnId, index: fnIdx });
          i += fnMatch[0].length;
          continue;
        }
      }
    }

    // 7. Markdown link [label](url "title") or reference link [label][ref]
    if (ch === '[') {
      const linkMatch = /^\[((?:[^\]\\]|\\.)+)\]\(([^)\n]+)\)/.exec(text.slice(i));
      if (linkMatch) {
        const labelRaw = linkMatch[1];
        const { url, title } = splitHrefAndTitle(linkMatch[2]);
        const href = sanitizeMarkdownLinkUrl(url);
        const children = parseInlineTokens(labelRaw, context, depth + 1);
        if (href) {
          tokens.push({ type: 'link', href, title, children });
        } else {
          tokens.push(...children);
        }
        i += linkMatch[0].length;
        continue;
      }

      const refLinkMatch = /^\[((?:[^\]\\]|\\.)+)\]\[([^\]]*)\]/.exec(text.slice(i));
      if (refLinkMatch) {
        const labelRaw = refLinkMatch[1];
        const refKey = (refLinkMatch[2] || labelRaw).trim().toLowerCase();
        const refDef = refs[refKey];
        if (refDef) {
          tokens.push({
            type: 'link',
            href: refDef.href,
            title: refDef.title,
            children: parseInlineTokens(labelRaw, context, depth + 1),
          });
          i += refLinkMatch[0].length;
          continue;
        }
      }
    }

    // 8. Bold + Italic (***...*** or ___...___)
    if (text.startsWith('***', i) || text.startsWith('___', i)) {
      const delim = text.slice(i, i + 3);
      const closeIdx = text.indexOf(delim, i + 3);
      if (closeIdx !== -1 && closeIdx > i + 3) {
        const inner = text.slice(i + 3, closeIdx);
        tokens.push({
          type: 'bold',
          children: [{ type: 'italic', children: parseInlineTokens(inner, context, depth + 1) }],
        });
        i = closeIdx + 3;
        continue;
      }
    }

    // 9. Bold (**...** or __...__)
    if (text.startsWith('**', i) || text.startsWith('__', i)) {
      const delim = text.slice(i, i + 2);
      const prevChar = i > 0 ? text[i - 1] : '';
      const canOpen = delim === '**' || !/[A-Za-z0-9]/.test(prevChar);
      if (canOpen) {
        const closeIdx = text.indexOf(delim, i + 2);
        if (closeIdx !== -1 && closeIdx > i + 2) {
          const inner = text.slice(i + 2, closeIdx);
          if (!inner.startsWith(' ') && !inner.endsWith(' ')) {
            tokens.push({ type: 'bold', children: parseInlineTokens(inner, context, depth + 1) });
            i = closeIdx + 2;
            continue;
          }
        }
      }
    }

    // 10. Strikethrough (~~...~~)
    if (text.startsWith('~~', i)) {
      const closeIdx = text.indexOf('~~', i + 2);
      if (closeIdx !== -1 && closeIdx > i + 2) {
        const inner = text.slice(i + 2, closeIdx);
        tokens.push({ type: 'strike', children: parseInlineTokens(inner, context, depth + 1) });
        i = closeIdx + 2;
        continue;
      }
    }

    // 11. Highlight (==...==)
    if (text.startsWith('==', i)) {
      const closeIdx = text.indexOf('==', i + 2);
      if (closeIdx !== -1 && closeIdx > i + 2) {
        const inner = text.slice(i + 2, closeIdx);
        tokens.push({ type: 'highlight', children: parseInlineTokens(inner, context, depth + 1) });
        i = closeIdx + 2;
        continue;
      }
    }

    // 12. Italic (*...* or _..._)
    if (ch === '*' || ch === '_') {
      const prevChar = i > 0 ? text[i - 1] : '';
      const nextChar = text[i + 1] ?? '';
      const canOpen =
        nextChar &&
        nextChar !== ch &&
        nextChar !== ' ' &&
        (ch === '*' || !/[A-Za-z0-9]/.test(prevChar));
      if (canOpen) {
        let closeIdx = text.indexOf(ch, i + 1);
        while (closeIdx !== -1) {
          const beforeClose = text[closeIdx - 1];
          const afterClose = text[closeIdx + 1] ?? '';
          const validBoundary =
            beforeClose !== ' ' &&
            beforeClose !== '\\' &&
            (ch === '*' || !/[A-Za-z0-9]/.test(afterClose));
          if (validBoundary) break;
          closeIdx = text.indexOf(ch, closeIdx + 1);
        }
        if (closeIdx !== -1 && closeIdx > i + 1) {
          const inner = text.slice(i + 1, closeIdx);
          tokens.push({ type: 'italic', children: parseInlineTokens(inner, context, depth + 1) });
          i = closeIdx + 1;
          continue;
        }
      }
    }

    // 13. Superscript (^...^)
    if (ch === '^' && text[i + 1] && text[i + 1] !== ' ' && text[i + 1] !== '^') {
      const closeIdx = text.indexOf('^', i + 1);
      if (closeIdx !== -1 && closeIdx > i + 1 && !text.slice(i + 1, closeIdx).includes('\n')) {
        const inner = text.slice(i + 1, closeIdx);
        if (!inner.endsWith(' ')) {
          tokens.push({ type: 'sup', children: parseInlineTokens(inner, context, depth + 1) });
          i = closeIdx + 1;
          continue;
        }
      }
    }

    // 14. Subscript (~...~, single tilde only)
    if (ch === '~' && text[i + 1] && text[i + 1] !== '~' && text[i + 1] !== ' ') {
      const closeIdx = text.indexOf('~', i + 1);
      if (
        closeIdx !== -1 &&
        closeIdx > i + 1 &&
        text[closeIdx + 1] !== '~' &&
        !text.slice(i + 1, closeIdx).includes('\n')
      ) {
        const inner = text.slice(i + 1, closeIdx);
        if (!inner.endsWith(' ')) {
          tokens.push({ type: 'sub', children: parseInlineTokens(inner, context, depth + 1) });
          i = closeIdx + 1;
          continue;
        }
      }
    }

    // 15. Inline math ($expr$)
    if (ch === '$' && text[i + 1] && text[i + 1] !== '$' && text[i + 1] !== ' ') {
      const closeIdx = text.indexOf('$', i + 1);
      if (closeIdx !== -1 && closeIdx > i + 1) {
        const inner = text.slice(i + 1, closeIdx);
        if (!inner.includes('\n') && !inner.endsWith(' ') && !/^\d+(?:[.,]\d+)?$/.test(inner)) {
          tokens.push({ type: 'math', value: inner });
          i = closeIdx + 1;
          continue;
        }
      }
    }

    // 16. Bare URL autolink (GFM: https://... or http://...)
    if (
      (text.startsWith('https://', i) || text.startsWith('http://', i)) &&
      (i === 0 || /[\s([{-]/.test(text[i - 1]))
    ) {
      const urlMatch = /^(https?:\/\/[^\s<>()]+(?:\([^\s<>()]*\)[^\s<>()]*)*)/.exec(text.slice(i));
      if (urlMatch) {
        let rawUrl = urlMatch[1];
        while (/[.,;:!?]$/.test(rawUrl)) {
          rawUrl = rawUrl.slice(0, -1);
        }
        const safe = sanitizeSafeUrl(rawUrl);
        if (safe) {
          tokens.push({ type: 'link', href: safe, children: [{ type: 'text', value: rawUrl }] });
          i += rawUrl.length;
          continue;
        }
      }
    }

    pushText(ch);
    i += 1;
  }

  return tokens;
}

function parseBlocksSlice(lines: string[], baseLineOffset: number): MarkdownBlock[] {
  const blocks: MarkdownBlock[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    // 1. Fenced code block (``` or ~~~)
    const fenceMatch = /^(`{3,}|~{3,})(.*)$/.exec(trimmed);
    if (fenceMatch) {
      const fenceChar = fenceMatch[1][0];
      const fenceLen = fenceMatch[1].length;
      const language = fenceMatch[2].trim();
      const startLine = baseLineOffset + i;
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length) {
        const closeTrim = lines[i].trim();
        if (
          closeTrim.length >= fenceLen &&
          closeTrim.split('').every((c) => c === fenceChar)
        ) {
          i += 1;
          break;
        }
        codeLines.push(lines[i]);
        i += 1;
      }
      blocks.push({ type: 'codeblock', language, code: codeLines.join('\n'), lineIndex: startLine });
      continue;
    }

    // 2. Display math block ($$ ... $$)
    if (trimmed === '$$') {
      const startLine = baseLineOffset + i;
      const mathLines: string[] = [];
      i += 1;
      while (i < lines.length && lines[i].trim() !== '$$') {
        mathLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length && lines[i].trim() === '$$') i += 1;
      blocks.push({ type: 'mathblock', code: mathLines.join('\n'), lineIndex: startLine });
      continue;
    }

    // 3. Collapsible <details> block (Nextcloud / GFM)
    if (/^<details(?:\s+open)?\s*>$/i.test(trimmed)) {
      const startLine = baseLineOffset + i;
      let summary = 'Details';
      const innerStart = i + 1;
      let innerEnd = lines.length;
      let depth = 1;
      let j = i + 1;
      while (j < lines.length) {
        const jt = lines[j].trim();
        if (/^<details(?:\s+open)?\s*>$/i.test(jt)) depth += 1;
        else if (/^<\/details>$/i.test(jt)) {
          depth -= 1;
          if (depth === 0) {
            innerEnd = j;
            break;
          }
        }
        j += 1;
      }

      let bodyStart = innerStart;
      if (bodyStart < innerEnd) {
        const sumMatch = /^<summary>([\s\S]*?)<\/summary>$/i.exec(lines[bodyStart].trim());
        if (sumMatch) {
          summary = sumMatch[1].trim() || 'Details';
          bodyStart += 1;
        }
      }

      const innerBlocks = parseBlocksSlice(lines.slice(bodyStart, innerEnd), baseLineOffset + bodyStart);
      blocks.push({ type: 'details', summary, blocks: innerBlocks, lineIndex: startLine });
      i = innerEnd < lines.length ? innerEnd + 1 : lines.length;
      continue;
    }

    // 4. ATX Headings (# .. ######)
    const atxMatch = /^(#{1,6})\s+(.+?)(?:\s+#+)?$/.exec(trimmed);
    if (atxMatch) {
      const level = atxMatch[1].length as 1 | 2 | 3 | 4 | 5 | 6;
      const text = atxMatch[2].trim();
      blocks.push({
        type: 'heading',
        level,
        text,
        slug: slugifyHeading(text),
        lineIndex: baseLineOffset + i,
      });
      i += 1;
      continue;
    }

    // 5. Horizontal Rule (---, ***, ___)
    if (/^([-*_])(?:\s*\1){2,}$/.test(trimmed)) {
      blocks.push({ type: 'hr', lineIndex: baseLineOffset + i });
      i += 1;
      continue;
    }

    // 6. GFM Pipe Table
    if (trimmed.includes('|') && i + 1 < lines.length) {
      const alignments = parseTableSeparatorRow(lines[i + 1]);
      if (alignments) {
        const startLine = baseLineOffset + i;
        const headers = parseTableCells(line);
        const colCount = Math.max(headers.length, alignments.length);
        while (headers.length < colCount) headers.push('');
        while (alignments.length < colCount) alignments.push('left');

        const rows: string[][] = [];
        i += 2;
        while (i < lines.length) {
          const rowTrim = lines[i].trim();
          if (!rowTrim || !rowTrim.includes('|')) break;
          if (parseTableSeparatorRow(rowTrim)) break;
          const cells = parseTableCells(lines[i]);
          while (cells.length < colCount) cells.push('');
          rows.push(cells.slice(0, colCount));
          i += 1;
        }
        blocks.push({ type: 'table', headers: headers.slice(0, colCount), alignments, rows, lineIndex: startLine });
        continue;
      }
    }

    // 7. Standalone Image line
    const imgOnlyMatch = /^!\[([^\]]*)\]\(([^)\n]+)\)$/.exec(trimmed);
    if (imgOnlyMatch) {
      const { url, title } = splitHrefAndTitle(imgOnlyMatch[2]);
      const safeSrc = sanitizeMarkdownImageUrl(url);
      if (safeSrc) {
        blocks.push({
          type: 'image',
          alt: imgOnlyMatch[1],
          src: safeSrc,
          title,
          lineIndex: baseLineOffset + i,
        });
        i += 1;
        continue;
      }
    }

    // 8. Blockquote & Nextcloud / GFM Callout (> [!NOTE], > ...)
    const quoteMatch = /^\s*(>+)\s?(.*)$/.exec(line);
    if (quoteMatch) {
      const startLine = baseLineOffset + i;
      const depth = quoteMatch[1].length;
      const firstBody = quoteMatch[2];
      const calloutMatch = /^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\](?:\s+(.*))?$/i.exec(firstBody.trim());

      const collected: string[] = [];
      if (!calloutMatch) {
        collected.push(firstBody);
      }
      i += 1;
      while (i < lines.length) {
        const nextQ = /^\s*(>+)\s?(.*)$/.exec(lines[i]);
        if (!nextQ) break;
        if (!calloutMatch && nextQ[1].length !== depth) break;
        collected.push(nextQ[2]);
        i += 1;
      }

      if (calloutMatch) {
        blocks.push({
          type: 'callout',
          kind: calloutMatch[1].toLowerCase() as MarkdownCalloutKind,
          title: calloutMatch[2]?.trim() || undefined,
          lines: collected,
          lineIndex: startLine,
        });
      } else {
        blocks.push({
          type: 'blockquote',
          lines: collected,
          depth,
          lineIndex: startLine,
        });
      }
      continue;
    }

    // 9. Interactive Checkbox (- [ ] / - [x] with nested indentation)
    const cbMatch = CHECKBOX_RE.exec(line);
    if (cbMatch) {
      blocks.push({
        type: 'checkbox',
        checked: cbMatch[2].toLowerCase() === 'x',
        text: cbMatch[3].trim(),
        indent: computeIndentLevel(line),
        lineIndex: baseLineOffset + i,
      });
      i += 1;
      continue;
    }

    // 10. Unordered list (-, *, + with nested indentation)
    if (/^\s*[-*+]\s+/.test(line)) {
      blocks.push({
        type: 'bullet',
        text: line.replace(/^\s*[-*+]\s+/, ''),
        indent: computeIndentLevel(line),
        lineIndex: baseLineOffset + i,
      });
      i += 1;
      continue;
    }

    // 11. Ordered list (1. / 1) with nested indentation)
    const ordMatch = /^\s*(\d+)[.)]\s+(.*)$/.exec(line);
    if (ordMatch) {
      blocks.push({
        type: 'ordered',
        number: ordMatch[1],
        text: ordMatch[2],
        indent: computeIndentLevel(line),
        lineIndex: baseLineOffset + i,
      });
      i += 1;
      continue;
    }

    // 12. Setext heading (next line is === or ---)
    if (i + 1 < lines.length) {
      const nextTrim = lines[i + 1].trim();
      if (/^={3,}$/.test(nextTrim)) {
        blocks.push({
          type: 'heading',
          level: 1,
          text: trimmed,
          slug: slugifyHeading(trimmed),
          lineIndex: baseLineOffset + i,
        });
        i += 2;
        continue;
      }
      if (/^-{3,}$/.test(nextTrim)) {
        blocks.push({
          type: 'heading',
          level: 2,
          text: trimmed,
          slug: slugifyHeading(trimmed),
          lineIndex: baseLineOffset + i,
        });
        i += 2;
        continue;
      }
    }

    // 13. Multi-line paragraph (preserving single line breaks as in Nextcloud Notes)
    const startLine = baseLineOffset + i;
    const paraLines: string[] = [line.replace(/[ \t]+$/, '')];
    i += 1;
    while (i < lines.length && !isBlockStartLine(lines, i)) {
      // Stop before Setext underline of next line
      if (i + 1 < lines.length && /^(?:={3,}|-{3,})$/.test(lines[i + 1].trim())) break;
      paraLines.push(lines[i].replace(/[ \t]+$/, ''));
      i += 1;
    }
    blocks.push({ type: 'paragraph', text: paraLines.join('\n'), lineIndex: startLine });
  }

  return blocks;
}

export function parseMarkdownDocument(content: string): MarkdownDocument {
  const rawLines = content.replace(/\r\n/g, '\n').split('\n');
  const references: Record<string, MarkdownLinkRef> = {};
  const footnotes: MarkdownFootnote[] = [];
  const footnoteIndexById: Record<string, number> = {};

  // Pass 1: Extract reference link definitions ([id]: url) and footnote definitions ([^id]: text)
  // while preserving original line indices (blanking out extracted definition lines).
  const bodyLines = [...rawLines];
  let inFence = false;
  let fenceChar = '';
  let fenceLen = 0;

  for (let i = 0; i < rawLines.length; i++) {
    const trimmed = rawLines[i].trim();
    const fm = /^(`{3,}|~{3,})/.exec(trimmed);
    if (fm) {
      if (!inFence) {
        inFence = true;
        fenceChar = fm[1][0];
        fenceLen = fm[1].length;
      } else if (trimmed.length >= fenceLen && trimmed.split('').every((c) => c === fenceChar)) {
        inFence = false;
      }
      continue;
    }
    if (inFence) continue;

    const fnDef = /^\[\^([A-Za-z0-9_-]+)\]:\s+(.*)$/.exec(trimmed);
    if (fnDef) {
      const fnId = fnDef[1];
      if (footnoteIndexById[fnId] === undefined) {
        const index = footnotes.length + 1;
        footnoteIndexById[fnId] = index;
        footnotes.push({ id: fnId, index, text: fnDef[2].trim() });
      }
      bodyLines[i] = '';
      continue;
    }

    const refDef = /^\[([^\]^][^\]]*)\]:\s+(\S+)(?:\s+(?:"([^"]*)"|'([^']*)'))?$/.exec(trimmed);
    if (refDef) {
      const href = sanitizeMarkdownLinkUrl(refDef[2]);
      if (href) {
        references[refDef[1].trim().toLowerCase()] = {
          href,
          title: refDef[3] ?? refDef[4],
        };
        bodyLines[i] = '';
      }
    }
  }

  const blocks = parseBlocksSlice(bodyLines, 0);
  return { blocks, references, footnotes, footnoteIndexById };
}

export function parseMarkdownBlocks(content: string): MarkdownBlock[] {
  return parseMarkdownDocument(content).blocks;
}

// ---------------------------------------------------------------------------
// Browser-seitige Nextcloud CardDAV & Nextcloud Notes Sync-Helfer
// ---------------------------------------------------------------------------
function encodeBasicAuth(username: string, password: string): string {
  const bytes = new TextEncoder().encode(`${username}:${password}`);
  let binary = '';
  for (const b of bytes) binary += String.fromCharCode(b);
  return `Basic ${btoa(binary)}`;
}

function normalizeRemoteServerUrl(raw: string): string {
  const safe = sanitizeSafeUrl(raw);
  if (!safe || safe.startsWith('mailto:')) {
    throw new Error('Ungültige Server-URL: Bitte eine gültige https://- oder http://-Adresse angeben.');
  }
  return safe.replace(/\/+$/, '');
}

function wrapFetchError(err: unknown): Error {
  if (err instanceof TypeError) {
    return new Error(
      'Verbindung im Browser blockiert (CORS oder Server nicht erreichbar). Im nativen Linux-Client (GTK3) erfolgt die Synchronisation direkt ohne Browser-CORS-Grenzen.'
    );
  }
  return err instanceof Error ? err : new Error(String(err));
}

export async function syncCardDavSourceWeb(
  source: ContactSource,
  password: string,
  existingContacts: ContactItem[]
): Promise<{ contacts: ContactItem[]; pulled: number }> {
  const remoteUrl = normalizeRemoteServerUrl(source.remoteUrl ?? '');
  const reportBody =
    '<?xml version="1.0" encoding="UTF-8"?>' +
    '<c:addressbook-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav">' +
    '<d:prop><d:getetag/><c:address-data/></d:prop>' +
    '</c:addressbook-query>';

  let response: Response;
  try {
    response = await fetch(remoteUrl, {
      method: 'REPORT',
      headers: {
        Authorization: encodeBasicAuth(source.username ?? '', password),
        Depth: '1',
        'Content-Type': 'application/xml; charset=utf-8',
      },
      body: reportBody,
    });
  } catch (err) {
    throw wrapFetchError(err);
  }

  if (response.status === 401 || response.status === 403) {
    throw new Error(`Anmeldung fehlgeschlagen (HTTP ${response.status}). Benutzername und App-Passwort prüfen.`);
  }
  if (!response.ok) {
    throw new Error(`CardDAV-Serverfehler (HTTP ${response.status}).`);
  }

  const xmlText = await response.text();
  if (xmlText.length > MAX_IMPORT_CHARS) {
    throw new Error('Serverantwort überschreitet das Sicherheitslimit von 10 MB.');
  }

  const parser = new DOMParser();
  const doc = parser.parseFromString(xmlText, 'application/xml');
  const responses = Array.from(doc.getElementsByTagNameNS('*', 'response'));
  const existingByUid = new Map(
    existingContacts.filter((c) => c.sourceId === source.id).map((c) => [c.uid, c])
  );

  const mergedForSource: ContactItem[] = [];
  for (const resp of responses) {
    const hrefNode = resp.getElementsByTagNameNS('*', 'href')[0];
    const etagNode = resp.getElementsByTagNameNS('*', 'getetag')[0];
    const addrNode = resp.getElementsByTagNameNS('*', 'address-data')[0];
    const vcardText = addrNode?.textContent?.trim();
    if (!vcardText) continue;

    const parsed = parseVcards(vcardText, source.id);
    for (const item of parsed) {
      const prev = existingByUid.get(item.uid);
      mergedForSource.push({
        ...item,
        id: prev?.id ?? item.id,
        createdAt: prev?.createdAt ?? item.createdAt,
        favorite: item.favorite || Boolean(prev?.favorite),
        remoteHref: hrefNode?.textContent ? new URL(hrefNode.textContent, remoteUrl).toString() : undefined,
        etag: etagNode?.textContent?.trim() || undefined,
        syncDirty: false,
      });
    }
  }

  const otherContacts = existingContacts.filter((c) => c.sourceId !== source.id);
  return {
    contacts: [...otherContacts, ...mergedForSource],
    pulled: mergedForSource.length,
  };
}

export async function syncNextcloudNotesSourceWeb(
  source: NoteSource,
  password: string,
  existingNotes: NoteItem[]
): Promise<{ notes: NoteItem[]; pulled: number; pushed: number }> {
  const base = normalizeRemoteServerUrl(source.serverUrl ?? '');
  const endpoint = base.endsWith('/index.php/apps/notes/api/v1/notes')
    ? base
    : `${base}/index.php/apps/notes/api/v1/notes`;
  const auth = encodeBasicAuth(source.username ?? '', password);

  let pushed = 0;
  // 1. Lokal geänderte Notizen pushen
  const dirtyNotes = existingNotes.filter((n) => n.sourceId === source.id && n.syncDirty);
  for (const note of dirtyNotes) {
    const targetUrl = note.remoteId ? `${endpoint}/${note.remoteId}` : endpoint;
    const method = note.remoteId ? 'PUT' : 'POST';
    try {
      const pushResp = await fetch(targetUrl, {
        method,
        headers: {
          Authorization: auth,
          'Content-Type': 'application/json; charset=utf-8',
          Accept: 'application/json',
          'OCS-APIRequest': 'true',
        },
        body: JSON.stringify({
          title: note.title,
          content: note.content,
          category: note.category,
          favorite: note.favorite,
        }),
      });
      if (pushResp.ok) pushed++;
    } catch (err) {
      throw wrapFetchError(err);
    }
  }

  // 2. Server-Notizen abrufen
  let response: Response;
  try {
    response = await fetch(endpoint, {
      method: 'GET',
      headers: {
        Authorization: auth,
        Accept: 'application/json',
        'OCS-APIRequest': 'true',
      },
    });
  } catch (err) {
    throw wrapFetchError(err);
  }

  if (response.status === 401 || response.status === 403) {
    throw new Error(`Anmeldung fehlgeschlagen (HTTP ${response.status}). Benutzername und App-Passwort prüfen.`);
  }
  if (!response.ok) {
    throw new Error(`Nextcloud Notes API-Fehler (HTTP ${response.status}).`);
  }

  const rawText = await response.text();
  if (rawText.length > MAX_IMPORT_CHARS) {
    throw new Error('Serverantwort überschreitet das Sicherheitslimit von 10 MB.');
  }
  const remoteItems = JSON.parse(rawText);
  if (!Array.isArray(remoteItems)) {
    throw new Error('Nextcloud Notes API lieferte keine Notizliste zurück.');
  }

  const existingByRemoteId = new Map<number, NoteItem>();
  for (const n of existingNotes) {
    if (n.sourceId === source.id && typeof n.remoteId === 'number') {
      existingByRemoteId.set(n.remoteId, n);
    }
  }

  const mergedForSource: NoteItem[] = [];
  for (const item of remoteItems) {
    if (!item || typeof item.id !== 'number') continue;
    const prev = existingByRemoteId.get(item.id);
    const updatedAt =
      typeof item.modified === 'number' && item.modified > 0
        ? new Date(item.modified * 1000).toISOString()
        : new Date().toISOString();

    mergedForSource.push({
      id: prev?.id ?? generateId(`note_nc_${item.id}`),
      sourceId: source.id,
      remoteId: item.id,
      title: typeof item.title === 'string' && item.title.trim() ? item.title : 'Ohne Titel',
      content: typeof item.content === 'string' ? item.content : '',
      category: typeof item.category === 'string' && item.category.trim() ? item.category : 'Allgemein',
      tags: prev?.tags ?? [],
      pinned: prev?.pinned ?? false,
      favorite: Boolean(item.favorite),
      journalDate: prev?.journalDate,
      linkedEventId: prev?.linkedEventId,
      createdAt: prev?.createdAt ?? updatedAt,
      updatedAt,
      etag: typeof item.etag === 'string' ? item.etag.replace(/^"|"$/g, '') : undefined,
      syncDirty: false,
    });
  }

  const otherNotes = existingNotes.filter((n) => n.sourceId !== source.id);
  return {
    notes: [...otherNotes, ...mergedForSource],
    pulled: mergedForSource.length,
    pushed,
  };
}
