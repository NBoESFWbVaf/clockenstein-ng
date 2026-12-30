import React from 'react';
import { isSafeNextcloudUrl } from './nextcloudMarkdown';

/**
 * Safe React renderer for Nextcloud Deck's official Markdown syntax
 * (CommonMark + GFM strikethrough & task lists, zero raw HTML injection).
 * Mirrors the GTK3 `MarkdownPangoPlugin` renderer for expanded Kanban cards.
 */

function renderInlineSegments(line: string, keyPrefix: string): React.ReactNode[] {
  const tokenRegex =
    /(`[^`\n]+`|\*\*[^*\n]+?\*\*|~~[^~\n]+?~~|\*[^*\n]+?\*|\[([^\]\n]+)\]\(([^)\s]+)\))/g;
  const nodes: React.ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let idx = 0;

  while ((match = tokenRegex.exec(line)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(
        <React.Fragment key={`${keyPrefix}-t-${idx++}`}>
          {line.slice(lastIndex, match.index)}
        </React.Fragment>
      );
    }
    const part = match[0];
    if (part.startsWith('`') && part.endsWith('`') && part.length >= 3) {
      nodes.push(
        <code
          key={`${keyPrefix}-c-${idx++}`}
          className="font-mono text-[11px] px-1 py-0.5 rounded bg-[#ECEEF0] dark:bg-[#383B42] text-[#232629] dark:text-[#E5E8EC]"
        >
          {part.slice(1, -1)}
        </code>
      );
    } else if (part.startsWith('**') && part.endsWith('**') && part.length >= 5) {
      nodes.push(
        <strong
          key={`${keyPrefix}-b-${idx++}`}
          className="font-semibold text-[#232629] dark:text-[#F0F2F5]"
        >
          {renderInlineSegments(part.slice(2, -2), `${keyPrefix}-b-${idx}`)}
        </strong>
      );
    } else if (part.startsWith('~~') && part.endsWith('~~') && part.length >= 5) {
      nodes.push(
        <del key={`${keyPrefix}-s-${idx++}`} className="line-through opacity-75">
          {renderInlineSegments(part.slice(2, -2), `${keyPrefix}-s-${idx}`)}
        </del>
      );
    } else if (part.startsWith('*') && part.endsWith('*') && part.length >= 3) {
      nodes.push(
        <em key={`${keyPrefix}-i-${idx++}`} className="italic">
          {renderInlineSegments(part.slice(1, -1), `${keyPrefix}-i-${idx}`)}
        </em>
      );
    } else if (match[2] !== undefined && match[3] !== undefined) {
      const label = match[2];
      const href = match[3];
      if (isSafeNextcloudUrl(href)) {
        nodes.push(
          <a
            key={`${keyPrefix}-a-${idx++}`}
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            onClick={(e) => e.stopPropagation()}
            className="text-[#2563EB] dark:text-[#60A5FA] underline hover:opacity-80"
          >
            {label}
          </a>
        );
      } else {
        nodes.push(<React.Fragment key={`${keyPrefix}-u-${idx++}`}>{label}</React.Fragment>);
      }
    }
    lastIndex = match.index + part.length;
  }

  if (lastIndex < line.length) {
    nodes.push(
      <React.Fragment key={`${keyPrefix}-tail-${idx}`}>{line.slice(lastIndex)}</React.Fragment>
    );
  }
  return nodes;
}

export function PangoMarkdownPreview({
  markdown,
  compact = false,
}: {
  markdown: string;
  compact?: boolean;
}) {
  if (!markdown.trim()) {
    return null;
  }

  const lines = markdown.replace(/\r\n/g, '\n').split('\n');
  const elements: React.ReactNode[] = [];
  let i = 0;
  let blockKey = 0;

  while (i < lines.length) {
    const rawLine = lines[i];
    const trimmed = rawLine.trim();
    if (!trimmed) {
      i += 1;
      continue;
    }

    // Fenced code block
    if (/^```/.test(trimmed)) {
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !/^```\s*$/.test(lines[i].trim())) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1;
      elements.push(
        <pre
          key={`code-${blockKey++}`}
          className="p-2 rounded bg-[#ECEEF0] dark:bg-[#1E1F22] border border-[#D9DDE2] dark:border-[#383B42] font-mono text-[11px] text-[#232629] dark:text-[#E5E8EC] overflow-x-auto whitespace-pre-wrap"
        >
          <code>{codeLines.join('\n')}</code>
        </pre>
      );
      continue;
    }

    // Horizontal rule
    if (/^(?:---+|\*\*\*+|___+)$/.test(trimmed)) {
      elements.push(
        <hr
          key={`hr-${blockKey++}`}
          className="my-1.5 border-[#D9DDE2] dark:border-[#3E4249]"
        />
      );
      i += 1;
      continue;
    }

    // Headings (# .. ######)
    const headingMatch = trimmed.match(/^(#{1,6})\s+(.*)$/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const sizeClass =
        level === 1
          ? 'text-sm font-bold text-[#232629] dark:text-[#F0F2F5]'
          : level === 2
            ? 'text-[13px] font-bold text-[#232629] dark:text-[#F0F2F5]'
            : 'text-xs font-semibold text-[#232629] dark:text-[#F0F2F5]';
      elements.push(
        <p key={`h-${blockKey++}`} className={`${sizeClass} break-words`}>
          {renderInlineSegments(headingMatch[2], `h-${blockKey}`)}
        </p>
      );
      i += 1;
      continue;
    }

    // Blockquote
    if (trimmed.startsWith('>')) {
      const qText = trimmed.replace(/^>\s?/, '');
      elements.push(
        <blockquote
          key={`bq-${blockKey++}`}
          className="pl-2.5 border-l-2 border-[#35A854] text-[#5C636B] dark:text-[#A5ABB5] italic break-words"
        >
          {renderInlineSegments(qText, `bq-${blockKey}`)}
        </blockquote>
      );
      i += 1;
      continue;
    }

    // Nextcloud Task / Checklist item (- [ ] / - [x])
    const taskMatch = trimmed.match(/^[-*+]\s+\[([ xX])\]\s*(.*)$/);
    if (taskMatch) {
      const checked = taskMatch[1].toLowerCase() === 'x';
      elements.push(
        <div key={`task-${blockKey++}`} className="flex items-start gap-1.5 pl-0.5">
          <span
            className={`font-mono select-none ${
              checked
                ? 'text-[#35A854] dark:text-[#44B863]'
                : 'text-[#7D8590] dark:text-[#8E95A0]'
            }`}
            aria-hidden="true"
          >
            {checked ? '☑' : '☐'}
          </span>
          <span
            className={`min-w-0 break-words ${checked ? 'line-through opacity-70' : ''}`}
          >
            {renderInlineSegments(taskMatch[2], `task-${blockKey}`)}
          </span>
        </div>
      );
      i += 1;
      continue;
    }

    // Unordered list item
    if (/^[-*+]\s+/.test(trimmed)) {
      elements.push(
        <div key={`ul-${blockKey++}`} className="flex items-start gap-1.5 pl-0.5">
          <span className="text-[#35A854] dark:text-[#44B863] select-none" aria-hidden="true">
            •
          </span>
          <span className="min-w-0 break-words">
            {renderInlineSegments(trimmed.replace(/^[-*+]\s+/, ''), `ul-${blockKey}`)}
          </span>
        </div>
      );
      i += 1;
      continue;
    }

    // Ordered list item
    const orderedMatch = trimmed.match(/^(\d+)\.\s+(.*)$/);
    if (orderedMatch) {
      elements.push(
        <div key={`ol-${blockKey++}`} className="flex items-start gap-1.5 pl-0.5">
          <span className="font-mono text-[11px] text-[#35A854] dark:text-[#44B863] select-none">
            {orderedMatch[1]}.
          </span>
          <span className="min-w-0 break-words">
            {renderInlineSegments(orderedMatch[2], `ol-${blockKey}`)}
          </span>
        </div>
      );
      i += 1;
      continue;
    }

    // Standard paragraph line
    elements.push(
      <p key={`p-${blockKey++}`} className="break-words">
        {renderInlineSegments(trimmed, `p-${blockKey}`)}
      </p>
    );
    i += 1;
  }

  const visible = compact ? elements.slice(0, 3) : elements;

  return (
    <div className="space-y-1 text-xs leading-relaxed text-[#5C636B] dark:text-[#A5ABB5]">
      {visible}
      {compact && elements.length > 3 && (
        <p className="text-[11px] text-[#7D8590] dark:text-[#848B96]">…</p>
      )}
    </div>
  );
}
