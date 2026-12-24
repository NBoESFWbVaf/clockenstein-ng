import React, { useMemo, useState } from 'react';
import {
  Bell,
  CalendarPlus,
  Check,
  Clock,
  CornerDownRight,
  ExternalLink,
  Lock,
  Paperclip,
  Pencil,
  Plus,
  Repeat,
  Trash2,
  X,
} from 'lucide-react';
import {
  CalendarAlarm,
  CalendarAttachment,
  CalendarEvent,
  CalendarSource,
  RecurrenceFrequency,
  TaskItem,
  TaskPriority,
  TaskStatus,
} from '../types/clockenstein';
import {
  advanceRecurringTask,
  findNextFreeSlots,
  formatShortGermanDate,
  formatTaskRecurrenceLabel,
  formatTime,
  isCustomTaskRrule,
  parseLocalDateTime,
  toDateKey,
  toLocalDateTimeInput,
} from '../utils/dateUtils';
import {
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
import { ModernDatePicker } from './ModernDatePicker';

interface TasksWorkspaceProps {
  tasks: TaskItem[];
  events: CalendarEvent[];
  sources: CalendarSource[];
  workdayStartHour: number;
  workdayEndHour: number;
  onAddTask: (task: TaskItem) => void;
  onUpdateTask: (task: TaskItem) => void;
  onToggleTask: (taskId: string) => void;
  onDeleteTask: (taskId: string) => void;
  onScheduleTaskAsEvent: (task: TaskItem, event: CalendarEvent) => void;
}

const PRIORITY_LABELS: Record<TaskPriority, string> = {
  high: 'Hoch',
  medium: 'Mittel',
  low: 'Niedrig',
};

const PRIORITY_TEXT_CLASS: Record<TaskPriority, string> = {
  high: 'text-rose-700 dark:text-rose-400',
  medium: 'text-amber-700 dark:text-amber-400',
  low: 'text-slate-500 dark:text-slate-400',
};

export const TasksWorkspace: React.FC<TasksWorkspaceProps> = ({
  tasks,
  events,
  sources,
  workdayStartHour,
  workdayEndHour,
  onAddTask,
  onUpdateTask,
  onToggleTask,
  onDeleteTask,
  onScheduleTaskAsEvent,
}) => {
  const writableSources = sources.filter(
    (s) => !s.readOnly && s.syncStatus !== 'offline_readonly' && s.syncStatus !== 'error'
  );
  const [title, setTitle] = useState('');
  const [notes, setNotes] = useState('');
  const [priority, setPriority] = useState<TaskPriority>('medium');
  const [durationMinutes, setDurationMinutes] = useState(45);
  const [dueDate, setDueDate] = useState(toDateKey(new Date()));
  const [calendarId, setCalendarId] = useState(writableSources[0]?.id || sources[0]?.id || '');
  const [filter, setFilter] = useState<'all' | 'open' | 'done'>('open');
  const [feedback, setFeedback] = useState<string | null>(null);

  const [editingTaskId, setEditingTaskId] = useState<string | null>(null);
  const [closingEdit, setClosingEdit] = useState(false);
  const [editTitle, setEditTitle] = useState('');
  const [editNotes, setEditNotes] = useState('');
  const [editPriority, setEditPriority] = useState<TaskPriority>('medium');
  const [editDurationMinutes, setEditDurationMinutes] = useState(45);
  const [editStartDate, setEditStartDate] = useState('');
  const [editDueDate, setEditDueDate] = useState('');
  const [editCalendarId, setEditCalendarId] = useState('');
  const [editStatus, setEditStatus] = useState<TaskStatus>('NEEDS-ACTION');
  const [editParentUid, setEditParentUid] = useState('');
  const [editRecurrence, setEditRecurrence] = useState<RecurrenceFrequency | 'custom'>('none');
  const [editAlarms, setEditAlarms] = useState<CalendarAlarm[]>([]);
  const [editClassification, setEditClassification] = useState('');
  const [editCategoriesInput, setEditCategoriesInput] = useState('');
  const [editUrl, setEditUrl] = useState('');
  const [editResourcesInput, setEditResourcesInput] = useState('');
  const [editAttachments, setEditAttachments] = useState<CalendarAttachment[]>([]);

  const sourceMap = useMemo(() => new Map(sources.map((s) => [s.id, s])), [sources]);
  const visibleIds = useMemo(() => new Set(sources.map((s) => s.id)), [sources]);

  const getTaskUid = (t: TaskItem): string =>
    (t.remoteUid || `${t.id}@clockenstein-ng.local`).trim();

  const allTasksByUid = useMemo(() => {
    const map = new Map<string, TaskItem>();
    for (const t of tasks) map.set(getTaskUid(t), t);
    return map;
  }, [tasks]);

  const orderedTaskRows = useMemo(() => {
    const filtered = tasks
      .filter((t) => {
        if (filter === 'open') return !t.completed;
        if (filter === 'done') return t.completed;
        return true;
      })
      .sort((a, b) => {
        if (a.completed !== b.completed) return a.completed ? 1 : -1;
        const pOrder = { high: 0, medium: 1, low: 2 };
        return pOrder[a.priority] - pOrder[b.priority];
      });

    const filteredByUid = new Map<string, TaskItem>();
    for (const t of filtered) filteredByUid.set(getTaskUid(t), t);

    const childrenMap = new Map<string, TaskItem[]>();
    const roots: TaskItem[] = [];
    for (const t of filtered) {
      const pUid = (t.parentUid || '').trim();
      if (pUid && filteredByUid.has(pUid) && pUid !== getTaskUid(t)) {
        const list = childrenMap.get(pUid) || [];
        list.push(t);
        childrenMap.set(pUid, list);
      } else {
        roots.push(t);
      }
    }

    const rows: Array<{ task: TaskItem; depth: number }> = [];
    const visited = new Set<string>();
    const visit = (node: TaskItem, depth: number) => {
      if (visited.has(node.id)) return;
      visited.add(node.id);
      rows.push({ task: node, depth: Math.min(depth, 4) });
      for (const child of childrenMap.get(getTaskUid(node)) || []) {
        visit(child, depth + 1);
      }
    };
    for (const root of roots) visit(root, 0);
    for (const leftover of filtered) {
      if (!visited.has(leftover.id)) visit(leftover, 0);
    }
    return rows;
  }, [tasks, filter]);

  const openCount = tasks.filter((t) => !t.completed).length;
  const doneCount = tasks.filter((t) => t.completed).length;

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    const created = touchSyncMetadata<TaskItem>(
      {
        id: `task_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
        title: title.trim(),
        notes: notes.trim() || undefined,
        completed: false,
        status: 'NEEDS-ACTION',
        percentComplete: 0,
        priority,
        dueDate: dueDate || undefined,
        durationMinutes,
        calendarId: calendarId || writableSources[0]?.id || sources[0]?.id,
        createdAt: new Date().toISOString(),
      },
      { isNew: true, isTask: true }
    );
    onAddTask(created);
    setTitle('');
    setNotes('');
  };

  const startEdit = (task: TaskItem) => {
    const meta = getEffectiveMetadata(task, true);
    setClosingEdit(false);
    setEditingTaskId(task.id);
    setEditTitle(task.title);
    setEditNotes(task.notes || '');
    setEditPriority(task.priority);
    setEditDurationMinutes(task.durationMinutes);
    setEditStartDate(task.startDate || '');
    setEditDueDate(task.dueDate || '');
    setEditCalendarId(task.calendarId || writableSources[0]?.id || sources[0]?.id || '');
    setEditStatus(
      task.completed
        ? 'COMPLETED'
        : task.status === 'IN-PROCESS'
          ? 'IN-PROCESS'
          : 'NEEDS-ACTION'
    );
    setEditParentUid(task.parentUid || '');
    setEditRecurrence(
      isCustomTaskRrule(task.recurrence) ? 'custom' : task.recurrence?.frequency || 'none'
    );
    setEditAlarms(getEffectiveAlarms(task, true));
    setEditClassification(meta.classification);
    setEditCategoriesInput(meta.categories.join(', '));
    setEditUrl(meta.url);
    setEditResourcesInput(meta.resources.join(', '));
    setEditAttachments(getEffectiveAttachments(task));
  };

  const finishCloseEdit = (after?: () => void) => {
    if (closingEdit) return;
    setClosingEdit(true);
    const reduced =
      typeof window !== 'undefined' &&
      window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    window.setTimeout(() => {
      if (after) after();
      setEditingTaskId(null);
      setClosingEdit(false);
    }, reduced ? 0 : 500);
  };

  const cancelEdit = () => {
    finishCloseEdit();
  };

  const handleSaveEdit = (e: React.FormEvent, task: TaskItem) => {
    e.preventDefault();
    const trimmed = editTitle.trim();
    if (!trimmed) return;
    const isCompleted = editStatus === 'COMPLETED';
    const nowUtcStamp = new Date()
      .toISOString()
      .replace(/[-:]/g, '')
      .replace(/\.\d{3}Z$/, 'Z');
    const nextPercent = isCompleted
      ? 100
      : editStatus === 'IN-PROCESS'
        ? task.percentComplete && task.percentComplete >= 1 && task.percentComplete <= 99
          ? task.percentComplete
          : 50
        : 0;
    let nextRecurrence = task.recurrence;
    let nextExdates = task.exdates;
    let nextRdates = task.rdates;
    if (editRecurrence === 'none') {
      nextRecurrence = undefined;
      nextExdates = undefined;
      nextRdates = undefined;
    } else if (editRecurrence !== 'custom') {
      nextRecurrence = { frequency: editRecurrence };
    }
    const nextStart = editStartDate || undefined;
    const nextDue =
      editDueDate || (nextRecurrence && !nextStart ? toDateKey(new Date()) : undefined);
    const finalCats = parseTagListInput(editCategoriesInput);
    const finalRes = parseTagListInput(editResourcesInput);
    const finalCls = editClassification.trim().toUpperCase();
    const finalUrl = editUrl.trim();
    const preservedInvites = getEffectiveInvitations(task);
    const updatedTask = touchSyncMetadata<TaskItem>(
      {
        ...task,
        title: trimmed,
        notes: editNotes.trim() || undefined,
        priority: editPriority,
        durationMinutes: editDurationMinutes,
        startDate: nextStart,
        dueDate: nextDue,
        calendarId: editCalendarId || task.calendarId,
        completed: isCompleted,
        status: editStatus,
        percentComplete: nextPercent,
        completedAt: isCompleted ? task.completedAt || nowUtcStamp : undefined,
        parentUid: editParentUid.trim() || undefined,
        recurrence: nextRecurrence,
        exdates: nextExdates,
        rdates: nextRdates,
        alarms: editAlarms,
        categories: finalCats.length > 0 ? finalCats : undefined,
        classification: finalCls || undefined,
        url: finalUrl || undefined,
        resources: finalRes.length > 0 ? finalRes : undefined,
        organizer: preservedInvites.organizer,
        attendees:
          preservedInvites.attendees.length > 0 ? preservedInvites.attendees : undefined,
        attachments: editAttachments.length > 0 ? editAttachments : undefined,
        extraIcsSubcomponents: stripValarmSubcomponents(task.extraIcsSubcomponents),
      },
      { isNew: false, prev: task, isTask: true }
    );
    finishCloseEdit(() => onUpdateTask(updatedTask));
  };

  const handleTimebox = (task: TaskItem) => {
    const slots = findNextFreeSlots(
      events,
      visibleIds,
      task.durationMinutes,
      workdayStartHour,
      workdayEndHour,
      new Date(),
      1
    );
    const chosen = slots[0] || {
      start: new Date(Date.now() + 30 * 60000),
      end: new Date(Date.now() + (30 + task.durationMinutes) * 60000),
    };
    const targetCal =
      writableSources.find((s) => s.id === task.calendarId)?.id ||
      writableSources[0]?.id ||
      sources[0]?.id;

    const newEvent: CalendarEvent = touchSyncMetadata<CalendarEvent>(
      {
        id: `ev_tb_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        calendarId: targetCal,
        title: `Zeitblock: ${task.title}`,
        description: task.notes,
        start: toLocalDateTimeInput(chosen.start),
        end: toLocalDateTimeInput(chosen.end),
        allDay: false,
        reminderMinutes: 10,
        linkedTaskId: task.id,
      },
      { isNew: true, isTask: false }
    );

    onScheduleTaskAsEvent(task, newEvent);
    setFeedback(
      `„${task.title}“ wurde für ${formatShortGermanDate(chosen.start)}, ${formatTime(chosen.start)}–${formatTime(chosen.end)} eingeplant.`
    );
    window.setTimeout(() => setFeedback(null), 5000);
  };

  return (
    <div className="h-full overflow-y-auto bg-white dark:bg-[#0F151D] p-6">
      <div className="max-w-4xl mx-auto space-y-6">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-4 border-b border-slate-200 dark:border-slate-800">
          <div>
            <h2 className="text-xl font-semibold text-slate-900 dark:text-slate-100">
              Aufgaben & Zeitblockung
            </h2>
            <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
              Planen Sie offene Aufgaben per Klick direkt in den nächsten freien Kalenderslot.
            </p>
          </div>

          <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-100 dark:bg-slate-800/80 shrink-0 self-start">
            {(
              [
                ['open', `Offen (${openCount})`],
                ['done', `Erledigt (${doneCount})`],
                ['all', `Alle (${tasks.length})`],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setFilter(key)}
                className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap cursor-pointer ${
                  filter === key
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {feedback && (
          <div className="p-3.5 rounded-lg border border-emerald-300 dark:border-emerald-800 bg-emerald-50 dark:bg-emerald-950/40 text-sm text-emerald-900 dark:text-emerald-200">
            {feedback}
          </div>
        )}

        {/* Create Task Form */}
        <form
          onSubmit={handleCreate}
          className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-[#111821] space-y-3"
        >
          <div className="flex flex-col sm:flex-row gap-3">
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Neue Aufgabe hinzufügen…"
              className="flex-1 px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600"
            />
            <button
              type="submit"
              disabled={!title.trim()}
              className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg text-sm font-medium bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white transition-colors disabled:opacity-40 cursor-pointer whitespace-nowrap"
            >
              <Plus className="w-4 h-4" />
              <span>Aufgabe erstellen</span>
            </button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <select
              aria-label="Priorität"
              value={priority}
              onChange={(e) => setPriority(e.target.value as TaskPriority)}
              className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
            >
              <option value="high">Priorität: Hoch</option>
              <option value="medium">Priorität: Mittel</option>
              <option value="low">Priorität: Niedrig</option>
            </select>

            <select
              aria-label="Geschätzte Dauer"
              value={durationMinutes}
              onChange={(e) => setDurationMinutes(Number(e.target.value))}
              className="px-2.5 py-1.5 text-xs font-mono tabular-nums rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
            >
              <option value={15}>15 Min. Zeitblock</option>
              <option value={30}>30 Min. Zeitblock</option>
              <option value={45}>45 Min. Zeitblock</option>
              <option value={60}>60 Min. Zeitblock</option>
              <option value={90}>90 Min. Zeitblock</option>
              <option value={120}>120 Min. Zeitblock</option>
            </select>

            <ModernDatePicker
              compact
              allowClear
              value={dueDate}
              onChange={setDueDate}
              placeholder="Fällig am…"
              ariaLabel="Fälligkeitsdatum"
            />

            <select
              aria-label="Kalender"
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
          </div>

          <input
            type="text"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Optionale Notiz zur Aufgabe…"
            className="w-full px-3 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600"
          />
        </form>

        {/* Task List */}
        {orderedTaskRows.length === 0 ? (
          <div className="py-12 text-center border border-dashed border-slate-200 dark:border-slate-800 rounded-xl">
            <p className="text-sm font-medium text-slate-700 dark:text-slate-300">
              Keine Aufgaben in dieser Ansicht
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              Legen Sie oben eine neue Aufgabe an oder wechseln Sie den Filter.
            </p>
          </div>
        ) : (
          <div className="divide-y divide-slate-200 dark:divide-slate-800 border-t border-b border-slate-200 dark:border-slate-800">
            {orderedTaskRows.map(({ task, depth }) => {
              const src = sourceMap.get(task.calendarId);
              const isEditing = editingTaskId === task.id;

              if (isEditing) {
                const currentCalOption =
                  editCalendarId && !writableSources.some((s) => s.id === editCalendarId)
                    ? sourceMap.get(editCalendarId)
                    : undefined;

                // Cycle-safe parent candidates within the selected calendar
                const selfUid = getTaskUid(task);
                const forbidden = new Set<string>([selfUid]);
                let grew = true;
                while (grew) {
                  grew = false;
                  for (const cand of tasks) {
                    const cUid = getTaskUid(cand);
                    const cParent = (cand.parentUid || '').trim();
                    if (cParent && forbidden.has(cParent) && !forbidden.has(cUid)) {
                      forbidden.add(cUid);
                      grew = true;
                    }
                  }
                }
                const parentOptions = tasks.filter(
                  (cand) =>
                    cand.id !== task.id &&
                    cand.calendarId === (editCalendarId || task.calendarId) &&
                    !forbidden.has(getTaskUid(cand))
                );
                const hasCustomParent =
                  Boolean(editParentUid) &&
                  !parentOptions.some((cand) => getTaskUid(cand) === editParentUid);

                return (
                  <form
                    key={task.id}
                    onSubmit={(e) => handleSaveEdit(e, task)}
                    onKeyDown={(e) => {
                      if (e.key === 'Escape') {
                        e.preventDefault();
                        cancelEdit();
                      }
                    }}
                    className={`${
                      closingEdit ? 'cn-inline-slide-out' : 'cn-inline-slide'
                    } my-2.5 p-3.5 rounded-xl border border-emerald-600/50 dark:border-emerald-500/50 bg-slate-50/90 dark:bg-[#111821] space-y-2.5`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-medium text-emerald-700 dark:text-emerald-400">
                        Aufgabe bearbeiten
                      </span>
                      <button
                        type="button"
                        aria-label="Bearbeitung abbrechen"
                        onClick={cancelEdit}
                        className="p-1 rounded-md text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-200/70 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>

                    <input
                      type="text"
                      autoFocus
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      placeholder="Aufgabentitel…"
                      className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600"
                    />

                    <div className="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
                      <select
                        aria-label="Status bearbeiten"
                        value={editStatus}
                        onChange={(e) => setEditStatus(e.target.value as TaskStatus)}
                        className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
                      >
                        <option value="NEEDS-ACTION">Status: Offen</option>
                        <option value="IN-PROCESS">Status: In Bearbeitung</option>
                        <option value="COMPLETED">Status: Erledigt</option>
                      </select>

                      <select
                        aria-label="Priorität bearbeiten"
                        value={editPriority}
                        onChange={(e) => setEditPriority(e.target.value as TaskPriority)}
                        className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
                      >
                        <option value="high">Priorität: Hoch</option>
                        <option value="medium">Priorität: Mittel</option>
                        <option value="low">Priorität: Niedrig</option>
                      </select>

                      <select
                        aria-label="Geschätzte Dauer bearbeiten"
                        value={editDurationMinutes}
                        onChange={(e) => setEditDurationMinutes(Number(e.target.value))}
                        className="px-2.5 py-1.5 text-xs font-mono tabular-nums rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
                      >
                        <option value={15}>15 Min. Zeitblock</option>
                        <option value={30}>30 Min. Zeitblock</option>
                        <option value={45}>45 Min. Zeitblock</option>
                        <option value={60}>60 Min. Zeitblock</option>
                        <option value={90}>90 Min. Zeitblock</option>
                        <option value={120}>120 Min. Zeitblock</option>
                      </select>

                      <select
                        aria-label="Wiederholung bearbeiten"
                        value={editRecurrence}
                        onChange={(e) =>
                          setEditRecurrence(e.target.value as RecurrenceFrequency | 'custom')
                        }
                        className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
                      >
                        <option value="none">Wiederholung: Keine</option>
                        <option value="daily">Täglich</option>
                        <option value="weekdays">Werktags (Mo–Fr)</option>
                        <option value="weekly">Wöchentlich</option>
                        <option value="monthly">Monatlich</option>
                        <option value="yearly">Jährlich</option>
                        {isCustomTaskRrule(task.recurrence) && (
                          <option value="custom">
                            Benutzerdefiniert ({formatTaskRecurrenceLabel(task) || 'RRULE'})
                          </option>
                        )}
                      </select>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
                      <ModernDatePicker
                        compact
                        allowClear
                        value={editStartDate}
                        onChange={setEditStartDate}
                        placeholder="Startdatum…"
                        ariaLabel="Startdatum bearbeiten"
                      />

                      <ModernDatePicker
                        compact
                        allowClear
                        value={editDueDate}
                        onChange={setEditDueDate}
                        placeholder="Fällig am…"
                        ariaLabel="Fälligkeitsdatum bearbeiten"
                      />

                      <select
                        aria-label="Übergeordnete Aufgabe bearbeiten"
                        value={editParentUid}
                        onChange={(e) => setEditParentUid(e.target.value)}
                        className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
                      >
                        <option value="">Keine (Hauptaufgabe)</option>
                        {parentOptions.map((cand) => (
                          <option key={cand.id} value={getTaskUid(cand)}>
                            Unteraufgabe von: {cand.title}
                          </option>
                        ))}
                        {hasCustomParent && (
                          <option value={editParentUid}>
                            Verknüpfte Aufgabe ({editParentUid.slice(0, 16)}…)
                          </option>
                        )}
                      </select>

                      <select
                        aria-label="Kalender bearbeiten"
                        value={editCalendarId}
                        onChange={(e) => {
                          setEditCalendarId(e.target.value);
                          setEditParentUid('');
                        }}
                        className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
                      >
                        {currentCalOption && (
                          <option value={currentCalOption.id}>{currentCalOption.name}</option>
                        )}
                        {writableSources.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name}
                          </option>
                        ))}
                      </select>
                    </div>

                    <AlarmListEditor
                      compact
                      isTask
                      alarms={editAlarms}
                      onChange={setEditAlarms}
                      defaultDate={editDueDate || editStartDate}
                    />

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                      <select
                        aria-label="Sichtbarkeit bearbeiten"
                        value={editClassification}
                        onChange={(e) => setEditClassification(e.target.value)}
                        className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
                      >
                        <option value="">Sichtbarkeit: Standard</option>
                        <option value="PUBLIC">Öffentlich</option>
                        <option value="PRIVATE">Privat</option>
                        <option value="CONFIDENTIAL">Vertraulich</option>
                        {editClassification &&
                          !['PUBLIC', 'PRIVATE', 'CONFIDENTIAL'].includes(editClassification) && (
                            <option value={editClassification}>{editClassification}</option>
                          )}
                      </select>

                      <input
                        type="text"
                        aria-label="Kategorien bearbeiten"
                        value={editCategoriesInput}
                        onChange={(e) => setEditCategoriesInput(e.target.value)}
                        placeholder="Kategorien (z. B. Arbeit, Privat)"
                        className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600"
                      />

                      <input
                        type="text"
                        aria-label="Ressourcen bearbeiten"
                        value={editResourcesInput}
                        onChange={(e) => setEditResourcesInput(e.target.value)}
                        placeholder="Ressourcen (z. B. Labor, Laptop)"
                        className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600"
                      />
                    </div>

                    <div className="flex items-center gap-2">
                      <input
                        type="url"
                        aria-label="URL bearbeiten"
                        value={editUrl}
                        onChange={(e) => setEditUrl(e.target.value)}
                        placeholder="Optionale URL (https://…)"
                        className="flex-1 px-3 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600"
                      />
                      {isSafeHttpUrl(editUrl) && (
                        <a
                          href={editUrl.trim()}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:border-emerald-600 hover:text-emerald-700 dark:hover:text-emerald-400 transition-colors whitespace-nowrap"
                        >
                          <ExternalLink className="w-3 h-3" />
                          <span>Öffnen</span>
                        </a>
                      )}
                    </div>

                    <AttachmentListEditor
                      compact
                      attachments={editAttachments}
                      onChange={setEditAttachments}
                    />

                    <input
                      type="text"
                      value={editNotes}
                      onChange={(e) => setEditNotes(e.target.value)}
                      placeholder="Optionale Notiz zur Aufgabe…"
                      className="w-full px-3 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600"
                    />

                    <div className="flex items-center justify-end gap-2 pt-1">
                      <button
                        type="button"
                        onClick={cancelEdit}
                        className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                      >
                        Abbrechen
                      </button>
                      <button
                        type="submit"
                        disabled={!editTitle.trim()}
                        className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-medium bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white transition-colors disabled:opacity-40 cursor-pointer"
                      >
                        <Check className="w-3.5 h-3.5" />
                        <span>Speichern</span>
                      </button>
                    </div>
                  </form>
                );
              }

              const parentTask =
                depth === 0 && task.parentUid ? allTasksByUid.get(task.parentUid.trim()) : undefined;
              const indentClass =
                depth === 1
                  ? 'pl-6 border-l-2 border-slate-200 dark:border-slate-700 ml-3'
                  : depth === 2
                    ? 'pl-10 border-l-2 border-slate-200 dark:border-slate-700 ml-6'
                    : depth >= 3
                      ? 'pl-12 border-l-2 border-slate-200 dark:border-slate-700 ml-9'
                      : '';

              return (
                <div
                  key={task.id}
                  className={`py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${indentClass}`}
                >
                  <div className="flex items-start gap-3 min-w-0">
                    <button
                      type="button"
                      aria-label={task.completed ? 'Als offen markieren' : 'Als erledigt markieren'}
                      onClick={() => {
                        if (!task.completed) {
                          const preview = advanceRecurringTask(task);
                          if (preview.advanced && preview.nextDate) {
                            setFeedback(
                              `„${task.title}“ erledigt — nächste Wiederholung am ${formatShortGermanDate(
                                parseLocalDateTime(preview.nextDate)
                              )}.`
                            );
                            window.setTimeout(() => setFeedback(null), 5000);
                          }
                        }
                        onToggleTask(task.id);
                      }}
                      className={`mt-0.5 w-5 h-5 rounded border flex items-center justify-center shrink-0 transition-colors cursor-pointer ${
                        task.completed
                          ? 'bg-emerald-700 border-emerald-700 dark:bg-emerald-600 dark:border-emerald-600 text-white'
                          : 'border-slate-300 dark:border-slate-600 hover:border-emerald-600'
                      }`}
                    >
                      {task.completed && <Check className="w-3.5 h-3.5" />}
                    </button>

                    <div className="min-w-0">
                      <div
                        className={`text-sm font-medium flex items-center gap-1.5 ${
                          task.completed
                            ? 'line-through text-slate-400 dark:text-slate-500'
                            : 'text-slate-900 dark:text-slate-100'
                        }`}
                      >
                        {depth > 0 && (
                          <CornerDownRight
                            className="w-3.5 h-3.5 text-slate-400 dark:text-slate-500 shrink-0"
                            aria-hidden="true"
                          />
                        )}
                        <span className="truncate">{task.title}</span>
                      </div>
                      {task.notes && (
                        <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                          {task.notes}
                        </p>
                      )}
                      <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-slate-500 dark:text-slate-400">
                        <span className={`font-medium ${PRIORITY_TEXT_CLASS[task.priority]}`}>
                          {PRIORITY_LABELS[task.priority]}
                        </span>
                        {!task.completed && task.status === 'IN-PROCESS' && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="font-medium text-sky-700 dark:text-sky-400">
                              In Bearbeitung
                            </span>
                          </>
                        )}
                        <span aria-hidden="true">·</span>
                        <span className="inline-flex items-center gap-1 font-mono tabular-nums">
                          <Clock className="w-3 h-3" />
                          {task.durationMinutes} Min.
                        </span>
                        {task.startDate && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="font-mono tabular-nums">Start {task.startDate}</span>
                          </>
                        )}
                        {task.dueDate && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="font-mono tabular-nums">Fällig {task.dueDate}</span>
                          </>
                        )}
                        {(() => {
                          const recLbl = formatTaskRecurrenceLabel(task);
                          if (!recLbl) return null;
                          return (
                            <>
                              <span aria-hidden="true">·</span>
                              <span className="inline-flex items-center gap-1 text-teal-700 dark:text-teal-400 font-medium">
                                <Repeat className="w-3 h-3" />
                                {recLbl}
                              </span>
                            </>
                          );
                        })()}
                        {(() => {
                          const alarmCount = getEffectiveAlarms(task, true).length;
                          if (alarmCount === 0) return null;
                          return (
                            <>
                              <span aria-hidden="true">·</span>
                              <span className="inline-flex items-center gap-1 text-amber-700 dark:text-amber-400 font-medium">
                                <Bell className="w-3 h-3" />
                                {alarmCount === 1 ? '1 Erinnerung' : `${alarmCount} Erinnerungen`}
                              </span>
                            </>
                          );
                        })()}
                        {(() => {
                          const meta = getEffectiveMetadata(task, true);
                          const cls = meta.classification;
                          const cats = meta.categories;
                          const res = meta.resources;
                          return (
                            <>
                              {cls && cls !== 'PUBLIC' && (
                                <>
                                  <span aria-hidden="true">·</span>
                                  <span
                                    className={`inline-flex items-center gap-1 font-medium ${
                                      cls === 'CONFIDENTIAL'
                                        ? 'text-rose-700 dark:text-rose-400'
                                        : 'text-slate-600 dark:text-slate-300'
                                    }`}
                                  >
                                    <Lock className="w-3 h-3" />
                                    {cls === 'PRIVATE'
                                      ? 'Privat'
                                      : cls === 'CONFIDENTIAL'
                                        ? 'Vertraulich'
                                        : cls}
                                  </span>
                                </>
                              )}
                              {cats.length > 0 && (
                                <>
                                  <span aria-hidden="true">·</span>
                                  <span className="text-emerald-700 dark:text-emerald-400 font-medium">
                                    {cats
                                      .slice(0, 3)
                                      .map((c) => `#${c}`)
                                      .join(' ')}
                                    {cats.length > 3 ? ` +${cats.length - 3}` : ''}
                                  </span>
                                </>
                              )}
                              {res.length > 0 && (
                                <>
                                  <span aria-hidden="true">·</span>
                                  <span>{res.slice(0, 2).join(', ')}</span>
                                </>
                              )}
                              {(() => {
                                const attCount = getEffectiveAttachments(task).length;
                                if (attCount === 0) return null;
                                return (
                                  <>
                                    <span aria-hidden="true">·</span>
                                    <span className="inline-flex items-center gap-1 text-slate-600 dark:text-slate-300 font-medium">
                                      <Paperclip className="w-3 h-3" />
                                      {attCount === 1 ? '1 Anhang' : `${attCount} Anhänge`}
                                    </span>
                                  </>
                                );
                              })()}
                            </>
                          );
                        })()}
                        {parentTask && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span>Unteraufgabe von „{parentTask.title}“</span>
                          </>
                        )}
                        {src && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="inline-flex items-center gap-1.5">
                              <span
                                className="w-2 h-2 rounded-full"
                                style={{ backgroundColor: src.color }}
                              />
                              {src.name}
                            </span>
                          </>
                        )}
                        {task.scheduledEventId && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="text-emerald-700 dark:text-emerald-400 font-medium">
                              Im Kalender eingeplant
                            </span>
                          </>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0 pl-8 sm:pl-0">
                    {(() => {
                      const taskUrl = getEffectiveMetadata(task, true).url;
                      if (!isSafeHttpUrl(taskUrl)) return null;
                      return (
                        <a
                          href={taskUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          title={taskUrl}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:border-emerald-600 hover:text-emerald-700 dark:hover:text-emerald-400 transition-colors whitespace-nowrap"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                          <span>Link</span>
                        </a>
                      );
                    })()}
                    {!task.completed && (
                      <button
                        type="button"
                        onClick={() => handleTimebox(task)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:border-emerald-600 hover:text-emerald-700 dark:hover:text-emerald-400 transition-colors cursor-pointer whitespace-nowrap"
                      >
                        <CalendarPlus className="w-3.5 h-3.5" />
                        <span>Zeitblock planen</span>
                      </button>
                    )}
                    <button
                      type="button"
                      aria-label="Aufgabe bearbeiten"
                      title="Aufgabe bearbeiten"
                      onClick={() => startEdit(task)}
                      className="p-1.5 rounded-md text-slate-400 hover:text-emerald-700 dark:hover:text-emerald-400 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                    >
                      <Pencil className="w-4 h-4" />
                    </button>
                    <button
                      type="button"
                      aria-label="Aufgabe löschen"
                      title="Aufgabe löschen"
                      onClick={() => {
                        if (editingTaskId === task.id) setEditingTaskId(null);
                        onDeleteTask(task.id);
                      }}
                      className="p-1.5 rounded-md text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
