/**
 * Strict Nextcloud Deck Markdown (CommonMark + GFM strikethrough & task lists)
 * bidirectional DOM renderer and serializer.
 *
 * Security & compatibility guarantees:
 * - Zero raw HTML injection: Markdown is converted into DOM nodes strictly via
 *   `document.createElement` and `document.createTextNode` (never `innerHTML`).
 * - URL scheme allowlist: Only `http:`, `https:`, and `mailto:` links are accepted;
 *   `javascript:`, `data:`, and other schemes are downgraded to plain text.
 * - Strict Nextcloud Deck syntax output: Emits only `#`..`######`, `**bold**`,
 *   `*italic*`, `~~strike~~`, `` `code` ``, fenced code blocks, `- `, `1. `,
 *   `- [ ]` / `- [x]`, `> `, `[label](url)`, and `---` — zero raw HTML tags.
 */

const SAFE_URL_RE = /^(https?:\/\/|mailto:)/i;

export function isSafeNextcloudUrl(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed) return false;
  if (/[\u0000-\u001f\s]/.test(trimmed)) return false;
  return SAFE_URL_RE.test(trimmed);
}

export function sanitizeNextcloudUrl(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const candidate =
    !/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(trimmed) && /^[\w.-]+\.[a-zA-Z]{2,}(\/|$)/.test(trimmed)
      ? `https://${trimmed}`
      : trimmed;
  return isSafeNextcloudUrl(candidate) ? candidate : null;
}

/**
 * Parse inline Nextcloud Deck Markdown tokens into safe DOM nodes.
 */
function appendInlineNodes(doc: Document, parent: Node, text: string): void {
  const tokenRe =
    /(`[^`\n]+`|\*\*[^*\n]+?\*\*|~~[^~\n]+?~~|\*[^*\n]+?\*|\[([^\]\n]+)\]\(([^)\s]+)\))/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = tokenRe.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parent.appendChild(doc.createTextNode(text.slice(lastIndex, match.index)));
    }
    const token = match[0];
    if (token.startsWith('`') && token.endsWith('`') && token.length >= 3) {
      const code = doc.createElement('code');
      code.textContent = token.slice(1, -1);
      parent.appendChild(code);
    } else if (token.startsWith('**') && token.endsWith('**') && token.length >= 5) {
      const strong = doc.createElement('strong');
      appendInlineNodes(doc, strong, token.slice(2, -2));
      parent.appendChild(strong);
    } else if (token.startsWith('~~') && token.endsWith('~~') && token.length >= 5) {
      const del = doc.createElement('del');
      appendInlineNodes(doc, del, token.slice(2, -2));
      parent.appendChild(del);
    } else if (token.startsWith('*') && token.endsWith('*') && token.length >= 3) {
      const em = doc.createElement('em');
      appendInlineNodes(doc, em, token.slice(1, -1));
      parent.appendChild(em);
    } else if (match[2] !== undefined && match[3] !== undefined) {
      const linkText = match[2];
      const rawUrl = match[3];
      if (isSafeNextcloudUrl(rawUrl)) {
        const a = doc.createElement('a');
        a.setAttribute('href', rawUrl);
        a.setAttribute('rel', 'noopener noreferrer');
        a.textContent = linkText;
        parent.appendChild(a);
      } else {
        parent.appendChild(doc.createTextNode(linkText));
      }
    } else {
      parent.appendChild(doc.createTextNode(token));
    }
    lastIndex = match.index + token.length;
  }

  if (lastIndex < text.length) {
    parent.appendChild(doc.createTextNode(text.slice(lastIndex)));
  }
}

function createTaskListItem(doc: Document, checked: boolean, text: string): HTMLLIElement {
  const li = doc.createElement('li');
  li.setAttribute('data-task-item', 'true');
  const cb = doc.createElement('input');
  cb.type = 'checkbox';
  cb.checked = checked;
  if (checked) {
    cb.setAttribute('checked', 'checked');
  }
  cb.setAttribute('contenteditable', 'false');
  li.appendChild(cb);
  li.appendChild(doc.createTextNode(' '));
  const span = doc.createElement('span');
  appendInlineNodes(doc, span, text);
  if (!span.childNodes.length) {
    span.appendChild(doc.createElement('br'));
  }
  li.appendChild(span);
  return li;
}

/**
 * Populate a `contentEditable` container strictly via safe DOM APIs from
 * Nextcloud Deck Markdown text.
 */
export function populateNextcloudEditorDom(container: HTMLElement, markdown: string): void {
  const doc = container.ownerDocument;
  while (container.firstChild) {
    container.removeChild(container.firstChild);
  }

  const normalized = markdown.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  if (!normalized.trim()) {
    const p = doc.createElement('p');
    p.appendChild(doc.createElement('br'));
    container.appendChild(p);
    return;
  }

  const lines = normalized.split('\n');
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (!line.trim()) {
      i += 1;
      continue;
    }

    // Fenced code block ```
    const fenceMatch = line.match(/^```([a-zA-Z0-9_+-]*)\s*$/);
    if (fenceMatch) {
      const lang = fenceMatch[1] || '';
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !/^```\s*$/.test(lines[i])) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1;
      const pre = doc.createElement('pre');
      if (lang) pre.setAttribute('data-lang', lang);
      const code = doc.createElement('code');
      code.textContent = codeLines.join('\n');
      pre.appendChild(code);
      container.appendChild(pre);
      continue;
    }

    // Horizontal rule ---
    if (/^\s*(?:---+|\*\*\*+|___+)\s*$/.test(line)) {
      container.appendChild(doc.createElement('hr'));
      i += 1;
      continue;
    }

    // Heading # .. ######
    const headingMatch = line.match(/^(#{1,6})\s+(.*)$/);
    if (headingMatch) {
      const level = Math.min(6, Math.max(1, headingMatch[1].length));
      const h = doc.createElement(`h${level}`);
      appendInlineNodes(doc, h, headingMatch[2].trim());
      container.appendChild(h);
      i += 1;
      continue;
    }

    // Blockquote >
    if (/^\s*>\s?/.test(line)) {
      const quoteLines: string[] = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        quoteLines.push(lines[i].replace(/^\s*>\s?/, ''));
        i += 1;
      }
      const bq = doc.createElement('blockquote');
      const p = doc.createElement('p');
      quoteLines.forEach((ql, qIdx) => {
        if (qIdx > 0) p.appendChild(doc.createElement('br'));
        appendInlineNodes(doc, p, ql);
      });
      bq.appendChild(p);
      container.appendChild(bq);
      continue;
    }

    // Task list (- [ ] / - [x]) or unordered bullet list (- / *)
    if (/^\s*[-*+]\s+/.test(line)) {
      const ul = doc.createElement('ul');
      while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
        const taskMatch = lines[i].match(/^\s*[-*+]\s+\[([ xX])\]\s*(.*)$/);
        if (taskMatch) {
          ul.setAttribute('data-task-list', 'true');
          ul.appendChild(
            createTaskListItem(doc, taskMatch[1].toLowerCase() === 'x', taskMatch[2])
          );
        } else {
          const itemText = lines[i].replace(/^\s*[-*+]\s+/, '');
          const li = doc.createElement('li');
          appendInlineNodes(doc, li, itemText);
          ul.appendChild(li);
        }
        i += 1;
      }
      container.appendChild(ul);
      continue;
    }

    // Ordered list (1. )
    if (/^\s*\d+\.\s+/.test(line)) {
      const ol = doc.createElement('ol');
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        const itemText = lines[i].replace(/^\s*\d+\.\s+/, '');
        const li = doc.createElement('li');
        appendInlineNodes(doc, li, itemText);
        ol.appendChild(li);
        i += 1;
      }
      container.appendChild(ol);
      continue;
    }

    // Regular paragraph (consume consecutive non-block lines)
    const paraLines: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^```/.test(lines[i]) &&
      !/^\s*(?:---+|\*\*\*+|___+)\s*$/.test(lines[i]) &&
      !/^(#{1,6})\s+/.test(lines[i]) &&
      !/^\s*>\s?/.test(lines[i]) &&
      !/^\s*[-*+]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i])
    ) {
      paraLines.push(lines[i]);
      i += 1;
    }
    const p = doc.createElement('p');
    paraLines.forEach((pl, pIdx) => {
      if (pIdx > 0) p.appendChild(doc.createElement('br'));
      appendInlineNodes(doc, p, pl);
    });
    container.appendChild(p);
  }
}

function serializeInline(node: Node): string {
  if (node.nodeType === Node.TEXT_NODE) {
    return (node.textContent || '').replace(/\u00a0/g, ' ');
  }
  if (node.nodeType !== Node.ELEMENT_NODE) {
    return '';
  }
  const el = node as HTMLElement;
  const tag = el.tagName.toLowerCase();

  if (tag === 'script' || tag === 'style' || tag === 'iframe' || tag === 'object') {
    return '';
  }
  if (tag === 'input') {
    return '';
  }
  if (tag === 'br') {
    return '\n';
  }
  if (tag === 'code') {
    const raw = (el.textContent || '').replace(/\u00a0/g, ' ').replace(/`/g, '');
    return raw ? `\`${raw}\`` : '';
  }

  let inner = '';
  el.childNodes.forEach((child) => {
    inner += serializeInline(child);
  });

  if (tag === 'strong' || tag === 'b') {
    const trimmed = inner.trim();
    if (!trimmed) return inner;
    const lead = inner.match(/^\s*/)?.[0] ?? '';
    const trail = inner.match(/\s*$/)?.[0] ?? '';
    return `${lead}**${trimmed}**${trail}`;
  }
  if (tag === 'em' || tag === 'i') {
    const trimmed = inner.trim();
    if (!trimmed) return inner;
    const lead = inner.match(/^\s*/)?.[0] ?? '';
    const trail = inner.match(/\s*$/)?.[0] ?? '';
    return `${lead}*${trimmed}*${trail}`;
  }
  if (tag === 'del' || tag === 's' || tag === 'strike') {
    const trimmed = inner.trim();
    if (!trimmed) return inner;
    const lead = inner.match(/^\s*/)?.[0] ?? '';
    const trail = inner.match(/\s*$/)?.[0] ?? '';
    return `${lead}~~${trimmed}~~${trail}`;
  }
  if (tag === 'a') {
    const href = el.getAttribute('href') || '';
    const label = inner.trim();
    if (label && isSafeNextcloudUrl(href)) {
      return `[${label}](${href.trim()})`;
    }
    return inner;
  }

  // Unwrap any other inline tags (span, u, font, etc.) strictly into plain text
  // so no unsupported HTML ever reaches Nextcloud Deck.
  return inner;
}

function serializeListItem(li: HTMLElement, prefix: string, indent: string): string {
  const checkbox = li.querySelector(':scope > input[type="checkbox"]') as HTMLInputElement | null;
  let actualPrefix = prefix;
  if (checkbox) {
    actualPrefix = checkbox.checked ? '- [x] ' : '- [ ] ';
  }

  const textParts: string[] = [];
  const nestedLists: string[] = [];

  li.childNodes.forEach((child) => {
    if (child.nodeType === Node.ELEMENT_NODE) {
      const childEl = child as HTMLElement;
      const ctag = childEl.tagName.toLowerCase();
      if (ctag === 'input') return;
      if (ctag === 'ul' || ctag === 'ol') {
        const sub = serializeList(childEl, indent + '  ');
        if (sub) nestedLists.push(sub);
        return;
      }
    }
    textParts.push(serializeInline(child));
  });

  const lineText = textParts.join('').replace(/\n+$/, '').trim();
  const mainLine = `${indent}${actualPrefix}${lineText}`;
  return nestedLists.length > 0 ? `${mainLine}\n${nestedLists.join('\n')}` : mainLine;
}

function serializeList(listEl: HTMLElement, indent = ''): string {
  const isOrdered = listEl.tagName.toLowerCase() === 'ol';
  const rows: string[] = [];
  let idx = 1;

  listEl.childNodes.forEach((child) => {
    if (child.nodeType === Node.ELEMENT_NODE && (child as HTMLElement).tagName.toLowerCase() === 'li') {
      const prefix = isOrdered ? `${idx}. ` : '- ';
      rows.push(serializeListItem(child as HTMLElement, prefix, indent));
      idx += 1;
    }
  });
  return rows.join('\n');
}

function serializeBlockChildren(container: Node): string {
  const blocks: string[] = [];
  let inlineBuffer = '';

  const flushInline = () => {
    const cleaned = inlineBuffer.replace(/\n+$/, '').trim();
    if (cleaned) {
      blocks.push(cleaned);
    }
    inlineBuffer = '';
  };

  container.childNodes.forEach((node) => {
    if (node.nodeType === Node.TEXT_NODE) {
      inlineBuffer += (node.textContent || '').replace(/\u00a0/g, ' ');
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return;

    const el = node as HTMLElement;
    const tag = el.tagName.toLowerCase();

    if (tag === 'script' || tag === 'style' || tag === 'iframe') return;

    if (/^h[1-6]$/.test(tag)) {
      flushInline();
      const level = Number(tag[1]);
      const content = serializeInline(el).replace(/\n+/g, ' ').trim();
      if (content) {
        blocks.push(`${'#'.repeat(level)} ${content}`);
      }
      return;
    }

    if (tag === 'hr') {
      flushInline();
      blocks.push('---');
      return;
    }

    if (tag === 'pre') {
      flushInline();
      const lang = (el.getAttribute('data-lang') || '').replace(/[^a-zA-Z0-9_+-]/g, '');
      const codeEl = el.querySelector('code');
      const codeText = (codeEl ? codeEl.textContent : el.textContent || '')
        .replace(/\u00a0/g, ' ')
        .replace(/\n+$/, '');
      blocks.push(`\`\`\`${lang}\n${codeText}\n\`\`\``);
      return;
    }

    if (tag === 'blockquote') {
      flushInline();
      const inner = serializeBlockChildren(el);
      if (inner) {
        const quoted = inner
          .split('\n')
          .map((l) => (l.trim() ? `> ${l}` : '>'))
          .join('\n');
        blocks.push(quoted);
      }
      return;
    }

    if (tag === 'ul' || tag === 'ol') {
      flushInline();
      const listMd = serializeList(el);
      if (listMd) blocks.push(listMd);
      return;
    }

    if (tag === 'p' || tag === 'div') {
      flushInline();
      const hasBlockChildren = Array.from(el.children).some((c) =>
        ['p', 'div', 'ul', 'ol', 'blockquote', 'pre', 'hr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'].includes(
          c.tagName.toLowerCase()
        )
      );
      const content = hasBlockChildren
        ? serializeBlockChildren(el)
        : serializeInline(el).replace(/\n+$/, '').trim();
      if (content) {
        blocks.push(content);
      }
      return;
    }

    inlineBuffer += serializeInline(el);
  });

  flushInline();
  return blocks.join('\n\n').replace(/\n{3,}/g, '\n\n').trim();
}

/**
 * Convert an editable WebView DOM tree strictly into clean Nextcloud Deck Markdown.
 */
export function serializeEditorDomToNextcloudMarkdown(container: HTMLElement): string {
  return serializeBlockChildren(container);
}
