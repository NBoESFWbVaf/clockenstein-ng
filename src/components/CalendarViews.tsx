import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bell,
  Calendar as CalendarIcon,
  ChevronDown,
  ChevronRight,
  Clock,
  MapPin,
  Plus,
  Repeat,
  Search,
  Sparkles,
} from 'lucide-react';
import {
  CalendarEvent,
  CalendarSource,
  CalendarViewMode,
  ExpandedEventInstance,
} from '../types/clockenstein';
import {
  addDays,
  endOfDay,
  expandEventsInRange,
  findConflictingEvents,
  findNextFreeSlots,
  formatDuration,
  formatGermanDate,
  formatIsoWeekWithYear,
  formatRecurrenceLabel,
  formatReminderLabel,
  formatShortGermanDate,
  formatTime,
  GERMAN_MONTHS,
  GERMAN_WEEKDAYS_SHORT,
  getIsoWeekNumber,
  getMonthGridDays,
  isSameDay,
  pad2,
  startOfDay,
  startOfWeek,
  toDateKey,
} from '../utils/dateUtils';

interface CalendarViewsProps {
  viewMode: CalendarViewMode;
  selectedDate: Date;
  events: CalendarEvent[];
  sources: CalendarSource[];
  showWeekNumbers: boolean;
  workdayStartHour: number;
  workdayEndHour: number;
  collapseOffHours: boolean;
  showDescriptionDay: boolean;
  showDescriptionWeek: boolean;
  showDescriptionAgenda: boolean;
  onSelectDate: (date: Date) => void;
  onChangeView: (mode: CalendarViewMode) => void;
  onClickEvent: (eventId: string) => void;
  onCreateAtSlot: (start: Date, end: Date, allDay?: boolean) => void;
}

const HOUR_HEIGHT = 40; // px per hour in Week/Day grids (1/3 kompakter)

export const CalendarViews: React.FC<CalendarViewsProps> = ({
  viewMode,
  selectedDate,
  events,
  sources,
  showWeekNumbers,
  workdayStartHour,
  workdayEndHour,
  collapseOffHours,
  showDescriptionDay,
  showDescriptionWeek,
  showDescriptionAgenda,
  onSelectDate,
  onChangeView,
  onClickEvent,
  onCreateAtSlot,
}) => {
  const [agendaQuery, setAgendaQuery] = useState('');
  const [freeSlotDuration, setFreeSlotDuration] = useState(60);
  const [now, setNow] = useState(() => new Date());
  const [yearCols, setYearCols] = useState<number>(4);
  const [timelineViewportHeight, setTimelineViewportHeight] = useState<number>(0);
  const [offHoursCollapsed, setOffHoursCollapsed] = useState<boolean>(collapseOffHours);
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const yearContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setOffHoursCollapsed(collapseOffHours);
  }, [collapseOffHours]);

  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 60000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    if ((viewMode === 'week' || viewMode === 'day') && scrollContainerRef.current) {
      scrollContainerRef.current.scrollTop = offHoursCollapsed
        ? 0
        : Math.max(0, (workdayStartHour - 1) * HOUR_HEIGHT);
    }
  }, [viewMode, workdayStartHour, offHoursCollapsed]);

  useEffect(() => {
    if (viewMode !== 'week' && viewMode !== 'day') return;
    const el = scrollContainerRef.current;
    if (!el) return;

    const updateHeight = (h: number) => {
      const rounded = Math.floor(h);
      setTimelineViewportHeight((prev) => (prev === rounded ? prev : rounded));
    };

    updateHeight(el.clientHeight);

    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver((entries) => {
        for (const entry of entries) {
          updateHeight(entry.contentRect.height);
        }
      });
      ro.observe(el);
      return () => ro.disconnect();
    }

    const onResize = () => updateHeight(el.clientHeight);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [viewMode, offHoursCollapsed]);

  useEffect(() => {
    if (viewMode !== 'year') return;
    const el = yearContainerRef.current;
    if (!el) return;

    const updateCols = (width: number) => {
      const next = width >= 980 ? 4 : width >= 720 ? 3 : width >= 460 ? 2 : 1;
      setYearCols((prev) => (prev === next ? prev : next));
    };

    updateCols(el.clientWidth);

    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver((entries) => {
        for (const entry of entries) {
          updateCols(entry.contentRect.width);
        }
      });
      ro.observe(el);
      return () => ro.disconnect();
    }

    const onResize = () => updateCols(el.clientWidth);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [viewMode]);

  const sourceMap = useMemo(() => new Map(sources.map((s) => [s.id, s])), [sources]);
  const visibleCalendarIds = useMemo(
    () => new Set(sources.filter((s) => s.visible).map((s) => s.id)),
    [sources]
  );

  // Date range for current view
  const { rangeStart, rangeEnd, gridDays } = useMemo(() => {
    if (viewMode === 'year') {
      const y = selectedDate.getFullYear();
      return {
        rangeStart: new Date(y, 0, 1, 0, 0, 0, 0),
        rangeEnd: new Date(y, 11, 31, 23, 59, 59, 999),
        gridDays: [],
      };
    }
    if (viewMode === 'month') {
      const days = getMonthGridDays(selectedDate.getFullYear(), selectedDate.getMonth(), true);
      return {
        rangeStart: startOfDay(days[0]),
        rangeEnd: endOfDay(days[days.length - 1]),
        gridDays: days,
      };
    }
    if (viewMode === 'week') {
      const start = startOfWeek(selectedDate, true);
      const days = Array.from({ length: 7 }, (_, i) => addDays(start, i));
      return {
        rangeStart: startOfDay(days[0]),
        rangeEnd: endOfDay(days[6]),
        gridDays: days,
      };
    }
    if (viewMode === 'day') {
      const day = startOfDay(selectedDate);
      return {
        rangeStart: day,
        rangeEnd: endOfDay(day),
        gridDays: [day],
      };
    }
    // Agenda: 45 days forward from selectedDate
    const start = startOfDay(selectedDate);
    const end = endOfDay(addDays(start, 45));
    return {
      rangeStart: start,
      rangeEnd: end,
      gridDays: [],
    };
  }, [viewMode, selectedDate]);

  const instances = useMemo(
    () => expandEventsInRange(events, visibleCalendarIds, rangeStart, rangeEnd),
    [events, visibleCalendarIds, rangeStart, rangeEnd]
  );

  const freeSlots = useMemo(() => {
    if (viewMode !== 'day') return [];
    return findNextFreeSlots(
      events,
      visibleCalendarIds,
      freeSlotDuration,
      workdayStartHour,
      workdayEndHour,
      selectedDate,
      4
    );
  }, [viewMode, events, visibleCalendarIds, freeSlotDuration, workdayStartHour, workdayEndHour, selectedDate]);

  const getColor = (calId: string) => sourceMap.get(calId)?.color || '#1E8E5A';

  /* ==================== YEAR VIEW ==================== */
  if (viewMode === 'year') {
    const year = selectedDate.getFullYear();
    const eventsByDateKey = new Map<string, ExpandedEventInstance[]>();
    const eventsCountByMonth = new Array<number>(12).fill(0);

    for (const inst of instances) {
      const cur = new Date(inst.start.getFullYear(), inst.start.getMonth(), inst.start.getDate());
      const last = new Date(inst.end.getFullYear(), inst.end.getMonth(), inst.end.getDate());
      while (cur <= last) {
        if (cur.getFullYear() === year) {
          const key = toDateKey(cur);
          const list = eventsByDateKey.get(key) || [];
          list.push(inst);
          eventsByDateKey.set(key, list);
          eventsCountByMonth[cur.getMonth()] += 1;
        }
        cur.setDate(cur.getDate() + 1);
      }
    }

    return (
      <div
        ref={yearContainerRef}
        className="h-full w-full overflow-y-auto overflow-x-hidden bg-white dark:bg-[#0F151D] p-3 lg:p-4"
        style={{ scrollbarGutter: 'stable' }}
      >
        <div
          className="w-full min-h-full grid auto-rows-fr gap-3"
          style={{ gridTemplateColumns: `repeat(${yearCols}, minmax(0, 1fr))` }}
        >
          {GERMAN_MONTHS.map((monthName, monthIdx) => {
            const firstOfMonth = new Date(year, monthIdx, 1);
            const daysInMonth = new Date(year, monthIdx + 1, 0).getDate();
            const startOffset = (firstOfMonth.getDay() + 6) % 7; // Mo=0..So=6
            const cells: (Date | null)[] = [
              ...Array.from({ length: startOffset }, () => null),
              ...Array.from({ length: daysInMonth }, (_, d) => new Date(year, monthIdx, d + 1)),
            ];
            while (cells.length % 7 !== 0) {
              cells.push(null);
            }
            const weekCount = cells.length / 7;
            const isCurrentMonth = now.getFullYear() === year && now.getMonth() === monthIdx;
            const monthCount = eventsCountByMonth[monthIdx];

            return (
              <section
                key={monthIdx}
                className={`h-full min-h-[210px] rounded-lg border p-2.5 flex flex-col bg-slate-50/40 dark:bg-[#111821] transition-colors ${
                  isCurrentMonth
                    ? 'border-emerald-600/50 dark:border-emerald-500/40'
                    : 'border-slate-200 dark:border-slate-800'
                }`}
              >
                <div className="flex items-center justify-between mb-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => {
                      onSelectDate(new Date(year, monthIdx, 1));
                      onChangeView('month');
                    }}
                    className={`text-sm font-semibold hover:text-emerald-700 dark:hover:text-emerald-400 transition-colors cursor-pointer ${
                      isCurrentMonth
                        ? 'text-emerald-700 dark:text-emerald-400'
                        : 'text-slate-900 dark:text-slate-100'
                    }`}
                  >
                    {monthName}
                  </button>
                  {monthCount > 0 && (
                    <span className="text-[11px] font-mono tabular-nums text-slate-500 dark:text-slate-400">
                      {monthCount} {monthCount === 1 ? 'Termin' : 'Termine'}
                    </span>
                  )}
                </div>

                <div
                  className={`grid gap-0.5 mb-1 shrink-0 ${
                    showWeekNumbers
                      ? 'grid-cols-[22px_repeat(7,minmax(0,1fr))]'
                      : 'grid-cols-7'
                  }`}
                >
                  {showWeekNumbers && (
                    <div className="text-center text-[10px] font-mono text-slate-400 dark:text-slate-500 py-0.5">
                      KW
                    </div>
                  )}
                  {GERMAN_WEEKDAYS_SHORT.map((wd, i) => (
                    <div
                      key={wd}
                      className={`text-center text-[10px] font-medium py-0.5 ${
                        i >= 5
                          ? 'text-slate-400 dark:text-slate-500'
                          : 'text-slate-500 dark:text-slate-400'
                      }`}
                    >
                      {wd}
                    </div>
                  ))}
                </div>

                <div
                  className="flex-1 grid gap-0.5"
                  style={{ gridTemplateRows: `repeat(${weekCount}, minmax(24px, 1fr))` }}
                >
                  {Array.from({ length: weekCount }, (_, weekRowIdx) => {
                    const rowCells = cells.slice(weekRowIdx * 7, weekRowIdx * 7 + 7);
                    const firstValidDay = rowCells.find((c): c is Date => c !== null);
                    const kw = firstValidDay ? getIsoWeekNumber(firstValidDay) : '';
                    return (
                      <div
                        key={`w_${weekRowIdx}`}
                        className={`grid gap-0.5 h-full ${
                          showWeekNumbers
                            ? 'grid-cols-[22px_repeat(7,minmax(0,1fr))]'
                            : 'grid-cols-7'
                        }`}
                      >
                        {showWeekNumbers && (
                          <div className="h-full flex items-center justify-center text-[10px] font-mono tabular-nums text-slate-400 dark:text-slate-500 border-r border-slate-200/70 dark:border-slate-800/70 pr-0.5">
                            {kw}
                          </div>
                        )}
                        {rowCells.map((day, idx) => {
                          if (!day) {
                            return <div key={`empty_${weekRowIdx}_${idx}`} className="h-full" />;
                          }
                          const key = toDateKey(day);
                          const dayEvs = eventsByDateKey.get(key) || [];
                          const isToday = isSameDay(day, now);
                          const isSelected = isSameDay(day, selectedDate);
                          const isWeekend = idx >= 5;
                          const dotColor =
                            dayEvs.length > 0 ? getColor(dayEvs[0].calendarId) : undefined;

                          return (
                            <button
                              key={key}
                              type="button"
                              title={
                                dayEvs.length > 0
                                  ? `${formatGermanDate(day)} · KW ${kw} · ${dayEvs.length} ${dayEvs.length === 1 ? 'Termin' : 'Termine'}`
                                  : `${formatGermanDate(day)} · KW ${kw}`
                              }
                              onClick={() => {
                                onSelectDate(day);
                                onChangeView('day');
                              }}
                              className={`relative h-full w-full min-h-[24px] rounded text-[11px] font-mono tabular-nums flex flex-col items-center justify-center transition-colors cursor-pointer ${
                                isToday
                                  ? 'bg-emerald-700 dark:bg-emerald-600 text-white font-semibold'
                                  : isSelected
                                  ? 'bg-emerald-100 dark:bg-emerald-950/60 text-emerald-900 dark:text-emerald-200 ring-1 ring-emerald-600/50 font-semibold'
                                  : isWeekend
                                  ? 'text-slate-500 dark:text-slate-400 hover:bg-slate-200/60 dark:hover:bg-slate-800'
                                  : 'text-slate-800 dark:text-slate-200 hover:bg-slate-200/60 dark:hover:bg-slate-800'
                              }`}
                            >
                              <span className="leading-none">{day.getDate()}</span>
                              {dotColor && (
                                <span
                                  className="w-1 h-1 rounded-full mt-0.5"
                                  style={{
                                    backgroundColor: isToday ? '#ffffff' : dotColor,
                                  }}
                                />
                              )}
                            </button>
                          );
                        })}
                      </div>
                    );
                  })}
                </div>
              </section>
            );
          })}
        </div>
      </div>
    );
  }

  /* ==================== MONTH VIEW ==================== */
  if (viewMode === 'month') {
    const weekCount = Math.max(1, Math.ceil(gridDays.length / 7));
    const weeks = Array.from({ length: weekCount }, (_, i) => gridDays.slice(i * 7, i * 7 + 7));
    return (
      <div className="flex flex-col h-full bg-white dark:bg-[#0F151D] overflow-y-auto">
        {/* Weekday header */}
        <div
          className={`grid shrink-0 border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-[#111821] ${
            showWeekNumbers ? 'grid-cols-[44px_repeat(7,minmax(0,1fr))]' : 'grid-cols-7'
          }`}
        >
          {showWeekNumbers && (
            <div className="py-2.5 text-center text-xs font-mono text-slate-400 dark:text-slate-500 border-r border-slate-200 dark:border-slate-800">
              KW
            </div>
          )}
          {GERMAN_WEEKDAYS_SHORT.map((wd, i) => (
            <div
              key={wd}
              className={`py-2.5 px-3 text-xs font-semibold border-r border-slate-200/70 dark:border-slate-800/70 last:border-r-0 ${
                i >= 5
                  ? 'text-slate-500 dark:text-slate-400'
                  : 'text-slate-700 dark:text-slate-300'
              }`}
            >
              {wd}
            </div>
          ))}
        </div>

        {/* Exact month week rows (4, 5 or 6 weeks) */}
        <div
          className="flex-1 grid min-h-0"
          style={{ gridTemplateRows: `repeat(${weekCount}, minmax(112px, 1fr))` }}
        >
          {weeks.map((weekDays, wIdx) => {
            const kw = getIsoWeekNumber(weekDays[0]);
            return (
              <div
                key={wIdx}
                className={`grid border-b border-slate-200 dark:border-slate-800 last:border-b-0 min-h-[112px] ${
                  showWeekNumbers ? 'grid-cols-[44px_repeat(7,minmax(0,1fr))]' : 'grid-cols-7'
                }`}
              >
                {showWeekNumbers && (
                  <div className="pt-2 text-center text-xs font-mono tabular-nums text-slate-400 dark:text-slate-500 border-r border-slate-200 dark:border-slate-800 bg-slate-50/40 dark:bg-[#111821]/40">
                    {pad2(kw)}
                  </div>
                )}
                {weekDays.map((day) => {
                  const dayKey = toDateKey(day);
                  const inMonth = day.getMonth() === selectedDate.getMonth();
                  const isToday = isSameDay(day, now);
                  const isSelected = isSameDay(day, selectedDate);
                  const dayEvents = instances.filter(
                    (inst) => inst.start <= endOfDay(day) && inst.end >= startOfDay(day)
                  );
                  const maxVisible = 3;
                  const hiddenCount = Math.max(0, dayEvents.length - maxVisible);

                  return (
                    <div
                      key={dayKey}
                      onClick={() => onSelectDate(day)}
                      onDoubleClick={() => {
                        const s = new Date(day.getFullYear(), day.getMonth(), day.getDate(), 9, 0);
                        const e = new Date(day.getFullYear(), day.getMonth(), day.getDate(), 10, 0);
                        onCreateAtSlot(s, e, false);
                      }}
                      className={`group p-1.5 border-r border-slate-200 dark:border-slate-800 last:border-r-0 flex flex-col min-w-0 transition-colors cursor-pointer ${
                        !inMonth
                          ? 'bg-slate-50/60 dark:bg-[#0B1117]/60'
                          : isSelected
                          ? 'bg-emerald-50/40 dark:bg-emerald-950/20'
                          : 'hover:bg-slate-50 dark:hover:bg-slate-800/30'
                      }`}
                    >
                      <div className="flex items-center justify-between mb-1">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onSelectDate(day);
                            onChangeView('day');
                          }}
                          className={`h-6 min-w-6 px-1.5 rounded-md text-xs font-mono tabular-nums inline-flex items-center justify-center transition-colors cursor-pointer ${
                            isToday
                              ? 'bg-emerald-700 dark:bg-emerald-600 text-white font-semibold'
                              : inMonth
                              ? 'text-slate-800 dark:text-slate-200 hover:bg-slate-200/70 dark:hover:bg-slate-700'
                              : 'text-slate-400 dark:text-slate-600'
                          }`}
                        >
                          {day.getDate()}
                        </button>

                        <button
                          type="button"
                          aria-label={`Termin am ${day.getDate()}. erstellen`}
                          onClick={(e) => {
                            e.stopPropagation();
                            const s = new Date(day.getFullYear(), day.getMonth(), day.getDate(), 10, 0);
                            const end = new Date(day.getFullYear(), day.getMonth(), day.getDate(), 11, 0);
                            onCreateAtSlot(s, end, false);
                          }}
                          className="opacity-0 group-hover:opacity-100 p-0.5 rounded text-slate-400 hover:text-emerald-700 dark:hover:text-emerald-400 transition-opacity cursor-pointer"
                        >
                          <Plus className="w-3.5 h-3.5" />
                        </button>
                      </div>

                      <div className="space-y-1 flex-1 min-w-0">
                        {dayEvents.slice(0, maxVisible).map((inst) => {
                          const color = getColor(inst.calendarId);
                          return (
                            <button
                              key={inst.instanceId}
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onClickEvent(inst.eventId);
                              }}
                              className="w-full text-left px-1.5 py-0.5 rounded text-xs flex items-center gap-1.5 truncate border transition-opacity hover:opacity-90 cursor-pointer"
                              style={{
                                backgroundColor: `${color}16`,
                                borderColor: `${color}3D`,
                              }}
                            >
                              <span
                                className="w-1.5 h-1.5 rounded-full shrink-0"
                                style={{ backgroundColor: color }}
                              />
                              {!inst.allDay && (
                                <span className="font-mono tabular-nums text-[11px] text-slate-600 dark:text-slate-300 shrink-0">
                                  {formatTime(inst.start)}
                                </span>
                              )}
                              <span className="truncate font-medium text-slate-900 dark:text-slate-100">
                                {inst.title}
                              </span>
                            </button>
                          );
                        })}

                        {hiddenCount > 0 && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectDate(day);
                              onChangeView('day');
                            }}
                            className="text-[11px] font-medium text-slate-500 dark:text-slate-400 hover:text-emerald-700 dark:hover:text-emerald-400 px-1.5 cursor-pointer"
                          >
                            +{hiddenCount} weitere
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            );
          })}
        </div>
      </div>
    );
  }

  /* ==================== WEEK & DAY TIMELINE VIEW ==================== */
  if (viewMode === 'week' || viewMode === 'day') {
    const safeStart = Math.max(0, Math.min(22, workdayStartHour));
    const safeEnd = Math.max(safeStart + 1, Math.min(24, workdayEndHour));
    const visibleStartHour = offHoursCollapsed ? safeStart : 0;
    const visibleEndHour = offHoursCollapsed ? safeEnd : 24;
    const visibleStartMin = visibleStartHour * 60;
    const visibleEndMin = visibleEndHour * 60;
    const hours = Array.from(
      { length: visibleEndHour - visibleStartHour },
      (_, i) => visibleStartHour + i
    );
    const COLLAPSED_BAR_HEIGHT = 28;
    const collapsedBarsHeight = offHoursCollapsed
      ? (safeStart > 0 ? COLLAPSED_BAR_HEIGHT : 0) +
        (safeEnd < 24 ? COLLAPSED_BAR_HEIGHT : 0)
      : 0;
    const minGridHeightPx = hours.length * HOUR_HEIGHT;
    const availGridHeightPx =
      offHoursCollapsed && timelineViewportHeight > 0
        ? Math.max(minGridHeightPx, timelineViewportHeight - collapsedBarsHeight)
        : minGridHeightPx;
    const effectiveHourHeight = availGridHeightPx / Math.max(1, hours.length);
    const gridHeightPx = availGridHeightPx;
    const currentMinutesOfDay = now.getHours() * 60 + now.getMinutes();
    const showDescriptionInTimeline =
      viewMode === 'day' ? showDescriptionDay : showDescriptionWeek;

    const dayAllDayEvents = (day: Date) =>
      instances.filter(
        (inst) => inst.allDay && inst.start <= endOfDay(day) && inst.end >= startOfDay(day)
      );

    const dayTimedEvents = (day: Date) =>
      instances.filter((inst) => !inst.allDay && isSameDay(inst.start, day));

    const earlyHiddenCount = offHoursCollapsed
      ? gridDays.reduce((acc, day) => {
          return (
            acc +
            dayTimedEvents(day).filter((inst) => {
              const eMin = isSameDay(inst.start, inst.end)
                ? inst.end.getHours() * 60 + inst.end.getMinutes()
                : 24 * 60;
              return eMin <= safeStart * 60;
            }).length
          );
        }, 0)
      : 0;

    const lateHiddenCount = offHoursCollapsed
      ? gridDays.reduce((acc, day) => {
          return (
            acc +
            dayTimedEvents(day).filter((inst) => {
              const sMin = inst.start.getHours() * 60 + inst.start.getMinutes();
              return sMin >= safeEnd * 60;
            }).length
          );
        }, 0)
      : 0;

    const computePositionedEvents = (dayEvents: ExpandedEventInstance[]) => {
      const sorted = [...dayEvents].sort((a, b) => a.start.getTime() - b.start.getTime());
      const columns: ExpandedEventInstance[][] = [];
      const positioned: {
        inst: ExpandedEventInstance;
        col: number;
        totalCols: number;
        hasConflict: boolean;
      }[] = [];

      for (const inst of sorted) {
        let placedCol = -1;
        for (let c = 0; c < columns.length; c++) {
          const lastInCol = columns[c][columns[c].length - 1];
          if (lastInCol.end.getTime() <= inst.start.getTime()) {
            columns[c].push(inst);
            placedCol = c;
            break;
          }
        }
        if (placedCol === -1) {
          columns.push([inst]);
          placedCol = columns.length - 1;
        }
        const conflicts = findConflictingEvents(sorted, inst.start, inst.end, inst.eventId);
        positioned.push({
          inst,
          col: placedCol,
          totalCols: 1,
          hasConflict: conflicts.length > 0,
        });
      }

      const maxCols = Math.max(1, columns.length);
      return positioned.map((p) => ({
        ...p,
        totalCols: p.hasConflict ? maxCols : 1,
      }));
    };

    const timeline = (
      <div className="flex flex-col flex-1 min-w-0 h-full bg-white dark:bg-[#0F151D]">
        {/* Day columns header */}
        <div
          className="grid border-b border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-[#111821] shrink-0 pr-2"
          style={{
            gridTemplateColumns: `64px repeat(${gridDays.length}, minmax(0, 1fr))`,
          }}
        >
          <div className="py-3 px-2 text-center text-[11px] font-mono text-slate-400 dark:text-slate-500 border-r border-slate-200 dark:border-slate-800 flex items-center justify-center">
            KW {pad2(getIsoWeekNumber(gridDays[0]))}
          </div>
          {gridDays.map((day) => {
            const isToday = isSameDay(day, now);
            const isSelected = isSameDay(day, selectedDate);
            return (
              <button
                key={toDateKey(day)}
                type="button"
                onClick={() => onSelectDate(day)}
                className={`py-2.5 px-3 text-left border-r border-slate-200 dark:border-slate-800 last:border-r-0 transition-colors cursor-pointer ${
                  isSelected && viewMode === 'week'
                    ? 'bg-emerald-50/60 dark:bg-emerald-950/25'
                    : 'hover:bg-slate-100/70 dark:hover:bg-slate-800/40'
                }`}
              >
                <div className="text-xs font-medium text-slate-500 dark:text-slate-400">
                  {GERMAN_WEEKDAYS_SHORT[(day.getDay() + 6) % 7]}
                </div>
                <div className="mt-0.5 flex items-baseline gap-1.5">
                  <span
                    className={`font-mono tabular-nums text-lg font-semibold leading-none ${
                      isToday
                        ? 'text-emerald-700 dark:text-emerald-400'
                        : 'text-slate-900 dark:text-slate-100'
                    }`}
                  >
                    {day.getDate()}
                  </span>
                  {isToday && (
                    <span className="text-[11px] font-medium text-emerald-700 dark:text-emerald-400">
                      Heute
                    </span>
                  )}
                </div>
              </button>
            );
          })}
        </div>

        {/* All-day strip */}
        <div
          className="grid border-b border-slate-200 dark:border-slate-800 bg-slate-50/40 dark:bg-[#111821]/40 shrink-0 pr-2"
          style={{
            gridTemplateColumns: `64px repeat(${gridDays.length}, minmax(0, 1fr))`,
          }}
        >
          <div className="py-2 px-2 text-[11px] text-slate-500 dark:text-slate-400 border-r border-slate-200 dark:border-slate-800 flex items-center justify-end">
            Ganztägig
          </div>
          {gridDays.map((day) => {
            const allDays = dayAllDayEvents(day);
            return (
              <div
                key={`allday_${toDateKey(day)}`}
                className="p-1.5 border-r border-slate-200 dark:border-slate-800 last:border-r-0 space-y-1 min-h-[34px]"
              >
                {allDays.map((inst) => {
                  const color = getColor(inst.calendarId);
                  const descText = inst.description?.trim();
                  return (
                    <button
                      key={inst.instanceId}
                      type="button"
                      onClick={() => onClickEvent(inst.eventId)}
                      className="w-full text-left px-2 py-0.5 rounded text-xs font-medium truncate border cursor-pointer"
                      style={{
                        backgroundColor: `${color}1C`,
                        borderColor: `${color}45`,
                      }}
                    >
                      <span className="text-slate-900 dark:text-slate-100">{inst.title}</span>
                      {showDescriptionInTimeline && descText && (
                        <span className="font-normal text-slate-600 dark:text-slate-300/85">
                          {' '}· {descText}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            );
          })}
        </div>

        {/* Optional strip to re-collapse off-hours when expanded */}
        {!offHoursCollapsed && collapseOffHours && (
          <button
            type="button"
            onClick={() => setOffHoursCollapsed(true)}
            className="w-full px-3 py-1 border-b border-slate-200 dark:border-slate-800 bg-slate-50/80 dark:bg-[#111821] hover:bg-slate-100 dark:hover:bg-slate-800/60 flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400 transition-colors cursor-pointer shrink-0"
          >
            <ChevronDown className="w-3.5 h-3.5" />
            <span>
              Randzeiten (00:00–{pad2(safeStart)}:00 &amp; {pad2(safeEnd)}:00–24:00) wieder einklappen
            </span>
          </button>
        )}

        {/* Scrollable hourly grid */}
        <div
          ref={scrollContainerRef}
          className="flex-1 overflow-y-auto relative"
          style={{ scrollbarGutter: 'stable' }}
        >
          <div className="flex flex-col min-h-full">
            {/* Top collapsed bar (00:00 - workdayStartHour) */}
            {offHoursCollapsed && safeStart > 0 && (
              <button
                type="button"
                onClick={() => setOffHoursCollapsed(false)}
                className="w-full h-7 shrink-0 px-3 border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0B1117] hover:bg-slate-100 dark:hover:bg-slate-800/60 flex items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400 transition-colors cursor-pointer"
              >
                <ChevronRight className="w-3.5 h-3.5 shrink-0" />
                <span className="font-mono tabular-nums">
                  00:00–{pad2(safeStart)}:00
                </span>
                <span>eingeklappt</span>
                {earlyHiddenCount > 0 && (
                  <span className="ml-auto font-mono tabular-nums text-emerald-700 dark:text-emerald-400 font-medium">
                    {earlyHiddenCount} {earlyHiddenCount === 1 ? 'Termin' : 'Termine'} ausbl.
                  </span>
                )}
              </button>
            )}

            <div
              className="grid relative shrink-0"
              style={{
                gridTemplateColumns: `64px repeat(${gridDays.length}, minmax(0, 1fr))`,
                height: `${gridHeightPx}px`,
              }}
            >
              {/* Hour labels column — positioned at exact pixel coordinates */}
              <div
                className="border-r border-slate-200 dark:border-slate-800 relative bg-slate-50/30 dark:bg-[#111821]/30 select-none"
                style={{ height: `${gridHeightPx}px` }}
              >
                {hours.map((h, idx) => (
                  <div
                    key={h}
                    style={{ top: `${idx * effectiveHourHeight}px`, height: `${effectiveHourHeight}px` }}
                    className="absolute inset-x-0 pr-2.5 text-right text-[11px] font-mono tabular-nums text-slate-400 dark:text-slate-500 border-t border-transparent"
                  >
                    <span
                      className={`inline-block leading-none ${
                        idx === 0 ? 'translate-y-1' : '-translate-y-1.5'
                      }`}
                    >
                      {pad2(h)}:00
                    </span>
                  </div>
                ))}
              </div>

              {/* Day columns */}
              {gridDays.map((day) => {
                const timed = computePositionedEvents(dayTimedEvents(day));
                const isToday = isSameDay(day, now);
                return (
                  <div
                    key={`col_${toDateKey(day)}`}
                    style={{ height: `${gridHeightPx}px` }}
                    className="relative border-r border-slate-200 dark:border-slate-800 last:border-r-0"
                  >
                    {/* Hour slots */}
                    {hours.map((h) => {
                      const isWorkHour = h >= safeStart && h < safeEnd;
                      return (
                        <div
                          key={h}
                          onClick={() => {
                            const s = new Date(day.getFullYear(), day.getMonth(), day.getDate(), h, 0);
                            const e = new Date(day.getFullYear(), day.getMonth(), day.getDate(), h + 1, 0);
                            onCreateAtSlot(s, e, false);
                          }}
                          style={{ height: `${effectiveHourHeight}px` }}
                          className={`box-border border-b border-slate-100 dark:border-slate-800/70 transition-colors hover:bg-emerald-50/40 dark:hover:bg-emerald-950/20 cursor-pointer ${
                            isWorkHour ? '' : 'bg-slate-50/50 dark:bg-[#0B1117]/40'
                          }`}
                        />
                      );
                    })}

                    {/* Current time indicator line (1px) */}
                    {isToday &&
                      currentMinutesOfDay >= visibleStartMin &&
                      currentMinutesOfDay <= visibleEndMin && (
                        <div
                          aria-hidden="true"
                          style={{
                            top: `${((currentMinutesOfDay - visibleStartMin) / 60) * effectiveHourHeight}px`,
                          }}
                          className="absolute left-0 right-0 z-20 pointer-events-none flex items-center"
                        >
                          <span className="w-2 h-2 rounded-full bg-rose-600 -ml-1 shrink-0" />
                          <div className="h-[1px] bg-rose-600 w-full" />
                        </div>
                      )}

                    {/* Timed event blocks */}
                    {timed.map(({ inst, col, totalCols, hasConflict }) => {
                      const startMin = inst.start.getHours() * 60 + inst.start.getMinutes();
                      const rawEndMin = isSameDay(inst.start, inst.end)
                        ? inst.end.getHours() * 60 + inst.end.getMinutes()
                        : 24 * 60;
                      const endMin = Math.min(24 * 60, Math.max(startMin + 25, rawEndMin));
                      if (endMin <= visibleStartMin || startMin >= visibleEndMin) {
                        return null;
                      }
                      const drawStart = Math.max(visibleStartMin, startMin);
                      const drawEnd = Math.min(visibleEndMin, endMin);
                      const topPx = ((drawStart - visibleStartMin) / 60) * effectiveHourHeight;
                      const heightPx = Math.max(
                        20,
                        ((drawEnd - drawStart) / 60) * effectiveHourHeight - 2
                      );
                      const widthPct = 100 / totalCols;
                      const leftPct = col * widthPct;
                      const color = getColor(inst.calendarId);
                      const descText = inst.description?.trim() || '';
                      const showDescBlock = showDescriptionInTimeline && descText.length > 0;
                      const showSeparateDesc = showDescBlock && heightPx >= 44;
                      const showInlineDesc = showDescBlock && !showSeparateDesc && heightPx >= 28;

                      return (
                        <button
                          key={inst.instanceId}
                          type="button"
                          title={
                            descText
                              ? `${inst.title} (${formatTime(inst.start)}–${formatTime(inst.end)})\n${descText}`
                              : `${inst.title} (${formatTime(inst.start)}–${formatTime(inst.end)})`
                          }
                          onClick={(e) => {
                            e.stopPropagation();
                            onClickEvent(inst.eventId);
                          }}
                          style={{
                            top: `${topPx}px`,
                            height: `${heightPx}px`,
                            left: `calc(${leftPct}% + 3px)`,
                            width: `calc(${widthPct}% - 6px)`,
                            backgroundColor: `${color}1C`,
                            borderColor: hasConflict ? '#D97706' : `${color}55`,
                          }}
                          className={`absolute z-10 rounded border px-1.5 py-0.5 text-left overflow-hidden flex flex-col transition-shadow hover:shadow-sm cursor-pointer focus-visible:outline-2 focus-visible:outline-emerald-600 ${
                            showSeparateDesc ? 'justify-start pt-1' : 'justify-center'
                          }`}
                        >
                          <div className="flex items-center gap-1 min-w-0 shrink-0">
                            <span
                              className="w-1.5 h-1.5 rounded-full shrink-0"
                              style={{ backgroundColor: color }}
                            />
                            <span className="text-[11px] font-semibold leading-tight text-slate-900 dark:text-slate-100 truncate">
                              {inst.title}
                            </span>
                            {hasConflict && (
                              <span title="Zeitlicher Konflikt erkannt" className="shrink-0 text-amber-600 dark:text-amber-400">
                                <AlertTriangle className="w-3 h-3" />
                              </span>
                            )}
                          </div>
                          {(heightPx >= 32 || showInlineDesc) && (
                            <div className="text-[10px] font-mono tabular-nums leading-tight text-slate-600 dark:text-slate-300 truncate mt-0.5 shrink-0">
                              {formatTime(inst.start)}–{formatTime(inst.end)}
                              {showInlineDesc
                                ? ` · ${descText}`
                                : inst.location
                                ? ` · ${inst.location}`
                                : ''}
                            </div>
                          )}
                          {showSeparateDesc && (
                            <div className="text-[10px] leading-snug text-slate-600/95 dark:text-slate-300/85 mt-0.5 line-clamp-3 break-words">
                              {descText}
                            </div>
                          )}
                        </button>
                      );
                    })}
                  </div>
                );
              })}
            </div>

            {/* Bottom collapsed bar (workdayEndHour - 24:00) */}
            {offHoursCollapsed && safeEnd < 24 && (
              <button
                type="button"
                onClick={() => setOffHoursCollapsed(false)}
                className="w-full h-7 shrink-0 mt-auto px-3 border-t border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0B1117] hover:bg-slate-100 dark:hover:bg-slate-800/60 flex items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400 transition-colors cursor-pointer"
              >
                <ChevronRight className="w-3.5 h-3.5 shrink-0" />
                <span className="font-mono tabular-nums">
                  {pad2(safeEnd)}:00–24:00
                </span>
                <span>eingeklappt</span>
                {lateHiddenCount > 0 && (
                  <span className="ml-auto font-mono tabular-nums text-emerald-700 dark:text-emerald-400 font-medium">
                    {lateHiddenCount} {lateHiddenCount === 1 ? 'Termin' : 'Termine'} ausbl.
                  </span>
                )}
              </button>
            )}
          </div>
        </div>
      </div>
    );

    if (viewMode === 'week') {
      return timeline;
    }

    // Day view: Timeline + Right Free-Slot & Summary Rail
    const selectedDayEvents = instances;
    return (
      <div className="flex flex-col xl:flex-row h-full min-h-0">
        <div className="flex-1 min-w-0 h-full">{timeline}</div>
        <aside className="w-full xl:w-[320px] shrink-0 border-t xl:border-t-0 xl:border-l border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-[#111821] p-5 overflow-y-auto space-y-6">
          <div>
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Tagesübersicht
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              {formatGermanDate(selectedDate)} · {selectedDayEvents.length}{' '}
              {selectedDayEvents.length === 1 ? 'Termin' : 'Termine'}
            </p>
          </div>

          {/* Free Slot Finder */}
          <div className="pt-4 border-t border-slate-200 dark:border-slate-800 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-sm font-semibold text-slate-900 dark:text-slate-100">
                <Sparkles className="w-4 h-4 text-emerald-700 dark:text-emerald-400" />
                <span>Freie Zeitfenster</span>
              </div>
              <select
                aria-label="Gewünschte Dauer"
                value={freeSlotDuration}
                onChange={(e) => setFreeSlotDuration(Number(e.target.value))}
                className="text-xs font-mono tabular-nums px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
              >
                <option value={30}>30 Min.</option>
                <option value={45}>45 Min.</option>
                <option value={60}>60 Min.</option>
                <option value={90}>90 Min.</option>
              </select>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Konfliktfreie Slots zwischen {pad2(workdayStartHour)}:00 und {pad2(workdayEndHour)}:00 Uhr.
            </p>
            <div className="space-y-2">
              {freeSlots.map((slot, i) => (
                <button
                  key={i}
                  type="button"
                  onClick={() => onCreateAtSlot(slot.start, slot.end, false)}
                  className="w-full flex items-center justify-between px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0F151D] hover:border-emerald-600 dark:hover:border-emerald-500 text-left transition-colors cursor-pointer"
                >
                  <div>
                    <div className="text-xs font-medium text-slate-900 dark:text-slate-100">
                      {formatShortGermanDate(slot.start)}
                    </div>
                    <div className="text-xs font-mono tabular-nums text-slate-500 dark:text-slate-400">
                      {formatTime(slot.start)} – {formatTime(slot.end)}
                    </div>
                  </div>
                  <span className="text-xs font-medium text-emerald-700 dark:text-emerald-400 whitespace-nowrap">
                    Buchen
                  </span>
                </button>
              ))}
              {freeSlots.length === 0 && (
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Keine freien Zeitfenster im gewählten Zeitraum verfügbar.
                </p>
              )}
            </div>
          </div>
        </aside>
      </div>
    );
  }

  /* ==================== AGENDA VIEW ==================== */
  const filteredInstances = instances.filter((inst) => {
    if (!agendaQuery.trim()) return true;
    const q = agendaQuery.toLowerCase();
    return (
      inst.title.toLowerCase().includes(q) ||
      (inst.location || '').toLowerCase().includes(q) ||
      (inst.description || '').toLowerCase().includes(q)
    );
  });

  const groupedByDay = new Map<string, ExpandedEventInstance[]>();
  for (const inst of filteredInstances) {
    const k = toDateKey(inst.start);
    const list = groupedByDay.get(k) || [];
    list.push(inst);
    groupedByDay.set(k, list);
  }

  return (
    <div
      className="h-full overflow-y-auto bg-white dark:bg-[#0F151D] p-6 pr-8"
      style={{ scrollbarGutter: 'stable' }}
    >
      <div className="max-w-4xl mx-auto space-y-6">
        {/* Search & filter header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-200 dark:border-slate-800">
          <div>
            <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
              Agenda der nächsten 45 Tage
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Ab {formatGermanDate(selectedDate, false)} · {filteredInstances.length} sichtbare Einträge
            </p>
          </div>
          <div className="relative w-full sm:w-72">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={agendaQuery}
              onChange={(e) => setAgendaQuery(e.target.value)}
              placeholder="Termine, Orte, Notizen durchsuchen…"
              className="w-full pl-9 pr-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:border-emerald-600"
            />
          </div>
        </div>

        {groupedByDay.size === 0 ? (
          <div className="py-16 text-center space-y-3">
            <CalendarIcon className="w-8 h-8 text-slate-400 mx-auto" />
            <p className="text-sm font-medium text-slate-700 dark:text-slate-300">
              Keine Termine für diese Auswahl gefunden
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Passen Sie den Suchbegriff oder die Kalenderfilter an oder erstellen Sie einen neuen Termin.
            </p>
            <button
              type="button"
              onClick={() => {
                const s = new Date(selectedDate.getFullYear(), selectedDate.getMonth(), selectedDate.getDate(), 10, 0);
                const e = new Date(selectedDate.getFullYear(), selectedDate.getMonth(), selectedDate.getDate(), 11, 0);
                onCreateAtSlot(s, e, false);
              }}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-sm font-medium transition-colors cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              <span>Termin erstellen</span>
            </button>
          </div>
        ) : (
          <div className="space-y-6">
            {Array.from(groupedByDay.entries()).map(([dateKey, dayList]) => {
              const firstDate = dayList[0].start;
              const isToday = isSameDay(firstDate, now);
              return (
                <section
                  key={dateKey}
                  className={
                    isToday
                      ? 'space-y-2 rounded-lg border border-emerald-600/45 dark:border-emerald-500/45 border-l-4 border-l-emerald-600 dark:border-l-emerald-500 bg-emerald-50/60 dark:bg-emerald-950/25 p-4'
                      : 'space-y-2'
                  }
                >
                  <div
                    className={`flex items-center gap-2 pb-1.5 border-b ${
                      isToday
                        ? 'border-emerald-200/80 dark:border-emerald-800/60'
                        : 'border-slate-100 dark:border-slate-800/80'
                    }`}
                  >
                    <h3
                      className={`text-sm font-semibold ${
                        isToday
                          ? 'text-emerald-800 dark:text-emerald-300'
                          : 'text-slate-900 dark:text-slate-100'
                      }`}
                    >
                      {formatGermanDate(firstDate)}
                    </h3>
                    {isToday && (
                      <span className="px-2 py-0.5 rounded text-[11px] font-semibold bg-emerald-700 dark:bg-emerald-600 text-white">
                        Heute
                      </span>
                    )}
                    <span
                      className={`text-xs font-mono tabular-nums ml-auto shrink-0 whitespace-nowrap ${
                        isToday
                          ? 'font-semibold text-emerald-700 dark:text-emerald-400'
                          : 'text-slate-400 dark:text-slate-500'
                      }`}
                    >
                      {formatIsoWeekWithYear(firstDate)}
                    </span>
                  </div>

                  <div className="divide-y divide-slate-100 dark:divide-slate-800/70">
                    {dayList.map((inst) => {
                      const src = sourceMap.get(inst.calendarId);
                      const color = src?.color || '#1E8E5A';
                      return (
                        <button
                          key={inst.instanceId}
                          type="button"
                          onClick={() => onClickEvent(inst.eventId)}
                          className="w-full py-3 px-2 -mx-2 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-800/40 flex flex-col sm:flex-row sm:items-start gap-2 sm:gap-5 text-left transition-colors cursor-pointer"
                        >
                          <div className="w-32 shrink-0 flex items-center gap-2 sm:pt-0.5">
                            <span
                              className="w-2.5 h-2.5 rounded-full shrink-0"
                              style={{ backgroundColor: color }}
                            />
                            <span className="text-xs font-mono tabular-nums text-slate-600 dark:text-slate-300">
                              {inst.allDay
                                ? 'Ganztägig'
                                : `${formatTime(inst.start)}–${formatTime(inst.end)}`}
                            </span>
                          </div>

                          <div className="flex-1 min-w-0">
                            <div className="text-sm font-medium text-slate-900 dark:text-slate-100 truncate">
                              {inst.title}
                            </div>
                            <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-slate-500 dark:text-slate-400">
                              <span>{src?.name || 'Kalender'}</span>
                              <span aria-hidden="true">·</span>
                              <span className="inline-flex items-center gap-1">
                                <Clock className="w-3 h-3" />
                                {formatDuration(inst.start, inst.end, inst.allDay)}
                              </span>
                              {inst.location && (
                                <>
                                  <span aria-hidden="true">·</span>
                                  <span className="inline-flex items-center gap-1 truncate max-w-[220px]">
                                    <MapPin className="w-3 h-3 shrink-0" />
                                    {inst.location}
                                  </span>
                                </>
                              )}
                              {inst.isRecurring && (
                                <>
                                  <span aria-hidden="true">·</span>
                                  <span className="inline-flex items-center gap-1">
                                    <Repeat className="w-3 h-3" />
                                    {formatRecurrenceLabel(inst.recurrence)}
                                  </span>
                                </>
                              )}
                              {inst.reminderMinutes !== undefined && (
                                <>
                                  <span aria-hidden="true">·</span>
                                  <span className="inline-flex items-center gap-1">
                                    <Bell className="w-3 h-3" />
                                    {formatReminderLabel(inst.reminderMinutes)}
                                  </span>
                                </>
                              )}
                            </div>
                            {showDescriptionAgenda && inst.description?.trim() && (
                              <p className="mt-1.5 text-xs leading-relaxed text-slate-600 dark:text-slate-300/90 whitespace-pre-line">
                                {inst.description.trim()}
                              </p>
                            )}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </section>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
