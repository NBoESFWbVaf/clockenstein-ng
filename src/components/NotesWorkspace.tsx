import React, { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react';
import {
  BookOpen,
  CalendarDays,
  CheckSquare,
  Download,
  FilePlus2,
  Pin,
  RefreshCw,
  Search,
  Star,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import type { NoteItem, NoteSource } from '../types/clockenstein';
import {
  countMarkdownChecklist,
  exportMarkdownNote,
  parseInlineTokens,
  parseMarkdownBlocks,
  parseMarkdownNote,
  toggleMarkdownCheckboxAtLine,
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

const SafeInlineMarkdown: React.FC<{ text: string }> = ({ text }) => {
  const tokens = useMemo(() => parseInlineTokens(text), [text]);
  return (
    <>
      {tokens.map((tok, idx) => {
        if (tok.type === 'bold') {
          return (
            <strong key={idx} className="font-semibold text-slate-900 dark:text-slate-100">
              {tok.value}
            </strong>
          );
        }
        if (tok.type === 'italic') {
          return (
            <em key={idx} className="italic">
              {tok.value}
            </em>
          );
        }
        if (tok.type === 'strike') {
          return (
            <del key={idx} className="line-through opacity-70">
              {tok.value}
            </del>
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
        if (tok.type === 'link') {
          return (
            <a
              key={idx}
              href={tok.href}
              target="_blank"
              rel="noopener noreferrer"
              className="text-[#1E8E5A] underline decoration-emerald-500/50 underline-offset-2 hover:text-[#18754A]"
            >
              {tok.label}
            </a>
          );
        }
        return <React.Fragment key={idx}>{tok.value}</React.Fragment>;
      })}
    </>
  );
};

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

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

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

  const previewBlocks = useMemo(
    () => parseMarkdownBlocks(activeNote?.content ?? ''),
    [activeNote?.content]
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

  const handleInsertSnippet = (snippet: string) => {
    if (!activeNote) return;
    const el = textareaRef.current;
    if (!el) {
      onUpdateNote(activeNote.id, { content: `${activeNote.content}${snippet}` });
      return;
    }
    const start = el.selectionStart ?? activeNote.content.length;
    const end = el.selectionEnd ?? activeNote.content.length;
    const nextContent =
      activeNote.content.slice(0, start) + snippet + activeNote.content.slice(end);
    onUpdateNote(activeNote.id, { content: nextContent });
    window.requestAnimationFrame(() => {
      el.focus();
      const cursor = start + snippet.length;
      el.setSelectionRange(cursor, cursor);
    });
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

              {/* Formatierungs- & Ansichtsleiste */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50/70 px-5 py-2 dark:border-slate-800 dark:bg-slate-950/60">
                <div className="flex flex-wrap items-center gap-1">
                  {[
                    { label: 'H2', snippet: '\n## Überschrift\n' },
                    { label: 'Fett', snippet: '**Text**' },
                    { label: 'Kursiv', snippet: '*Text*' },
                    { label: 'Checkliste', snippet: '\n- [ ] Aufgabe' },
                    { label: 'Liste', snippet: '\n- Punkt' },
                    { label: 'Zitat', snippet: '\n> Hinweis' },
                    { label: 'Code', snippet: '`code`' },
                  ].map((item) => (
                    <button
                      key={item.label}
                      type="button"
                      onClick={() => handleInsertSnippet(item.snippet)}
                      className="rounded px-2 py-1 text-xs font-medium text-slate-600 hover:bg-slate-200/70 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-slate-100"
                    >
                      {item.label}
                    </button>
                  ))}
                </div>

                <div className="inline-flex rounded-md border border-slate-200 bg-white p-0.5 dark:border-slate-700 dark:bg-slate-900">
                  {(
                    [
                      ['write', 'Schreiben'],
                      ['split', 'Geteilt'],
                      ['preview', 'Vorschau'],
                    ] as Array<[EditorMode, string]>
                  ).map(([mode, label]) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => setEditorMode(mode)}
                      className={`rounded px-2.5 py-1 text-xs font-medium transition-colors ${
                        editorMode === mode
                          ? 'bg-[#1E8E5A] text-white'
                          : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
                      }`}
                    >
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
                    placeholder="Markdown schreiben… (z. B. - [ ] Checklisten-Eintrag)"
                    className={`min-h-[260px] w-full resize-none bg-white p-5 font-mono text-[13px] leading-relaxed text-slate-900 placeholder:text-slate-400 focus:outline-none dark:bg-slate-900 dark:text-slate-100 ${
                      editorMode === 'split'
                        ? 'border-b border-slate-200 lg:border-b-0 lg:border-r dark:border-slate-800'
                        : ''
                    }`}
                  />
                )}

                {editorMode !== 'write' && (
                  <div className="min-h-0 overflow-y-auto bg-slate-50/40 p-5 dark:bg-slate-950/30">
                    {previewBlocks.length === 0 ? (
                      <p className="text-xs text-slate-400 dark:text-slate-500">
                        Noch kein Inhalt – schreiben Sie links Markdown oder fügen Sie eine
                        Checkliste ein.
                      </p>
                    ) : (
                      <div className="space-y-2.5 text-sm leading-relaxed text-slate-800 dark:text-slate-200">
                        {previewBlocks.map((block) => {
                          if (block.type === 'heading') {
                            if (block.level === 1) {
                              return (
                                <h1
                                  key={block.lineIndex}
                                  className="pt-1 text-xl font-semibold text-slate-900 dark:text-slate-100"
                                >
                                  <SafeInlineMarkdown text={block.text} />
                                </h1>
                              );
                            }
                            if (block.level === 2) {
                              return (
                                <h2
                                  key={block.lineIndex}
                                  className="pt-1 text-base font-semibold text-slate-900 dark:text-slate-100"
                                >
                                  <SafeInlineMarkdown text={block.text} />
                                </h2>
                              );
                            }
                            return (
                              <h3
                                key={block.lineIndex}
                                className="pt-1 text-sm font-semibold text-slate-900 dark:text-slate-100"
                              >
                                <SafeInlineMarkdown text={block.text} />
                              </h3>
                            );
                          }

                          if (block.type === 'checkbox') {
                            return (
                              <label
                                key={block.lineIndex}
                                className="flex cursor-pointer items-start gap-2.5 rounded px-1.5 py-1 hover:bg-slate-100/80 dark:hover:bg-slate-800/60"
                              >
                                <input
                                  type="checkbox"
                                  checked={block.checked}
                                  onChange={() => handleToggleCheckbox(block.lineIndex)}
                                  className="mt-1 h-4 w-4 rounded border-slate-300 text-[#1E8E5A] focus:ring-[#1E8E5A]"
                                />
                                <span
                                  className={
                                    block.checked
                                      ? 'text-slate-400 line-through dark:text-slate-500'
                                      : 'text-slate-800 dark:text-slate-200'
                                  }
                                >
                                  <SafeInlineMarkdown text={block.text} />
                                </span>
                              </label>
                            );
                          }

                          if (block.type === 'bullet') {
                            return (
                              <div key={block.lineIndex} className="flex items-start gap-2 pl-2">
                                <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-slate-400" />
                                <span>
                                  <SafeInlineMarkdown text={block.text} />
                                </span>
                              </div>
                            );
                          }

                          if (block.type === 'ordered') {
                            return (
                              <div key={block.lineIndex} className="flex items-start gap-2 pl-1">
                                <span className="min-w-[1.25rem] font-mono text-xs tabular-nums text-slate-500">
                                  {block.number}.
                                </span>
                                <span>
                                  <SafeInlineMarkdown text={block.text} />
                                </span>
                              </div>
                            );
                          }

                          if (block.type === 'blockquote') {
                            return (
                              <blockquote
                                key={block.lineIndex}
                                className="border-l-2 border-[#1E8E5A] bg-slate-100/70 px-3 py-1.5 text-sm italic text-slate-700 dark:bg-slate-800/60 dark:text-slate-300"
                              >
                                <SafeInlineMarkdown text={block.text} />
                              </blockquote>
                            );
                          }

                          if (block.type === 'codeblock') {
                            return (
                              <pre
                                key={block.lineIndex}
                                className="overflow-x-auto rounded-md border border-slate-200 bg-slate-100 p-3 font-mono text-xs text-slate-800 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                              >
                                <code>{block.code}</code>
                              </pre>
                            );
                          }

                          if (block.type === 'hr') {
                            return (
                              <hr
                                key={block.lineIndex}
                                className="my-3 border-slate-200 dark:border-slate-800"
                              />
                            );
                          }

                          return (
                            <p key={block.lineIndex}>
                              <SafeInlineMarkdown text={block.text} />
                            </p>
                          );
                        })}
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
                <span>
                  {activeNote.content.trim()
                    ? `${activeNote.content.trim().split(/\s+/).length} Wörter`
                    : '0 Wörter'}
                </span>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
});

NotesWorkspace.displayName = 'NotesWorkspace';
