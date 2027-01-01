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

export function countMarkdownWords(content: string): number {
  if (!content || !content.trim()) return 0;
  const cleaned = content
    .replace(/\r\n/g, '\n')
    .replace(/^\s*```[^\n]*$/gm, ' ')
    .replace(/^\s*[-*+]\s+\[[ xX]\]\s*/gm, ' ')
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1');
  return cleaned
    .trim()
    .split(/\s+/)
    .filter((tok) => /[\p{L}\p{N}]/u.test(tok)).length;
}

export type MarkdownInlineToken =
  | { type: 'text'; value: string }
  | { type: 'bold'; value: string }
  | { type: 'italic'; value: string }
  | { type: 'strike'; value: string }
  | { type: 'code'; value: string }
  | { type: 'link'; label: string; href: string };

export type MarkdownBlock =
  | { type: 'heading'; level: 1 | 2 | 3; text: string; lineIndex: number }
  | { type: 'checkbox'; checked: boolean; text: string; lineIndex: number }
  | { type: 'bullet'; text: string; lineIndex: number }
  | { type: 'ordered'; number: string; text: string; lineIndex: number }
  | { type: 'blockquote'; text: string; lineIndex: number }
  | { type: 'codeblock'; language: string; code: string; lineIndex: number }
  | { type: 'hr'; lineIndex: number }
  | { type: 'paragraph'; text: string; lineIndex: number };

export function parseInlineTokens(text: string): MarkdownInlineToken[] {
  const tokens: MarkdownInlineToken[] = [];
  const pattern = /(\*\*[^*]+\*\*|~~[^~]+~~|`[^`]+`|\*[^*]+\*|\[[^\]]+\]\([^)]+\))/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      tokens.push({ type: 'text', value: text.slice(lastIndex, match.index) });
    }
    const raw = match[0];
    if (raw.startsWith('**') && raw.endsWith('**')) {
      tokens.push({ type: 'bold', value: raw.slice(2, -2) });
    } else if (raw.startsWith('~~') && raw.endsWith('~~')) {
      tokens.push({ type: 'strike', value: raw.slice(2, -2) });
    } else if (raw.startsWith('`') && raw.endsWith('`')) {
      tokens.push({ type: 'code', value: raw.slice(1, -1) });
    } else if (raw.startsWith('*') && raw.endsWith('*')) {
      tokens.push({ type: 'italic', value: raw.slice(1, -1) });
    } else if (raw.startsWith('[')) {
      const mid = raw.indexOf('](');
      if (mid !== -1) {
        const label = raw.slice(1, mid);
        const href = sanitizeSafeUrl(raw.slice(mid + 2, -1));
        if (href) {
          tokens.push({ type: 'link', label, href });
        } else {
          tokens.push({ type: 'text', value: label });
        }
      } else {
        tokens.push({ type: 'text', value: raw });
      }
    }
    lastIndex = pattern.lastIndex;
  }

  if (lastIndex < text.length) {
    tokens.push({ type: 'text', value: text.slice(lastIndex) });
  }
  return tokens;
}

export function parseMarkdownBlocks(content: string): MarkdownBlock[] {
  const lines = content.replace(/\r\n/g, '\n').split('\n');
  const blocks: MarkdownBlock[] = [];
  let inCode = false;
  let codeLang = '';
  let codeStart = 0;
  let codeLines: string[] = [];

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const trimmed = line.trim();

    if (trimmed.startsWith('```')) {
      if (!inCode) {
        inCode = true;
        codeLang = trimmed.slice(3).trim();
        codeStart = i;
        codeLines = [];
      } else {
        blocks.push({ type: 'codeblock', language: codeLang, code: codeLines.join('\n'), lineIndex: codeStart });
        inCode = false;
        codeLang = '';
        codeLines = [];
      }
      continue;
    }

    if (inCode) {
      codeLines.push(line);
      continue;
    }

    if (!trimmed) continue;

    if (/^([-*_]){3,}$/.test(trimmed)) {
      blocks.push({ type: 'hr', lineIndex: i });
      continue;
    }

    if (trimmed.startsWith('### ')) {
      blocks.push({ type: 'heading', level: 3, text: trimmed.slice(4).trim(), lineIndex: i });
      continue;
    }
    if (trimmed.startsWith('## ')) {
      blocks.push({ type: 'heading', level: 2, text: trimmed.slice(3).trim(), lineIndex: i });
      continue;
    }
    if (trimmed.startsWith('# ')) {
      blocks.push({ type: 'heading', level: 1, text: trimmed.slice(2).trim(), lineIndex: i });
      continue;
    }

    const cbMatch = CHECKBOX_RE.exec(line);
    if (cbMatch) {
      blocks.push({
        type: 'checkbox',
        checked: cbMatch[2].toLowerCase() === 'x',
        text: cbMatch[3].trim(),
        lineIndex: i,
      });
      continue;
    }

    if (/^\s*[-*+]\s+/.test(line)) {
      blocks.push({ type: 'bullet', text: line.replace(/^\s*[-*+]\s+/, ''), lineIndex: i });
      continue;
    }

    const ordMatch = /^\s*(\d+)\.\s+(.*)$/.exec(line);
    if (ordMatch) {
      blocks.push({ type: 'ordered', number: ordMatch[1], text: ordMatch[2], lineIndex: i });
      continue;
    }

    if (trimmed.startsWith('> ')) {
      blocks.push({ type: 'blockquote', text: trimmed.slice(2), lineIndex: i });
      continue;
    }

    blocks.push({ type: 'paragraph', text: trimmed, lineIndex: i });
  }

  if (inCode && codeLines.length > 0) {
    blocks.push({ type: 'codeblock', language: codeLang, code: codeLines.join('\n'), lineIndex: codeStart });
  }

  return blocks;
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
