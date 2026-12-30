import React, { useMemo, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  Calendar,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock,
  Plus,
  Tag,
  Trash2,
  X,
} from 'lucide-react';
import type { TranslationCatalog } from '../../i18n/deckTranslations';
import type { DeckBoard, DeckCard, DeckLabel } from '../../types/deck';
import { NextcloudDescriptionEditor } from './NextcloudDescriptionEditor';

interface CardModalProps {
  card: DeckCard | null;
  activeBoardId: number;
  boards: DeckBoard[];
  defaultStackId: number;
  markdownPluginEnabled: boolean;
  onSave: (payload: {
    id?: number;
    title: string;
    description: string;
    boardId: number;
    stackId: number;
    startdate: string | null;
    duedate: string | null;
    assignee: string;
    labels: DeckLabel[];
  }) => void;
  onCreateLabel: (boardId: number, title: string, color: string) => DeckLabel;
  onArchive?: (cardId: number) => void;
  onClose: () => void;
  t: TranslationCatalog;
}

const WEEKDAYS_DE = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'];
const WEEKDAYS_EN = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const MONTHS_DE = ['Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez'];
const MONTHS_EN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const TIME_PRESETS = ['08:00', '09:00', '12:00', '14:00', '17:00', '18:00'];
const DECK_TAG_PALETTE = [
  '#31CC7C',
  '#317CCC',
  '#FF7A66',
  '#F1DB50',
  '#8E44AD',
  '#F09B4B',
  '#0D9488',
  '#64748B',
];

function getTagContrastText(hex: string): string {
  const clean = hex.replace('#', '');
  if (clean.length !== 6) return '#FFFFFF';
  const r = Number.parseInt(clean.slice(0, 2), 16) / 255;
  const g = Number.parseInt(clean.slice(2, 4), 16) / 255;
  const b = Number.parseInt(clean.slice(4, 6), 16) / 255;
  const luminance = 0.299 * r + 0.587 * g + 0.114 * b;
  return luminance > 0.62 ? '#1F2328' : '#FFFFFF';
}

function toIsoDate(year: number, monthIndex: number, day: number): string {
  const m = String(monthIndex + 1).padStart(2, '0');
  const d = String(day).padStart(2, '0');
  return `${year}-${m}-${d}`;
}

function addDaysIso(offsetDays: number): string {
  const dt = new Date();
  dt.setDate(dt.getDate() + offsetDays);
  return toIsoDate(dt.getFullYear(), dt.getMonth(), dt.getDate());
}

function stepTimeString(current: string, deltaMinutes: number): string {
  const [hRaw, mRaw] = current.split(':');
  const h = Number.parseInt(hRaw || '9', 10) || 0;
  const m = Number.parseInt(mRaw || '0', 10) || 0;
  const total = (((h * 60 + m + deltaMinutes) % 1440) + 1440) % 1440;
  const nh = String(Math.floor(total / 60)).padStart(2, '0');
  const nm = String(total % 60).padStart(2, '0');
  return `${nh}:${nm}`;
}

function formatHumanDateTime(dateStr: string, timeStr: string, isGerman: boolean): string {
  const parts = dateStr.split('-').map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return dateStr;
  const [y, m, d] = parts;
  const jsDate = new Date(y, m - 1, d);
  const weekdayIdx = (jsDate.getDay() + 6) % 7;
  const wd = isGerman ? WEEKDAYS_DE[weekdayIdx] : WEEKDAYS_EN[weekdayIdx];
  const mo = isGerman ? MONTHS_DE[m - 1] : MONTHS_EN[m - 1];
  const formattedDate = isGerman ? `${wd}, ${d}. ${mo} ${y}` : `${wd}, ${d} ${mo} ${y}`;
  return timeStr ? `${formattedDate} · ${timeStr}` : formattedDate;
}

interface ModernDateTimePickerProps {
  label: string;
  dateValue: string;
  timeValue: string;
  defaultTime: string;
  isOpen: boolean;
  onToggleOpen: () => void;
  onClose: () => void;
  onChangeDate: (next: string) => void;
  onChangeTime: (next: string) => void;
  t: TranslationCatalog;
}

/**
 * Modern 2026 Date & Time popover picker mirroring the GTK3 CardEditorDialogGtk3 picker:
 * quick presets (Today, Tomorrow, +1 Week), single-click calendar grid, quick time chips,
 * and 15-minute steppers.
 */
function ModernDateTimePicker({
  label,
  dateValue,
  timeValue,
  defaultTime,
  isOpen,
  onToggleOpen,
  onClose,
  onChangeDate,
  onChangeTime,
  t,
}: ModernDateTimePickerProps) {
  const isGerman = t.dialog.today === 'Heute';
  const todayIso = addDaysIso(0);

  const initialParts = (dateValue || todayIso).split('-').map(Number);
  const [viewYear, setViewYear] = useState<number>(initialParts[0] || 2026);
  const [viewMonth, setViewMonth] = useState<number>((initialParts[1] || 11) - 1);

  const calendarCells = useMemo(() => {
    const firstDay = new Date(viewYear, viewMonth, 1);
    const startOffset = (firstDay.getDay() + 6) % 7; // Monday = 0
    const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();
    const cells: (number | null)[] = [];
    for (let i = 0; i < startOffset; i++) cells.push(null);
    for (let d = 1; d <= daysInMonth; d++) cells.push(d);
    while (cells.length % 7 !== 0) cells.push(null);
    return cells;
  }, [viewYear, viewMonth]);

  const weekdays = isGerman ? WEEKDAYS_DE : WEEKDAYS_EN;
  const monthName = isGerman ? MONTHS_DE[viewMonth] : MONTHS_EN[viewMonth];

  const selectDate = (iso: string) => {
    onChangeDate(iso);
    if (!timeValue) onChangeTime(defaultTime);
    const [y, m] = iso.split('-').map(Number);
    if (y && m) {
      setViewYear(y);
      setViewMonth(m - 1);
    }
  };

  const selectTime = (tm: string) => {
    if (!dateValue) onChangeDate(todayIso);
    onChangeTime(tm);
  };

  const shiftMonth = (delta: number) => {
    const next = new Date(viewYear, viewMonth + delta, 1);
    setViewYear(next.getFullYear());
    setViewMonth(next.getMonth());
  };

  return (
    <div className="relative">
      <span className="block text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400 mb-1.5">
        {label}
      </span>

      <div className="flex items-center gap-1">
        <button
          type="button"
          onClick={onToggleOpen}
          className={`flex-1 min-w-0 flex items-center gap-2 px-2.5 py-2 text-xs rounded-lg border transition-colors cursor-pointer text-left ${
            isOpen
              ? 'bg-white dark:bg-slate-900 border-emerald-600 dark:border-emerald-500 ring-1 ring-emerald-600 dark:ring-emerald-500'
              : 'bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-700 hover:border-emerald-600 dark:hover:border-emerald-500'
          }`}
        >
          <Calendar className="w-3.5 h-3.5 text-emerald-700 dark:text-emerald-400 shrink-0" aria-hidden="true" />
          <span
            className={`truncate font-medium ${
              dateValue
                ? 'text-slate-900 dark:text-slate-100'
                : 'text-slate-400 dark:text-slate-500'
            }`}
          >
            {dateValue ? formatHumanDateTime(dateValue, timeValue, isGerman) : t.dialog.pickDateTime}
          </span>
        </button>

        {dateValue && (
          <button
            type="button"
            onClick={() => {
              onChangeDate('');
              onChangeTime(defaultTime);
            }}
            title={t.dialog.clearDate}
            aria-label={t.dialog.clearDate}
            className="p-2 rounded-md text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer shrink-0"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      {isOpen && (
        <div className="absolute left-0 right-0 sm:w-[276px] mt-1.5 z-50 bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-xl shadow-xl p-3 space-y-3">
          {/* Quick Date Presets */}
          <div className="grid grid-cols-3 gap-1.5">
            {[
              { label: t.dialog.today, offset: 0 },
              { label: t.dialog.tomorrow, offset: 1 },
              { label: t.dialog.nextWeek, offset: 7 },
            ].map((preset) => {
              const targetIso = addDaysIso(preset.offset);
              const isSelected = dateValue === targetIso;
              return (
                <button
                  key={preset.offset}
                  type="button"
                  onClick={() => selectDate(targetIso)}
                  className={`px-2 py-1 text-[11px] font-semibold rounded-md border transition-colors cursor-pointer ${
                    isSelected
                      ? 'bg-emerald-700 dark:bg-emerald-600 border-emerald-700 dark:border-emerald-600 text-white'
                      : 'bg-slate-50 dark:bg-slate-900 border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 hover:border-emerald-600 dark:hover:border-emerald-500'
                  }`}
                >
                  {preset.label}
                </button>
              );
            })}
          </div>

          {/* Month Header + Interactive Calendar Grid */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between px-0.5">
              <button
                type="button"
                onClick={() => shiftMonth(-1)}
                className="p-1 rounded-md text-slate-500 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
              </button>
              <span className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                {monthName} {viewYear}
              </span>
              <button
                type="button"
                onClick={() => shiftMonth(1)}
                className="p-1 rounded-md text-slate-500 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
              >
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>

            <div className="grid grid-cols-7 gap-0.5 text-center">
              {weekdays.map((wd) => (
                <span
                  key={wd}
                  className="text-[10px] font-semibold text-slate-400 dark:text-slate-500 py-0.5"
                >
                  {wd}
                </span>
              ))}
              {calendarCells.map((day, idx) => {
                if (day === null) return <span key={`empty-${idx}`} />;
                const iso = toIsoDate(viewYear, viewMonth, day);
                const selected = dateValue === iso;
                const isToday = iso === todayIso;
                return (
                  <button
                    key={iso}
                    type="button"
                    onClick={() => selectDate(iso)}
                    className={`h-7 text-[11px] font-mono tabular-nums rounded-md transition-colors cursor-pointer ${
                      selected
                        ? 'bg-emerald-700 dark:bg-emerald-600 text-white font-bold'
                        : isToday
                          ? 'border border-emerald-600 dark:border-emerald-500 text-emerald-700 dark:text-emerald-400 font-semibold hover:bg-emerald-50 dark:hover:bg-emerald-950/50'
                          : 'text-slate-800 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800'
                    }`}
                  >
                    {day}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Modern Time Chips + 15-Minute Stepper */}
          <div className="pt-2 border-t border-slate-100 dark:border-slate-800 space-y-2">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500 dark:text-slate-400">
              <Clock className="w-3 h-3" aria-hidden="true" />
              <span>{t.dialog.timeLabel}</span>
            </div>

            <div className="grid grid-cols-3 gap-1">
              {TIME_PRESETS.map((preset) => {
                const active = Boolean(dateValue) && timeValue === preset;
                return (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => selectTime(preset)}
                    className={`py-1 text-[11px] font-mono tabular-nums rounded-md border transition-colors cursor-pointer ${
                      active
                        ? 'bg-emerald-700 dark:bg-emerald-600 border-emerald-700 dark:border-emerald-600 text-white font-semibold'
                        : 'bg-slate-50 dark:bg-slate-900 border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 hover:border-emerald-600 dark:hover:border-emerald-500'
                    }`}
                  >
                    {preset}
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => selectTime(stepTimeString(timeValue || defaultTime, -15))}
                className="px-2 py-1 text-[11px] font-mono bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md text-slate-800 dark:text-slate-200 hover:border-emerald-600 dark:hover:border-emerald-500 cursor-pointer"
              >
                -15m
              </button>
              <input
                type="time"
                aria-label={t.dialog.timeLabel}
                value={timeValue}
                onChange={(e) => selectTime(e.target.value)}
                className="flex-1 min-w-0 px-2 py-1 text-xs font-mono font-semibold text-center tabular-nums bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
              />
              <button
                type="button"
                onClick={() => selectTime(stepTimeString(timeValue || defaultTime, 15))}
                className="px-2 py-1 text-[11px] font-mono bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md text-slate-800 dark:text-slate-200 hover:border-emerald-600 dark:hover:border-emerald-500 cursor-pointer"
              >
                +15m
              </button>
            </div>
          </div>

          {/* Popover Footer */}
          <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between">
            <button
              type="button"
              onClick={() => {
                onChangeDate('');
                onChangeTime(defaultTime);
                onClose();
              }}
              className="px-2.5 py-1 text-xs font-medium text-slate-500 dark:text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 rounded-md cursor-pointer"
            >
              {t.dialog.clearDate}
            </button>
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1 text-xs font-semibold text-white bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 rounded-md cursor-pointer"
            >
              {t.dialog.done}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * GTK3-inspired card creation and editing modal with modern Date & Time popover pickers,
 * dedicated Edit / Preview tabs, and cross-board relocation.
 */
export function CardModal({
  card,
  activeBoardId,
  boards,
  defaultStackId,
  markdownPluginEnabled,
  onSave,
  onCreateLabel,
  onArchive,
  onClose,
  t,
}: CardModalProps) {
  const parseDatePart = (raw?: string | null): string => {
    if (!raw) return '';
    return raw.slice(0, 10);
  };
  const parseTimePart = (raw?: string | null, fallback = ''): string => {
    if (!raw) return fallback;
    const match = raw.match(/T(\d{2}:\d{2})/);
    return match ? match[1] : fallback;
  };

  const [title, setTitle] = useState(card?.title ?? '');
  const [description, setDescription] = useState(card?.description ?? '');
  const [boardId, setBoardId] = useState<number>(activeBoardId);
  const [stackId, setStackId] = useState<number>(card?.stackId ?? defaultStackId);
  const [startDate, setStartDate] = useState<string>(() => parseDatePart(card?.startdate));
  const [startTime, setStartTime] = useState<string>(() => parseTimePart(card?.startdate, '09:00'));
  const [dueDate, setDueDate] = useState<string>(() => parseDatePart(card?.duedate));
  const [dueTime, setDueTime] = useState<string>(() => parseTimePart(card?.duedate, '17:00'));
  const [openPicker, setOpenPicker] = useState<'start' | 'due' | null>(null);
  const [assignee, setAssignee] = useState<string>(card?.assignee ?? 'mirko');
  const [selectedLabelIds, setSelectedLabelIds] = useState<number[]>(
    card ? card.labels.map((l) => l.id) : []
  );
  const [newTagTitle, setNewTagTitle] = useState('');
  const [newTagColor, setNewTagColor] = useState(DECK_TAG_PALETTE[1]);

  const selectedBoard = useMemo(
    () => boards.find((b) => b.id === boardId) ?? boards[0],
    [boards, boardId]
  );

  const sortedStacks = useMemo(
    () => (selectedBoard ? [...selectedBoard.stacks].sort((a, b) => a.order - b.order) : []),
    [selectedBoard]
  );

  const boardLabels = selectedBoard?.labels ?? [];
  const currentStackIndex = sortedStacks.findIndex((s) => s.id === stackId);

  const handleBoardChange = (nextBoardId: number) => {
    setBoardId(nextBoardId);
    const nextBoard = boards.find((b) => b.id === nextBoardId);
    const nextStacks = nextBoard ? [...nextBoard.stacks].sort((a, b) => a.order - b.order) : [];
    if (nextStacks.length > 0) {
      setStackId(nextStacks[0].id);
    }
    setSelectedLabelIds([]);
  };

  const toggleLabel = (labelId: number) => {
    setSelectedLabelIds((prev) =>
      prev.includes(labelId) ? prev.filter((id) => id !== labelId) : [...prev, labelId]
    );
  };

  const handleAddCustomTag = () => {
    const cleaned = newTagTitle.trim();
    if (!cleaned) return;
    const created = onCreateLabel(boardId, cleaned, newTagColor);
    setSelectedLabelIds((prev) => (prev.includes(created.id) ? prev : [...prev, created.id]));
    setNewTagTitle('');
  };

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!title.trim()) {
      return;
    }
    const composeDateTime = (d: string, tm: string): string | null => {
      const cleanDate = d.trim();
      if (!cleanDate) return null;
      const cleanTime = tm.trim();
      return cleanTime ? `${cleanDate}T${cleanTime}` : cleanDate;
    };

    const labels = boardLabels.filter((l) => selectedLabelIds.includes(l.id));
    onSave({
      id: card?.id,
      title: title.trim(),
      description: description.trim(),
      boardId,
      stackId,
      startdate: composeDateTime(startDate, startTime),
      duedate: composeDateTime(dueDate, dueTime),
      assignee: assignee.trim() || 'mirko',
      labels,
    });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/50 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="card-modal-heading"
    >
      <div className="w-full max-w-xl bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-xl shadow-2xl overflow-visible">
        <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/40 rounded-t-xl flex items-center justify-between gap-4">
          <h2 id="card-modal-heading" className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            {card ? t.dialog.editTitle : t.dialog.createTitle}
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
              htmlFor="deck-card-title"
              className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
            >
              {t.dialog.titleLabel}
            </label>
            <input
              id="deck-card-title"
              type="text"
              required
              autoFocus
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder={t.dialog.titlePlaceholder}
              className="w-full px-3 py-2 text-sm bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label
                htmlFor="deck-card-board"
                className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
              >
                {t.dialog.boardLabel}
              </label>
              <select
                id="deck-card-board"
                value={boardId}
                onChange={(e) => handleBoardChange(Number(e.target.value))}
                className="w-full px-2.5 py-2 text-sm bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
              >
                {boards.map((board) => (
                  <option key={board.id} value={board.id}>
                    {board.title}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="deck-card-stack"
                className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
              >
                {t.dialog.stackLabel}
              </label>
              <select
                id="deck-card-stack"
                value={stackId}
                onChange={(e) => setStackId(Number(e.target.value))}
                className="w-full px-2.5 py-2 text-sm bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
              >
                {sortedStacks.map((stack) => (
                  <option key={stack.id} value={stack.id}>
                    {stack.title}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Modern 2026 Start & Due Date/Time Popover Pickers */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <ModernDateTimePicker
              label={t.dialog.startDateLabel}
              dateValue={startDate}
              timeValue={startTime}
              defaultTime="09:00"
              isOpen={openPicker === 'start'}
              onToggleOpen={() => setOpenPicker((prev) => (prev === 'start' ? null : 'start'))}
              onClose={() => setOpenPicker(null)}
              onChangeDate={setStartDate}
              onChangeTime={setStartTime}
              t={t}
            />
            <ModernDateTimePicker
              label={t.dialog.dueDateLabel}
              dateValue={dueDate}
              timeValue={dueTime}
              defaultTime="17:00"
              isOpen={openPicker === 'due'}
              onToggleOpen={() => setOpenPicker((prev) => (prev === 'due' ? null : 'due'))}
              onClose={() => setOpenPicker(null)}
              onChangeDate={setDueDate}
              onChangeTime={setDueTime}
              t={t}
            />
          </div>

          <div>
            <label
              htmlFor="deck-card-assignee"
              className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
            >
              {t.dialog.assigneeLabel}
            </label>
            <input
              id="deck-card-assignee"
              type="text"
              value={assignee}
              onChange={(e) => setAssignee(e.target.value)}
              className="w-full px-2.5 py-2 text-sm bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
            />
          </div>

          {/* Nextcloud Deck Tag Selection & Synchronized Custom Tag Creation */}
          <div className="space-y-2">
            <span className="flex items-center gap-1.5 text-xs font-medium text-slate-600 dark:text-slate-400">
              <Tag className="w-3.5 h-3.5 text-emerald-700 dark:text-emerald-400" aria-hidden="true" />
              <span>{t.dialog.labelsLabel}</span>
            </span>

            {boardLabels.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {boardLabels.map((label) => {
                  const active = selectedLabelIds.includes(label.id);
                  const fg = getTagContrastText(label.color);
                  return (
                    <button
                      key={label.id}
                      type="button"
                      onClick={() => toggleLabel(label.id)}
                      style={
                        active
                          ? {
                              backgroundColor: label.color,
                              borderColor: label.color,
                              color: fg,
                            }
                          : undefined
                      }
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-semibold rounded-sm border transition-colors cursor-pointer ${
                        active
                          ? ''
                          : 'bg-slate-50 dark:bg-slate-900 border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 hover:border-slate-400 dark:hover:border-slate-500'
                      }`}
                    >
                      {active ? (
                        <Check className="w-3 h-3 shrink-0" aria-hidden="true" />
                      ) : (
                        <span
                          className="w-2.5 h-2.5 rounded-xs shrink-0"
                          style={{ backgroundColor: label.color }}
                          aria-hidden="true"
                        />
                      )}
                      <span>{label.title}</span>
                    </button>
                  );
                })}
              </div>
            ) : (
              <p className="text-xs italic text-slate-400 dark:text-slate-500">
                {t.dialog.noTagsYet}
              </p>
            )}

            {/* Inline custom tag creator synchronized with Nextcloud Deck board labels */}
            <div className="pt-1.5 flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={newTagTitle}
                onChange={(e) => setNewTagTitle(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    handleAddCustomTag();
                  }
                }}
                placeholder={t.dialog.newTagPlaceholder}
                className="flex-1 min-w-[150px] px-2.5 py-1.5 text-xs bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
              />
              <div className="flex items-center gap-1">
                {DECK_TAG_PALETTE.slice(0, 6).map((hex) => (
                  <button
                    key={hex}
                    type="button"
                    onClick={() => setNewTagColor(hex)}
                    title={hex}
                    aria-label={hex}
                    style={{ backgroundColor: hex }}
                    className={`w-5 h-5 rounded-xs cursor-pointer transition-transform ${
                      newTagColor.toUpperCase() === hex
                        ? 'ring-2 ring-offset-1 ring-slate-900 dark:ring-white dark:ring-offset-[#111821] scale-110'
                        : 'opacity-80 hover:opacity-100'
                    }`}
                  />
                ))}
                <input
                  type="color"
                  value={newTagColor}
                  onChange={(e) => setNewTagColor(e.target.value.toUpperCase())}
                  title={t.boardManager.customColorLabel}
                  aria-label={t.boardManager.customColorLabel}
                  className="w-6 h-6 p-0 border border-slate-200 dark:border-slate-700 rounded-xs bg-transparent cursor-pointer"
                />
              </div>
              <button
                type="button"
                onClick={handleAddCustomTag}
                disabled={!newTagTitle.trim()}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold rounded-md border border-emerald-600 dark:border-emerald-500 text-emerald-700 dark:text-emerald-400 hover:bg-emerald-50 dark:hover:bg-emerald-950/50 disabled:opacity-45 disabled:cursor-not-allowed transition-colors cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{t.dialog.addTag}</span>
              </button>
            </div>
          </div>

          {/* Dual-mode Description Editor: Rendered WebView (primary) + raw Nextcloud Markdown Code */}
          <NextcloudDescriptionEditor
            value={description}
            onChange={setDescription}
            t={t}
          />

          <div className="pt-3 border-t border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              {card && onArchive && (
                <button
                  type="button"
                  onClick={() => onArchive(card.id)}
                  className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30 rounded-lg transition-colors cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>{t.dialog.deleteCard}</span>
                </button>
              )}
              {card && currentStackIndex > 0 && (
                <button
                  type="button"
                  onClick={() => setStackId(sortedStacks[currentStackIndex - 1].id)}
                  className="inline-flex items-center gap-1 px-2.5 py-2 text-xs font-medium text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg transition-colors cursor-pointer"
                >
                  <ArrowLeft className="w-3.5 h-3.5" />
                  <span>{t.dialog.moveLeft}</span>
                </button>
              )}
              {card && currentStackIndex >= 0 && currentStackIndex < sortedStacks.length - 1 && (
                <button
                  type="button"
                  onClick={() => setStackId(sortedStacks[currentStackIndex + 1].id)}
                  className="inline-flex items-center gap-1 px-2.5 py-2 text-xs font-medium text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg transition-colors cursor-pointer"
                >
                  <span>{t.dialog.moveRight}</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <div className="flex items-center gap-2">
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
          </div>
        </form>
      </div>
    </div>
  );
}
