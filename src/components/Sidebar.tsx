import React, { useMemo } from 'react';
import {
  AlarmClock,
  BookUser,
  Calendar as CalendarIcon,
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  CloudSun,
  Download,
  Globe,
  LayoutGrid,
  NotebookPen,
} from 'lucide-react';
import { ModuleSettings, WorkspaceSection } from '../types/clockenstein';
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
  modules: ModuleSettings;
  openTasksCount: number;
  openDeckCardsCount: number;
  contactsCount: number;
  notesCount: number;
  activeAlarmsCount: number;
  weatherCurrentTemp?: string;
  eventDateKeys: Set<string>;
  showWeekNumbers: boolean;
  sidebarCalendarCount: 1 | 3;
  sidebarWidth: number;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  deckSidebarSlotRef?: (node: HTMLDivElement | null) => void;
  weatherSidebarSlotRef?: (node: HTMLDivElement | null) => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  activeSection,
  onSelectSection,
  selectedDate,
  onSelectDate,
  modules,
  openTasksCount,
  openDeckCardsCount,
  contactsCount,
  notesCount,
  activeAlarmsCount,
  weatherCurrentTemp,
  eventDateKeys,
  showWeekNumbers,
  sidebarCalendarCount,
  sidebarWidth,
  mobileOpen,
  onCloseMobile,
  deckSidebarSlotRef,
  weatherSidebarSlotRef,
}) => {
  const [miniMonthDate, setMiniMonthDate] = React.useState<Date>(
    () => new Date(selectedDate.getFullYear(), selectedDate.getMonth(), 1)
  );

  React.useEffect(() => {
    setMiniMonthDate(new Date(selectedDate.getFullYear(), selectedDate.getMonth(), 1));
  }, [selectedDate]);

  const visibleMiniMonths = useMemo(() => {
    if (sidebarCalendarCount === 1) {
      return [{ offset: 0, date: miniMonthDate }];
    }
    return [
      { offset: -1, date: addMonths(miniMonthDate, -1) },
      { offset: 0, date: miniMonthDate },
      { offset: 1, date: addMonths(miniMonthDate, 1) },
    ];
  }, [miniMonthDate, sidebarCalendarCount]);

  const clampedWidth = Math.max(220, Math.min(420, sidebarWidth || 264));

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
    ...(modules.tasks
      ? [
          {
            id: 'tasks' as WorkspaceSection,
            label: 'Aufgaben',
            icon: <CheckSquare className="w-4 h-4 shrink-0" />,
            meta: openTasksCount > 0 ? String(openTasksCount) : undefined,
          },
        ]
      : []),
    ...(modules.deck
      ? [
          {
            id: 'deck' as WorkspaceSection,
            label: 'Deck Kanban',
            icon: <LayoutGrid className="w-4 h-4 shrink-0" />,
            meta: openDeckCardsCount > 0 ? String(openDeckCardsCount) : undefined,
          },
        ]
      : []),
    ...(modules.contacts
      ? [
          {
            id: 'contacts' as WorkspaceSection,
            label: 'Adressbuch',
            icon: <BookUser className="w-4 h-4 shrink-0" />,
            meta: contactsCount > 0 ? String(contactsCount) : undefined,
          },
        ]
      : []),
    ...(modules.notes
      ? [
          {
            id: 'notes' as WorkspaceSection,
            label: 'Notizen',
            icon: <NotebookPen className="w-4 h-4 shrink-0" />,
            meta: notesCount > 0 ? String(notesCount) : undefined,
          },
        ]
      : []),
    ...(modules.weather
      ? [
          {
            id: 'weather' as WorkspaceSection,
            label: 'Wetter',
            icon: <CloudSun className="w-4 h-4 shrink-0" />,
            meta: weatherCurrentTemp || undefined,
          },
        ]
      : []),
    ...(modules.clocks
      ? [
          {
            id: 'clocks' as WorkspaceSection,
            label: 'Wecker & Timer',
            icon: <AlarmClock className="w-4 h-4 shrink-0" />,
            meta: activeAlarmsCount > 0 ? String(activeAlarmsCount) : undefined,
          },
        ]
      : []),
    ...(modules.worldclock
      ? [
          {
            id: 'worldclock' as WorkspaceSection,
            label: 'Weltzeit',
            icon: <Globe className="w-4 h-4 shrink-0" />,
          },
        ]
      : []),
    {
      id: 'install',
      label: 'Linux & Installation',
      icon: <Download className="w-4 h-4 shrink-0" />,
    },
  ];

  const isDeckSection = activeSection === 'deck';
  const isWeatherSection = activeSection === 'weather';

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-30 lg:hidden bg-slate-950/40 backdrop-blur-[1px]"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}
      <aside
        style={{ width: `${clampedWidth}px` }}
        className={`${
          mobileOpen
            ? 'fixed inset-y-0 left-0 z-40 flex shadow-xl lg:static lg:z-auto lg:shadow-none'
            : 'hidden lg:flex'
        } flex-col h-full shrink-0 bg-white dark:bg-[#111821] border-r border-slate-200 dark:border-slate-800 select-none`}
      >
        {/* Main Navigation (dynamisch nach aktiven Modulen) */}
        <nav aria-label="Arbeitsbereiche" className="p-3 space-y-0.5 border-b border-slate-200 dark:border-slate-800 shrink-0">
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

        {/* Contextual Middle Area: Deck Boards, Weather Locations, or Mini Calendars */}
        {isDeckSection ? (
          <div
            ref={deckSidebarSlotRef}
            className="flex-1 min-h-0 flex flex-col overflow-hidden select-text"
          />
        ) : isWeatherSection ? (
          <div
            ref={weatherSidebarSlotRef}
            className="flex-1 min-h-0 flex flex-col overflow-hidden select-text"
          />
        ) : (
          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            <section
              aria-label={sidebarCalendarCount === 3 ? '3-Monats-Übersicht' : 'Monatsübersicht'}
              className="space-y-3"
            >
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  {sidebarCalendarCount === 3 ? '3-Monats-Ansicht' : 'Monatsübersicht'}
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

              {visibleMiniMonths.map(({ offset, date: mDate }) => {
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
                    className="rounded-lg border border-slate-200/80 dark:border-slate-800 bg-slate-50/40 dark:bg-[#0D131B]/60 p-2"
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
                                      className={`w-1.5 h-1.5 rounded-full mt-0.5 ${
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
          </div>
        )}

        {/* Footer Info */}
        <div className="px-4 py-3 border-t border-slate-200 dark:border-slate-800 text-xs text-slate-500 dark:text-slate-400 flex items-center justify-between shrink-0">
          <span>Lokal gespeichert</span>
          <span className="font-mono tabular-nums">v{APP_VERSION}</span>
        </div>
      </aside>
    </>
  );
};
