import React, { useState } from 'react';
import { Archive, ArchiveRestore, Check, LayoutGrid, Trash2, X } from 'lucide-react';
import type { TranslationCatalog } from '../../i18n/deckTranslations';
import type { DeckBoard } from '../../types/deck';

interface BoardModalProps {
  board: DeckBoard | null;
  onSave: (payload: { id?: number; title: string; color: string; archived?: boolean }) => void;
  onDelete?: (boardId: number) => void;
  onClose: () => void;
  t: TranslationCatalog;
}

/**
 * Standard Nextcloud Deck board accent palette (6-char hex without # in Deck API).
 */
const DECK_BOARD_COLORS = [
  '#0082C9',
  '#1E8E5A',
  '#2563EB',
  '#0D9488',
  '#D97706',
  '#DC2626',
  '#7C3AED',
  '#DB2777',
  '#0891B2',
  '#475569',
];

function getContrastFg(hex: string): string {
  const clean = hex.replace(/^#/, '');
  if (!/^[0-9a-fA-F]{6}$/.test(clean)) return '#FFFFFF';
  const r = Number.parseInt(clean.slice(0, 2), 16) / 255;
  const g = Number.parseInt(clean.slice(2, 4), 16) / 255;
  const b = Number.parseInt(clean.slice(4, 6), 16) / 255;
  const lin = (c: number) => (c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));
  const lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
  return lum > 0.4 ? '#0F172A' : '#FFFFFF';
}

/**
 * Modal for Nextcloud Deck board CRUD (POST /boards, PUT /boards/{id},
 * archive toggle, and DELETE /boards/{id} with undo_delete support).
 */
export function BoardModal({ board, onSave, onDelete, onClose, t }: BoardModalProps) {
  const [title, setTitle] = useState(board?.title ?? '');
  const [color, setColor] = useState(board?.color ?? '#1E8E5A');
  const [archived, setArchived] = useState(Boolean(board?.archived));

  const previewFg = getContrastFg(color);

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!title.trim()) return;
    onSave({
      id: board?.id,
      title: title.trim(),
      color: color.toUpperCase(),
      archived,
    });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/50 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="board-modal-heading"
    >
      <div className="w-full max-w-md bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-xl shadow-2xl overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/40 flex items-center justify-between gap-4">
          <h2 id="board-modal-heading" className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            {board ? t.boardManager.editBoard : t.boardManager.newBoard}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label={t.dialog.cancel}
            className="p-1.5 rounded-md text-slate-500 dark:text-slate-400 hover:bg-slate-200/70 dark:hover:bg-slate-800 transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div>
            <label
              htmlFor="deck-board-title"
              className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
            >
              {t.boardManager.titleLabel}
            </label>
            <input
              id="deck-board-title"
              type="text"
              required
              autoFocus
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder={t.boardManager.titlePlaceholder}
              className="w-full px-3 py-2 text-sm bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
            />
          </div>

          <div className="space-y-2.5">
            <span className="block text-xs font-medium text-slate-600 dark:text-slate-400">
              {t.boardManager.colorLabel}
            </span>

            {/* Live sidebar board-button preview */}
            <div
              style={{ backgroundColor: color, color: previewFg }}
              className="flex items-center gap-2 px-3 py-2 rounded-md text-sm font-semibold transition-colors"
              aria-label={t.boardManager.buttonPreviewLabel}
            >
              <LayoutGrid className="w-3.5 h-3.5 shrink-0 opacity-90" aria-hidden="true" />
              <span className="truncate">{title.trim() || t.boardManager.titlePlaceholder}</span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {DECK_BOARD_COLORS.map((hex) => {
                const selected = color.toLowerCase() === hex.toLowerCase();
                const fg = getContrastFg(hex);
                return (
                  <button
                    key={hex}
                    type="button"
                    onClick={() => setColor(hex)}
                    aria-label={hex}
                    className={`w-7 h-7 rounded-md flex items-center justify-center transition-transform cursor-pointer ${
                      selected
                        ? 'ring-2 ring-offset-2 ring-slate-900 dark:ring-slate-100 dark:ring-offset-[#111821] scale-105'
                        : 'hover:scale-105'
                    }`}
                    style={{ backgroundColor: hex, color: fg }}
                  >
                    {selected && <Check className="w-3.5 h-3.5" aria-hidden="true" />}
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-2.5 pt-1">
              <label
                htmlFor="deck-board-custom-color"
                className="text-xs text-slate-600 dark:text-slate-400"
              >
                {t.boardManager.customColorLabel}
              </label>
              <input
                id="deck-board-custom-color"
                type="color"
                value={color}
                onChange={(e) => setColor(e.target.value.toUpperCase())}
                className="w-8 h-7 p-0.5 rounded-sm border border-slate-200 dark:border-slate-700 bg-transparent cursor-pointer"
              />
              <span className="text-xs font-mono text-slate-500 dark:text-slate-400">
                {color.toUpperCase()}
              </span>
            </div>
          </div>

          {board && (
            <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => setArchived((prev) => !prev)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-slate-50 dark:bg-slate-900 hover:bg-slate-100 dark:hover:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-md text-slate-800 dark:text-slate-100 transition-colors cursor-pointer"
              >
                {archived ? (
                  <ArchiveRestore className="w-3.5 h-3.5 text-emerald-700 dark:text-emerald-400" aria-hidden="true" />
                ) : (
                  <Archive className="w-3.5 h-3.5 text-slate-500 dark:text-slate-400" aria-hidden="true" />
                )}
                <span>
                  {archived ? t.boardManager.unarchiveBoard : t.boardManager.archiveBoard}
                </span>
              </button>

              {onDelete && (
                <button
                  type="button"
                  onClick={() => onDelete(board.id)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30 rounded-md transition-colors cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>{t.boardManager.deleteBoard}</span>
                </button>
              )}
            </div>
          )}

          <div className="pt-3 border-t border-slate-200 dark:border-slate-800 flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-xs font-medium text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg transition-colors cursor-pointer"
            >
              {t.dialog.cancel}
            </button>
            <button
              type="submit"
              className="px-4 py-2 text-xs font-semibold text-white bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 rounded-lg transition-colors cursor-pointer"
            >
              {t.dialog.save}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
