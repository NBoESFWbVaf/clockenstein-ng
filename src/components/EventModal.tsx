import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Clock, Copy, Lock, Trash2, X } from 'lucide-react';
import {
  CalendarEvent,
  CalendarSource,
  RecurrenceFrequency,
} from '../types/clockenstein';
import {
  addDays,
  endOfDay,
  expandEventsInRange,
  findConflictingEvents,
  formatTime,
  pad2,
  parseLocalDateTime,
  startOfDay,
  toDateKey,
  toLocalDateTimeInput,
} from '../utils/dateUtils';
import { ModernDatePicker } from './ModernDatePicker';

interface EventModalProps {
  event: CalendarEvent | null;
  initialSlot?: { start: Date; end: Date; allDay?: boolean };
  sources: CalendarSource[];
  allEvents: CalendarEvent[];
  onSave: (event: CalendarEvent) => void;
  onDelete: (eventId: string) => void;
  onDuplicate: (event: CalendarEvent) => void;
  onClose: () => void;
}

const SLIDE_DURATION_MS = 500;

function splitDateAndTime(isoLocal: string, fallbackTime: string): { date: string; time: string } {
  const clean = isoLocal.slice(0, 16);
  const [d, t] = clean.split('T');
  return {
    date: d && /^\d{4}-\d{2}-\d{2}$/.test(d) ? d : toDateKey(new Date()),
    time: t && /^\d{2}:\d{2}$/.test(t) ? t : fallbackTime,
  };
}

export const EventModal: React.FC<EventModalProps> = ({
  event,
  initialSlot,
  sources,
  allEvents,
  onSave,
  onDelete,
  onDuplicate,
  onClose,
}) => {
  const defaultWritable =
    sources.find(
      (s) => !s.readOnly && s.syncStatus !== 'offline_readonly' && s.syncStatus !== 'error'
    ) || sources[0];

  const initialStart = event
    ? event.start
    : toLocalDateTimeInput(initialSlot?.start || new Date());
  const initialEnd = event
    ? event.end
    : toLocalDateTimeInput(initialSlot?.end || new Date(Date.now() + 60 * 60000));

  const startParts = splitDateAndTime(initialStart, '10:00');
  const endParts = splitDateAndTime(initialEnd, '11:00');

  const [title, setTitle] = useState(event?.title || '');
  const [calendarId, setCalendarId] = useState(event?.calendarId || defaultWritable?.id || '');
  const [allDay, setAllDay] = useState(event?.allDay ?? initialSlot?.allDay ?? false);
  const [startDate, setStartDate] = useState(startParts.date);
  const [startTime, setStartTime] = useState(startParts.time);
  const [endDate, setEndDate] = useState(
    endParts.date >= startParts.date ? endParts.date : startParts.date
  );
  const [endTime, setEndTime] = useState(endParts.time);
  const [location, setLocation] = useState(event?.location || '');
  const [description, setDescription] = useState(event?.description || '');
  const [reminderMinutes, setReminderMinutes] = useState<string>(
    event ? (event.reminderMinutes !== undefined ? String(event.reminderMinutes) : 'none') : '15'
  );
  const [frequency, setFrequency] = useState<RecurrenceFrequency>(
    event?.recurrence?.frequency || 'none'
  );
  const [until, setUntil] = useState(event?.recurrence?.until || '');
  const [validationError, setValidationError] = useState<string | null>(null);

  // 500ms smooth slide-in & slide-out state (CSS keyframes ensure frame 1 never skips)
  const [closing, setClosing] = useState(false);
  const closingRef = useRef(false);
  const closeTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
      }
    };
  }, []);

  const animateClose = useCallback(
    (afterClose?: () => void) => {
      if (closingRef.current) return;
      closingRef.current = true;
      setClosing(true);
      const reduced =
        typeof window !== 'undefined' &&
        window.matchMedia &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const delay = reduced ? 0 : SLIDE_DURATION_MS;
      closeTimerRef.current = window.setTimeout(() => {
        if (afterClose) {
          afterClose();
        } else {
          onClose();
        }
      }, delay);
    },
    [onClose]
  );

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented) {
        animateClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [animateClose]);

  const startIso = `${startDate}T${allDay ? '00:00' : startTime || '00:00'}`;
  const endIso = `${endDate}T${allDay ? '23:59' : endTime || '23:59'}`;

  const selectedSource = sources.find((s) => s.id === calendarId);
  const isSourceLocked =
    Boolean(selectedSource?.readOnly) ||
    selectedSource?.syncStatus === 'offline_readonly' ||
    selectedSource?.syncStatus === 'error';

  const daySpanCount = useMemo(() => {
    const s = startOfDay(parseLocalDateTime(`${startDate}T00:00`));
    const e = startOfDay(parseLocalDateTime(`${endDate}T00:00`));
    if (isNaN(s.getTime()) || isNaN(e.getTime()) || e < s) return 1;
    return Math.round((e.getTime() - s.getTime()) / 86400000) + 1;
  }, [startDate, endDate]);

  // Live conflict check
  const conflicts = useMemo(() => {
    if (allDay || !startIso || !endIso) return [];
    const s = parseLocalDateTime(startIso);
    const e = parseLocalDateTime(endIso);
    if (isNaN(s.getTime()) || isNaN(e.getTime()) || e <= s) return [];
    const allIds = new Set(sources.map((src) => src.id));
    const expanded = expandEventsInRange(allEvents, allIds, startOfDay(s), endOfDay(e));
    return findConflictingEvents(expanded, s, e, event?.id);
  }, [allDay, startIso, endIso, allEvents, sources, event?.id]);

  const handleStartDateChange = (nextStartDate: string) => {
    if (!nextStartDate) return;
    const prevS = startOfDay(parseLocalDateTime(`${startDate}T00:00`));
    const prevE = startOfDay(parseLocalDateTime(`${endDate}T00:00`));
    const spanDays = Math.max(0, Math.round((prevE.getTime() - prevS.getTime()) / 86400000));
    setStartDate(nextStartDate);
    setValidationError(null);
    if (nextStartDate > endDate) {
      const nextE = addDays(parseLocalDateTime(`${nextStartDate}T00:00`), spanDays);
      setEndDate(toDateKey(nextE));
    }
  };

  const handleEndDateChange = (nextEndDate: string) => {
    if (!nextEndDate) return;
    setEndDate(nextEndDate < startDate ? startDate : nextEndDate);
    setValidationError(null);
  };

  const handleStartTimeChange = (nextStartTime: string) => {
    setStartTime(nextStartTime);
    setValidationError(null);
    if (!allDay && startDate === endDate && nextStartTime && endTime && nextStartTime >= endTime) {
      const [hStr, mStr] = nextStartTime.split(':');
      const totalMin = Math.min(23 * 60 + 45, Number(hStr) * 60 + Number(mStr) + 60);
      setEndTime(`${pad2(Math.floor(totalMin / 60))}:${pad2(totalMin % 60)}`);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (isSourceLocked) {
      setValidationError(
        'Der gewählte Kalender ist schreibgeschützt oder im Offline-Cache-Modus. Bitte wählen Sie einen lokalen oder verbundenen Kalender.'
      );
      return;
    }
    if (!title.trim()) {
      setValidationError('Bitte geben Sie einen Titel für den Termin ein.');
      return;
    }
    if (endDate < startDate) {
      setValidationError('Das Enddatum darf nicht vor dem Startdatum liegen.');
      return;
    }
    const sDate = parseLocalDateTime(startIso);
    const eDate = parseLocalDateTime(endIso);
    if (!allDay && eDate.getTime() <= sDate.getTime()) {
      setValidationError('Die Endzeit muss nach der Startzeit liegen.');
      return;
    }

    const sameRecurrence =
      frequency === (event?.recurrence?.frequency || 'none') &&
      (until || '') === (event?.recurrence?.until || '');
    const sameCalendar = event ? calendarId === event.calendarId : false;

    const payload: CalendarEvent = {
      id: event?.id || `ev_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
      calendarId,
      title: title.trim(),
      description: description.trim() || undefined,
      location: location.trim() || undefined,
      start: startIso,
      end: endIso,
      allDay,
      reminderMinutes: reminderMinutes === 'none' ? undefined : Number(reminderMinutes),
      recurrence:
        frequency !== 'none'
          ? sameRecurrence && event?.recurrence
            ? { ...event.recurrence, frequency, until: until || undefined }
            : { frequency, until: until || undefined }
          : undefined,
      exdates: sameRecurrence ? event?.exdates : undefined,
      rdates: sameRecurrence ? event?.rdates : undefined,
      remoteUid: sameCalendar ? event?.remoteUid : undefined,
      recurrenceId: sameCalendar ? event?.recurrenceId : undefined,
      status: sameCalendar ? event?.status : undefined,
      linkedTaskId: event?.linkedTaskId,
      extraIcsLines: event?.extraIcsLines,
      extraIcsSubcomponents: event?.extraIcsSubcomponents,
      extraIcsSiblings: sameCalendar ? event?.extraIcsSiblings : undefined,
    };
    animateClose(() => onSave(payload));
  };

  return (
    <div
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) animateClose();
      }}
      className={`fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/50 backdrop-blur-[1px] ${
        closing ? 'cn-modal-backdrop-out' : 'cn-modal-backdrop-in'
      }`}
      role="dialog"
      aria-modal="true"
      aria-labelledby="event-modal-title"
    >
      <div
        className={`w-full max-w-xl bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-xl shadow-xl overflow-hidden flex flex-col max-h-[92vh] ${
          closing ? 'cn-modal-slide-out' : 'cn-modal-slide-in'
        }`}
      >
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-4 shrink-0">
          <h2
            id="event-modal-title"
            className="text-base font-semibold text-slate-900 dark:text-slate-100"
          >
            {event ? 'Termin bearbeiten' : 'Neuer Termin'}
          </h2>
          <button
            type="button"
            onClick={() => animateClose()}
            aria-label="Schließen"
            className="p-1.5 rounded-md text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Form Body */}
        <form onSubmit={handleSubmit} className="p-6 space-y-4 overflow-y-auto">
          {isSourceLocked && (
            <div className="p-3 rounded-lg border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2.5">
              <Lock className="w-4 h-4 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
              <div>
                <p className="font-semibold">
                  Schreibgeschützter Kalender ({selectedSource?.name})
                </p>
                <p className="mt-0.5 text-amber-800 dark:text-amber-300">
                  {selectedSource?.syncStatus === 'offline_readonly'
                    ? 'Diese Quelle befindet sich im Offline-Cache-Modus. Zwischengespeicherte Termine bleiben lesbar, Änderungen sind vorübergehend gesperrt.'
                    : 'Dieser abonnierte Kalender ist schreibgeschützt.'}
                </p>
              </div>
            </div>
          )}

          {conflicts.length > 0 && (
            <div className="p-3 rounded-lg border border-amber-300 dark:border-amber-800 bg-amber-50/70 dark:bg-amber-950/30 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2.5">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
              <div>
                <p className="font-semibold">
                  Zeitliche Überschneidung mit {conflicts.length}{' '}
                  {conflicts.length === 1 ? 'Termin' : 'Terminen'}
                </p>
                <p className="mt-0.5 font-mono tabular-nums">
                  {conflicts
                    .slice(0, 2)
                    .map((c) => `${c.title} (${formatTime(c.start)}–${formatTime(c.end)})`)
                    .join(' · ')}
                </p>
              </div>
            </div>
          )}

          {validationError && (
            <div className="p-3 rounded-lg border border-rose-300 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/40 text-xs text-rose-800 dark:text-rose-200">
              {validationError}
            </div>
          )}

          <div>
            <label
              htmlFor="ev-title"
              className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
            >
              Titel
            </label>
            <input
              id="ev-title"
              type="text"
              required
              autoFocus
              disabled={isSourceLocked}
              value={title}
              onChange={(e) => {
                setTitle(e.target.value);
                setValidationError(null);
              }}
              placeholder="z. B. Architektur-Besprechung"
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 disabled:opacity-60"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="ev-cal"
                className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
              >
                Kalenderquelle
              </label>
              <select
                id="ev-cal"
                value={calendarId}
                onChange={(e) => {
                  setCalendarId(e.target.value);
                  setValidationError(null);
                }}
                className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600"
              >
                {sources.map((src) => (
                  <option key={src.id} value={src.id}>
                    {src.name}
                    {src.readOnly || src.syncStatus === 'offline_readonly' ? ' (Nur-Lesen)' : ''}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-end pb-2">
              <label className="inline-flex items-center gap-2 text-sm text-slate-700 dark:text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  disabled={isSourceLocked}
                  checked={allDay}
                  onChange={(e) => setAllDay(e.target.checked)}
                  className="rounded border-slate-300 text-emerald-700 focus:ring-emerald-600"
                />
                <span>Ganztägiger Termin</span>
              </label>
            </div>
          </div>

          {/* Modern Start & End Date + Time Section */}
          <div className="space-y-3 pt-1">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label
                  htmlFor="ev-start-date"
                  className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
                >
                  Startdatum
                </label>
                <ModernDatePicker
                  id="ev-start-date"
                  value={startDate}
                  onChange={handleStartDateChange}
                  disabled={isSourceLocked}
                  rangeStartDate={startDate}
                  rangeEndDate={endDate}
                  ariaLabel="Startdatum auswählen"
                />
              </div>

              {!allDay && (
                <div>
                  <label
                    htmlFor="ev-start-time"
                    className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
                  >
                    Startzeit
                  </label>
                  <div className="relative">
                    <Clock className="w-4 h-4 text-slate-400 dark:text-slate-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                    <input
                      id="ev-start-time"
                      type="time"
                      disabled={isSourceLocked}
                      value={startTime}
                      onChange={(e) => handleStartTimeChange(e.target.value)}
                      className="w-full pl-9 pr-3 py-2 text-sm font-mono tabular-nums rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 disabled:opacity-60"
                    />
                  </div>
                </div>
              )}

              <div>
                <label
                  htmlFor="ev-end-date"
                  className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
                >
                  Enddatum
                </label>
                <ModernDatePicker
                  id="ev-end-date"
                  value={endDate}
                  onChange={handleEndDateChange}
                  disabled={isSourceLocked}
                  minDate={startDate}
                  rangeStartDate={startDate}
                  rangeEndDate={endDate}
                  ariaLabel="Enddatum auswählen"
                />
              </div>

              {!allDay && (
                <div>
                  <label
                    htmlFor="ev-end-time"
                    className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
                  >
                    Endzeit
                  </label>
                  <div className="relative">
                    <Clock className="w-4 h-4 text-slate-400 dark:text-slate-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                    <input
                      id="ev-end-time"
                      type="time"
                      disabled={isSourceLocked}
                      value={endTime}
                      onChange={(e) => {
                        setEndTime(e.target.value);
                        setValidationError(null);
                      }}
                      className="w-full pl-9 pr-3 py-2 text-sm font-mono tabular-nums rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 disabled:opacity-60"
                    />
                  </div>
                </div>
              )}
            </div>

            {daySpanCount > 1 && (
              <div className="text-xs text-emerald-700 dark:text-emerald-400 font-medium font-mono tabular-nums">
                Mehrtägiger Termin · {daySpanCount} Tage
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="ev-recurrence"
                className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
              >
                Wiederholung (Serientermin)
              </label>
              <select
                id="ev-recurrence"
                disabled={isSourceLocked}
                value={frequency}
                onChange={(e) => setFrequency(e.target.value as RecurrenceFrequency)}
                className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 disabled:opacity-60"
              >
                <option value="none">Keine Wiederholung</option>
                <option value="daily">Täglich</option>
                <option value="weekdays">Werktags (Mo–Fr)</option>
                <option value="weekly">Wöchentlich</option>
                <option value="monthly">Monatlich</option>
                <option value="yearly">Jährlich</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="ev-reminder"
                className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
              >
                Erinnerung (Benachrichtigungs-Agent)
              </label>
              <select
                id="ev-reminder"
                disabled={isSourceLocked}
                value={reminderMinutes}
                onChange={(e) => setReminderMinutes(e.target.value)}
                className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 disabled:opacity-60"
              >
                <option value="none">Keine Erinnerung</option>
                <option value="0">Zum Startzeitpunkt</option>
                <option value="5">5 Minuten vorher</option>
                <option value="10">10 Minuten vorher</option>
                <option value="15">15 Minuten vorher</option>
                <option value="30">30 Minuten vorher</option>
                <option value="60">1 Stunde vorher</option>
                <option value="1440">1 Tag vorher</option>
                {!['none', '0', '5', '10', '15', '30', '60', '1440'].includes(reminderMinutes) && (
                  <option value={reminderMinutes}>{reminderMinutes} Minuten vorher</option>
                )}
              </select>
            </div>
          </div>

          {frequency !== 'none' && (
            <div className="sm:w-64">
              <label
                htmlFor="ev-until"
                className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
              >
                Serie endet am (optional)
              </label>
              <ModernDatePicker
                id="ev-until"
                value={until}
                onChange={setUntil}
                disabled={isSourceLocked}
                minDate={startDate}
                allowClear
                placeholder="Ohne Enddatum"
                ariaLabel="Serienende auswählen"
              />
            </div>
          )}

          <div>
            <label
              htmlFor="ev-location"
              className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
            >
              Ort oder Videolink
            </label>
            <input
              id="ev-location"
              type="text"
              disabled={isSourceLocked}
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder="z. B. Konferenzraum B oder Jitsi-Link"
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 disabled:opacity-60"
            />
          </div>

          <div>
            <label
              htmlFor="ev-desc"
              className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5"
            >
              Beschreibung & Notizen
            </label>
            <textarea
              id="ev-desc"
              rows={3}
              disabled={isSourceLocked}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Agenda, Vorbereitung oder Hinweise…"
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 disabled:opacity-60 resize-none"
            />
          </div>

          {/* Footer actions */}
          <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              {event && !isSourceLocked && (
                <>
                  <button
                    type="button"
                    onClick={() => animateClose(() => onDelete(event.id))}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium text-rose-700 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 transition-colors cursor-pointer whitespace-nowrap"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>Löschen</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => animateClose(() => onDuplicate(event))}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer whitespace-nowrap"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    <span>Duplizieren</span>
                  </button>
                </>
              )}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => animateClose()}
                className="px-4 py-2 rounded-lg text-sm font-medium text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer whitespace-nowrap"
              >
                Abbrechen
              </button>
              <button
                type="submit"
                disabled={isSourceLocked}
                className="px-4 py-2 rounded-lg text-sm font-medium text-white bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 transition-colors cursor-pointer disabled:opacity-40 whitespace-nowrap"
              >
                Speichern
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};
