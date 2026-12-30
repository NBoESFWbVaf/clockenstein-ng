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
  '#35A854',
  '#2563EB',
  '#0D9488',
  '#D97706',
  '#DC2626',
  '#7C3AED',
  '#DB2777',
  '#0891B2',
  '#4B5563',
];

function getContrastFg(hex: string): string {
  const clean = hex.replace(/^#/, '');
  if (!/^[0-9a-fA-F]{6}$/.test(clean)) return '#FFFFFF';
  const r = Number.parseInt(clean.slice(0, 2), 16) / 255;
  const g = Number.parseInt(clean.slice(2, 4), 16) / 255;
  const b = Number.parseInt(clean.slice(4, 6), 16) / 255;
  const lin = (c: number) => (c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));
  const lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
  return lum > 0.4 ? '#111827' : '#FFFFFF';
}

/**
 * GTK3-styled modal for Nextcloud Deck board CRUD (POST /boards, PUT /boards/{id},
 * archive toggle, and DELETE /boards/{id} with undo_delete support).
 */
export function BoardModal({ board, onSave, onDelete, onClose, t }: BoardModalProps) {
  const [title, setTitle] = useState(board?.title ?? '');
  const [color, setColor] = useState(board?.color ?? '#35A854');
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
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/45"
      role="dialog"
      aria-modal="true"
      aria-labelledby="board-modal-heading"
    >
      <div className="w-full max-w-md bg-white dark:bg-[#2B2D30] border border-[#D9DDE2] dark:border-[#3E4249] rounded-lg overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[#D9DDE2] dark:border-[#3E4249] flex items-center justify-between gap-4">
          <h2 id="board-modal-heading" className="text-sm font-semibold text-[#232629] dark:text-[#F0F2F5]">
            {board ? t.boardManager.editBoard : t.boardManager.newBoard}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label={t.dialog.cancel}
            className="p-1.5 rounded-md text-[#5C636B] dark:text-[#A0A6AF] hover:bg-[#ECEEF0] dark:hover:bg-[#383B42] transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div>
            <label
              htmlFor="deck-board-title"
              className="block text-xs font-medium text-[#5C636B] dark:text-[#A0A6AF] mb-1.5"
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
              className="w-full px-3 py-2 text-sm bg-[#F5F6F7] dark:bg-[#1E1F22] border border-[#D9DDE2] dark:border-[#3E4249] rounded-md text-[#232629] dark:text-[#F0F2F5] placeholder:text-[#8A919B] focus:outline-none focus:border-[#35A854]"
            />
          </div>

          <div className="space-y-2.5">
            <span className="block text-xs font-medium text-[#5C636B] dark:text-[#A0A6AF]">
              {t.boardManager.colorLabel}
            </span>

            {/* Live sidebar board-button preview */}
            <div
              style={{ backgroundColor: color, color: previewFg }}
              className="flex items-center gap-2 px-3 py-2 rounded-[5px] text-sm font-semibold transition-colors"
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
                        ? 'ring-2 ring-offset-2 ring-[#232629] dark:ring-[#F0F2F5] dark:ring-offset-[#2B2D30] scale-105'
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
                className="text-xs text-[#5C636B] dark:text-[#A0A6AF]"
              >
                {t.boardManager.customColorLabel}
              </label>
              <input
                id="deck-board-custom-color"
                type="color"
                value={color}
                onChange={(e) => setColor(e.target.value.toUpperCase())}
                className="w-8 h-7 p-0.5 rounded-sm border border-[#D9DDE2] dark:border-[#3E4249] bg-transparent cursor-pointer"
              />
              <span className="text-xs font-mono text-[#5C636B] dark:text-[#A0A6AF]">
                {color.toUpperCase()}
              </span>
            </div>
          </div>

          {board && (
            <div className="pt-2 border-t border-[#ECEEF0] dark:border-[#383B42] flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => setArchived((prev) => !prev)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-[#F5F6F7] dark:bg-[#1E1F22] hover:bg-[#ECEEF0] dark:hover:bg-[#383B42] border border-[#D9DDE2] dark:border-[#3E4249] rounded-md text-[#232629] dark:text-[#F0F2F5] transition-colors cursor-pointer"
              >
                {archived ? (
                  <ArchiveRestore className="w-3.5 h-3.5 text-[#35A854]" aria-hidden="true" />
                ) : (
                  <Archive className="w-3.5 h-3.5 text-[#5C636B]" aria-hidden="true" />
                )}
                <span>
                  {archived ? t.boardManager.unarchiveBoard : t.boardManager.archiveBoard}
                </span>
              </button>

              {onDelete && (
                <button
                  type="button"
                  onClick={() => onDelete(board.id)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-[#DC2626] hover:bg-[#DC2626]/10 rounded-md transition-colors cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>{t.boardManager.deleteBoard}</span>
                </button>
              )}
            </div>
          )}

          <div className="pt-3 border-t border-[#D9DDE2] dark:border-[#3E4249] flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-xs font-medium text-[#5C636B] dark:text-[#A0A6AF] hover:bg-[#ECEEF0] dark:hover:bg-[#383B42] rounded-md transition-colors cursor-pointer"
            >
              {t.dialog.cancel}
            </button>
            <button
              type="submit"
              className="px-4 py-2 text-xs font-semibold text-white bg-[#35A854] hover:bg-[#2B8A44] rounded-md transition-colors cursor-pointer"
            >
              {t.dialog.save}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
