import React from 'react';
import { Bell, Mail, Plus, Volume2, X } from 'lucide-react';
import { AlarmAction, CalendarAlarm } from '../types/clockenstein';
import { toDateKey } from '../utils/dateUtils';
import { ModernDatePicker } from './ModernDatePicker';

interface AlarmListEditorProps {
  alarms: CalendarAlarm[];
  onChange: (nextAlarms: CalendarAlarm[]) => void;
  isTask?: boolean;
  disabled?: boolean;
  defaultDate?: string;
  defaultTime?: string;
  compact?: boolean;
}

function getTimingPresets(isTask: boolean): Array<{ key: string; label: string }> {
  const endLbl = isTask ? 'Fälligkeit' : 'Ende';
  return [
    { key: 'START:0', label: 'Zum Beginn' },
    { key: 'START:-5', label: '5 Min. vor Beginn' },
    { key: 'START:-10', label: '10 Min. vor Beginn' },
    { key: 'START:-15', label: '15 Min. vor Beginn' },
    { key: 'START:-30', label: '30 Min. vor Beginn' },
    { key: 'START:-60', label: '1 Std. vor Beginn' },
    { key: 'START:-1440', label: '1 Tag vor Beginn' },
    { key: 'END:-15', label: `15 Min. vor ${endLbl}` },
    { key: 'END:0', label: isTask ? `Zur ${endLbl}` : `Zum ${endLbl}` },
    { key: 'ABSOLUTE', label: 'Fester Zeitpunkt…' },
  ];
}

function formatCustomTimingLabel(rel: 'START' | 'END', offset: number, isTask: boolean): string {
  const anchor = rel === 'END' ? (isTask ? 'Fälligkeit' : 'Ende') : 'Beginn';
  if (offset === 0) return isTask && rel === 'END' ? `Zur ${anchor}` : `Zum ${anchor}`;
  const dir = offset < 0 ? 'vor' : 'nach';
  const mins = Math.abs(offset);
  let amt = `${mins} Min.`;
  if (mins % 1440 === 0) {
    const d = mins / 1440;
    amt = d === 1 ? '1 Tag' : `${d} Tagen`;
  } else if (mins % 60 === 0) {
    amt = `${mins / 60} Std.`;
  }
  return `${amt} ${dir} ${anchor}`;
}

const REPEAT_PRESETS: Array<{ key: string; label: string }> = [
  { key: 'none', label: 'Einmalig' },
  { key: '1:5', label: '2× alle 5 Min.' },
  { key: '2:10', label: '3× alle 10 Min.' },
  { key: '2:15', label: '3× alle 15 Min.' },
];

function extractAttendeeEmailsText(attendees?: string[]): string {
  if (!attendees || attendees.length === 0) return '';
  return attendees
    .map((att) => {
      const trimmed = att.trim();
      if (trimmed.toUpperCase().startsWith('ATTENDEE') && trimmed.includes(':')) {
        const val = trimmed.slice(trimmed.lastIndexOf(':') + 1).trim();
        return val.toLowerCase().startsWith('mailto:') ? val.slice(7) : val;
      }
      return trimmed.toLowerCase().startsWith('mailto:') ? trimmed.slice(7) : trimmed;
    })
    .filter(Boolean)
    .join(', ');
}

export const AlarmListEditor: React.FC<AlarmListEditorProps> = ({
  alarms,
  onChange,
  isTask = false,
  disabled = false,
  defaultDate,
  defaultTime = '09:00',
  compact = false,
}) => {
  const fallbackDate = defaultDate && /^\d{4}-\d{2}-\d{2}$/.test(defaultDate)
    ? defaultDate
    : toDateKey(new Date());
  const presets = getTimingPresets(isTask);
  const presetKeys = new Set(presets.map((p) => p.key));
  const repeatKeys = new Set(REPEAT_PRESETS.map((p) => p.key));

  const handleAdd = () => {
    const next: CalendarAlarm = {
      id: `al_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      action: 'DISPLAY',
      triggerType: 'relative',
      offsetMinutes: -15,
      related: isTask ? 'END' : 'START',
    };
    onChange([...alarms, next]);
  };

  const updateAlarm = (idx: number, patch: Partial<CalendarAlarm>) => {
    onChange(alarms.map((al, i) => (i === idx ? { ...al, ...patch } : al)));
  };

  const removeAlarm = (idx: number) => {
    onChange(alarms.filter((_, i) => i !== idx));
  };

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-slate-600 dark:text-slate-400">
          Erinnerungen
          {alarms.length > 0 && (
            <span className="ml-1.5 font-mono tabular-nums text-slate-400 dark:text-slate-500">
              · {alarms.length}
            </span>
          )}
        </span>
        {!disabled && (
          <button
            type="button"
            onClick={handleAdd}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium text-emerald-700 dark:text-emerald-400 hover:bg-emerald-50 dark:hover:bg-emerald-950/40 transition-colors cursor-pointer whitespace-nowrap shrink-0"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Hinzufügen</span>
          </button>
        )}
      </div>

      {alarms.length === 0 ? (
        <p className="text-xs text-slate-400 dark:text-slate-500">
          Keine Erinnerungen konfiguriert.
        </p>
      ) : (
        <div className="space-y-2">
          {alarms.map((al, idx) => {
            const rel: 'START' | 'END' = al.related === 'END' ? 'END' : 'START';
            const off = typeof al.offsetMinutes === 'number' ? Math.round(al.offsetMinutes) : -15;
            const timingVal = al.triggerType === 'absolute' ? 'ABSOLUTE' : `${rel}:${off}`;
            const repVal =
              typeof al.repeat === 'number' &&
              al.repeat >= 1 &&
              typeof al.repeatDurationMinutes === 'number' &&
              al.repeatDurationMinutes >= 1
                ? `${Math.round(al.repeat)}:${Math.round(al.repeatDurationMinutes)}`
                : 'none';

            const absSplit = (al.absoluteAt || `${fallbackDate}T${defaultTime}`).split('T');
            const absDate =
              absSplit[0] && /^\d{4}-\d{2}-\d{2}$/.test(absSplit[0]) ? absSplit[0] : fallbackDate;
            const absTime =
              absSplit[1] && /^\d{2}:\d{2}/.test(absSplit[1]) ? absSplit[1].slice(0, 5) : defaultTime;

            const ActionIcon =
              al.action === 'EMAIL' ? Mail : al.action === 'AUDIO' ? Volume2 : Bell;

            return (
              <div
                key={al.id || idx}
                className={`${
                  compact ? 'p-2' : 'p-2.5'
                } rounded-lg border border-slate-200 dark:border-slate-700/80 bg-slate-50/80 dark:bg-slate-900/60 space-y-2`}
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  <ActionIcon
                    className="w-3.5 h-3.5 text-slate-500 dark:text-slate-400 shrink-0"
                    aria-hidden="true"
                  />

                  <select
                    aria-label="Erinnerungstyp"
                    disabled={disabled}
                    value={al.action}
                    onChange={(e) => {
                      const nextAct = e.target.value as AlarmAction;
                      updateAlarm(idx, {
                        action: nextAct,
                        attendees: nextAct === 'EMAIL' ? al.attendees : undefined,
                      });
                    }}
                    className="px-2 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 disabled:opacity-60"
                  >
                    <option value="DISPLAY">Hinweis</option>
                    <option value="EMAIL">E-Mail</option>
                    {al.action === 'AUDIO' && <option value="AUDIO">Ton</option>}
                  </select>

                  <select
                    aria-label="Auslösezeitpunkt"
                    disabled={disabled}
                    value={timingVal}
                    onChange={(e) => {
                      const v = e.target.value;
                      if (v === 'ABSOLUTE') {
                        updateAlarm(idx, {
                          triggerType: 'absolute',
                          absoluteAt: `${absDate}T${absTime}`,
                          offsetMinutes: undefined,
                          related: undefined,
                        });
                      } else {
                        const [rPart, oPart] = v.split(':');
                        updateAlarm(idx, {
                          triggerType: 'relative',
                          related: rPart === 'END' ? 'END' : 'START',
                          offsetMinutes: Number.parseInt(oPart, 10) || 0,
                          absoluteAt: undefined,
                        });
                      }
                    }}
                    className="flex-1 min-w-[140px] px-2 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 disabled:opacity-60"
                  >
                    {presets.map((p) => (
                      <option key={p.key} value={p.key}>
                        {p.label}
                      </option>
                    ))}
                    {timingVal !== 'ABSOLUTE' && !presetKeys.has(timingVal) && (
                      <option value={timingVal}>
                        {formatCustomTimingLabel(rel, off, isTask)}
                      </option>
                    )}
                  </select>

                  <select
                    aria-label="Wiederholung der Erinnerung"
                    disabled={disabled}
                    value={repVal}
                    onChange={(e) => {
                      const v = e.target.value;
                      if (v === 'none') {
                        updateAlarm(idx, {
                          repeat: undefined,
                          repeatDurationMinutes: undefined,
                        });
                      } else {
                        const [rStr, dStr] = v.split(':');
                        updateAlarm(idx, {
                          repeat: Number.parseInt(rStr, 10),
                          repeatDurationMinutes: Number.parseInt(dStr, 10),
                        });
                      }
                    }}
                    className="px-2 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 disabled:opacity-60"
                  >
                    {REPEAT_PRESETS.map((rp) => (
                      <option key={rp.key} value={rp.key}>
                        {rp.label}
                      </option>
                    ))}
                    {repVal !== 'none' && !repeatKeys.has(repVal) && (
                      <option value={repVal}>
                        {(al.repeat || 1) + 1}× alle {al.repeatDurationMinutes || 5} Min.
                      </option>
                    )}
                  </select>

                  {!disabled && (
                    <button
                      type="button"
                      aria-label="Erinnerung entfernen"
                      onClick={() => removeAlarm(idx)}
                      className="p-1 rounded-md text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-slate-200/60 dark:hover:bg-slate-800 transition-colors cursor-pointer shrink-0"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>

                {al.triggerType === 'absolute' && (
                  <div className="flex flex-wrap sm:flex-nowrap items-center gap-2 pl-5">
                    <span className="text-[11px] text-slate-500 dark:text-slate-400 shrink-0">
                      Zeitpunkt:
                    </span>
                    <div className="flex-1 min-w-[140px]">
                      <ModernDatePicker
                        compact
                        disabled={disabled}
                        value={absDate}
                        onChange={(nextD) =>
                          updateAlarm(idx, {
                            absoluteAt: `${nextD || fallbackDate}T${absTime}`,
                          })
                        }
                        ariaLabel="Absolutes Erinnerungsdatum"
                      />
                    </div>
                    <input
                      type="time"
                      aria-label="Absolute Erinnerungszeit"
                      disabled={disabled}
                      value={absTime}
                      onChange={(e) =>
                        updateAlarm(idx, {
                          absoluteAt: `${absDate}T${e.target.value || defaultTime}`,
                        })
                      }
                      className="px-2 py-1.5 text-xs font-mono tabular-nums rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 disabled:opacity-60"
                    />
                  </div>
                )}

                {al.action === 'EMAIL' && (
                  <div className="flex items-center gap-2 pl-5">
                    <span className="text-[11px] text-slate-500 dark:text-slate-400 shrink-0">
                      Empfänger:
                    </span>
                    <input
                      type="text"
                      disabled={disabled}
                      value={extractAttendeeEmailsText(al.attendees)}
                      onChange={(e) => {
                        const raw = e.target.value;
                        const list = raw
                          .split(',')
                          .map((s) => s.trim())
                          .filter(Boolean)
                          .map((s) => (s.includes(':') ? s : `mailto:${s}`));
                        updateAlarm(idx, { attendees: list.length > 0 ? list : undefined });
                      }}
                      placeholder="name@beispiel.de (Nextcloud E-Mail-Erinnerung)"
                      className="flex-1 min-w-0 px-2.5 py-1 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600 disabled:opacity-60"
                    />
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
