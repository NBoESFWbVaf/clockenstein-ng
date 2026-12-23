import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Calendar as CalendarIcon, ChevronLeft, ChevronRight, X } from 'lucide-react';
import {
  addDays,
  GERMAN_MONTHS,
  GERMAN_WEEKDAYS_SHORT,
  getIsoWeekNumber,
  getMonthGridDays,
  isSameDay,
  pad2,
  parseLocalDateTime,
  startOfDay,
  toDateKey,
} from '../utils/dateUtils';

const GERMAN_MONTHS_SHORT = [
  'Jan.',
  'Feb.',
  'März',
  'Apr.',
  'Mai',
  'Juni',
  'Juli',
  'Aug.',
  'Sep.',
  'Okt.',
  'Nov.',
  'Dez.',
];

const POPOVER_WIDTH = 296;
const POPOVER_ESTIMATED_HEIGHT = 340;

interface ModernDatePickerProps {
  id?: string;
  value: string; // YYYY-MM-DD or ''
  onChange: (isoDate: string) => void;
  disabled?: boolean;
  placeholder?: string;
  minDate?: string; // YYYY-MM-DD
  rangeStartDate?: string; // YYYY-MM-DD
  rangeEndDate?: string; // YYYY-MM-DD
  allowClear?: boolean;
  compact?: boolean;
  ariaLabel?: string;
}

function parseDateKeySafe(value: string): Date | null {
  if (!value || !/^\d{4}-\d{2}-\d{2}/.test(value)) return null;
  const d = parseLocalDateTime(`${value.slice(0, 10)}T00:00`);
  return isNaN(d.getTime()) ? null : startOfDay(d);
}

function formatTriggerDate(d: Date): string {
  const wd = GERMAN_WEEKDAYS_SHORT[(d.getDay() + 6) % 7];
  return `${wd}., ${pad2(d.getDate())}. ${GERMAN_MONTHS_SHORT[d.getMonth()]} ${d.getFullYear()}`;
}

export const ModernDatePicker: React.FC<ModernDatePickerProps> = ({
  id,
  value,
  onChange,
  disabled = false,
  placeholder = 'Datum wählen…',
  minDate,
  rangeStartDate,
  rangeEndDate,
  allowClear = false,
  compact = false,
  ariaLabel,
}) => {
  const parsedValue = useMemo(() => parseDateKeySafe(value), [value]);
  const parsedMin = useMemo(() => parseDateKeySafe(minDate || ''), [minDate]);
  const parsedRangeStart = useMemo(() => parseDateKeySafe(rangeStartDate || ''), [rangeStartDate]);
  const parsedRangeEnd = useMemo(() => parseDateKeySafe(rangeEndDate || ''), [rangeEndDate]);

  const [open, setOpen] = useState(false);
  const [popoverPos, setPopoverPos] = useState<{ top: number; left: number } | null>(null);
  const [pickerMode, setPickerMode] = useState<'days' | 'months'>('days');
  const [viewYear, setViewYear] = useState<number>(() => (parsedValue || new Date()).getFullYear());
  const [viewMonth, setViewMonth] = useState<number>(() => (parsedValue || new Date()).getMonth());

  const containerRef = useRef<HTMLDivElement | null>(null);
  const popoverRef = useRef<HTMLDivElement | null>(null);
  const today = useMemo(() => startOfDay(new Date()), []);

  const updatePosition = useCallback(() => {
    if (!containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const spaceBelow = window.innerHeight - rect.bottom;
    const openUpward = spaceBelow < POPOVER_ESTIMATED_HEIGHT && rect.top > spaceBelow;
    const top = openUpward
      ? Math.max(8, rect.top - POPOVER_ESTIMATED_HEIGHT - 6)
      : Math.min(window.innerHeight - POPOVER_ESTIMATED_HEIGHT - 8, rect.bottom + 6);
    const left = Math.max(8, Math.min(window.innerWidth - POPOVER_WIDTH - 8, rect.left));
    setPopoverPos({ top, left });
  }, []);

  useEffect(() => {
    if (!open) return;
    const base = parsedValue || parsedMin || new Date();
    setViewYear(base.getFullYear());
    setViewMonth(base.getMonth());
    setPickerMode('days');
    updatePosition();

    const handlePointerDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (
        containerRef.current &&
        !containerRef.current.contains(target) &&
        (!popoverRef.current || !popoverRef.current.contains(target))
      ) {
        setOpen(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        setOpen(false);
      }
    };
    const handleReposition = () => updatePosition();

    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown, true);
    window.addEventListener('resize', handleReposition);
    window.addEventListener('scroll', handleReposition, true);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown, true);
      window.removeEventListener('resize', handleReposition);
      window.removeEventListener('scroll', handleReposition, true);
    };
  }, [open, parsedValue, parsedMin, updatePosition]);

  const monthDays = useMemo(() => getMonthGridDays(viewYear, viewMonth, true), [viewYear, viewMonth]);
  const weekRows = useMemo(() => {
    const rows: Date[][] = [];
    for (let i = 0; i < monthDays.length; i += 7) {
      rows.push(monthDays.slice(i, i + 7));
    }
    return rows;
  }, [monthDays]);

  const handleSelectDay = (day: Date) => {
    if (parsedMin && day < parsedMin) return;
    onChange(toDateKey(day));
    setOpen(false);
  };

  const handleStepMonth = (delta: number) => {
    const next = new Date(viewYear, viewMonth + delta, 1);
    setViewYear(next.getFullYear());
    setViewMonth(next.getMonth());
  };

  const isDisabledDay = (day: Date) => Boolean(parsedMin && day < parsedMin);

  const isInRange = (day: Date) => {
    if (!parsedRangeStart || !parsedRangeEnd) return false;
    const t = day.getTime();
    return t > parsedRangeStart.getTime() && t < parsedRangeEnd.getTime();
  };

  const isRangeEdge = (day: Date) =>
    Boolean(
      (parsedRangeStart && isSameDay(day, parsedRangeStart)) ||
        (parsedRangeEnd && isSameDay(day, parsedRangeEnd))
    );

  const popoverNode =
    open && popoverPos && typeof document !== 'undefined'
      ? createPortal(
          <div
            ref={popoverRef}
            role="dialog"
            aria-label="Datumsauswahl"
            style={{
              position: 'fixed',
              top: `${popoverPos.top}px`,
              left: `${popoverPos.left}px`,
              width: `${POPOVER_WIDTH}px`,
            }}
            className="cn-popover-slide z-[100] rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-[#111821] shadow-2xl p-3 select-none"
          >
            {/* Header: Month & Year Navigation */}
            <div className="flex items-center justify-between gap-1 mb-2.5">
              <button
                type="button"
                aria-label={pickerMode === 'days' ? 'Vorheriger Monat' : 'Vorheriges Jahr'}
                onClick={() =>
                  pickerMode === 'days' ? handleStepMonth(-1) : setViewYear((y) => y - 1)
                }
                className="p-1.5 rounded-lg text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>

              <button
                type="button"
                onClick={() => setPickerMode((m) => (m === 'days' ? 'months' : 'days'))}
                className="px-2.5 py-1 rounded-lg text-sm font-semibold text-slate-900 dark:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer whitespace-nowrap"
              >
                {pickerMode === 'days'
                  ? `${GERMAN_MONTHS[viewMonth]} ${viewYear}`
                  : `${viewYear}`}
              </button>

              <button
                type="button"
                aria-label={pickerMode === 'days' ? 'Nächster Monat' : 'Nächstes Jahr'}
                onClick={() =>
                  pickerMode === 'days' ? handleStepMonth(1) : setViewYear((y) => y + 1)
                }
                className="p-1.5 rounded-lg text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            {pickerMode === 'months' ? (
              <div className="grid grid-cols-3 gap-1.5 py-1">
                {GERMAN_MONTHS_SHORT.map((label, mIdx) => {
                  const isActive = mIdx === viewMonth;
                  return (
                    <button
                      key={label}
                      type="button"
                      onClick={() => {
                        setViewMonth(mIdx);
                        setPickerMode('days');
                      }}
                      className={`py-2 px-2 rounded-lg text-xs font-medium transition-colors cursor-pointer ${
                        isActive
                          ? 'bg-emerald-700 text-white dark:bg-emerald-600'
                          : 'text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800'
                      }`}
                    >
                      {label}
                    </button>
                  );
                })}
              </div>
            ) : (
              <>
                {/* Weekday Header Row with KW */}
                <div className="grid grid-cols-8 gap-0.5 mb-1">
                  <div className="text-center text-[10px] font-mono text-slate-400 dark:text-slate-500 py-1">
                    KW
                  </div>
                  {GERMAN_WEEKDAYS_SHORT.map((wd) => (
                    <div
                      key={wd}
                      className="text-center text-[11px] font-medium text-slate-500 dark:text-slate-400 py-1"
                    >
                      {wd}
                    </div>
                  ))}
                </div>

                {/* Days Grid */}
                <div className="space-y-0.5">
                  {weekRows.map((row, rowIdx) => {
                    const kw = getIsoWeekNumber(row[0]);
                    return (
                      <div key={rowIdx} className="grid grid-cols-8 gap-0.5 items-center">
                        <div className="text-center text-[10px] font-mono tabular-nums text-slate-400 dark:text-slate-500">
                          {pad2(kw)}
                        </div>
                        {row.map((day) => {
                          const inCurrentMonth = day.getMonth() === viewMonth;
                          const isSelected = Boolean(parsedValue && isSameDay(day, parsedValue));
                          const isToday = isSameDay(day, today);
                          const dayDisabled = isDisabledDay(day);
                          const inRange = isInRange(day);
                          const rangeEdge = isRangeEdge(day);

                          return (
                            <button
                              key={toDateKey(day)}
                              type="button"
                              disabled={dayDisabled}
                              onClick={() => handleSelectDay(day)}
                              className={`h-8 w-full rounded-md text-xs font-mono tabular-nums transition-colors flex items-center justify-center ${
                                dayDisabled
                                  ? 'text-slate-300 dark:text-slate-700 cursor-not-allowed'
                                  : isSelected
                                  ? 'bg-emerald-700 dark:bg-emerald-600 text-white font-semibold cursor-pointer'
                                  : rangeEdge
                                  ? 'bg-emerald-600/20 dark:bg-emerald-500/25 text-emerald-900 dark:text-emerald-200 font-semibold cursor-pointer'
                                  : inRange
                                  ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-900 dark:text-emerald-200 hover:bg-emerald-100 dark:hover:bg-emerald-900/50 cursor-pointer'
                                  : isToday
                                  ? 'ring-1 ring-inset ring-emerald-600 dark:ring-emerald-400 text-emerald-700 dark:text-emerald-400 font-semibold hover:bg-emerald-50 dark:hover:bg-emerald-950/40 cursor-pointer'
                                  : inCurrentMonth
                                  ? 'text-slate-800 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer'
                                  : 'text-slate-400 dark:text-slate-600 hover:bg-slate-100/70 dark:hover:bg-slate-800/60 cursor-pointer'
                              }`}
                            >
                              {day.getDate()}
                            </button>
                          );
                        })}
                      </div>
                    );
                  })}
                </div>
              </>
            )}

            {/* Quick-Pick Footer */}
            <div className="mt-2.5 pt-2 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between gap-1">
              <div className="flex items-center gap-1">
                {[
                  { label: 'Heute', date: today },
                  { label: 'Morgen', date: addDays(today, 1) },
                  { label: '+7 Tage', date: addDays(parsedValue || today, 7) },
                ].map((shortcut) => {
                  const disabledShortcut = isDisabledDay(shortcut.date);
                  return (
                    <button
                      key={shortcut.label}
                      type="button"
                      disabled={disabledShortcut}
                      onClick={() => handleSelectDay(shortcut.date)}
                      className="px-2 py-1 rounded-md text-[11px] font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-emerald-700 dark:hover:text-emerald-400 transition-colors disabled:opacity-35 disabled:cursor-not-allowed cursor-pointer whitespace-nowrap"
                    >
                      {shortcut.label}
                    </button>
                  );
                })}
              </div>

              {allowClear && parsedValue && (
                <button
                  type="button"
                  onClick={() => {
                    onChange('');
                    setOpen(false);
                  }}
                  className="px-2 py-1 rounded-md text-[11px] font-medium text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 transition-colors cursor-pointer whitespace-nowrap"
                >
                  Leeren
                </button>
              )}
            </div>
          </div>,
          document.body
        )
      : null;

  return (
    <div ref={containerRef} className="relative">
      <div className="flex items-center">
        <button
          id={id}
          type="button"
          disabled={disabled}
          aria-label={ariaLabel}
          aria-expanded={open}
          aria-haspopup="dialog"
          onClick={() => !disabled && setOpen((o) => !o)}
          className={`w-full flex items-center justify-between gap-2 rounded-lg border bg-white dark:bg-slate-900 transition-colors cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed text-left ${
            compact ? 'px-2.5 py-1.5 text-xs rounded-md' : 'px-3 py-2 text-sm'
          } ${
            open
              ? 'border-emerald-600 ring-2 ring-emerald-600/15 dark:border-emerald-500'
              : 'border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600'
          }`}
        >
          <span className="inline-flex items-center gap-2 min-w-0">
            <CalendarIcon
              className={`${compact ? 'w-3.5 h-3.5' : 'w-4 h-4'} text-emerald-700 dark:text-emerald-400 shrink-0`}
            />
            <span
              className={`font-mono tabular-nums truncate ${
                parsedValue
                  ? 'text-slate-900 dark:text-slate-100'
                  : 'text-slate-400 dark:text-slate-500 font-sans'
              }`}
            >
              {parsedValue ? formatTriggerDate(parsedValue) : placeholder}
            </span>
          </span>
        </button>

        {allowClear && parsedValue && !disabled && (
          <button
            type="button"
            aria-label="Datum löschen"
            onClick={(e) => {
              e.stopPropagation();
              onChange('');
              setOpen(false);
            }}
            className="ml-1.5 p-1.5 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer shrink-0"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </div>
      {popoverNode}
    </div>
  );
};
