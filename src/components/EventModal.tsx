import React, { useMemo, useState } from 'react';
import { AlertTriangle, Copy, Lock, Trash2, X } from 'lucide-react';
import {
  CalendarEvent,
  CalendarSource,
  RecurrenceFrequency,
} from '../types/clockenstein';
import {
  endOfDay,
  expandEventsInRange,
  findConflictingEvents,
  formatTime,
  parseLocalDateTime,
  startOfDay,
  toLocalDateTimeInput,
} from '../utils/dateUtils';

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
    sources.find((s) => !s.readOnly && s.syncStatus !== 'offline_readonly' && s.syncStatus !== 'error') ||
    sources[0];

  const initialStart = event
    ? event.start
    : toLocalDateTimeInput(initialSlot?.start || new Date());
  const initialEnd = event
    ? event.end
    : toLocalDateTimeInput(
        initialSlot?.end || new Date(Date.now() + 60 * 60000)
      );

  const [title, setTitle] = useState(event?.title || '');
  const [calendarId, setCalendarId] = useState(event?.calendarId || defaultWritable?.id || '');
  const [allDay, setAllDay] = useState(event?.allDay ?? initialSlot?.allDay ?? false);
  const [start, setStart] = useState(initialStart.slice(0, 16));
  const [end, setEnd] = useState(initialEnd.slice(0, 16));
  const [location, setLocation] = useState(event?.location || '');
  const [description, setDescription] = useState(event?.description || '');
  const [reminderMinutes, setReminderMinutes] = useState<string>(
    event?.reminderMinutes !== undefined ? String(event.reminderMinutes) : '15'
  );
  const [frequency, setFrequency] = useState<RecurrenceFrequency>(
    event?.recurrence?.frequency || 'none'
  );
  const [until, setUntil] = useState(event?.recurrence?.until || '');
  const [validationError, setValidationError] = useState<string | null>(null);

  const selectedSource = sources.find((s) => s.id === calendarId);
  const isSourceLocked =
    Boolean(selectedSource?.readOnly) ||
    selectedSource?.syncStatus === 'offline_readonly' ||
    selectedSource?.syncStatus === 'error';

  // Live conflict check
  const conflicts = useMemo(() => {
    if (allDay || !start || !end) return [];
    const s = parseLocalDateTime(start);
    const e = parseLocalDateTime(end);
    if (isNaN(s.getTime()) || isNaN(e.getTime()) || e <= s) return [];
    const allIds = new Set(sources.map((src) => src.id));
    const expanded = expandEventsInRange(allEvents, allIds, startOfDay(s), endOfDay(e));
    return findConflictingEvents(expanded, s, e, event?.id);
  }, [allDay, start, end, allEvents, sources, event?.id]);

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
    const sDate = parseLocalDateTime(start);
    const eDate = parseLocalDateTime(end);
    if (!allDay && eDate.getTime() <= sDate.getTime()) {
      setValidationError('Die Endzeit muss nach der Startzeit liegen.');
      return;
    }

    const payload: CalendarEvent = {
      id: event?.id || `ev_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
      calendarId,
      title: title.trim(),
      description: description.trim() || undefined,
      location: location.trim() || undefined,
      start: allDay ? `${start.slice(0, 10)}T00:00` : start,
      end: allDay ? `${end.slice(0, 10)}T23:59` : end,
      allDay,
      reminderMinutes: reminderMinutes === 'none' ? undefined : Number(reminderMinutes),
      recurrence:
        frequency !== 'none'
          ? { frequency, until: until || undefined }
          : undefined,
      linkedTaskId: event?.linkedTaskId,
    };
    onSave(payload);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/50 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="event-modal-title"
    >
      <div className="w-full max-w-xl bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-xl shadow-xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-4">
          <h2 id="event-modal-title" className="text-base font-semibold text-slate-900 dark:text-slate-100">
            {event ? 'Termin bearbeiten' : 'Neuer Termin'}
          </h2>
          <button
            type="button"
            onClick={onClose}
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
                <p className="font-semibold">Schreibgeschützter Kalender ({selectedSource?.name})</p>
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
            <label htmlFor="ev-title" className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
              Titel
            </label>
            <input
              id="ev-title"
              type="text"
              required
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
              <label htmlFor="ev-cal" className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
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

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="ev-start" className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
                Beginn
              </label>
              <input
                id="ev-start"
                type={allDay ? 'date' : 'datetime-local'}
                disabled={isSourceLocked}
                value={allDay ? start.slice(0, 10) : start}
                onChange={(e) => {
                  const val = allDay ? `${e.target.value}T00:00` : e.target.value;
                  setStart(val);
                  if (!allDay && val > end) {
                    const nextEnd = new Date(parseLocalDateTime(val).getTime() + 60 * 60000);
                    setEnd(toLocalDateTimeInput(nextEnd));
                  }
                }}
                className="w-full px-3 py-2 text-sm font-mono tabular-nums rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 disabled:opacity-60"
              />
            </div>

            <div>
              <label htmlFor="ev-end" className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
                Ende
              </label>
              <input
                id="ev-end"
                type={allDay ? 'date' : 'datetime-local'}
                disabled={isSourceLocked}
                value={allDay ? end.slice(0, 10) : end}
                onChange={(e) => setEnd(allDay ? `${e.target.value}T23:59` : e.target.value)}
                className="w-full px-3 py-2 text-sm font-mono tabular-nums rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 disabled:opacity-60"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="ev-recurrence" className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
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
              <label htmlFor="ev-reminder" className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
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
              </select>
            </div>
          </div>

          {frequency !== 'none' && (
            <div>
              <label htmlFor="ev-until" className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
                Serie endet am (optional)
              </label>
              <input
                id="ev-until"
                type="date"
                disabled={isSourceLocked}
                value={until}
                onChange={(e) => setUntil(e.target.value)}
                className="w-full sm:w-56 px-3 py-2 text-sm font-mono tabular-nums rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:border-emerald-600 disabled:opacity-60"
              />
            </div>
          )}

          <div>
            <label htmlFor="ev-location" className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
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
            <label htmlFor="ev-desc" className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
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
                    onClick={() => onDelete(event.id)}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium text-rose-700 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 transition-colors cursor-pointer whitespace-nowrap"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>Löschen</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onDuplicate(event)}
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
                onClick={onClose}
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
