import React, { useEffect, useMemo, useState } from 'react';
import { CalendarPlus, Plus, Trash2 } from 'lucide-react';
import { WORLD_CLOCK_DIRECTORY } from '../data/seedData';
import { WorldClockCity } from '../types/clockenstein';
import { pad2 } from '../utils/dateUtils';

interface WorldClockWorkspaceProps {
  cities: WorldClockCity[];
  onAddCity: (city: WorldClockCity) => void;
  onRemoveCity: (id: string) => void;
  onScheduleAtHour: (date: Date) => void;
}

function formatInTimeZone(date: Date, timeZone: string) {
  const timeFmt = new Intl.DateTimeFormat('de-DE', {
    timeZone,
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
  const dateFmt = new Intl.DateTimeFormat('de-DE', {
    timeZone,
    weekday: 'short',
    day: '2-digit',
    month: '2-digit',
  });
  const hourFmt = new Intl.DateTimeFormat('en-US', {
    timeZone,
    hour: 'numeric',
    hour12: false,
  });
  const hourNum = Number(hourFmt.format(date)) % 24;
  return {
    time: timeFmt.format(date),
    dateStr: dateFmt.format(date),
    hour: hourNum,
  };
}

export const WorldClockWorkspace: React.FC<WorldClockWorkspaceProps> = ({
  cities,
  onAddCity,
  onRemoveCity,
  onScheduleAtHour,
}) => {
  const [now, setNow] = useState(() => new Date());
  const [offsetHours, setOffsetHours] = useState(0);
  const [selectedDirectoryTz, setSelectedDirectoryTz] = useState(
    WORLD_CLOCK_DIRECTORY[0].timeZone
  );

  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 15000);
    return () => window.clearInterval(id);
  }, []);

  const previewDate = useMemo(() => {
    const d = new Date(now.getTime() + offsetHours * 3600000);
    if (offsetHours !== 0) {
      d.setMinutes(0, 0, 0);
    }
    return d;
  }, [now, offsetHours]);

  const availableToAdd = WORLD_CLOCK_DIRECTORY.filter(
    (entry) => !cities.some((c) => c.timeZone === entry.timeZone)
  );

  const handleAdd = () => {
    const match = WORLD_CLOCK_DIRECTORY.find((d) => d.timeZone === selectedDirectoryTz);
    if (!match || cities.some((c) => c.timeZone === match.timeZone)) return;
    onAddCity({
      id: `wc_${Date.now()}`,
      ...match,
    });
    const nextAvail = WORLD_CLOCK_DIRECTORY.find(
      (d) => d.timeZone !== match.timeZone && !cities.some((c) => c.timeZone === d.timeZone)
    );
    if (nextAvail) setSelectedDirectoryTz(nextAvail.timeZone);
  };

  return (
    <div className="h-full overflow-y-auto bg-white dark:bg-[#0F151D] p-6">
      <div className="max-w-5xl mx-auto space-y-8">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-4 border-b border-slate-200 dark:border-slate-800">
          <div>
            <h2 className="text-xl font-semibold text-slate-900 dark:text-slate-100">
              Weltzeituhr & Zeitzonen-Planer
            </h2>
            <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
              Vergleichen Sie internationale Arbeitszeiten in Echtzeit und planen Sie globale Meetings ohne Umrechnungsfehler.
            </p>
          </div>

          {availableToAdd.length > 0 && (
            <div className="flex items-center gap-2 shrink-0">
              <select
                aria-label="Stadt hinzufügen"
                value={
                  availableToAdd.some((a) => a.timeZone === selectedDirectoryTz)
                    ? selectedDirectoryTz
                    : availableToAdd[0].timeZone
                }
                onChange={(e) => setSelectedDirectoryTz(e.target.value)}
                className="px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
              >
                {availableToAdd.map((entry) => (
                  <option key={entry.timeZone} value={entry.timeZone}>
                    {entry.city} ({entry.country})
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={handleAdd}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white transition-colors cursor-pointer whitespace-nowrap"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Stadt hinzufügen</span>
              </button>
            </div>
          )}
        </div>

        {/* Interactive Time-Shift Scrubber */}
        <section className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-[#111821] space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                Meeting-Zeit simulieren
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                {offsetHours === 0
                  ? 'Aktuelle Echtzeit in allen Zeitzonen'
                  : `Vorschau: ${offsetHours > 0 ? `+${offsetHours}` : offsetHours} Stunden ab jetzt (${pad2(previewDate.getHours())}:00 Uhr lokal)`}
              </p>
            </div>
            <div className="flex items-center gap-2">
              {offsetHours !== 0 && (
                <button
                  type="button"
                  onClick={() => setOffsetHours(0)}
                  className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-800 cursor-pointer"
                >
                  Jetzt
                </button>
              )}
              <button
                type="button"
                onClick={() => onScheduleAtHour(previewDate)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white text-xs font-medium transition-colors cursor-pointer whitespace-nowrap"
              >
                <CalendarPlus className="w-3.5 h-3.5" />
                <span>Meeting zu dieser Zeit anlegen</span>
              </button>
            </div>
          </div>

          <div className="space-y-1.5">
            <input
              type="range"
              min={-12}
              max={24}
              step={1}
              value={offsetHours}
              onChange={(e) => setOffsetHours(Number(e.target.value))}
              aria-label="Zeitversatz in Stunden"
              className="w-full accent-emerald-700 dark:accent-emerald-500 cursor-pointer"
            />
            <div className="flex justify-between text-[11px] font-mono tabular-nums text-slate-400 dark:text-slate-500">
              <span>-12 Std.</span>
              <span>Jetzt (0)</span>
              <span>+12 Std.</span>
              <span>+24 Std.</span>
            </div>
          </div>
        </section>

        {/* Cities Table / Grid */}
        <div className="divide-y divide-slate-200 dark:divide-slate-800 border-t border-b border-slate-200 dark:border-slate-800">
          {cities.map((c) => {
            const info = formatInTimeZone(previewDate, c.timeZone);
            const isBusinessHours = info.hour >= 8 && info.hour < 18;
            const isEvening = info.hour >= 18 && info.hour < 22;

            return (
              <div
                key={c.id}
                className="py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
              >
                <div className="min-w-0">
                  <div className="text-base font-semibold text-slate-900 dark:text-slate-100">
                    {c.city}
                  </div>
                  <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    {c.country} · <span className="font-mono">{c.timeZone}</span> ·{' '}
                    <span
                      className={
                        isBusinessHours
                          ? 'text-emerald-700 dark:text-emerald-400 font-medium'
                          : isEvening
                          ? 'text-amber-700 dark:text-amber-400'
                          : 'text-slate-500 dark:text-slate-400'
                      }
                    >
                      {isBusinessHours
                        ? 'Geschäftszeit'
                        : isEvening
                        ? 'Abendzeit'
                        : 'Nachtzeit'}
                    </span>
                  </div>
                </div>

                <div className="flex items-center gap-5 shrink-0">
                  <div className="text-right">
                    <div className="text-2xl font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                      {info.time}
                    </div>
                    <div className="text-xs font-mono tabular-nums text-slate-500 dark:text-slate-400">
                      {info.dateStr}
                    </div>
                  </div>
                  {cities.length > 1 && (
                    <button
                      type="button"
                      aria-label={`${c.city} entfernen`}
                      onClick={() => onRemoveCity(c.id)}
                      className="p-1.5 rounded-md text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
