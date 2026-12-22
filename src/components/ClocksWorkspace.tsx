import React, { useState } from 'react';
import {
  AlarmClock,
  Pause,
  Play,
  Plus,
  RotateCcw,
  Trash2,
  Volume2,
} from 'lucide-react';
import { AlarmItem, AlarmSoundType } from '../types/clockenstein';
import { GERMAN_WEEKDAYS_SHORT, pad2 } from '../utils/dateUtils';
import { playNotificationSound } from '../utils/soundUtils';

interface ClocksWorkspaceProps {
  alarms: AlarmItem[];
  onAddAlarm: (alarm: AlarmItem) => void;
  onToggleAlarm: (alarmId: string) => void;
  onDeleteAlarm: (alarmId: string) => void;
  onTestAlarm: (alarm: AlarmItem) => void;
  // Focus / Pomodoro timer state lifted to App so it keeps ticking when switching tabs
  timerSecondsLeft: number;
  timerTotalSeconds: number;
  timerRunning: boolean;
  timerLabel: string;
  onStartPauseTimer: () => void;
  onResetTimer: () => void;
  onSelectTimerPreset: (minutes: number, label: string) => void;
}

const SOUND_LABELS: Record<AlarmSoundType, string> = {
  chime: 'Sanfter Dreiklang',
  bell: 'Helle Glocke',
  pulse: 'Digital-Puls',
};

const TIMER_PRESETS = [
  { label: 'Fokus (25 Min.)', minutes: 25 },
  { label: 'Kurzpause (5 Min.)', minutes: 5 },
  { label: 'Lange Pause (15 Min.)', minutes: 15 },
  { label: 'Deep Work (50 Min.)', minutes: 50 },
];

export const ClocksWorkspace: React.FC<ClocksWorkspaceProps> = ({
  alarms,
  onAddAlarm,
  onToggleAlarm,
  onDeleteAlarm,
  onTestAlarm,
  timerSecondsLeft,
  timerTotalSeconds,
  timerRunning,
  timerLabel,
  onStartPauseTimer,
  onResetTimer,
  onSelectTimerPreset,
}) => {
  const [label, setLabel] = useState('');
  const [time, setTime] = useState('07:30');
  const [days, setDays] = useState<number[]>([1, 2, 3, 4, 5]);
  const [snoozeMinutes, setSnoozeMinutes] = useState(10);
  const [sound, setSound] = useState<AlarmSoundType>('chime');
  const [customMinutes, setCustomMinutes] = useState(10);

  const toggleDay = (d: number) => {
    setDays((prev) =>
      prev.includes(d) ? prev.filter((x) => x !== d) : [...prev, d].sort((a, b) => a - b)
    );
  };

  const handleAddAlarm = (e: React.FormEvent) => {
    e.preventDefault();
    onAddAlarm({
      id: `alarm_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      label: label.trim() || 'Wecker',
      time,
      days: days.length > 0 ? days : [1, 2, 3, 4, 5, 6, 7],
      enabled: true,
      snoozeMinutes,
      sound,
    });
    setLabel('');
  };

  const minutesDisplay = pad2(Math.floor(timerSecondsLeft / 60));
  const secondsDisplay = pad2(timerSecondsLeft % 60);
  const progressPct =
    timerTotalSeconds > 0
      ? Math.min(100, Math.max(0, ((timerTotalSeconds - timerSecondsLeft) / timerTotalSeconds) * 100))
      : 0;

  return (
    <div className="h-full overflow-y-auto bg-white dark:bg-[#0F151D] p-6">
      <div className="max-w-5xl mx-auto space-y-8">
        {/* Header */}
        <div className="pb-4 border-b border-slate-200 dark:border-slate-800">
          <h2 className="text-xl font-semibold text-slate-900 dark:text-slate-100">
            Wecker & Fokus-Timer
          </h2>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Wiederkehrende Desktop-Wecker (inspiriert von Clockenstein Clocks) kombiniert mit einem Hintergrund-Fokustimer.
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
          {/* Left: Recurring Alarms (7 cols) */}
          <section className="lg:col-span-7 space-y-5">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Wiederkehrende Wecker
              </h3>
              <span className="text-xs font-mono tabular-nums text-slate-500 dark:text-slate-400">
                {alarms.filter((a) => a.enabled).length} von {alarms.length} aktiv
              </span>
            </div>

            {/* New Alarm Form */}
            <form
              onSubmit={handleAddAlarm}
              className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-[#111821] space-y-3.5"
            >
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label htmlFor="alarm-time" className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
                    Uhrzeit
                  </label>
                  <input
                    id="alarm-time"
                    type="time"
                    required
                    value={time}
                    onChange={(e) => setTime(e.target.value)}
                    className="w-full px-3 py-2 text-sm font-mono tabular-nums rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                  />
                </div>
                <div className="sm:col-span-2">
                  <label htmlFor="alarm-label" className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
                    Beschriftung
                  </label>
                  <input
                    id="alarm-label"
                    type="text"
                    value={label}
                    onChange={(e) => setLabel(e.target.value)}
                    placeholder="z. B. Morgenroutine oder Medikamente"
                    className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 placeholder:text-slate-400"
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-1" role="group" aria-label="Wochentage">
                  {GERMAN_WEEKDAYS_SHORT.map((wd, idx) => {
                    const dayNum = idx + 1;
                    const active = days.includes(dayNum);
                    return (
                      <button
                        key={wd}
                        type="button"
                        onClick={() => toggleDay(dayNum)}
                        className={`w-8 h-8 rounded-md text-xs font-medium transition-colors cursor-pointer ${
                          active
                            ? 'bg-emerald-700 dark:bg-emerald-600 text-white'
                            : 'bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-400 hover:border-emerald-600'
                        }`}
                      >
                        {wd}
                      </button>
                    );
                  })}
                </div>

                <div className="flex items-center gap-2">
                  <select
                    aria-label="Signalton"
                    value={sound}
                    onChange={(e) => setSound(e.target.value as AlarmSoundType)}
                    className="px-2.5 py-1.5 text-xs rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
                  >
                    <option value="chime">{SOUND_LABELS.chime}</option>
                    <option value="bell">{SOUND_LABELS.bell}</option>
                    <option value="pulse">{SOUND_LABELS.pulse}</option>
                  </select>

                  <select
                    aria-label="Schlummerdauer"
                    value={snoozeMinutes}
                    onChange={(e) => setSnoozeMinutes(Number(e.target.value))}
                    className="px-2.5 py-1.5 text-xs font-mono tabular-nums rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
                  >
                    <option value={5}>Schlummern 5m</option>
                    <option value={10}>Schlummern 10m</option>
                    <option value={15}>Schlummern 15m</option>
                  </select>
                </div>
              </div>

              <div className="flex items-center justify-between pt-1">
                <button
                  type="button"
                  onClick={() => playNotificationSound(sound)}
                  className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 dark:text-slate-300 hover:text-emerald-700 dark:hover:text-emerald-400 cursor-pointer"
                >
                  <Volume2 className="w-3.5 h-3.5" />
                  <span>Ton vorhören</span>
                </button>
                <button
                  type="submit"
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-medium bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white transition-colors cursor-pointer whitespace-nowrap"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Wecker hinzufügen</span>
                </button>
              </div>
            </form>

            {/* Alarms list */}
            <div className="divide-y divide-slate-200 dark:divide-slate-800 border-t border-b border-slate-200 dark:border-slate-800">
              {alarms.map((alarm) => {
                const dayNames =
                  alarm.days.length === 7
                    ? 'Täglich'
                    : alarm.days.join(',') === '1,2,3,4,5'
                    ? 'Mo–Fr'
                    : alarm.days.join(',') === '6,7'
                    ? 'Wochenende'
                    : alarm.days.map((d) => GERMAN_WEEKDAYS_SHORT[d - 1]).join(', ');

                return (
                  <div
                    key={alarm.id}
                    className="py-4 flex items-center justify-between gap-4"
                  >
                    <div className="flex items-baseline gap-4 min-w-0">
                      <span
                        className={`text-2xl font-mono tabular-nums font-semibold ${
                          alarm.enabled
                            ? 'text-slate-900 dark:text-slate-100'
                            : 'text-slate-400 dark:text-slate-600'
                        }`}
                      >
                        {alarm.time}
                      </span>
                      <div className="min-w-0">
                        <div
                          className={`text-sm font-medium truncate ${
                            alarm.enabled
                              ? 'text-slate-900 dark:text-slate-100'
                              : 'text-slate-500 dark:text-slate-500'
                          }`}
                        >
                          {alarm.label}
                        </div>
                        <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                          {dayNames} · {SOUND_LABELS[alarm.sound]} · Schlummern {alarm.snoozeMinutes} Min.
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-2.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => onTestAlarm(alarm)}
                        title="Weck-Benachrichtigung testen"
                        className="px-2.5 py-1.5 rounded-md border border-slate-200 dark:border-slate-700 text-xs text-slate-600 dark:text-slate-300 hover:border-emerald-600 hover:text-emerald-700 dark:hover:text-emerald-400 transition-colors cursor-pointer whitespace-nowrap"
                      >
                        Testen
                      </button>

                      <button
                        type="button"
                        role="switch"
                        aria-checked={alarm.enabled}
                        aria-label={`Wecker ${alarm.label} umschalten`}
                        onClick={() => onToggleAlarm(alarm.id)}
                        className={`relative w-11 h-6 rounded-full transition-colors cursor-pointer ${
                          alarm.enabled
                            ? 'bg-emerald-700 dark:bg-emerald-600'
                            : 'bg-slate-300 dark:bg-slate-700'
                        }`}
                      >
                        <span
                          className={`block w-4 h-4 rounded-full bg-white transition-transform translate-y-0 ${
                            alarm.enabled ? 'translate-x-6' : 'translate-x-1'
                          }`}
                        />
                      </button>

                      <button
                        type="button"
                        aria-label="Wecker löschen"
                        onClick={() => onDeleteAlarm(alarm.id)}
                        className="p-1.5 rounded-md text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                );
              })}

              {alarms.length === 0 && (
                <div className="py-10 text-center text-sm text-slate-500 dark:text-slate-400">
                  <AlarmClock className="w-6 h-6 mx-auto mb-2 text-slate-400" />
                  Noch keine Wecker eingerichtet.
                </div>
              )}
            </div>
          </section>

          {/* Right: Focus & Countdown Timer (5 cols) */}
          <section className="lg:col-span-5 p-6 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-[#111821] space-y-6">
            <div>
              <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Fokus- & Pomodoro-Timer
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                Läuft auch beim Wechsel in den Kalender im Hintergrund weiter.
              </p>
            </div>

            {/* Timer Display */}
            <div className="py-6 text-center space-y-3 border-t border-b border-slate-200 dark:border-slate-800">
              <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
                {timerLabel}
              </div>
              <div className="text-5xl font-mono tabular-nums font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                {minutesDisplay}:{secondsDisplay}
              </div>

              {/* Clean progress bar */}
              <div className="w-full h-1.5 bg-slate-200 dark:bg-slate-800 rounded-full overflow-hidden mt-4">
                <div
                  className="h-full bg-emerald-700 dark:bg-emerald-500 transition-all duration-300"
                  style={{ width: `${progressPct}%` }}
                />
              </div>

              <div className="pt-4 flex items-center justify-center gap-3">
                <button
                  type="button"
                  onClick={onStartPauseTimer}
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white text-sm font-medium transition-colors cursor-pointer whitespace-nowrap"
                >
                  {timerRunning ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
                  <span>{timerRunning ? 'Pausieren' : 'Starten'}</span>
                </button>
                <button
                  type="button"
                  onClick={onResetTimer}
                  className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 text-sm font-medium transition-colors cursor-pointer whitespace-nowrap"
                >
                  <RotateCcw className="w-4 h-4" />
                  <span>Zurücksetzen</span>
                </button>
              </div>
            </div>

            {/* Presets */}
            <div className="space-y-3">
              <div className="text-xs font-medium text-slate-600 dark:text-slate-400">
                Vorlagen
              </div>
              <div className="grid grid-cols-2 gap-2">
                {TIMER_PRESETS.map((preset) => (
                  <button
                    key={preset.label}
                    type="button"
                    onClick={() => onSelectTimerPreset(preset.minutes, preset.label)}
                    className="px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 hover:border-emerald-600 text-xs font-medium text-slate-800 dark:text-slate-200 text-left transition-colors cursor-pointer"
                  >
                    {preset.label}
                  </button>
                ))}
              </div>

              {/* Custom Countdown */}
              <div className="pt-2 flex items-center gap-2">
                <input
                  type="number"
                  min={1}
                  max={180}
                  value={customMinutes}
                  onChange={(e) => setCustomMinutes(Math.max(1, Number(e.target.value)))}
                  aria-label="Eigene Minuten"
                  className="w-20 px-2.5 py-1.5 text-xs font-mono tabular-nums rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                />
                <span className="text-xs text-slate-500 dark:text-slate-400">Minuten</span>
                <button
                  type="button"
                  onClick={() =>
                    onSelectTimerPreset(customMinutes, `Countdown (${customMinutes} Min.)`)
                  }
                  className="ml-auto px-3 py-1.5 rounded-md border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:border-emerald-600 cursor-pointer whitespace-nowrap"
                >
                  Übernehmen
                </button>
              </div>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
};
