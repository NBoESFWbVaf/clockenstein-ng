import React, { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Asterisk,
  Bold,
  BookOpen,
  CalendarDays,
  Check,
  CheckSquare,
  ChevronDown,
  ChevronsUpDown,
  Code,
  Columns2,
  Copy,
  Download,
  Eye,
  FilePlus2,
  Flame,
  Heading,
  Heading1,
  Heading2,
  Heading3,
  Heading4,
  Heading5,
  Heading6,
  Highlighter,
  Image as ImageIcon,
  Info,
  Italic,
  Lightbulb,
  Link2,
  List,
  ListOrdered,
  ListTodo,
  Minus,
  PenLine,
  Pin,
  Quote,
  RefreshCw,
  Search,
  ShieldAlert,
  SquareCode,
  Star,
  Strikethrough,
  Subscript,
  Superscript,
  Table as TableIcon,
  Trash2,
  Underline,
  Upload,
  X,
} from 'lucide-react';
import type { NoteItem, NoteSource } from '../types/clockenstein';
import {
  countMarkdownChecklist,
  countMarkdownWords,
  exportMarkdownNote,
  parseInlineTokens,
  parseMarkdownDocument,
  parseMarkdownNote,
  toggleMarkdownCheckboxAtLine,
  type MarkdownBlock,
  type MarkdownCalloutKind,
  type MarkdownInlineToken,
  type MarkdownParseContext,
} from '../utils/contactsNotesUtils';

export interface NotesWorkspaceHandle {
  createNewNote: () => void;
}

interface NotesWorkspaceProps {
  notes: NoteItem[];
  sources: NoteSource[];
  onCreateNote: (note: NoteItem) => void;
  onUpdateNote: (noteId: string, patch: Partial<NoteItem>) => void;
  onDeleteNote: (noteId: string) => void;
  onSyncNextcloudNotes: () => Promise<string>;
  onOpenSyncSettings: () => void;
}

type ViewTab = 'notes' | 'journal';
type EditorMode = 'write' | 'split' | 'preview';

function getTodayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function formatJournalDateLabel(iso?: string): string {
  if (!iso) return '';
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso;
  const formatted = `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}`;
  return iso === getTodayIso() ? `Heute · ${formatted}` : formatted;
}

function downloadMarkdownFile(filename: string, content: string): void {
  const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

const CALLOUT_META: Record<
  MarkdownCalloutKind,
  {
    label: string;
    Icon: React.ComponentType<{ className?: string }>;
    borderClass: string;
    bgClass: string;
    titleClass: string;
  }
> = {
  note: {
    label: 'Hinweis',
    Icon: Info,
    borderClass: 'border-sky-500/70',
    bgClass: 'bg-sky-50/80 dark:bg-sky-950/35',
    titleClass: 'text-sky-700 dark:text-sky-300',
  },
  tip: {
    label: 'Tipp',
    Icon: Lightbulb,
    borderClass: 'border-[#1E8E5A]',
    bgClass: 'bg-emerald-50/80 dark:bg-emerald-950/35',
    titleClass: 'text-emerald-700 dark:text-emerald-300',
  },
  important: {
    label: 'Wichtig',
    Icon: ShieldAlert,
    borderClass: 'border-violet-500/70',
    bgClass: 'bg-violet-50/80 dark:bg-violet-950/35',
    titleClass: 'text-violet-700 dark:text-violet-300',
  },
  warning: {
    label: 'Warnung',
    Icon: AlertTriangle,
    borderClass: 'border-amber-500/80',
    bgClass: 'bg-amber-50/80 dark:bg-amber-950/35',
    titleClass: 'text-amber-700 dark:text-amber-300',
  },
  caution: {
    label: 'Achtung',
    Icon: Flame,
    borderClass: 'border-red-500/80',
    bgClass: 'bg-red-50/80 dark:bg-red-950/35',
    titleClass: 'text-red-700 dark:text-red-300',
  },
};

const RenderInlineTokens: React.FC<{ tokens: MarkdownInlineToken[] }> = ({ tokens }) => (
  <>
    {tokens.map((tok, idx) => {
      if (tok.type === 'br') {
        return <br key={idx} />;
      }
      if (tok.type === 'bold') {
        return (
          <strong key={idx} className="font-semibold text-slate-900 dark:text-slate-100">
            <RenderInlineTokens tokens={tok.children} />
          </strong>
        );
      }
      if (tok.type === 'italic') {
        return (
          <em key={idx} className="italic">
            <RenderInlineTokens tokens={tok.children} />
          </em>
        );
      }
      if (tok.type === 'strike') {
        return (
          <del key={idx} className="line-through opacity-70">
            <RenderInlineTokens tokens={tok.children} />
          </del>
        );
      }
      if (tok.type === 'underline') {
        return (
          <u key={idx} className="underline decoration-slate-500/80 underline-offset-2">
            <RenderInlineTokens tokens={tok.children} />
          </u>
        );
      }
      if (tok.type === 'highlight') {
        return (
          <mark
            key={idx}
            className="rounded-xs bg-amber-200/80 px-1 py-0.5 text-slate-900 dark:bg-amber-400/25 dark:text-amber-100"
          >
            <RenderInlineTokens tokens={tok.children} />
          </mark>
        );
      }
      if (tok.type === 'sup') {
        return (
          <sup key={idx} className="text-[0.75em] leading-none">
            <RenderInlineTokens tokens={tok.children} />
          </sup>
        );
      }
      if (tok.type === 'sub') {
        return (
          <sub key={idx} className="text-[0.75em] leading-none">
            <RenderInlineTokens tokens={tok.children} />
          </sub>
        );
      }
      if (tok.type === 'code') {
        return (
          <code
            key={idx}
            className="rounded border border-slate-200 bg-slate-100 px-1 py-0.5 font-mono text-[12px] text-slate-800 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
          >
            {tok.value}
          </code>
        );
      }
      if (tok.type === 'kbd') {
        return (
          <kbd
            key={idx}
            className="rounded border border-slate-300 bg-white px-1.5 py-0.5 font-mono text-[11px] font-medium text-slate-700 shadow-[0_1px_0_rgba(0,0,0,0.08)] dark:border-slate-600 dark:bg-slate-800 dark:text-slate-200"
          >
            {tok.value}
          </kbd>
        );
      }
      if (tok.type === 'math') {
        return (
          <span
            key={idx}
            className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[12.5px] italic text-emerald-800 dark:bg-slate-800/80 dark:text-emerald-300"
          >
            {tok.value}
          </span>
        );
      }
      if (tok.type === 'footnote_ref') {
        return (
          <sup key={idx} className="ml-0.5 font-mono text-[10.5px] font-semibold text-[#1E8E5A] dark:text-emerald-400">
            [{tok.index}]
          </sup>
        );
      }
      if (tok.type === 'image') {
        return (
          <img
            key={idx}
            src={tok.src}
            alt={tok.alt}
            title={tok.title || tok.alt}
            loading="lazy"
            className="my-1 inline-block max-h-48 rounded border border-slate-200 object-contain dark:border-slate-700"
          />
        );
      }
      if (tok.type === 'link') {
        const isAnchor = tok.href.startsWith('#');
        return (
          <a
            key={idx}
            href={tok.href}
            title={tok.title}
            target={isAnchor ? undefined : '_blank'}
            rel={isAnchor ? undefined : 'noopener noreferrer'}
            className="text-[#1E8E5A] underline decoration-emerald-500/50 underline-offset-2 hover:text-[#18754A] dark:text-emerald-400 dark:hover:text-emerald-300"
          >
            <RenderInlineTokens tokens={tok.children} />
          </a>
        );
      }
      return <React.Fragment key={idx}>{tok.value}</React.Fragment>;
    })}
  </>
);

const SafeInlineMarkdown: React.FC<{ text: string; context?: MarkdownParseContext }> = ({
  text,
  context,
}) => {
  const tokens = useMemo(() => parseInlineTokens(text, context), [text, context]);
  return <RenderInlineTokens tokens={tokens} />;
};

const CodeBlockPreview: React.FC<{ language: string; code: string }> = ({ language, code }) => {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    navigator.clipboard?.writeText(code).catch(() => {});
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1600);
  };

  return (
    <div className="overflow-hidden rounded-md border border-slate-200 bg-slate-100/90 dark:border-slate-700 dark:bg-slate-900">
      <div className="flex items-center justify-between border-b border-slate-200/80 bg-slate-200/50 px-3 py-1 text-[11px] text-slate-600 dark:border-slate-800 dark:bg-slate-950/60 dark:text-slate-400">
        <span className="font-mono uppercase tracking-wide">{language || 'Code'}</span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium text-slate-600 hover:bg-slate-200 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-100"
          title="Code kopieren"
        >
          {copied ? <Check className="h-3 w-3 text-[#1E8E5A]" /> : <Copy className="h-3 w-3" />}
          {copied ? 'Kopiert' : 'Kopieren'}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 font-mono text-xs leading-relaxed text-slate-800 dark:text-slate-200">
        <code>{code}</code>
      </pre>
    </div>
  );
};

const MarkdownBlocksView: React.FC<{
  blocks: MarkdownBlock[];
  context: MarkdownParseContext;
  onToggleCheckbox: (lineIndex: number) => void;
}> = ({ blocks, context, onToggleCheckbox }) => (
  <div className="space-y-2.5 text-sm leading-relaxed text-slate-800 dark:text-slate-200">
    {blocks.map((block, idx) => {
      const key = `${block.type}_${block.lineIndex}_${idx}`;

      if (block.type === 'heading') {
        const headingStyles: Record<1 | 2 | 3 | 4 | 5 | 6, string> = {
          1: 'border-b border-slate-200 pb-1 pt-1 text-xl font-bold text-slate-900 dark:border-slate-800 dark:text-slate-100',
          2: 'border-b border-slate-200/70 pb-0.5 pt-1.5 text-lg font-semibold text-slate-900 dark:border-slate-800/70 dark:text-slate-100',
          3: 'pt-1 text-base font-semibold text-slate-900 dark:text-slate-100',
          4: 'pt-1 text-sm font-semibold text-slate-900 dark:text-slate-100',
          5: 'pt-0.5 text-xs font-semibold uppercase tracking-wide text-slate-700 dark:text-slate-300',
          6: 'pt-0.5 text-xs font-medium text-slate-500 dark:text-slate-400',
        };
        const Tag = `h${block.level}` as 'h1' | 'h2' | 'h3' | 'h4' | 'h5' | 'h6';
        return (
          <Tag key={key} id={block.slug || undefined} className={headingStyles[block.level]}>
            <SafeInlineMarkdown text={block.text} context={context} />
          </Tag>
        );
      }

      if (block.type === 'checkbox') {
        return (
          <label
            key={key}
            style={{ paddingLeft: `${block.indent * 20 + 6}px` }}
            className="flex cursor-pointer items-start gap-2.5 rounded py-1 pr-1.5 hover:bg-slate-100/80 dark:hover:bg-slate-800/60"
          >
            <input
              type="checkbox"
              checked={block.checked}
              onChange={() => onToggleCheckbox(block.lineIndex)}
              className="mt-1 h-4 w-4 shrink-0 rounded border-slate-300 text-[#1E8E5A] focus:ring-[#1E8E5A]"
            />
            <span
              className={
                block.checked
                  ? 'text-slate-400 line-through dark:text-slate-500'
                  : 'text-slate-800 dark:text-slate-200'
              }
            >
              <SafeInlineMarkdown text={block.text} context={context} />
            </span>
          </label>
        );
      }

      if (block.type === 'bullet') {
        const marker = block.indent === 0 ? '•' : block.indent === 1 ? '◦' : '▪';
        return (
          <div
            key={key}
            style={{ paddingLeft: `${block.indent * 20 + 8}px` }}
            className="flex items-start gap-2"
          >
            <span className="mt-0.5 shrink-0 text-slate-400 dark:text-slate-500">{marker}</span>
            <span className="min-w-0 flex-1">
              <SafeInlineMarkdown text={block.text} context={context} />
            </span>
          </div>
        );
      }

      if (block.type === 'ordered') {
        return (
          <div
            key={key}
            style={{ paddingLeft: `${block.indent * 20 + 4}px` }}
            className="flex items-start gap-2"
          >
            <span className="min-w-[1.35rem] shrink-0 text-right font-mono text-xs tabular-nums text-slate-500 dark:text-slate-400">
              {block.number}.
            </span>
            <span className="min-w-0 flex-1">
              <SafeInlineMarkdown text={block.text} context={context} />
            </span>
          </div>
        );
      }

      if (block.type === 'callout') {
        const meta = CALLOUT_META[block.kind];
        const CalloutIcon = meta.Icon;
        return (
          <div
            key={key}
            className={`rounded-r-md border-l-[3px] px-3.5 py-2.5 ${meta.borderClass} ${meta.bgClass}`}
          >
            <div className={`mb-1 flex items-center gap-1.5 text-xs font-semibold ${meta.titleClass}`}>
              <CalloutIcon className="h-3.5 w-3.5 shrink-0" />
              <span>{block.title || meta.label}</span>
            </div>
            {block.lines.length > 0 && (
              <div className="space-y-1 text-sm text-slate-700 dark:text-slate-200">
                {block.lines.map((ln, lIdx) => (
                  <p key={lIdx}>
                    <SafeInlineMarkdown text={ln} context={context} />
                  </p>
                ))}
              </div>
            )}
          </div>
        );
      }

      if (block.type === 'blockquote') {
        return (
          <blockquote
            key={key}
            style={{ marginLeft: `${Math.max(0, block.depth - 1) * 14}px` }}
            className="space-y-1 rounded-r-md border-l-[3px] border-[#1E8E5A] bg-slate-100/70 px-3 py-2 text-sm italic text-slate-700 dark:bg-slate-800/60 dark:text-slate-300"
          >
            {block.lines.map((ln, lIdx) => (
              <p key={lIdx}>
                <SafeInlineMarkdown text={ln} context={context} />
              </p>
            ))}
          </blockquote>
        );
      }

      if (block.type === 'table') {
        const alignClass = (a: 'left' | 'center' | 'right') =>
          a === 'center' ? 'text-center' : a === 'right' ? 'text-right' : 'text-left';
        return (
          <div
            key={key}
            className="overflow-x-auto rounded-md border border-slate-200 dark:border-slate-700"
          >
            <table className="w-full border-collapse text-xs">
              <thead className="bg-slate-100/90 dark:bg-slate-800/80">
                <tr>
                  {block.headers.map((head, cIdx) => (
                    <th
                      key={cIdx}
                      className={`border-b border-slate-200 px-3 py-2 font-semibold text-slate-800 dark:border-slate-700 dark:text-slate-100 ${alignClass(
                        block.alignments[cIdx] ?? 'left'
                      )}`}
                    >
                      <SafeInlineMarkdown text={head} context={context} />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/80 dark:divide-slate-800">
                {block.rows.map((row, rIdx) => (
                  <tr
                    key={rIdx}
                    className="bg-white hover:bg-slate-50/90 dark:bg-slate-900/40 dark:hover:bg-slate-800/40"
                  >
                    {row.map((cell, cIdx) => (
                      <td
                        key={cIdx}
                        className={`px-3 py-1.5 text-slate-700 dark:text-slate-200 ${alignClass(
                          block.alignments[cIdx] ?? 'left'
                        )}`}
                      >
                        <SafeInlineMarkdown text={cell} context={context} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      }

      if (block.type === 'codeblock') {
        return <CodeBlockPreview key={key} language={block.language} code={block.code} />;
      }

      if (block.type === 'mathblock') {
        return (
          <div
            key={key}
            className="overflow-x-auto rounded-md border border-slate-200 bg-slate-100/70 px-4 py-3 text-center font-mono text-xs italic text-emerald-800 dark:border-slate-700 dark:bg-slate-900/70 dark:text-emerald-300"
          >
            {block.code}
          </div>
        );
      }

      if (block.type === 'details') {
        return (
          <details
            key={key}
            className="rounded-md border border-slate-200 bg-white/80 px-3 py-2 dark:border-slate-700 dark:bg-slate-900/50"
          >
            <summary className="cursor-pointer select-none text-sm font-medium text-slate-800 hover:text-[#1E8E5A] dark:text-slate-100 dark:hover:text-emerald-300">
              <SafeInlineMarkdown text={block.summary} context={context} />
            </summary>
            <div className="mt-2 border-t border-slate-200/70 pt-2 dark:border-slate-800">
              <MarkdownBlocksView
                blocks={block.blocks}
                context={context}
                onToggleCheckbox={onToggleCheckbox}
              />
            </div>
          </details>
        );
      }

      if (block.type === 'image') {
        return (
          <figure key={key} className="my-2">
            <img
              src={block.src}
              alt={block.alt}
              title={block.title || block.alt}
              loading="lazy"
              className="max-h-80 rounded-md border border-slate-200 object-contain dark:border-slate-700"
            />
            {(block.title || block.alt) && (
              <figcaption className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                {block.title || block.alt}
              </figcaption>
            )}
          </figure>
        );
      }

      if (block.type === 'hr') {
        return <hr key={key} className="my-3 border-slate-200 dark:border-slate-800" />;
      }

      return (
        <p key={key} className="whitespace-pre-wrap break-words">
          <SafeInlineMarkdown text={block.text} context={context} />
        </p>
      );
    })}
  </div>
);

export const NotesWorkspace = forwardRef<NotesWorkspaceHandle, NotesWorkspaceProps>(({
  notes,
  sources,
  onCreateNote,
  onUpdateNote,
  onDeleteNote,
  onSyncNextcloudNotes,
  onOpenSyncSettings,
}, ref) => {
  const [viewTab, setViewTab] = useState<ViewTab>('notes');
  const [editorMode, setEditorMode] = useState<EditorMode>('split');
  const [search, setSearch] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('');
  const [selectedTag, setSelectedTag] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(notes[0]?.id ?? null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [tagsDraft, setTagsDraft] = useState('');

  const [headingMenuOpen, setHeadingMenuOpen] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const headingMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!headingMenuOpen) return;
    const onDocMouseDown = (e: MouseEvent) => {
      if (headingMenuRef.current && !headingMenuRef.current.contains(e.target as Node)) {
        setHeadingMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocMouseDown);
    return () => document.removeEventListener('mousedown', onDocMouseDown);
  }, [headingMenuOpen]);

  const ncSourcesCount = useMemo(
    () => sources.filter((s) => s.provider === 'nextcloud_notes').length,
    [sources]
  );

  const allCategories = useMemo(() => {
    const set = new Set<string>();
    for (const n of notes) {
      if (n.category.trim()) set.add(n.category.trim());
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b, 'de'));
  }, [notes]);

  const allTags = useMemo(() => {
    const set = new Set<string>();
    for (const n of notes) {
      for (const t of n.tags) {
        if (t.trim()) set.add(t.trim());
      }
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b, 'de'));
  }, [notes]);

  const filteredNotes = useMemo(() => {
    const q = search.trim().toLowerCase();
    return notes
      .filter((n) => {
        if (viewTab === 'journal' && !n.journalDate) return false;
        if (selectedCategory && n.category !== selectedCategory) return false;
        if (selectedTag && !n.tags.includes(selectedTag)) return false;
        if (!q) return true;
        const hay = [n.title, n.content, n.category, n.journalDate ?? '', ...n.tags]
          .join(' ')
          .toLowerCase();
        return hay.includes(q);
      })
      .sort((a, b) => {
        if (viewTab === 'journal') {
          return (
            (b.journalDate ?? '').localeCompare(a.journalDate ?? '') ||
            b.updatedAt.localeCompare(a.updatedAt)
          );
        }
        if (a.pinned !== b.pinned) return a.pinned ? -1 : 1;
        return b.updatedAt.localeCompare(a.updatedAt);
      });
  }, [notes, search, selectedCategory, selectedTag, viewTab]);

  const activeNote = useMemo(() => {
    if (!selectedId) return filteredNotes[0] ?? null;
    return notes.find((n) => n.id === selectedId) ?? filteredNotes[0] ?? null;
  }, [filteredNotes, notes, selectedId]);

  const parsedDoc = useMemo(
    () => parseMarkdownDocument(activeNote?.content ?? ''),
    [activeNote?.content]
  );

  const mdContext = useMemo<MarkdownParseContext>(
    () => ({
      references: parsedDoc.references,
      footnoteIndexById: parsedDoc.footnoteIndexById,
    }),
    [parsedDoc.footnoteIndexById, parsedDoc.references]
  );

  useEffect(() => {
    setTagsDraft(activeNote ? activeNote.tags.join(', ') : '');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeNote?.id]);

  const handleCreateNew = (asJournal = viewTab === 'journal') => {
    const today = getTodayIso();
    const nowIso = new Date().toISOString();
    const defaultSource = sources[0];
    const newNote: NoteItem = {
      id: `note_${Math.random().toString(36).slice(2, 11)}`,
      sourceId: defaultSource?.id ?? 'nsrc_local',
      title: asJournal
        ? `Tagesnotiz ${today.slice(8, 10)}.${today.slice(5, 7)}.${today.slice(0, 4)}`
        : 'Neue Notiz',
      content: asJournal
        ? '## Fokus heute\n\n- [ ] Wichtigste Aufgabe festlegen\n- [ ] Offene Punkte prüfen\n\n## Gedanken\n\n'
        : '## Notizen\n\n- [ ] Erster Punkt\n',
      category: asJournal ? 'Tagesjournal' : selectedCategory || 'Allgemein',
      tags: asJournal ? ['journal'] : [],
      pinned: false,
      favorite: false,
      journalDate: asJournal ? today : undefined,
      createdAt: nowIso,
      updatedAt: nowIso,
      syncDirty: defaultSource?.provider === 'nextcloud_notes',
    };
    onCreateNote(newNote);
    setSelectedId(newNote.id);
    setConfirmDeleteId(null);
  };

  useImperativeHandle(ref, () => ({
    createNewNote: () => handleCreateNew(),
  }));

  const handleOpenTodayJournal = () => {
    const today = getTodayIso();
    setViewTab('journal');
    const existing = notes.find((n) => n.journalDate === today);
    if (existing) {
      setSelectedId(existing.id);
      return;
    }
    handleCreateNew(true);
  };

  const applyEditorEdit = (nextContent: string, selStart: number, selEnd: number) => {
    if (!activeNote) return;
    onUpdateNote(activeNote.id, { content: nextContent });
    const el = textareaRef.current;
    if (!el) return;
    window.requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(selStart, selEnd);
    });
  };

  const handleWrapSelection = (before: string, after: string, placeholder: string) => {
    if (!activeNote) return;
    if (editorMode === 'preview') setEditorMode('split');
    const el = textareaRef.current;
    const text = activeNote.content;
    const start = el?.selectionStart ?? text.length;
    const end = el?.selectionEnd ?? text.length;
    const selected = text.slice(start, end);
    const inner = selected || placeholder;
    const nextContent = text.slice(0, start) + before + inner + after + text.slice(end);
    const nextStart = start + before.length;
    applyEditorEdit(nextContent, nextStart, nextStart + inner.length);
  };

  const handlePrefixLines = (prefix: string, placeholder: string, replaceHeading = false) => {
    if (!activeNote) return;
    if (editorMode === 'preview') setEditorMode('split');
    const el = textareaRef.current;
    const text = activeNote.content;
    const start = el?.selectionStart ?? text.length;
    const end = el?.selectionEnd ?? text.length;

    const lineStart = text.lastIndexOf('\n', Math.max(0, start - 1)) + 1;
    const nextNewline = text.indexOf('\n', end);
    const lineEnd = nextNewline === -1 ? text.length : nextNewline;
    const blockText = text.slice(lineStart, lineEnd);

    if (!blockText.trim()) {
      const inserted = `${prefix}${placeholder}`;
      const nextContent = text.slice(0, lineStart) + inserted + text.slice(lineEnd);
      applyEditorEdit(nextContent, lineStart + prefix.length, lineStart + inserted.length);
      return;
    }

    const lines = blockText.split('\n');
    const updated = lines
      .map((ln, idx) => {
        const cleaned = replaceHeading ? ln.replace(/^#{1,6}\s+/, '') : ln;
        const effectivePrefix = prefix === '1. ' ? `${idx + 1}. ` : prefix;
        return `${effectivePrefix}${cleaned}`;
      })
      .join('\n');
    const nextContent = text.slice(0, lineStart) + updated + text.slice(lineEnd);
    applyEditorEdit(nextContent, lineStart, lineStart + updated.length);
  };

  const handleInsertBlock = (blockSnippet: string) => {
    if (!activeNote) return;
    if (editorMode === 'preview') setEditorMode('split');
    const el = textareaRef.current;
    const text = activeNote.content;
    const start = el?.selectionStart ?? text.length;
    const end = el?.selectionEnd ?? text.length;
    const needsLead = start > 0 && text[start - 1] !== '\n' ? '\n\n' : start > 1 && text[start - 2] !== '\n' ? '\n' : '';
    const needsTrail = end < text.length && text[end] !== '\n' ? '\n' : '';
    const inserted = `${needsLead}${blockSnippet}${needsTrail}`;
    const nextContent = text.slice(0, start) + inserted + text.slice(end);
    const cursor = start + inserted.length;
    applyEditorEdit(nextContent, cursor, cursor);
  };

  const handleInsertFootnote = () => {
    if (!activeNote) return;
    if (editorMode === 'preview') setEditorMode('split');
    const nextNum = parsedDoc.footnotes.length + 1;
    const el = textareaRef.current;
    const text = activeNote.content;
    const pos = el?.selectionEnd ?? text.length;
    const marker = `[^${nextNum}]`;
    const defLine = `\n\n[^${nextNum}]: Fußnotentext`;
    const withMarker = text.slice(0, pos) + marker + text.slice(pos);
    const nextContent = `${withMarker.trimEnd()}${defLine}\n`;
    const defTextStart = nextContent.lastIndexOf('Fußnotentext');
    applyEditorEdit(nextContent, defTextStart, defTextStart + 'Fußnotentext'.length);
  };

  const handleEditorKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (!activeNote) return;
    const mod = e.ctrlKey || e.metaKey;
    const key = e.key.toLowerCase();

    if (mod && !e.shiftKey && key === 'b') {
      e.preventDefault();
      handleWrapSelection('**', '**', 'Fett');
      return;
    }
    if (mod && !e.shiftKey && key === 'i') {
      e.preventDefault();
      handleWrapSelection('*', '*', 'Kursiv');
      return;
    }
    if (mod && !e.shiftKey && key === 'u') {
      e.preventDefault();
      handleWrapSelection('<u>', '</u>', 'Unterstrichen');
      return;
    }
    if (mod && !e.shiftKey && key === 'k') {
      e.preventDefault();
      handleWrapSelection('[', '](https://)', 'Linktext');
      return;
    }
    if (mod && !e.shiftKey && key === 'e') {
      e.preventDefault();
      handleWrapSelection('`', '`', 'code');
      return;
    }
    if (mod && e.shiftKey && key === 'x') {
      e.preventDefault();
      handleWrapSelection('~~', '~~', 'Durchgestrichen');
      return;
    }
    if (mod && e.shiftKey && key === 'h') {
      e.preventDefault();
      handleWrapSelection('==', '==', 'Markiert');
      return;
    }
    if (e.key === 'Tab') {
      e.preventDefault();
      const el = e.currentTarget;
      const text = activeNote.content;
      const start = el.selectionStart;
      const end = el.selectionEnd;
      const lineStart = text.lastIndexOf('\n', Math.max(0, start - 1)) + 1;
      const nextNl = text.indexOf('\n', end);
      const lineEnd = nextNl === -1 ? text.length : nextNl;
      const segment = text.slice(lineStart, lineEnd);
      const lines = segment.split('\n');
      const updated = e.shiftKey
        ? lines.map((ln) => ln.replace(/^ {1,2}|\t/, '')).join('\n')
        : lines.map((ln) => `  ${ln}`).join('\n');
      const nextContent = text.slice(0, lineStart) + updated + text.slice(lineEnd);
      const delta = updated.length - segment.length;
      applyEditorEdit(nextContent, Math.max(lineStart, start + (e.shiftKey ? -2 : 2)), Math.max(lineStart, end + delta));
    }
  };

  const handleToggleCheckbox = (lineIndex: number) => {
    if (!activeNote) return;
    const nextContent = toggleMarkdownCheckboxAtLine(activeNote.content, lineIndex);
    onUpdateNote(activeNote.id, { content: nextContent });
  };

  const handleImportMd = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      const text = await file.text();
      const stem = file.name.replace(/\.(md|markdown|txt)$/i, '') || 'Importierte Notiz';
      const parsed = parseMarkdownNote(text, stem, sources[0]?.id ?? 'nsrc_local');
      onCreateNote(parsed);
      setSelectedId(parsed.id);
      setStatusMessage(`Notiz „${parsed.title}“ importiert.`);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : 'Markdown-Import fehlgeschlagen.');
    }
  };

  const handleSyncClick = async () => {
    if (ncSourcesCount === 0) {
      onOpenSyncSettings();
      return;
    }
    setSyncing(true);
    try {
      const msg = await onSyncNextcloudNotes();
      setStatusMessage(msg);
    } catch (err) {
      setStatusMessage(
        err instanceof Error ? err.message : 'Nextcloud-Notes-Abgleich fehlgeschlagen.'
      );
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="flex h-full flex-col bg-slate-50 dark:bg-slate-950">
      {/* Kopfzeile */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-3 dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-wrap items-center gap-3">
          {/* Segmentierter Umschalter: Notizen | Tagesjournal */}
          <div className="inline-flex rounded-md border border-slate-200 bg-slate-100 p-0.5 dark:border-slate-700 dark:bg-slate-950">
            <button
              type="button"
              onClick={() => setViewTab('notes')}
              className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                viewTab === 'notes'
                  ? 'bg-white text-slate-900 shadow-xs dark:bg-slate-800 dark:text-slate-100'
                  : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              <BookOpen className="h-3.5 w-3.5" />
              Notizen
            </button>
            <button
              type="button"
              onClick={() => setViewTab('journal')}
              className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                viewTab === 'journal'
                  ? 'bg-white text-slate-900 shadow-xs dark:bg-slate-800 dark:text-slate-100'
                  : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              <CalendarDays className="h-3.5 w-3.5" />
              Tagesjournal
            </button>
          </div>

          <button
            type="button"
            onClick={handleOpenTodayJournal}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            <CalendarDays className="h-3.5 w-3.5 text-[#1E8E5A]" />
            Heutige Tagesnotiz
          </button>

          <span className="text-xs text-slate-500 tabular-nums dark:text-slate-400">
            {notes.length} Notizen · {ncSourcesCount > 0 ? 'Nextcloud Notes' : 'Lokal & .md'}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={fileInputRef}
            type="file"
            accept=".md,.markdown,.txt,text/markdown,text/plain"
            className="hidden"
            onChange={handleImportMd}
          />
          <button
            type="button"
            onClick={handleSyncClick}
            disabled={syncing}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
            {syncing ? 'Abgleich…' : ncSourcesCount > 0 ? 'Nextcloud Sync' : 'Nextcloud einrichten'}
          </button>
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            <Upload className="h-3.5 w-3.5" />
            .md importieren
          </button>
          <button
            type="button"
            disabled={!activeNote}
            onClick={() => {
              if (!activeNote) return;
              const slug =
                activeNote.title
                  .toLowerCase()
                  .replace(/[^a-z0-9]+/g, '-')
                  .replace(/^-|-$/g, '') || 'notiz';
              downloadMarkdownFile(`${slug}.md`, exportMarkdownNote(activeNote, true));
              setStatusMessage(`„${activeNote.title}“ als .md exportiert.`);
            }}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
          >
            <Download className="h-3.5 w-3.5" />
            .md exportieren
          </button>
        </div>
      </div>

      {statusMessage && (
        <div className="flex items-center justify-between gap-2 border-b border-emerald-200 bg-emerald-50/70 px-5 py-2 text-xs text-emerald-900 dark:border-emerald-900/60 dark:bg-emerald-950/40 dark:text-emerald-200">
          <span>{statusMessage}</span>
          <button
            type="button"
            onClick={() => setStatusMessage(null)}
            className="rounded p-0.5 hover:bg-emerald-100 dark:hover:bg-emerald-900/60"
            aria-label="Hinweis schließen"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Master-Detail-Bereich */}
      <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[310px_1fr]">
        {/* Linke Spalte: Suche, Filter, Liste */}
        <div className="flex min-h-0 flex-col border-b border-slate-200 bg-white md:border-b-0 md:border-r dark:border-slate-800 dark:bg-slate-900">
          <div className="space-y-2 border-b border-slate-200 p-3 dark:border-slate-800">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Notizen durchsuchen…"
                className="w-full rounded-md border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs text-slate-900 placeholder:text-slate-400 focus:border-[#1E8E5A] focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"
              />
            </div>

            <div className="grid grid-cols-2 gap-2">
              <select
                value={selectedCategory}
                onChange={(e) => setSelectedCategory(e.target.value)}
                aria-label="Kategorie filtern"
                className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-700 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
              >
                <option value="">Alle Kategorien</option>
                {allCategories.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>

              <select
                value={selectedTag}
                onChange={(e) => setSelectedTag(e.target.value)}
                aria-label="Tag filtern"
                className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-700 focus:border-[#1E8E5A] focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
              >
                <option value="">Alle Tags</option>
                {allTags.map((t) => (
                  <option key={t} value={t}>
                    #{t}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            {filteredNotes.length === 0 ? (
              <div className="px-3 py-10 text-center text-xs text-slate-500 dark:text-slate-400">
                {viewTab === 'journal'
                  ? 'Noch keine Tagesnotizen vorhanden. Klicken Sie oben auf „Heutige Tagesnotiz“.'
                  : 'Keine passenden Notizen gefunden.'}
              </div>
            ) : (
              <div className="space-y-1">
                {filteredNotes.map((note) => {
                  const isSelected = activeNote?.id === note.id;
                  const checklist = countMarkdownChecklist(note.content);
                  const snippet =
                    note.content
                      .split('\n')
                      .map((l) => l.trim().replace(/^[#>*\-\s]+/, ''))
                      .find(Boolean) ?? '';
                  const metaParts = [
                    note.journalDate ? formatJournalDateLabel(note.journalDate) : '',
                    note.category,
                    checklist.total > 0 ? `${checklist.done}/${checklist.total} erledigt` : '',
                  ].filter(Boolean);

                  return (
                    <button
                      key={note.id}
                      type="button"
                      onClick={() => {
                        setSelectedId(note.id);
                        setConfirmDeleteId(null);
                      }}
                      className={`w-full rounded-md px-3 py-2.5 text-left transition-colors ${
                        isSelected
                          ? 'bg-emerald-50 text-emerald-950 dark:bg-emerald-950/50 dark:text-emerald-100'
                          : 'text-slate-800 hover:bg-slate-100/80 dark:text-slate-200 dark:hover:bg-slate-800/70'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="flex min-w-0 items-center gap-1.5 text-sm font-medium">
                          {note.pinned && <Pin className="h-3 w-3 shrink-0 text-[#1E8E5A]" />}
                          <span className="truncate">{note.title || 'Ohne Titel'}</span>
                        </span>
                        {note.favorite && (
                          <Star className="h-3.5 w-3.5 shrink-0 fill-amber-400 text-amber-500" />
                        )}
                      </div>
                      {metaParts.length > 0 && (
                        <div className="mt-0.5 truncate text-[11px] text-slate-500 tabular-nums dark:text-slate-400">
                          {metaParts.join(' · ')}
                        </div>
                      )}
                      {snippet && (
                        <div className="mt-1 truncate text-xs text-slate-500 dark:text-slate-400">
                          {snippet}
                        </div>
                      )}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Rechte Spalte: Editor + Live-Vorschau */}
        <div className="flex min-h-0 flex-col bg-white dark:bg-slate-900">
          {!activeNote ? (
            <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
              <FilePlus2 className="mb-3 h-8 w-8 text-slate-400" />
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                Keine Notiz ausgewählt
              </h3>
              <p className="mt-1 max-w-sm text-xs text-slate-500 dark:text-slate-400">
                Erstellen Sie eine neue Markdown-Notiz, starten Sie Ihre heutige Tagesnotiz oder
                importieren Sie eine `.md`-Datei.
              </p>
              <button
                type="button"
                onClick={() => handleCreateNew()}
                className="mt-4 inline-flex items-center gap-1.5 rounded-md bg-[#1E8E5A] px-3.5 py-1.5 text-xs font-medium text-white hover:bg-[#18754A]"
              >
                <FilePlus2 className="h-3.5 w-3.5" />
                Neue Notiz erstellen
              </button>
            </div>
          ) : (
            <>
              {/* Metadaten-Kopf */}
              <div className="space-y-2.5 border-b border-slate-200 px-5 py-3.5 dark:border-slate-800">
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={activeNote.title}
                    onChange={(e) => onUpdateNote(activeNote.id, { title: e.target.value })}
                    placeholder="Titel der Notiz…"
                    className="min-w-0 flex-1 bg-transparent text-lg font-semibold text-slate-900 placeholder:text-slate-400 focus:outline-none dark:text-slate-100"
                  />

                  <button
                    type="button"
                    onClick={() => onUpdateNote(activeNote.id, { pinned: !activeNote.pinned })}
                    title="Oben anheften"
                    className={`rounded-md border p-1.5 transition-colors ${
                      activeNote.pinned
                        ? 'border-emerald-300 bg-emerald-50 text-[#1E8E5A] dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300'
                        : 'border-slate-200 text-slate-500 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-400 dark:hover:bg-slate-800'
                    }`}
                  >
                    <Pin className="h-4 w-4" />
                  </button>

                  <button
                    type="button"
                    onClick={() => onUpdateNote(activeNote.id, { favorite: !activeNote.favorite })}
                    title="Favorit umschalten"
                    className="rounded-md border border-slate-200 p-1.5 text-slate-500 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-400 dark:hover:bg-slate-800"
                  >
                    <Star
                      className={`h-4 w-4 ${
                        activeNote.favorite ? 'fill-amber-400 text-amber-500' : ''
                      }`}
                    />
                  </button>

                  <button
                    type="button"
                    onClick={() => setConfirmDeleteId(activeNote.id)}
                    title="Notiz löschen"
                    className="rounded-md border border-slate-200 p-1.5 text-slate-500 hover:border-red-300 hover:text-red-600 dark:border-slate-700 dark:text-slate-400 dark:hover:text-red-400"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>

                {confirmDeleteId === activeNote.id && (
                  <div className="flex items-center justify-between gap-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-200">
                    <span>Notiz „{activeNote.title || 'Ohne Titel'}“ wirklich löschen?</span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(null)}
                        className="rounded border border-red-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                      >
                        Abbrechen
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          onDeleteNote(activeNote.id);
                          setConfirmDeleteId(null);
                          setSelectedId(null);
                          setStatusMessage('Notiz gelöscht.');
                        }}
                        className="rounded bg-red-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-red-700"
                      >
                        Löschen
                      </button>
                    </div>
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <input
                    type="text"
                    value={activeNote.category}
                    onChange={(e) => onUpdateNote(activeNote.id, { category: e.target.value })}
                    placeholder="Kategorie"
                    aria-label="Kategorie"
                    className="w-36 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-800 focus:border-[#1E8E5A] focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
                  />
                  <input
                    type="text"
                    value={tagsDraft}
                    onChange={(e) => {
                      const raw = e.target.value;
                      setTagsDraft(raw);
                      onUpdateNote(activeNote.id, {
                        tags: raw
                          .split(',')
                          .map((t) => t.trim())
                          .filter(Boolean),
                      });
                    }}
                    placeholder="Tags (kommagetrennt)"
                    aria-label="Tags"
                    className="min-w-[160px] flex-1 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-800 focus:border-[#1E8E5A] focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
                  />
                  <input
                    type="date"
                    value={activeNote.journalDate ?? ''}
                    onChange={(e) =>
                      onUpdateNote(activeNote.id, {
                        journalDate: e.target.value || undefined,
                      })
                    }
                    title="Optionales Datum für das Tagesjournal"
                    aria-label="Journaldatum"
                    className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs tabular-nums text-slate-800 focus:border-[#1E8E5A] focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
                  />
                  {sources.length > 1 && (
                    <select
                      value={activeNote.sourceId}
                      onChange={(e) => onUpdateNote(activeNote.id, { sourceId: e.target.value })}
                      aria-label="Notizquelle"
                      className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-800 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-200"
                    >
                      {sources.map((src) => (
                        <option key={src.id} value={src.id}>
                          {src.name}
                        </option>
                      ))}
                    </select>
                  )}
                </div>
              </div>

              {/* Formatierungs- & Ansichtsleiste (Modernes Lucide-Iconset, Nextcloud-Markdown) */}
              <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5 border-b border-slate-200 bg-slate-50/75 px-3 py-1.5 dark:border-slate-800 dark:bg-slate-950/70">
                <div className="flex flex-wrap items-center gap-0.5">
                  {/* Überschriften H1–H6 */}
                  <div ref={headingMenuRef} className="relative">
                    <button
                      type="button"
                      onClick={() => setHeadingMenuOpen((prev) => !prev)}
                      title="Überschrift (H1–H6)"
                      aria-label="Überschrift auswählen"
                      className={`inline-flex h-6 items-center gap-0.5 rounded px-1 text-slate-600 transition-colors hover:bg-slate-200/80 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-slate-100 ${
                        headingMenuOpen ? 'bg-slate-200/80 text-slate-900 dark:bg-slate-800 dark:text-slate-100' : ''
                      }`}
                    >
                      <Heading className="h-3.5 w-3.5" strokeWidth={1.9} />
                      <ChevronDown className="h-2.5 w-2.5 opacity-70" />
                    </button>
                    {headingMenuOpen && (
                      <div className="absolute left-0 top-full z-30 mt-1 w-44 rounded-md border border-slate-200 bg-white p-1 shadow-lg dark:border-slate-700 dark:bg-slate-900">
                        {(
                          [
                            { level: 1, label: 'Überschrift 1', Icon: Heading1, textCls: 'text-sm font-bold' },
                            { level: 2, label: 'Überschrift 2', Icon: Heading2, textCls: 'text-[13px] font-semibold' },
                            { level: 3, label: 'Überschrift 3', Icon: Heading3, textCls: 'text-xs font-semibold' },
                            { level: 4, label: 'Überschrift 4', Icon: Heading4, textCls: 'text-xs font-medium' },
                            { level: 5, label: 'Überschrift 5', Icon: Heading5, textCls: 'text-[11px] font-medium' },
                            { level: 6, label: 'Überschrift 6', Icon: Heading6, textCls: 'text-[11px] text-slate-500 dark:text-slate-400' },
                          ] as const
                        ).map(({ level, label, Icon, textCls }) => (
                          <button
                            key={level}
                            type="button"
                            onClick={() => {
                              setHeadingMenuOpen(false);
                              handlePrefixLines(`${'#'.repeat(level)} `, label, true);
                            }}
                            className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-slate-700 hover:bg-emerald-50 hover:text-[#1E8E5A] dark:text-slate-200 dark:hover:bg-emerald-950/50 dark:hover:text-emerald-300"
                          >
                            <Icon className="h-4 w-4 shrink-0 opacity-75" strokeWidth={1.85} />
                            <span className={textCls}>{label}</span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  <span className="mx-0.5 h-4 w-px bg-slate-200 dark:bg-slate-700" aria-hidden="true" />

                  {/* Textformatierung */}
                  {(
                    [
                      { id: 'bold', title: 'Fett (Strg+B)', Icon: Bold, run: () => handleWrapSelection('**', '**', 'Fett') },
                      { id: 'italic', title: 'Kursiv (Strg+I)', Icon: Italic, run: () => handleWrapSelection('*', '*', 'Kursiv') },
                      { id: 'underline', title: 'Unterstrichen (Strg+U)', Icon: Underline, run: () => handleWrapSelection('<u>', '</u>', 'Unterstrichen') },
                      { id: 'strike', title: 'Durchgestrichen (Strg+Umschalt+X)', Icon: Strikethrough, run: () => handleWrapSelection('~~', '~~', 'Durchgestrichen') },
                      { id: 'mark', title: 'Hervorheben / Markieren (Strg+Umschalt+H)', Icon: Highlighter, run: () => handleWrapSelection('==', '==', 'Markiert') },
                      { id: 'sup', title: 'Hochgestellt (^…^)', Icon: Superscript, run: () => handleWrapSelection('^', '^', '2') },
                      { id: 'sub', title: 'Tiefgestellt (~…~)', Icon: Subscript, run: () => handleWrapSelection('~', '~', '2') },
                    ] as const
                  ).map(({ id, title, Icon, run }) => (
                    <button
                      key={id}
                      type="button"
                      onClick={run}
                      title={title}
                      aria-label={title}
                      className="inline-flex h-6 w-6 items-center justify-center rounded text-slate-600 transition-colors hover:bg-slate-200/80 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-slate-100"
                    >
                      <Icon className="h-3.5 w-3.5" strokeWidth={1.85} />
                    </button>
                  ))}

                  <span className="mx-0.5 h-4 w-px bg-slate-200 dark:bg-slate-700" aria-hidden="true" />

                  {/* Listen & Checklisten */}
                  {(
                    [
                      { id: 'checklist', title: 'Checkliste / Aufgabe', Icon: ListTodo, run: () => handlePrefixLines('- [ ] ', 'Aufgabe') },
                      { id: 'ul', title: 'Aufzählungsliste', Icon: List, run: () => handlePrefixLines('- ', 'Listenpunkt') },
                      { id: 'ol', title: 'Nummerierte Liste', Icon: ListOrdered, run: () => handlePrefixLines('1. ', 'Punkt') },
                    ] as const
                  ).map(({ id, title, Icon, run }) => (
                    <button
                      key={id}
                      type="button"
                      onClick={run}
                      title={title}
                      aria-label={title}
                      className="inline-flex h-6 w-6 items-center justify-center rounded text-slate-600 transition-colors hover:bg-slate-200/80 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-slate-100"
                    >
                      <Icon className="h-3.5 w-3.5" strokeWidth={1.85} />
                    </button>
                  ))}

                  <span className="mx-0.5 h-4 w-px bg-slate-200 dark:bg-slate-700" aria-hidden="true" />

                  {/* Blöcke & Struktur */}
                  {(
                    [
                      { id: 'quote', title: 'Zitat', Icon: Quote, run: () => handlePrefixLines('> ', 'Zitat') },
                      {
                        id: 'callout',
                        title: 'Hinweis-Box (Callout)',
                        Icon: Info,
                        run: () => handleInsertBlock('> [!NOTE]\n> Wichtiger Hinweis'),
                      },
                      { id: 'code', title: 'Inline-Code (Strg+E)', Icon: Code, run: () => handleWrapSelection('`', '`', 'code') },
                      {
                        id: 'codeblock',
                        title: 'Codeblock',
                        Icon: SquareCode,
                        run: () => handleInsertBlock('```txt\nCode hier einfügen\n```'),
                      },
                      {
                        id: 'table',
                        title: 'Tabelle einfügen',
                        Icon: TableIcon,
                        run: () =>
                          handleInsertBlock(
                            '| Spalte 1 | Spalte 2 | Spalte 3 |\n| --- | :---: | ---: |\n| Wert A | Wert B | 100 |\n| Wert C | Wert D | 200 |'
                          ),
                      },
                      { id: 'hr', title: 'Trennlinie', Icon: Minus, run: () => handleInsertBlock('---') },
                      {
                        id: 'details',
                        title: 'Klappbereich (<details>)',
                        Icon: ChevronsUpDown,
                        run: () => handleInsertBlock('<details>\n<summary>Mehr anzeigen</summary>\n\nVerborgener Inhalt\n</details>'),
                      },
                    ] as const
                  ).map(({ id, title, Icon, run }) => (
                    <button
                      key={id}
                      type="button"
                      onClick={run}
                      title={title}
                      aria-label={title}
                      className="inline-flex h-6 w-6 items-center justify-center rounded text-slate-600 transition-colors hover:bg-slate-200/80 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-slate-100"
                    >
                      <Icon className="h-3.5 w-3.5" strokeWidth={1.85} />
                    </button>
                  ))}

                  <span className="mx-0.5 h-4 w-px bg-slate-200 dark:bg-slate-700" aria-hidden="true" />

                  {/* Links, Bilder & Fußnoten */}
                  {(
                    [
                      { id: 'link', title: 'Link einfügen (Strg+K)', Icon: Link2, run: () => handleWrapSelection('[', '](https://)', 'Linktext') },
                      { id: 'image', title: 'Bild einfügen', Icon: ImageIcon, run: () => handleWrapSelection('![', '](https://)', 'Bildbeschreibung') },
                      { id: 'footnote', title: 'Fußnote einfügen', Icon: Asterisk, run: handleInsertFootnote },
                    ] as const
                  ).map(({ id, title, Icon, run }) => (
                    <button
                      key={id}
                      type="button"
                      onClick={run}
                      title={title}
                      aria-label={title}
                      className="inline-flex h-6 w-6 items-center justify-center rounded text-slate-600 transition-colors hover:bg-slate-200/80 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-slate-100"
                    >
                      <Icon className="h-3.5 w-3.5" strokeWidth={1.85} />
                    </button>
                  ))}
                </div>

                <div className="ml-auto inline-flex shrink-0 rounded-md border border-slate-200 bg-white p-0.5 dark:border-slate-700 dark:bg-slate-900">
                  {(
                    [
                      ['write', 'Schreiben', PenLine],
                      ['split', 'Geteilt', Columns2],
                      ['preview', 'Vorschau', Eye],
                    ] as Array<[EditorMode, string, React.ComponentType<{ className?: string }>]>
                  ).map(([mode, label, ModeIcon]) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => setEditorMode(mode)}
                      className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-medium transition-colors ${
                        editorMode === mode
                          ? 'bg-[#1E8E5A] text-white'
                          : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
                      }`}
                    >
                      <ModeIcon className="h-3 w-3" />
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Editor & Live-Vorschau */}
              <div
                className={`grid min-h-0 flex-1 ${
                  editorMode === 'split' ? 'grid-cols-1 lg:grid-cols-2' : 'grid-cols-1'
                }`}
              >
                {editorMode !== 'preview' && (
                  <textarea
                    ref={textareaRef}
                    value={activeNote.content}
                    onChange={(e) => onUpdateNote(activeNote.id, { content: e.target.value })}
                    onKeyDown={handleEditorKeyDown}
                    placeholder="Markdown schreiben… (Tabellen, Checklisten, Callouts, Codeblöcke, Fußnoten, Strg+B/I/K)"
                    className={`min-h-[260px] w-full resize-none bg-white p-5 font-mono text-[13px] leading-relaxed text-slate-900 placeholder:text-slate-400 focus:outline-none dark:bg-slate-900 dark:text-slate-100 ${
                      editorMode === 'split'
                        ? 'border-b border-slate-200 lg:border-b-0 lg:border-r dark:border-slate-800'
                        : ''
                    }`}
                  />
                )}

                {editorMode !== 'write' && (
                  <div className="min-h-0 overflow-y-auto bg-slate-50/40 p-5 dark:bg-slate-950/30">
                    {parsedDoc.blocks.length === 0 && parsedDoc.footnotes.length === 0 ? (
                      <p className="text-xs text-slate-400 dark:text-slate-500">
                        Noch kein Inhalt – schreiben Sie links Markdown oder nutzen Sie die
                        Formatierungsleiste oben.
                      </p>
                    ) : (
                      <div className="space-y-4">
                        <MarkdownBlocksView
                          blocks={parsedDoc.blocks}
                          context={mdContext}
                          onToggleCheckbox={handleToggleCheckbox}
                        />
                        {parsedDoc.footnotes.length > 0 && (
                          <div className="mt-5 border-t border-slate-200 pt-3 dark:border-slate-800">
                            <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-400 dark:text-slate-500">
                              Fußnoten
                            </div>
                            <ol className="space-y-1 text-xs text-slate-600 dark:text-slate-300">
                              {parsedDoc.footnotes.map((fn) => (
                                <li key={fn.id} className="flex items-start gap-2">
                                  <span className="font-mono font-semibold text-[#1E8E5A] dark:text-emerald-400">
                                    [{fn.index}]
                                  </span>
                                  <span className="min-w-0 flex-1">
                                    <SafeInlineMarkdown text={fn.text} context={mdContext} />
                                  </span>
                                </li>
                              ))}
                            </ol>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Fußzeile mit Checklisten-Fortschritt */}
              <div className="flex items-center justify-between border-t border-slate-200 px-5 py-1.5 text-[11px] text-slate-500 tabular-nums dark:border-slate-800 dark:text-slate-400">
                <span className="inline-flex items-center gap-1.5">
                  <CheckSquare className="h-3.5 w-3.5 text-[#1E8E5A]" />
                  {(() => {
                    const c = countMarkdownChecklist(activeNote.content);
                    return c.total > 0
                      ? `${c.done}/${c.total} Checklisten-Einträge erledigt`
                      : 'Markdown-Notiz';
                  })()}
                </span>
                <span>{`${countMarkdownWords(activeNote.content)} Wörter`}</span>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
});

NotesWorkspace.displayName = 'NotesWorkspace';
