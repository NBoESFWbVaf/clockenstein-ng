import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Calendar, Clock, MapPin, X, Zap } from 'lucide-react';
import { CalendarEvent, CalendarSource } from '../types/clockenstein';
import {
  formatGermanDate,
  formatTime,
  parseGermanQuickAdd,
  toLocalDateTimeInput,
} from '../utils/dateUtils';

interface QuickAddModalProps {
  sources: CalendarSource[];
  selectedDate: Date;
  onCreate: (event: CalendarEvent) => void;
  onClose: () => void;
}

const SLIDE_DURATION_MS = 500;

export const QuickAddModal: React.FC<QuickAddModalProps> = ({
  sources,
  selectedDate,
  onCreate,
  onClose,
}) => {
  const writableSources = sources.filter(
    (s) => !s.readOnly && s.syncStatus !== 'offline_readonly' && s.syncStatus !== 'error'
  );
  const [input, setInput] = useState('');
  const [calendarId, setCalendarId] = useState(writableSources[0]?.id || sources[0]?.id || '');

  const [visible, setVisible] = useState(false);
  const closingRef = useRef(false);
  const closeTimerRef = useRef<number | null>(null);

  useEffect(() => {
    const raf = window.requestAnimationFrame(() => setVisible(true));
    return () => {
      window.cancelAnimationFrame(raf);
      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
      }
    };
  }, []);

  const animateClose = useCallback(
    (afterClose?: () => void) => {
      if (closingRef.current) return;
      closingRef.current = true;
      setVisible(false);
      const reduced =
        typeof window !== 'undefined' &&
        window.matchMedia &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const delay = reduced ? 0 : SLIDE_DURATION_MS;
      closeTimerRef.current = window.setTimeout(() => {
        if (afterClose) afterClose();
        onClose();
      }, delay);
    },
    [onClose]
  );

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') animateClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [animateClose]);

  const parsed = useMemo(() => parseGermanQuickAdd(input, selectedDate), [input, selectedDate]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!parsed || !calendarId) return;
    const newEv: CalendarEvent = {
      id: `ev_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
      calendarId,
      title: parsed.title,
      location: parsed.location,
      start: toLocalDateTimeInput(parsed.start),
      end: toLocalDateTimeInput(parsed.end),
      allDay: parsed.allDay,
      reminderMinutes: 15,
    };
    animateClose(() => onCreate(newEv));
  };

  return (
    <div
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) animateClose();
      }}
      className={`fixed inset-0 z-50 flex items-start justify-center pt-[14vh] px-4 bg-slate-950/50 backdrop-blur-[1px] transition-opacity duration-500 ease-[cubic-bezier(0.22,1,0.36,1)] ${
        visible ? 'opacity-100' : 'opacity-0'
      }`}
      role="dialog"
      aria-modal="true"
      aria-label="Schnelleingabe"
    >
      <div
        className={`w-full max-w-lg bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-xl shadow-2xl overflow-hidden transition-all duration-500 ease-[cubic-bezier(0.22,1,0.36,1)] ${
          visible ? 'translate-y-0 scale-100 opacity-100' : '-translate-y-12 scale-[0.98] opacity-0'
        }`}
      >
        <form onSubmit={handleSubmit}>
          <div className="px-4 py-3.5 border-b border-slate-200 dark:border-slate-800 flex items-center gap-3">
            <Zap className="w-4 h-4 text-emerald-700 dark:text-emerald-400 shrink-0" />
            <input
              type="text"
              autoFocus
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder='z. B. "Team-Sync morgen 10:00 1h @Büro" oder "Zahnarzt 24.12. 14:30"'
              className="flex-1 bg-transparent text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none"
            />
            <button
              type="button"
              onClick={() => animateClose()}
              aria-label="Schließen"
              className="p-1 rounded text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="p-4 space-y-4">
            {parsed ? (
              <div className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-[#0F151D] space-y-1.5">
                <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  {parsed.title}
                </div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600 dark:text-slate-400">
                  <span className="inline-flex items-center gap-1">
                    <Calendar className="w-3.5 h-3.5" />
                    {formatGermanDate(parsed.start)}
                  </span>
                  <span className="inline-flex items-center gap-1 font-mono tabular-nums">
                    <Clock className="w-3.5 h-3.5" />
                    {parsed.allDay
                      ? 'Ganztägig'
                      : `${formatTime(parsed.start)} – ${formatTime(parsed.end)}`}
                  </span>
                  {parsed.location && (
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="w-3.5 h-3.5" />
                      {parsed.location}
                    </span>
                  )}
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
                Tippen Sie Titel, Datum (<span className="font-mono">heute</span>,{' '}
                <span className="font-mono">morgen</span>, <span className="font-mono">24.12.</span>),
                Uhrzeit (<span className="font-mono">14:30</span>), Dauer (
                <span className="font-mono">45m</span>, <span className="font-mono">1.5h</span>) und
                optional <span className="font-mono">@Ort</span>.
              </p>
            )}

            <div className="flex items-center justify-between gap-3">
              <select
                aria-label="Zielkalender"
                value={calendarId}
                onChange={(e) => setCalendarId(e.target.value)}
                className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
              >
                {writableSources.map((src) => (
                  <option key={src.id} value={src.id}>
                    {src.name}
                  </option>
                ))}
              </select>

              <button
                type="submit"
                disabled={!parsed || writableSources.length === 0}
                className="px-4 py-1.5 rounded-lg text-xs font-medium bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white transition-colors disabled:opacity-40 cursor-pointer whitespace-nowrap"
              >
                Termin anlegen
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};
