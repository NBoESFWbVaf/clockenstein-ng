import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Calendar as CalendarIcon,
  Check,
  Copy,
  ExternalLink,
  ListTodo,
  Lock,
  Trash2,
  X,
} from 'lucide-react';
import {
  CalendarAlarm,
  CalendarAttachment,
  CalendarEvent,
  CalendarSource,
  EventAttendee,
  EventOrganizer,
  EventTransparency,
  RecurrenceFrequency,
  TaskItem,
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
import {
  deriveLegacyReminderMinutes,
  getEffectiveAlarms,
  getEffectiveAttachments,
  getEffectiveInvitations,
  getEffectiveMetadata,
  isSafeHttpUrl,
  parseTagListInput,
  stripValarmSubcomponents,
  touchSyncMetadata,
} from '../utils/icsUtils';
import { AlarmListEditor } from './AlarmListEditor';
import { AttachmentListEditor } from './AttachmentListEditor';
import { InvitationEditor } from './InvitationEditor';
import { ModernDatePicker } from './ModernDatePicker';

interface EventModalProps {
  event: CalendarEvent | null;
  initialSlot?: { start: Date; end: Date; allDay?: boolean };
  sources: CalendarSource[];
  allEvents: CalendarEvent[];
  onSave: (event: CalendarEvent) => void;
  onDelete: (eventId: string) => void;
  onDuplicate: (event: CalendarEvent) => void;
  onCreateTaskFromEvent?: (task: TaskItem, sourceEventId?: string) => void;
  onOpenTasks?: () => void;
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
  onCreateTaskFromEvent,
  onOpenTasks,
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

  const initialMeta = useMemo(
    () =>
      event
        ? getEffectiveMetadata(event, false)
        : {
            categories: [] as string[],
            classification: '',
            transp: 'OPAQUE' as EventTransparency,
            url: '',
            resources: [] as string[],
          },
    [event]
  );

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
  const [classification, setClassification] = useState(initialMeta.classification);
  const [transp, setTransp] = useState<EventTransparency>(initialMeta.transp);
  const [categoriesInput, setCategoriesInput] = useState(initialMeta.categories.join(', '));
  const [url, setUrl] = useState(initialMeta.url);
  const [resourcesInput, setResourcesInput] = useState(initialMeta.resources.join(', '));
  const [alarms, setAlarms] = useState<CalendarAlarm[]>(() =>
    event
      ? getEffectiveAlarms(event, false)
      : [
          {
            id: `al_${Date.now()}_def`,
            action: 'DISPLAY',
            triggerType: 'relative',
            offsetMinutes: -15,
            related: 'START',
          },
        ]
  );
  const initialInvites = useMemo(
    () => (event ? getEffectiveInvitations(event) : { organizer: undefined, attendees: [] }),
    [event]
  );
  const [organizer, setOrganizer] = useState<EventOrganizer | undefined>(initialInvites.organizer);
  const [attendees, setAttendees] = useState<EventAttendee[]>(initialInvites.attendees);
  const [attachments, setAttachments] = useState<CalendarAttachment[]>(() =>
    event ? getEffectiveAttachments(event) : []
  );
  const [frequency, setFrequency] = useState<RecurrenceFrequency>(
    event?.recurrence?.frequency || 'none'
  );
  const [until, setUntil] = useState(event?.recurrence?.until || '');
  const [validationError, setValidationError] = useState<string | null>(null);
  const [createdTaskId, setCreatedTaskId] = useState<string | null>(null);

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

  // Live conflict check (skipped for all-day and TRANSPARENT / free events)
  const conflicts = useMemo(() => {
    if (allDay || transp === 'TRANSPARENT' || !startIso || !endIso) return [];
    const s = parseLocalDateTime(startIso);
    const e = parseLocalDateTime(endIso);
    if (isNaN(s.getTime()) || isNaN(e.getTime()) || e <= s) return [];
    const allIds = new Set(sources.map((src) => src.id));
    const expanded = expandEventsInRange(allEvents, allIds, startOfDay(s), endOfDay(e));
    return findConflictingEvents(expanded, s, e, event?.id);
  }, [allDay, transp, startIso, endIso, allEvents, sources, event?.id]);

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

  const handleCreateTask = () => {
    if (!onCreateTaskFromEvent) return;
    const cleanTitle = title.trim();
    if (!cleanTitle) {
      setValidationError('Bitte geben Sie zuerst einen Titel ein, um eine Aufgabe zu erstellen.');
      return;
    }

    const sDate = parseLocalDateTime(startIso);
    const eDate = parseLocalDateTime(endIso);
    const diffMin =
      !allDay && !isNaN(sDate.getTime()) && !isNaN(eDate.getTime()) && eDate > sDate
        ? Math.round((eDate.getTime() - sDate.getTime()) / 60000)
        : 60;
    const durationMinutes = Math.max(15, Math.min(480, diffMin));

    const targetCalendarId = isSourceLocked
      ? defaultWritable?.id || calendarId
      : calendarId || defaultWritable?.id || '';

    const noteParts: string[] = [];
    if (location.trim()) noteParts.push(`Ort: ${location.trim()}`);
    if (description.trim()) noteParts.push(description.trim());

    const finalCategories = parseTagListInput(categoriesInput);
    const finalResources = parseTagListInput(resourcesInput);
    const finalClassification = classification.trim().toUpperCase();
    const finalUrl = url.trim();

    const rawTask: TaskItem = {
      id: `task_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      title: cleanTitle,
      notes: noteParts.join('\n\n') || undefined,
      completed: false,
      status: 'NEEDS-ACTION',
      percentComplete: 0,
      priority: 'medium',
      startDate: startDate || undefined,
      dueDate: endDate || startDate || undefined,
      durationMinutes,
      calendarId: targetCalendarId,
      scheduledEventId: event?.id,
      createdAt: new Date().toISOString(),
      recurrence: frequency !== 'none' ? { frequency, until: until || undefined } : undefined,
      alarms: alarms.length > 0 ? alarms.map((a) => ({ ...a })) : undefined,
      categories: finalCategories.length > 0 ? finalCategories : undefined,
      classification: finalClassification || undefined,
      url: finalUrl || undefined,
      resources: finalResources.length > 0 ? finalResources : undefined,
      organizer: organizer ? { ...organizer } : undefined,
      attendees: attendees.length > 0 ? attendees.map((a) => ({ ...a })) : undefined,
      attachments: attachments.length > 0 ? attachments.map((a) => ({ ...a })) : undefined,
    };

    const stampedTask = touchSyncMetadata(rawTask, { isNew: true, isTask: true });
    onCreateTaskFromEvent(stampedTask, event?.id);
    setCreatedTaskId(stampedTask.id);
    setValidationError(null);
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

    const finalCategories = parseTagListInput(categoriesInput);
    const finalResources = parseTagListInput(resourcesInput);
    const finalClassification = classification.trim().toUpperCase();
    const finalUrl = url.trim();

    const basePayload: CalendarEvent = {
      id: event?.id || `ev_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
      calendarId,
      title: title.trim(),
      description: description.trim() || undefined,
      location: location.trim() || undefined,
      start: startIso,
      end: endIso,
      allDay,
      alarms,
      reminderMinutes: deriveLegacyReminderMinutes(alarms),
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
      categories: finalCategories.length > 0 ? finalCategories : undefined,
      classification: finalClassification || undefined,
      transp,
      url: finalUrl || undefined,
      resources: finalResources.length > 0 ? finalResources : undefined,
      organizer,
      attendees: attendees.length > 0 ? attendees : undefined,
      attachments: attachments.length > 0 ? attachments : undefined,
      linkedTaskId: createdTaskId || event?.linkedTaskId,
      extraIcsLines: event?.extraIcsLines,
      extraIcsSubcomponents: stripValarmSubcomponents(event?.extraIcsSubcomponents),
      extraIcsSiblings: sameCalendar ? event?.extraIcsSiblings : undefined,
    };
    const payload = touchSyncMetadata(basePayload, {
      isNew: !event,
      prev: event || undefined,
      isTask: false,
    });
    animateClose(() => onSave(payload));
  };

  const inputClass =
    'w-full px-3.5 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700/90 bg-white dark:bg-slate-900/90 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 transition-colors focus:outline-none focus:border-emerald-600 focus:ring-2 focus:ring-emerald-600/15 disabled:opacity-60';

  return (
    <div
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) animateClose();
      }}
      className={`fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/55 backdrop-blur-[2px] ${
        closing ? 'cn-modal-backdrop-out' : 'cn-modal-backdrop-in'
      }`}
      role="dialog"
      aria-modal="true"
      aria-labelledby="event-modal-title"
    >
      <div
        className={`w-full max-w-[960px] bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[92vh] ${
          closing ? 'cn-modal-slide-out' : 'cn-modal-slide-in'
        }`}
      >
        {/* Pinned Header */}
        <div className="px-6 py-4 border-b border-slate-200/80 dark:border-slate-800 bg-slate-50/60 dark:bg-slate-900/40 flex items-center justify-between gap-4 shrink-0">
          <div className="flex items-center gap-3 min-w-0">
            <span
              className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0 border border-slate-200/80 dark:border-slate-700/80 bg-white dark:bg-slate-900"
              aria-hidden="true"
            >
              <CalendarIcon
                className="w-4 h-4"
                style={{ color: selectedSource?.color || '#1E8E5A' }}
              />
            </span>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h2
                  id="event-modal-title"
                  className="text-base font-semibold tracking-tight text-slate-900 dark:text-slate-100 whitespace-nowrap"
                >
                  {event ? 'Termin bearbeiten' : 'Neuer Termin'}
                </h2>
                {daySpanCount > 1 && (
                  <span className="text-xs font-mono tabular-nums text-emerald-700 dark:text-emerald-400 whitespace-nowrap">
                    · {daySpanCount} Tage
                  </span>
                )}
              </div>
              {selectedSource && (
                <p className="text-xs text-slate-500 dark:text-slate-400 truncate">
                  {selectedSource.name}
                  {isSourceLocked ? ' · Schreibgeschützt' : ''}
                </p>
              )}
            </div>
          </div>

          <button
            type="button"
            onClick={() => animateClose()}
            aria-label="Schließen"
            className="p-2 rounded-lg text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100 hover:bg-slate-200/60 dark:hover:bg-slate-800 transition-colors cursor-pointer shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Form wrapper with scrollable content and pinned footer */}
        <form onSubmit={handleSubmit} className="flex flex-col flex-1 min-h-0">
          <div className="pl-6 pr-7 py-5 space-y-5 overflow-y-auto overflow-x-hidden [scrollbar-gutter:stable] flex-1">
            {/* Alerts / Feedback */}
            {(isSourceLocked || conflicts.length > 0 || validationError || createdTaskId) && (
              <div className="space-y-2.5">
                {createdTaskId && (
                  <div className="px-3.5 py-2.5 rounded-xl border border-emerald-300 dark:border-emerald-800/80 bg-emerald-50/80 dark:bg-emerald-950/35 text-xs text-emerald-900 dark:text-emerald-200 flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2 min-w-0">
                      <Check className="w-4 h-4 shrink-0 text-emerald-700 dark:text-emerald-400" />
                      <span className="font-medium truncate">
                        Aufgabe aus diesem Termin wurde erstellt.
                      </span>
                    </div>
                    {onOpenTasks && (
                      <button
                        type="button"
                        onClick={() => animateClose(() => onOpenTasks())}
                        className="inline-flex items-center gap-1 font-semibold text-emerald-800 dark:text-emerald-300 hover:underline whitespace-nowrap shrink-0 cursor-pointer"
                      >
                        <span>Zu Aufgaben</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                )}

                {isSourceLocked && (
                  <div className="px-3.5 py-2.5 rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2.5">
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
                  <div className="px-3.5 py-2.5 rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50/70 dark:bg-amber-950/30 text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2.5">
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
                  <div className="px-3.5 py-2.5 rounded-xl border border-rose-300 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/40 text-xs text-rose-800 dark:text-rose-200">
                    {validationError}
                  </div>
                )}
              </div>
            )}

            {/* Full-Width Hero Title */}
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
                className="w-full px-4 py-2.5 text-base font-semibold tracking-tight rounded-xl border border-slate-200 dark:border-slate-700/90 bg-white dark:bg-slate-900/90 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 transition-colors focus:outline-none focus:border-emerald-600 focus:ring-2 focus:ring-emerald-600/15 disabled:opacity-60"
              />
            </div>

            {/* Strictly Uniform 50/50 2-Column Workspace */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 lg:gap-0">
              {/* LEFT COLUMN (50%): Time, Place, Description & Properties — every pair strictly 50/50 */}
              <div className="min-w-0 space-y-5 lg:pr-7">
                {/* Section: Zeitraum & Ort */}
                <div className="space-y-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-xs font-semibold text-slate-800 dark:text-slate-200">
                      Zeitraum &amp; Ort
                    </h3>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={allDay}
                      disabled={isSourceLocked}
                      onClick={() => setAllDay((v) => !v)}
                      className="inline-flex items-center gap-2 text-xs font-medium text-slate-600 dark:text-slate-300 cursor-pointer disabled:opacity-50 whitespace-nowrap"
                    >
                      <span>Ganztägig</span>
                      <span
                        className={`relative inline-flex h-5 w-9 items-center rounded-full transition-colors ${
                          allDay
                            ? 'bg-emerald-600 dark:bg-emerald-500'
                            : 'bg-slate-200 dark:bg-slate-700'
                        }`}
                      >
                        <span
                          className={`inline-block h-3.5 w-3.5 rounded-full bg-white shadow-sm transition-transform ${
                            allDay ? 'translate-x-4.5' : 'translate-x-1'
                          }`}
                        />
                      </span>
                    </button>
                  </div>

                  {/* Uniform 2-col Date / Time pairs */}
                  {allDay ? (
                    <div className="grid grid-cols-2 gap-3">
                      <div className="min-w-0">
                        <label
                          htmlFor="ev-start-date"
                          className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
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
                      <div className="min-w-0">
                        <label
                          htmlFor="ev-end-date"
                          className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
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
                    </div>
                  ) : (
                    <>
                      <div className="grid grid-cols-2 gap-3">
                        <div className="min-w-0">
                          <label
                            htmlFor="ev-start-date"
                            className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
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
                        <div className="min-w-0">
                          <label
                            htmlFor="ev-start-time"
                            className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
                          >
                            Startzeit
                          </label>
                          <input
                            id="ev-start-time"
                            type="time"
                            disabled={isSourceLocked}
                            value={startTime}
                            onChange={(e) => handleStartTimeChange(e.target.value)}
                            className={`${inputClass} font-mono tabular-nums`}
                          />
                        </div>
                      </div>

                      <div className="grid grid-cols-2 gap-3">
                        <div className="min-w-0">
                          <label
                            htmlFor="ev-end-date"
                            className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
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
                        <div className="min-w-0">
                          <label
                            htmlFor="ev-end-time"
                            className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
                          >
                            Endzeit
                          </label>
                          <input
                            id="ev-end-time"
                            type="time"
                            disabled={isSourceLocked}
                            value={endTime}
                            onChange={(e) => {
                              setEndTime(e.target.value);
                              setValidationError(null);
                            }}
                            className={`${inputClass} font-mono tabular-nums`}
                          />
                        </div>
                      </div>
                    </>
                  )}

                  {/* Uniform 2-col Calendar + Location */}
                  <div className="grid grid-cols-2 gap-3">
                    <div className="min-w-0">
                      <label
                        htmlFor="ev-cal"
                        className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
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
                        className={inputClass}
                      >
                        {sources.map((src) => (
                          <option key={src.id} value={src.id}>
                            {src.name}
                            {src.readOnly || src.syncStatus === 'offline_readonly'
                              ? ' (Nur-Lesen)'
                              : ''}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="min-w-0">
                      <label
                        htmlFor="ev-location"
                        className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
                      >
                        Ort oder Videolink
                      </label>
                      <input
                        id="ev-location"
                        type="text"
                        disabled={isSourceLocked}
                        value={location}
                        onChange={(e) => setLocation(e.target.value)}
                        placeholder="z. B. Raum B oder Jitsi"
                        className={inputClass}
                      />
                    </div>
                  </div>

                  {/* Uniform 2-col Recurrence + Series End */}
                  <div className="grid grid-cols-2 gap-3">
                    <div className={frequency === 'none' ? 'col-span-2 min-w-0' : 'min-w-0'}>
                      <label
                        htmlFor="ev-recurrence"
                        className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
                      >
                        Wiederholung
                      </label>
                      <select
                        id="ev-recurrence"
                        disabled={isSourceLocked}
                        value={frequency}
                        onChange={(e) => setFrequency(e.target.value as RecurrenceFrequency)}
                        className={inputClass}
                      >
                        <option value="none">Keine Wiederholung</option>
                        <option value="daily">Täglich</option>
                        <option value="weekdays">Werktags (Mo–Fr)</option>
                        <option value="weekly">Wöchentlich</option>
                        <option value="monthly">Monatlich</option>
                        <option value="yearly">Jährlich</option>
                      </select>
                    </div>

                    {frequency !== 'none' && (
                      <div className="min-w-0">
                        <label
                          htmlFor="ev-until"
                          className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
                        >
                          Serie endet am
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
                  </div>
                </div>

                {/* Section: Details & Notizen */}
                <div className="pt-5 border-t border-slate-200/80 dark:border-slate-800 space-y-3.5">
                  <h3 className="text-xs font-semibold text-slate-800 dark:text-slate-200">
                    Details &amp; Notizen
                  </h3>

                  <div>
                    <label
                      htmlFor="ev-desc"
                      className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
                    >
                      Beschreibung
                    </label>
                    <textarea
                      id="ev-desc"
                      rows={4}
                      disabled={isSourceLocked}
                      value={description}
                      onChange={(e) => setDescription(e.target.value)}
                      placeholder="Agenda, Vorbereitung oder Hinweise…"
                      className="w-full px-3.5 py-2.5 text-sm leading-relaxed rounded-lg border border-slate-200 dark:border-slate-700/90 bg-white dark:bg-slate-900/90 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 transition-colors focus:outline-none focus:border-emerald-600 focus:ring-2 focus:ring-emerald-600/15 disabled:opacity-60 resize-y min-h-[104px]"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div className="min-w-0">
                      <label
                        htmlFor="ev-class"
                        className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
                      >
                        Sichtbarkeit
                      </label>
                      <select
                        id="ev-class"
                        disabled={isSourceLocked}
                        value={classification}
                        onChange={(e) => setClassification(e.target.value)}
                        className={inputClass}
                      >
                        <option value="">Standard</option>
                        <option value="PUBLIC">Öffentlich</option>
                        <option value="PRIVATE">Privat</option>
                        <option value="CONFIDENTIAL">Vertraulich</option>
                        {classification &&
                          !['PUBLIC', 'PRIVATE', 'CONFIDENTIAL'].includes(classification) && (
                            <option value={classification}>{classification}</option>
                          )}
                      </select>
                    </div>

                    <div className="min-w-0">
                      <label
                        htmlFor="ev-transp"
                        className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
                      >
                        Verfügbarkeit
                      </label>
                      <select
                        id="ev-transp"
                        disabled={isSourceLocked}
                        value={transp}
                        onChange={(e) => setTransp(e.target.value as EventTransparency)}
                        className={inputClass}
                      >
                        <option value="OPAQUE">Beschäftigt</option>
                        <option value="TRANSPARENT">Frei</option>
                      </select>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div className="min-w-0">
                      <label
                        htmlFor="ev-categories"
                        className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
                      >
                        Kategorien / Tags
                      </label>
                      <input
                        id="ev-categories"
                        type="text"
                        disabled={isSourceLocked}
                        value={categoriesInput}
                        onChange={(e) => setCategoriesInput(e.target.value)}
                        placeholder="z. B. Arbeit, Projekt"
                        className={inputClass}
                      />
                    </div>

                    <div className="min-w-0">
                      <label
                        htmlFor="ev-resources"
                        className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
                      >
                        Ressourcen
                      </label>
                      <input
                        id="ev-resources"
                        type="text"
                        disabled={isSourceLocked}
                        value={resourcesInput}
                        onChange={(e) => setResourcesInput(e.target.value)}
                        placeholder="z. B. Raum B, Beamer"
                        className={inputClass}
                      />
                    </div>
                  </div>

                  <div>
                    <label
                      htmlFor="ev-url"
                      className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1"
                    >
                      URL
                    </label>
                    <div className="flex items-center gap-2">
                      <input
                        id="ev-url"
                        type="url"
                        disabled={isSourceLocked}
                        value={url}
                        onChange={(e) => setUrl(e.target.value)}
                        placeholder="https://…"
                        className={`${inputClass} flex-1 min-w-0`}
                      />
                      {isSafeHttpUrl(url) && (
                        <a
                          href={url.trim()}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:border-emerald-600 hover:text-emerald-700 dark:hover:text-emerald-400 transition-colors whitespace-nowrap shrink-0"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                          <span>Öffnen</span>
                        </a>
                      )}
                    </div>
                  </div>
                </div>
              </div>

              {/* RIGHT COLUMN (50%): Reminders, Invitations & Attachments */}
              <div className="min-w-0 space-y-5 lg:border-l lg:border-slate-200/80 dark:lg:border-slate-800 lg:pl-7">
                <AlarmListEditor
                  alarms={alarms}
                  onChange={setAlarms}
                  disabled={isSourceLocked}
                  defaultDate={startDate}
                  defaultTime={allDay ? '09:00' : startTime}
                  compact
                />

                <div className="pt-5 border-t border-slate-200/80 dark:border-slate-800">
                  <InvitationEditor
                    organizer={organizer}
                    attendees={attendees}
                    source={selectedSource}
                    disabled={isSourceLocked}
                    onChangeOrganizer={setOrganizer}
                    onChangeAttendees={setAttendees}
                  />
                </div>

                <div className="pt-5 border-t border-slate-200/80 dark:border-slate-800">
                  <AttachmentListEditor
                    attachments={attachments}
                    onChange={setAttachments}
                    disabled={isSourceLocked}
                    compact
                  />
                </div>
              </div>
            </div>
          </div>

          {/* Pinned Modern Footer */}
          <div className="px-6 py-3.5 border-t border-slate-200/80 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/50 flex flex-wrap items-center justify-between gap-3 shrink-0">
            <div className="flex flex-wrap items-center gap-1.5">
              {onCreateTaskFromEvent && (
                <button
                  type="button"
                  onClick={handleCreateTask}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium text-slate-700 dark:text-slate-200 hover:border-emerald-600 hover:text-emerald-700 dark:hover:text-emerald-400 transition-colors cursor-pointer whitespace-nowrap shrink-0"
                >
                  <ListTodo className="w-3.5 h-3.5" />
                  <span>{createdTaskId ? 'Weitere Aufgabe erstellen' : 'Als Aufgabe erstellen'}</span>
                </button>
              )}

              {event && !isSourceLocked && (
                <>
                  <button
                    type="button"
                    onClick={() => animateClose(() => onDuplicate(event))}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-200/60 dark:hover:bg-slate-800 transition-colors cursor-pointer whitespace-nowrap shrink-0"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    <span>Duplizieren</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => animateClose(() => onDelete(event.id))}
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium text-rose-700 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 transition-colors cursor-pointer whitespace-nowrap shrink-0"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>Löschen</span>
                  </button>
                </>
              )}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => animateClose()}
                className="px-4 py-2 rounded-lg text-sm font-medium text-slate-700 dark:text-slate-300 hover:bg-slate-200/60 dark:hover:bg-slate-800 transition-colors cursor-pointer whitespace-nowrap shrink-0"
              >
                Abbrechen
              </button>
              <button
                type="submit"
                disabled={isSourceLocked}
                className="px-4 py-2 rounded-lg text-sm font-medium text-white bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 transition-colors cursor-pointer disabled:opacity-40 whitespace-nowrap shrink-0"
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
