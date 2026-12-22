import React, { useMemo } from 'react';
import {
  AlarmClock,
  Calendar as CalendarIcon,
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  CloudOff,
  Database,
  Download,
  Globe,
  Lock,
  Plus,
  RefreshCw,
} from 'lucide-react';
import { CalendarSource, WorkspaceSection } from '../types/clockenstein';
import { APP_VERSION } from '../version';
import {
  addMonths,
  GERMAN_MONTHS,
  GERMAN_WEEKDAYS_SHORT,
  getIsoWeekNumber,
  isSameDay,
  toDateKey,
} from '../utils/dateUtils';

interface SidebarProps {
  activeSection: WorkspaceSection;
  onSelectSection: (section: WorkspaceSection) => void;
  selectedDate: Date;
  onSelectDate: (date: Date) => void;
  sources: CalendarSource[];
  onToggleSourceVisibility: (sourceId: string) => void;
  onNewEvent: () => void;
  onSyncAll: () => void;
  isSyncingAll: boolean;
  openTasksCount: number;
  activeAlarmsCount: number;
  eventDateKeys: Set<string>;
  showWeekNumbers: boolean;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  activeSection,
  onSelectSection,
  selectedDate,
  onSelectDate,
  sources,
  onToggleSourceVisibility,
  onNewEvent,
  onSyncAll,
  isSyncingAll,
  openTasksCount,
  activeAlarmsCount,
  eventDateKeys,
  showWeekNumbers,
  mobileOpen,
  onCloseMobile,
}) => {
  const [miniMonthDate, setMiniMonthDate] = React.useState<Date>(
    () => new Date(selectedDate.getFullYear(), selectedDate.getMonth(), 1)
  );

  React.useEffect(() => {
    setMiniMonthDate(new Date(selectedDate.getFullYear(), selectedDate.getMonth(), 1));
  }, [selectedDate]);

  const threeMonths = useMemo(
    () => [
      { offset: -1, date: addMonths(miniMonthDate, -1) },
      { offset: 0, date: miniMonthDate },
      { offset: 1, date: addMonths(miniMonthDate, 1) },
    ],
    [miniMonthDate]
  );

  const today = useMemo(() => new Date(), []);

  const navItems: {
    id: WorkspaceSection;
    label: string;
    icon: React.ReactNode;
    meta?: string;
  }[] = [
    {
      id: 'calendar',
      label: 'Kalender',
      icon: <CalendarIcon className="w-4 h-4 shrink-0" />,
    },
    {
      id: 'tasks',
      label: 'Aufgaben',
      icon: <CheckSquare className="w-4 h-4 shrink-0" />,
      meta: openTasksCount > 0 ? String(openTasksCount) : undefined,
    },
    {
      id: 'clocks',
      label: 'Wecker & Timer',
      icon: <AlarmClock className="w-4 h-4 shrink-0" />,
      meta: activeAlarmsCount > 0 ? String(activeAlarmsCount) : undefined,
    },
    {
      id: 'worldclock',
      label: 'Weltzeit',
      icon: <Globe className="w-4 h-4 shrink-0" />,
    },
    {
      id: 'sources',
      label: 'Kalenderquellen',
      icon: <Database className="w-4 h-4 shrink-0" />,
      meta: String(sources.length),
    },
    {
      id: 'install',
      label: 'Linux & Installation',
      icon: <Download className="w-4 h-4 shrink-0" />,
    },
  ];

  const sidebarContent = (
    <aside className="flex flex-col h-full w-[264px] shrink-0 bg-white dark:bg-[#111821] border-r border-slate-200 dark:border-slate-800 select-none">
      {/* Primary Create Action */}
      <div className="p-4 border-b border-slate-200 dark:border-slate-800">
        <button
          type="button"
          onClick={() => {
            onNewEvent();
            onCloseMobile();
          }}
          className="w-full flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white text-sm font-medium transition-colors whitespace-nowrap focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-600 cursor-pointer"
        >
          <Plus className="w-4 h-4 shrink-0" />
          <span>Neuer Termin</span>
        </button>
      </div>

      {/* Main Navigation */}
      <nav aria-label="Arbeitsbereiche" className="p-3 space-y-0.5 border-b border-slate-200 dark:border-slate-800">
        {navItems.map((item) => {
          const isActive = activeSection === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                onSelectSection(item.id);
                onCloseMobile();
              }}
              className={`w-full flex items-center justify-between gap-2 px-3 py-2 rounded-md text-sm font-medium transition-colors whitespace-nowrap cursor-pointer focus-visible:outline-2 focus-visible:outline-emerald-600 ${
                isActive
                  ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-900 dark:text-emerald-200'
                  : 'text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800/70'
              }`}
            >
              <span className="flex items-center gap-2.5 min-w-0 truncate">
                <span className={isActive ? 'text-emerald-700 dark:text-emerald-400' : 'text-slate-500 dark:text-slate-400'}>
                  {item.icon}
                </span>
                <span className="truncate">{item.label}</span>
              </span>
              {item.meta && (
                <span className="font-mono tabular-nums text-xs text-slate-500 dark:text-slate-400 shrink-0">
                  {item.meta}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Scrollable Mini Month & Calendars */}
      <div className="flex-1 overflow-y-auto p-4 space-y-6">
        {/* 3 Mini-Kalender: Vergangener, Aktueller & Künftiger Monat */}
        <section aria-label="3-Monats-Übersicht" className="space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
              3-Monats-Ansicht
            </span>
            <div className="flex items-center gap-0.5">
              <button
                type="button"
                aria-label="Einen Monat zurück"
                onClick={() => setMiniMonthDate((d) => addMonths(d, -1))}
                className="p-1 rounded text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                aria-label="Zum aktuellen Monat"
                onClick={() =>
                  setMiniMonthDate(new Date(today.getFullYear(), today.getMonth(), 1))
                }
                className="px-1.5 py-0.5 rounded text-[11px] font-medium text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
              >
                Heute
              </button>
              <button
                type="button"
                aria-label="Einen Monat vor"
                onClick={() => setMiniMonthDate((d) => addMonths(d, 1))}
                className="p-1 rounded text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
              >
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {threeMonths.map(({ offset, date: mDate }) => {
            const year = mDate.getFullYear();
            const month = mDate.getMonth();
            const firstOfMonth = new Date(year, month, 1);
            const daysInMonth = new Date(year, month + 1, 0).getDate();
            const startOffset = (firstOfMonth.getDay() + 6) % 7;
            const cells: (Date | null)[] = [
              ...Array.from({ length: startOffset }, () => null),
              ...Array.from({ length: daysInMonth }, (_, d) => new Date(year, month, d + 1)),
            ];
            while (cells.length % 7 !== 0) {
              cells.push(null);
            }
            const isCenter = offset === 0;

            return (
              <div
                key={`${year}-${month}`}
                className={`rounded-lg border p-2 ${
                  isCenter
                    ? 'border-emerald-600/45 dark:border-emerald-500/40 bg-emerald-50/20 dark:bg-emerald-950/15'
                    : 'border-slate-200/80 dark:border-slate-800 bg-slate-50/40 dark:bg-[#0D131B]/60'
                }`}
              >
                <div className="flex items-center justify-between mb-1.5 px-0.5">
                  <span
                    className={`text-xs font-semibold ${
                      isCenter
                        ? 'text-emerald-800 dark:text-emerald-300'
                        : 'text-slate-700 dark:text-slate-300'
                    }`}
                  >
                    {GERMAN_MONTHS[month]} {year}
                  </span>
                </div>

                <div
                  className={`grid gap-y-0.5 text-center ${
                    showWeekNumbers ? 'grid-cols-8' : 'grid-cols-7'
                  }`}
                >
                  {showWeekNumbers && (
                    <span className="text-[10px] font-mono text-slate-400 dark:text-slate-500 py-0.5">
                      KW
                    </span>
                  )}
                  {GERMAN_WEEKDAYS_SHORT.map((wd) => (
                    <span
                      key={wd}
                      className="text-[10px] font-medium text-slate-500 dark:text-slate-400 py-0.5"
                    >
                      {wd}
                    </span>
                  ))}

                  {Array.from({ length: cells.length / 7 }).map((_, weekIdx) => {
                    const rowDays = cells.slice(weekIdx * 7, weekIdx * 7 + 7);
                    const firstValid = rowDays.find((d): d is Date => d !== null);
                    const kw = firstValid ? getIsoWeekNumber(firstValid) : '';
                    return (
                      <React.Fragment key={weekIdx}>
                        {showWeekNumbers && (
                          <span className="text-[9px] font-mono tabular-nums text-slate-400 dark:text-slate-500 flex items-center justify-center">
                            {kw}
                          </span>
                        )}
                        {rowDays.map((day, dIdx) => {
                          if (!day) {
                            return <span key={`e_${weekIdx}_${dIdx}`} className="h-6 w-6" />;
                          }
                          const isToday = isSameDay(day, today);
                          const isSelected = isSameDay(day, selectedDate);
                          const hasEvent = eventDateKeys.has(toDateKey(day));
                          return (
                            <button
                              key={toDateKey(day)}
                              type="button"
                              onClick={() => {
                                onSelectDate(day);
                                if (activeSection !== 'calendar') {
                                  onSelectSection('calendar');
                                }
                                onCloseMobile();
                              }}
                              className={`relative h-6 w-6 mx-auto rounded text-[11px] font-mono tabular-nums flex flex-col items-center justify-center transition-colors cursor-pointer ${
                                isSelected
                                  ? 'bg-emerald-700 dark:bg-emerald-600 text-white font-semibold'
                                  : isToday
                                  ? 'bg-slate-200 dark:bg-slate-700 text-slate-900 dark:text-white font-semibold'
                                  : 'text-slate-800 dark:text-slate-200 hover:bg-slate-200/70 dark:hover:bg-slate-800'
                              }`}
                            >
                              <span className="leading-none">{day.getDate()}</span>
                              {hasEvent && (
                                <span
                                  aria-hidden="true"
                                  className={`w-1 h-1 rounded-full mt-0.5 ${
                                    isSelected
                                      ? 'bg-white'
                                      : 'bg-emerald-600 dark:bg-emerald-400'
                                  }`}
                                />
                              )}
                            </button>
                          );
                        })}
                      </React.Fragment>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </section>

        {/* Calendar Sources List */}
        <section aria-label="Meine Kalender">
          <div className="flex items-center justify-between mb-2.5">
            <h2 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
              Kalender
            </h2>
            <button
              type="button"
              onClick={onSyncAll}
              disabled={isSyncingAll}
              title="Alle Remote-Kalender synchronisieren"
              className="flex items-center gap-1 text-xs text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100 transition-colors cursor-pointer disabled:opacity-50"
            >
              <RefreshCw className={`w-3 h-3 ${isSyncingAll ? 'animate-spin' : ''}`} />
              <span>Sync</span>
            </button>
          </div>

          <ul className="space-y-1.5">
            {sources.map((src) => {
              const isOffline = src.syncStatus === 'offline_readonly' || src.syncStatus === 'error';
              return (
                <li key={src.id}>
                  <button
                    type="button"
                    onClick={() => onToggleSourceVisibility(src.id)}
                    className="w-full flex items-center justify-between gap-2 px-2 py-1.5 rounded-md hover:bg-slate-100 dark:hover:bg-slate-800/70 transition-colors text-left cursor-pointer"
                  >
                    <span className="flex items-center gap-2.5 min-w-0">
                      <span
                        className="w-3.5 h-3.5 rounded shrink-0 flex items-center justify-center border transition-colors"
                        style={{
                          backgroundColor: src.visible ? src.color : 'transparent',
                          borderColor: src.color,
                        }}
                      >
                        {src.visible && (
                          <svg
                            viewBox="0 0 12 12"
                            className="w-2.5 h-2.5 text-white"
                            fill="none"
                            stroke="currentColor"
                            strokeWidth="2"
                          >
                            <path d="M2.5 6.5L5 9L9.5 3.5" strokeLinecap="round" strokeLinejoin="round" />
                          </svg>
                        )}
                      </span>
                      <span
                        className={`text-sm truncate ${
                          src.visible
                            ? 'text-slate-800 dark:text-slate-200'
                            : 'text-slate-400 dark:text-slate-500 line-through'
                        }`}
                      >
                        {src.name}
                      </span>
                    </span>

                    <span className="flex items-center gap-1 shrink-0 text-slate-400 dark:text-slate-500">
                      {isOffline && (
                        <span title="Offline – zwischengespeichert (Nur-Lesen)">
                          <CloudOff className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400" />
                        </span>
                      )}
                      {src.readOnly && !isOffline && (
                        <span title="Schreibgeschützt">
                          <Lock className="w-3 h-3" />
                        </span>
                      )}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      </div>

      {/* Footer Info */}
      <div className="px-4 py-3 border-t border-slate-200 dark:border-slate-800 text-xs text-slate-500 dark:text-slate-400 flex items-center justify-between">
        <span>Lokal gespeichert</span>
        <span className="font-mono tabular-nums">v{APP_VERSION}</span>
      </div>
    </aside>
  );

  return (
    <>
      <div className="hidden lg:block h-full">{sidebarContent}</div>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden flex">
          <div
            className="fixed inset-0 bg-slate-950/40 backdrop-blur-[1px]"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <div className="relative z-10 h-full">{sidebarContent}</div>
        </div>
      )}
    </>
  );
};
