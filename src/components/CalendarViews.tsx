import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bell,
  Calendar as CalendarIcon,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock,
  Flower2,
  Leaf,
  MapPin,
  Plus,
  Repeat,
  Search,
  Snowflake,
  Sparkles,
  Sun,
} from 'lucide-react';
import {
  CalendarEvent,
  CalendarSource,
  CalendarViewMode,
  ExpandedEventInstance,
  WeatherAlert,
  WeatherDailyForecast,
  WeatherUnit,
} from '../types/clockenstein';
import { formatTemp, getMoonPhaseInfo, getWmoWeatherMeta } from '../utils/weatherService';
import { MoonPhaseIcon, WeatherIcon } from './WeatherIcon';
import {
  addDays,
  CalendarSpecialMarker,
  endOfDay,
  expandEventsInRange,
  findConflictingEvents,
  findNextFreeSlots,
  formatDuration,
  formatGermanDate,
  formatIsoWeekWithYear,
  formatRecurrenceLabel,
  formatReminderLabel,
  formatTime,
  GERMAN_MONTHS,
  GERMAN_WEEKDAYS_FULL,
  GERMAN_WEEKDAYS_SHORT,
  getCalendarMarkersByDateKey,
  getIsoWeekNumber,
  getMonthGridDays,
  isLeapYear,
  isSameDay,
  pad2,
  parseLocalDateTime,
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
  showMoonPhasesInMonth?: boolean;
  showLeapYearInYear?: boolean;
  showDstChanges?: boolean;
  showSeasons?: boolean;
  moonLatitude?: number;
  workdayStartHour: number;
  workdayEndHour: number;
  collapseOffHours: boolean;
  collapseWeekend: boolean;
  showDescriptionDay: boolean;
  showDescriptionWeek: boolean;
  showDescriptionAgenda: boolean;
  onSelectDate: (date: Date) => void;
  onChangeView: (mode: CalendarViewMode) => void;
  onClickEvent: (eventId: string) => void;
  onCreateAtSlot: (start: Date, end: Date, allDay?: boolean) => void;
  onMoveEvent: (eventId: string, newStart: Date, newEnd: Date, newAllDay?: boolean) => void;
  weatherDailyByDate?: Record<string, WeatherDailyForecast>;
  weatherAlertsByDate?: Record<string, WeatherAlert[]>;
  weatherUnit?: WeatherUnit;
  onOpenWeatherForDate?: (dateKey: string) => void;
}

interface TimelineDragState {
  eventId: string;
  title: string;
  color: string;
  origStart: Date;
  origEnd: Date;
  durationMin: number;
  startClientX: number;
  startClientY: number;
  pointerOffsetY: number;
  active: boolean;
  targetDayIdx: number;
  targetStartMin: number;
}

const HOUR_HEIGHT = 40; // px per hour in Week/Day grids (1/3 kompakter)

export const CalendarViews: React.FC<CalendarViewsProps> = ({
  viewMode,
  selectedDate,
  events,
  sources,
  showWeekNumbers,
  showMoonPhasesInMonth = false,
  showLeapYearInYear = false,
  showDstChanges = false,
  showSeasons = false,
  moonLatitude,
  workdayStartHour,
  workdayEndHour,
  collapseOffHours,
  collapseWeekend,
  showDescriptionDay,
  showDescriptionWeek,
  showDescriptionAgenda,
  onSelectDate,
  onChangeView,
  onClickEvent,
  onCreateAtSlot,
  onMoveEvent,
  weatherDailyByDate,
  weatherAlertsByDate,
  weatherUnit = 'celsius',
  onOpenWeatherForDate,
}) => {
  const [agendaQuery, setAgendaQuery] = useState('');
  const [freeSlotDuration, setFreeSlotDuration] = useState(60);
  const [now, setNow] = useState(() => new Date());
  const [yearCols, setYearCols] = useState<number>(4);
  const [timelineViewportHeight, setTimelineViewportHeight] = useState<number>(0);
  const [offHoursCollapsed, setOffHoursCollapsed] = useState<boolean>(collapseOffHours);
  const [weekendCollapsed, setWeekendCollapsed] = useState<boolean>(collapseWeekend);
  const [collapseProgress, setCollapseProgress] = useState<number>(collapseOffHours ? 1 : 0);
  const collapseProgressRef = useRef<number>(collapseOffHours ? 1 : 0);
  const collapseAnchorRef = useRef<'top' | 'bottom' | 'default'>('default');
  const [dragOverDayKey, setDragOverDayKey] = useState<string | null>(null);
  const [dragOverAllDayKey, setDragOverAllDayKey] = useState<string | null>(null);
  const [timelineDrag, setTimelineDrag] = useState<TimelineDragState | null>(null);
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const timelineGridRef = useRef<HTMLDivElement | null>(null);
  const yearContainerRef = useRef<HTMLDivElement | null>(null);
  const timelineDragRef = useRef<TimelineDragState | null>(null);
  const suppressNextClickRef = useRef<boolean>(false);
  const timelineMetricsRef = useRef<{
    gridDays: Date[];
    visibleStartMin: number;
    visibleEndMin: number;
    yToMinute: (y: number) => number;
  }>({
    gridDays: [],
    visibleStartMin: 0,
    visibleEndMin: 24 * 60,
    yToMinute: (y: number) => (y / HOUR_HEIGHT) * 60,
  });

  useEffect(() => {
    collapseAnchorRef.current = 'default';
    setOffHoursCollapsed(collapseOffHours);
  }, [collapseOffHours]);

  useEffect(() => {
    setWeekendCollapsed(collapseWeekend);
  }, [collapseWeekend]);

  // Smooth 500ms slide animation when collapsing or expanding off-hours
  useEffect(() => {
    const target = offHoursCollapsed ? 1 : 0;
    const from = collapseProgressRef.current;
    if (Math.abs(target - from) < 0.001) {
      collapseProgressRef.current = target;
      setCollapseProgress(target);
      return;
    }

    const reducedMotion =
      typeof window !== 'undefined' &&
      window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reducedMotion) {
      collapseProgressRef.current = target;
      setCollapseProgress(target);
      return;
    }

    const durationMs = 500;
    const startTs = performance.now();
    const scrollEl = scrollContainerRef.current;
    const startScrollTop = scrollEl ? scrollEl.scrollTop : 0;
    const anchor = collapseAnchorRef.current;
    let targetScrollTop = 0;
    if (!offHoursCollapsed) {
      if (anchor === 'top') {
        targetScrollTop = 0;
      } else if (anchor === 'bottom') {
        const fullHeight = 24 * HOUR_HEIGHT;
        const viewportH = scrollEl ? scrollEl.clientHeight : 600;
        targetScrollTop = Math.max(0, fullHeight - viewportH);
      } else {
        targetScrollTop = Math.max(
          0,
          (Math.max(0, Math.min(22, workdayStartHour)) - 1) * HOUR_HEIGHT
        );
      }
    }
    let rafId = 0;

    const easeInOutCubic = (t: number) =>
      t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;

    const step = (nowTs: number) => {
      const elapsed = Math.max(0, nowTs - startTs);
      const rawT = Math.min(1, elapsed / durationMs);
      const eased = easeInOutCubic(rawT);
      const nextProgress = from + (target - from) * eased;
      collapseProgressRef.current = nextProgress;
      setCollapseProgress(nextProgress);
      if (scrollEl && (viewMode === 'week' || viewMode === 'day')) {
        scrollEl.scrollTop = startScrollTop + (targetScrollTop - startScrollTop) * eased;
      }
      if (rawT < 1) {
        rafId = window.requestAnimationFrame(step);
      } else {
        collapseProgressRef.current = target;
        setCollapseProgress(target);
      }
    };

    rafId = window.requestAnimationFrame(step);
    return () => window.cancelAnimationFrame(rafId);
  }, [offHoursCollapsed, workdayStartHour, viewMode]);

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
  }, [viewMode, workdayStartHour]);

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

  const specialMarkersByDateKey = useMemo(() => {
    if (!showDstChanges && !showSeasons) {
      return new Map<string, CalendarSpecialMarker[]>();
    }
    const years: number[] = [];
    for (let y = rangeStart.getFullYear(); y <= rangeEnd.getFullYear(); y += 1) {
      years.push(y);
    }
    const southernHemisphere = moonLatitude !== undefined && moonLatitude < 0;
    return getCalendarMarkersByDateKey(years, showDstChanges, showSeasons, southernHemisphere);
  }, [rangeStart, rangeEnd, showDstChanges, showSeasons, moonLatitude]);

  const renderSpecialMarkerIcon = (marker: CalendarSpecialMarker, className = 'w-3 h-3 shrink-0') => {
    if (marker.kind === 'dst') {
      return <Clock className={className} style={{ color: marker.color }} />;
    }
    if (marker.subkind === 'spring') {
      return <Flower2 className={className} style={{ color: marker.color }} />;
    }
    if (marker.subkind === 'summer') {
      return <Sun className={className} style={{ color: marker.color }} />;
    }
    if (marker.subkind === 'autumn') {
      return <Leaf className={className} style={{ color: marker.color }} />;
    }
    return <Snowflake className={className} style={{ color: marker.color }} />;
  };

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

  const isEventLocked = (calId: string) => {
    const src = sourceMap.get(calId);
    return Boolean(src?.readOnly || src?.syncStatus === 'offline_readonly');
  };

  const handleDropEventOnDay = (
    eventId: string,
    targetDay: Date,
    forceAllDay = false
  ) => {
    const ev = events.find((item) => item.id === eventId);
    if (!ev || isEventLocked(ev.calendarId)) return;
    const origStart = parseLocalDateTime(ev.start);
    const origEnd = parseLocalDateTime(ev.end);
    const allDay = forceAllDay ? true : ev.allDay;
    if (allDay) {
      const spanDays = Math.max(
        0,
        Math.round(
          (startOfDay(origEnd).getTime() - startOfDay(origStart).getTime()) / 86400000
        )
      );
      const newStart = new Date(targetDay.getFullYear(), targetDay.getMonth(), targetDay.getDate(), 0, 0);
      const endDay = addDays(targetDay, spanDays);
      const newEnd = new Date(endDay.getFullYear(), endDay.getMonth(), endDay.getDate(), 23, 59);
      onMoveEvent(eventId, newStart, newEnd, true);
    } else {
      const durationMs = Math.max(15 * 60000, origEnd.getTime() - origStart.getTime());
      const newStart = new Date(
        targetDay.getFullYear(),
        targetDay.getMonth(),
        targetDay.getDate(),
        origStart.getHours(),
        origStart.getMinutes()
      );
      const newEnd = new Date(newStart.getTime() + durationMs);
      onMoveEvent(eventId, newStart, newEnd, false);
    }
  };

  const hasActiveTimelineDrag = timelineDrag !== null;
  useEffect(() => {
    if (!hasActiveTimelineDrag) return;

    const onPointerMove = (e: PointerEvent) => {
      const d = timelineDragRef.current;
      const gridEl = timelineGridRef.current;
      if (!d || !gridEl) return;

      let active = d.active;
      if (!active) {
        if (Math.hypot(e.clientX - d.startClientX, e.clientY - d.startClientY) < 6) {
          return;
        }
        active = true;
      }

      const rect = gridEl.getBoundingClientRect();
      const { gridDays: daysList, visibleStartMin, visibleEndMin, yToMinute } =
        timelineMetricsRef.current;
      if (daysList.length === 0) return;

      const axisWidth = 64;
      const colAreaWidth = Math.max(1, rect.width - axisWidth);
      const rawCol = Math.floor(((e.clientX - (rect.left + axisWidth)) / colAreaWidth) * daysList.length);
      const targetDayIdx = Math.max(0, Math.min(daysList.length - 1, rawCol));

      const rawY = e.clientY - rect.top - d.pointerOffsetY;
      const rawMin = yToMinute(rawY);
      const snapped = Math.round(rawMin / 15) * 15;
      const maxStart = Math.max(visibleStartMin, visibleEndMin - 15);
      const targetStartMin = Math.max(visibleStartMin, Math.min(maxStart, snapped));

      if (
        d.active !== active ||
        d.targetDayIdx !== targetDayIdx ||
        d.targetStartMin !== targetStartMin
      ) {
        const next: TimelineDragState = {
          ...d,
          active,
          targetDayIdx,
          targetStartMin,
        };
        timelineDragRef.current = next;
        setTimelineDrag(next);
      }
    };

    const finishDrag = (commit: boolean) => {
      const d = timelineDragRef.current;
      timelineDragRef.current = null;
      setTimelineDrag(null);
      if (!d) return;

      if (d.active) {
        suppressNextClickRef.current = true;
        window.setTimeout(() => {
          suppressNextClickRef.current = false;
        }, 50);

        if (commit) {
          const { gridDays: daysList } = timelineMetricsRef.current;
          const targetDay = daysList[Math.max(0, Math.min(daysList.length - 1, d.targetDayIdx))];
          if (targetDay) {
            const sh = Math.floor(d.targetStartMin / 60);
            const sm = d.targetStartMin % 60;
            const newStart = new Date(
              targetDay.getFullYear(),
              targetDay.getMonth(),
              targetDay.getDate(),
              sh,
              sm
            );
            let newEnd = new Date(newStart.getTime() + d.durationMin * 60000);
            const dayLimit = new Date(
              targetDay.getFullYear(),
              targetDay.getMonth(),
              targetDay.getDate(),
              23,
              59
            );
            if (isSameDay(d.origStart, d.origEnd) && newEnd > dayLimit) {
              newEnd = dayLimit;
            }
            if (
              newStart.getTime() !== d.origStart.getTime() ||
              newEnd.getTime() !== d.origEnd.getTime()
            ) {
              onMoveEvent(d.eventId, newStart, newEnd, false);
            }
          }
        }
      }
    };

    const onPointerUp = () => finishDrag(true);
    const onPointerCancel = () => finishDrag(false);

    window.addEventListener('pointermove', onPointerMove);
    window.addEventListener('pointerup', onPointerUp);
    window.addEventListener('pointercancel', onPointerCancel);
    return () => {
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerup', onPointerUp);
      window.removeEventListener('pointercancel', onPointerCancel);
    };
  }, [hasActiveTimelineDrag, onMoveEvent]);

  /* ==================== YEAR VIEW ==================== */
  if (viewMode === 'year') {
    const year = selectedDate.getFullYear();
    const showLeapBanner = showLeapYearInYear && isLeapYear(year);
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
      <div className="h-full w-full flex flex-col overflow-hidden bg-white dark:bg-[#0F151D]">
        {showLeapBanner && (
          <div className="shrink-0 flex items-center justify-between gap-3 px-4 py-2 border-b border-emerald-600/30 dark:border-emerald-500/35 bg-emerald-50/80 dark:bg-emerald-950/35">
            <div className="flex items-center gap-2 min-w-0 text-xs text-slate-700 dark:text-slate-200">
              <CalendarIcon className="w-4 h-4 text-emerald-700 dark:text-emerald-400 shrink-0" />
              <span className="font-semibold text-emerald-800 dark:text-emerald-300 shrink-0">
                Schaltjahr {year}
              </span>
              <span className="text-slate-500 dark:text-slate-400 truncate">
                · 366 Tage · Zusätzlicher Schalttag am 29. Februar
              </span>
            </div>
            <button
              type="button"
              onClick={() => {
                onSelectDate(new Date(year, 1, 29));
                onChangeView('day');
              }}
              className="shrink-0 px-2.5 py-1 rounded text-xs font-medium text-emerald-800 dark:text-emerald-300 hover:bg-emerald-200/60 dark:hover:bg-emerald-900/50 transition-colors cursor-pointer"
            >
              29. Feb. öffnen
            </button>
          </div>
        )}
        <div
          ref={yearContainerRef}
          className="flex-1 min-h-0 w-full overflow-y-auto overflow-x-hidden p-3 lg:p-4"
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
              const monthSpecials: { day: Date; marker: CalendarSpecialMarker }[] = [];
              for (let d = 1; d <= daysInMonth; d += 1) {
                const dObj = new Date(year, monthIdx, d);
                const ms = specialMarkersByDateKey.get(toDateKey(dObj));
                if (ms) {
                  for (const m of ms) {
                    monthSpecials.push({ day: dObj, marker: m });
                  }
                }
              }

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
                            const daySpecials = specialMarkersByDateKey.get(key) || [];
                            const isToday = isSameDay(day, now);
                            const isSelected = isSameDay(day, selectedDate);
                            const isWeekend = idx >= 5;
                            const dotColor =
                              dayEvs.length > 0
                                ? getColor(dayEvs[0].calendarId)
                                : daySpecials.length > 0
                                ? daySpecials[0].color
                                : undefined;

                            const tooltipParts = [`${formatGermanDate(day)} · KW ${kw}`];
                            if (dayEvs.length > 0) {
                              tooltipParts.push(
                                `${dayEvs.length} ${dayEvs.length === 1 ? 'Termin' : 'Termine'}`
                              );
                            }
                            for (const sp of daySpecials) {
                              tooltipParts.push(sp.detail);
                            }

                            return (
                              <button
                                key={key}
                                type="button"
                                title={tooltipParts.join('\n')}
                                onClick={() => {
                                  onSelectDate(day);
                                  onChangeView('day');
                                }}
                                style={
                                  !isToday && !isSelected && daySpecials.length > 0
                                    ? {
                                        backgroundColor: `color-mix(in srgb, ${daySpecials[0].color} 16%, transparent)`,
                                        boxShadow: `inset 0 0 0 1px color-mix(in srgb, ${daySpecials[0].color} 45%, transparent)`,
                                      }
                                    : undefined
                                }
                                className={`relative h-full w-full min-h-[24px] rounded text-[11px] font-mono tabular-nums flex flex-col items-center justify-center transition-colors cursor-pointer ${
                                  isToday
                                    ? 'bg-emerald-700 dark:bg-emerald-600 text-white font-semibold'
                                    : isSelected
                                    ? 'bg-emerald-100 dark:bg-emerald-950/60 text-emerald-900 dark:text-emerald-200 ring-1 ring-emerald-600/50 font-semibold'
                                    : daySpecials.length > 0
                                    ? 'text-slate-900 dark:text-slate-100 font-semibold hover:brightness-95 dark:hover:brightness-110'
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

                  {monthSpecials.length > 0 && (
                    <div className="mt-1.5 pt-1.5 border-t border-slate-200/80 dark:border-slate-800 space-y-0.5 shrink-0">
                      {monthSpecials.map(({ day: mDay, marker }, spIdx) => (
                        <button
                          key={`${marker.dateKey}_${marker.subkind}_${spIdx}`}
                          type="button"
                          title={marker.detail}
                          onClick={() => {
                            onSelectDate(mDay);
                            onChangeView('day');
                          }}
                          className="w-full flex items-center gap-1.5 px-1 py-0.5 rounded text-left text-[11px] text-slate-700 dark:text-slate-300 hover:bg-slate-200/60 dark:hover:bg-slate-800/70 transition-colors cursor-pointer"
                        >
                          {renderSpecialMarkerIcon(marker, 'w-3 h-3 shrink-0')}
                          <span className="font-mono tabular-nums font-semibold shrink-0">
                            {pad2(mDay.getDate())}.
                          </span>
                          <span className="truncate">{marker.shortLabel}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </section>
              );
            })}
          </div>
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
          {GERMAN_WEEKDAYS_FULL.map((wd, i) => (
            <div
              key={wd}
              className={`py-2.5 px-3 text-xs font-semibold truncate border-r border-slate-200/70 dark:border-slate-800/70 last:border-r-0 ${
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

                  const isDropHovered = dragOverDayKey === dayKey;
                  return (
                    <div
                      key={dayKey}
                      onClick={() => onSelectDate(day)}
                      onDoubleClick={() => {
                        const s = new Date(day.getFullYear(), day.getMonth(), day.getDate(), 9, 0);
                        const e = new Date(day.getFullYear(), day.getMonth(), day.getDate(), 10, 0);
                        onCreateAtSlot(s, e, false);
                      }}
                      onDragOver={(e) => {
                        e.preventDefault();
                        e.dataTransfer.dropEffect = 'move';
                        if (dragOverDayKey !== dayKey) setDragOverDayKey(dayKey);
                      }}
                      onDragLeave={(e) => {
                        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                          setDragOverDayKey((prev) => (prev === dayKey ? null : prev));
                        }
                      }}
                      onDrop={(e) => {
                        e.preventDefault();
                        setDragOverDayKey(null);
                        const evId = e.dataTransfer.getData('text/plain');
                        if (evId) handleDropEventOnDay(evId, day, false);
                      }}
                      className={`group p-1.5 border-r border-slate-200 dark:border-slate-800 last:border-r-0 flex flex-col min-w-0 transition-colors cursor-pointer ${
                        isDropHovered
                          ? 'ring-2 ring-inset ring-emerald-500 bg-emerald-50/70 dark:bg-emerald-950/35'
                          : !inMonth
                          ? 'bg-slate-50/60 dark:bg-[#0B1117]/60'
                          : isSelected
                          ? 'bg-emerald-50/40 dark:bg-emerald-950/20'
                          : 'hover:bg-slate-50 dark:hover:bg-slate-800/30'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1 mb-1">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onSelectDate(day);
                            onChangeView('day');
                          }}
                          className={`h-6 min-w-6 px-1.5 rounded-md text-xs font-mono tabular-nums inline-flex items-center justify-center transition-colors cursor-pointer shrink-0 ${
                            isToday
                              ? 'bg-emerald-700 dark:bg-emerald-600 text-white font-semibold'
                              : inMonth
                              ? 'text-slate-800 dark:text-slate-200 hover:bg-slate-200/70 dark:hover:bg-slate-700'
                              : 'text-slate-400 dark:text-slate-600'
                          }`}
                        >
                          {day.getDate()}
                        </button>

                        <div className="flex items-center gap-1 min-w-0">
                          {weatherDailyByDate?.[dayKey] && (() => {
                            const wDay = weatherDailyByDate[dayKey];
                            const wMeta = getWmoWeatherMeta(wDay.weatherCode, true);
                            const hasAlert = (weatherAlertsByDate?.[dayKey]?.length || 0) > 0;
                            return (
                              <button
                                type="button"
                                title={`${wMeta.label} · ${formatTemp(wDay.tempMax, weatherUnit)} / ${formatTemp(wDay.tempMin, weatherUnit)}${wDay.precipitationProbabilityMax >= 30 ? ` · Regen ${Math.round(wDay.precipitationProbabilityMax)}%` : ''}`}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  onOpenWeatherForDate?.(dayKey);
                                }}
                                className="inline-flex items-center gap-1 px-1 py-0.5 rounded text-[10px] font-mono tabular-nums text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-700/70 transition-colors cursor-pointer"
                              >
                                {hasAlert && (
                                  <AlertTriangle className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400 shrink-0" />
                                )}
                                <WeatherIcon iconKey={wMeta.iconKey} className="w-5 h-5 shrink-0" />
                                <span className="font-medium text-slate-800 dark:text-slate-200">
                                  {formatTemp(wDay.tempMax, weatherUnit, false)}
                                </span>
                                <span className="hidden xl:inline text-slate-400 dark:text-slate-500">
                                  /{formatTemp(wDay.tempMin, weatherUnit, false)}
                                </span>
                              </button>
                            );
                          })()}

                          <button
                            type="button"
                            aria-label={`Termin am ${day.getDate()}. erstellen`}
                            onClick={(e) => {
                              e.stopPropagation();
                              const s = new Date(day.getFullYear(), day.getMonth(), day.getDate(), 10, 0);
                              const end = new Date(day.getFullYear(), day.getMonth(), day.getDate(), 11, 0);
                              onCreateAtSlot(s, end, false);
                            }}
                            className="opacity-0 group-hover:opacity-100 p-0.5 rounded text-slate-400 hover:text-emerald-700 dark:hover:text-emerald-400 transition-opacity cursor-pointer shrink-0"
                          >
                            <Plus className="w-3.5 h-3.5" />
                          </button>

                          {showMoonPhasesInMonth && (() => {
                            const moon = getMoonPhaseInfo(dayKey, {
                              latitude: moonLatitude,
                              utcOffsetSeconds: -day.getTimezoneOffset() * 60,
                              isToday: false,
                            });
                            return (
                              <span
                                title={`${moon.label} (${moon.illumination}%) · ${moon.hemisphereLabel}`}
                                aria-label={`${moon.label} (${moon.illumination}%)`}
                                className={`inline-flex items-center justify-center shrink-0 ${
                                  inMonth ? 'opacity-100' : 'opacity-50'
                                }`}
                              >
                                <MoonPhaseIcon
                                  phase={moon.phase}
                                  illumination={moon.illumination}
                                  southernHemisphere={moon.southernHemisphere}
                                  className="w-[18px] h-[18px]"
                                />
                              </span>
                            );
                          })()}
                        </div>
                      </div>

                      <div className="space-y-1 flex-1 min-w-0">
                        {(specialMarkersByDateKey.get(dayKey) || []).map((marker, mIdx) => (
                          <div
                            key={`${marker.dateKey}_${marker.subkind}_${mIdx}`}
                            title={marker.detail}
                            className={`w-full px-1.5 py-0.5 rounded text-[11px] flex items-center gap-1 truncate border ${
                              inMonth ? 'opacity-100' : 'opacity-60'
                            }`}
                            style={{
                              backgroundColor: `color-mix(in srgb, ${marker.color} 15%, var(--cn-surface))`,
                              borderColor: `color-mix(in srgb, ${marker.color} 45%, var(--cn-surface))`,
                              borderLeftWidth: '3px',
                              borderLeftColor: marker.color,
                            }}
                          >
                            {renderSpecialMarkerIcon(marker, 'w-3 h-3 shrink-0')}
                            <span className="truncate font-medium text-slate-800 dark:text-slate-200">
                              {marker.shortLabel}
                            </span>
                          </div>
                        ))}

                        {dayEvents.slice(0, maxVisible).map((inst) => {
                          const color = getColor(inst.calendarId);
                          const locked = isEventLocked(inst.calendarId);
                          return (
                            <button
                              key={inst.instanceId}
                              type="button"
                              draggable={!locked}
                              onDragStart={(e) => {
                                if (locked) return;
                                e.stopPropagation();
                                e.dataTransfer.setData('text/plain', inst.eventId);
                                e.dataTransfer.effectAllowed = 'move';
                              }}
                              onDragEnd={() => setDragOverDayKey(null)}
                              onClick={(e) => {
                                e.stopPropagation();
                                onClickEvent(inst.eventId);
                              }}
                              className={`w-full text-left px-1.5 py-0.5 rounded text-xs flex items-center gap-1.5 truncate border transition-all hover:brightness-95 dark:hover:brightness-110 ${
                                locked ? 'cursor-pointer' : 'cursor-grab active:cursor-grabbing'
                              }`}
                              style={{
                                backgroundColor: `color-mix(in srgb, ${color} var(--cn-event-mix), var(--cn-surface))`,
                                borderColor: `color-mix(in srgb, ${color} var(--cn-event-border-mix), var(--cn-surface))`,
                                borderLeftWidth: '3px',
                                borderLeftColor: color,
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
    const p = collapseProgress; // 0 = expanded, 1 = collapsed
    const isFullyCollapsed = p >= 0.999;
    const visibleStartMin = isFullyCollapsed ? safeStart * 60 : 0;
    const visibleEndMin = isFullyCollapsed ? safeEnd * 60 : 24 * 60;
    const allHours = Array.from({ length: 24 }, (_, i) => i);
    const COLLAPSED_BAR_HEIGHT = 28;
    const collapsedBarsFullHeight =
      (safeStart > 0 ? COLLAPSED_BAR_HEIGHT : 0) +
      (safeEnd < 24 ? COLLAPSED_BAR_HEIGHT : 0);
    const topBarHeight = safeStart > 0 ? COLLAPSED_BAR_HEIGHT * p : 0;
    const bottomBarHeight = safeEnd < 24 ? COLLAPSED_BAR_HEIGHT * p : 0;
    const coreHoursCount = Math.max(1, safeEnd - safeStart);
    const expandedCoreHourHeight =
      timelineViewportHeight > 0
        ? Math.max(HOUR_HEIGHT, (timelineViewportHeight - collapsedBarsFullHeight) / coreHoursCount)
        : HOUR_HEIGHT;

    const offHourHeight = HOUR_HEIGHT * (1 - p);
    const coreHourHeight = HOUR_HEIGHT + (expandedCoreHourHeight - HOUR_HEIGHT) * p;
    const earlyBandHeight = safeStart * offHourHeight;
    const coreBandHeight = coreHoursCount * coreHourHeight;
    const lateBandHeight = (24 - safeEnd) * offHourHeight;
    const gridHeightPx = earlyBandHeight + coreBandHeight + lateBandHeight;

    const minuteToY = (min: number): number => {
      const m = Math.max(0, Math.min(24 * 60, min));
      if (m <= safeStart * 60) {
        return (m / 60) * offHourHeight;
      }
      if (m <= safeEnd * 60) {
        return earlyBandHeight + ((m - safeStart * 60) / 60) * coreHourHeight;
      }
      return earlyBandHeight + coreBandHeight + ((m - safeEnd * 60) / 60) * offHourHeight;
    };

    const yToMinute = (y: number): number => {
      if (offHourHeight > 0.5 && y < earlyBandHeight) {
        return Math.max(0, (y / offHourHeight) * 60);
      }
      if (y <= earlyBandHeight + coreBandHeight) {
        return safeStart * 60 + ((y - earlyBandHeight) / Math.max(1, coreHourHeight)) * 60;
      }
      if (offHourHeight > 0.5) {
        return Math.min(
          24 * 60,
          safeEnd * 60 + ((y - earlyBandHeight - coreBandHeight) / offHourHeight) * 60
        );
      }
      return safeEnd * 60;
    };

    const isWeekWithWeekendCollapsed = viewMode === 'week' && weekendCollapsed && gridDays.length === 7;
    const visibleGridDays = isWeekWithWeekendCollapsed ? gridDays.slice(0, 5) : gridDays;
    const weekendDays = viewMode === 'week' && gridDays.length === 7 ? gridDays.slice(5, 7) : [];
    const weekendEventCount =
      weekendDays.length > 0
        ? instances.filter(
            (inst) =>
              inst.start <= endOfDay(weekendDays[weekendDays.length - 1]) &&
              inst.end >= startOfDay(weekendDays[0])
          ).length
        : 0;
    const isWeekendSelected = weekendDays.some((d) => isSameDay(d, selectedDate));

    const currentMinutesOfDay = now.getHours() * 60 + now.getMinutes();
    const showDescriptionInTimeline =
      viewMode === 'day' ? showDescriptionDay : showDescriptionWeek;
    timelineMetricsRef.current = {
      gridDays: visibleGridDays,
      visibleStartMin,
      visibleEndMin,
      yToMinute,
    };

    const dayAllDayEvents = (day: Date) =>
      instances.filter(
        (inst) => inst.allDay && inst.start <= endOfDay(day) && inst.end >= startOfDay(day)
      );

    const dayTimedEvents = (day: Date) =>
      instances.filter(
        (inst) => !inst.allDay && inst.start <= endOfDay(day) && inst.end > startOfDay(day)
      );

    const earlyHiddenCount =
      p > 0.01
        ? visibleGridDays.reduce((acc, day) => {
            return (
              acc +
              dayTimedEvents(day).filter((inst) => {
                const eMin = isSameDay(inst.end, day)
                  ? inst.end.getHours() * 60 + inst.end.getMinutes()
                  : 24 * 60;
                return eMin <= safeStart * 60;
              }).length
            );
          }, 0)
        : 0;

    const lateHiddenCount =
      p > 0.01
        ? visibleGridDays.reduce((acc, day) => {
            return (
              acc +
              dayTimedEvents(day).filter((inst) => {
                const sMin = isSameDay(inst.start, day)
                  ? inst.start.getHours() * 60 + inst.start.getMinutes()
                  : 0;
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
            gridTemplateColumns: `64px repeat(${visibleGridDays.length}, minmax(0, 1fr))`,
          }}
        >
          <div className="py-3 px-2 text-center text-[11px] font-mono text-slate-400 dark:text-slate-500 border-r border-slate-200 dark:border-slate-800 flex items-center justify-center">
            KW {pad2(getIsoWeekNumber(visibleGridDays[0]))}
          </div>
          {visibleGridDays.map((day, dayIdx) => {
            const dayKey = toDateKey(day);
            const isToday = isSameDay(day, now);
            const isSelected = isSameDay(day, selectedDate);
            const isSundayCollapseHost =
              viewMode === 'week' && !isWeekWithWeekendCollapsed && dayIdx === 6;
            const fullWeekday = GERMAN_WEEKDAYS_FULL[(day.getDay() + 6) % 7];
            const wDay = weatherDailyByDate?.[dayKey];
            const wAlerts = weatherAlertsByDate?.[dayKey] || [];
            const wMeta = wDay ? getWmoWeatherMeta(wDay.weatherCode, true) : null;
            return (
              <div
                key={dayKey}
                className={`relative flex items-stretch min-w-0 border-r border-slate-200 dark:border-slate-800 last:border-r-0 transition-colors ${
                  isSelected && viewMode === 'week'
                    ? 'bg-emerald-50/60 dark:bg-emerald-950/25'
                    : 'hover:bg-slate-100/70 dark:hover:bg-slate-800/40'
                }`}
              >
                <button
                  type="button"
                  onClick={() => onSelectDate(day)}
                  className={`flex-1 min-w-0 py-2.5 text-left cursor-pointer ${
                    isSundayCollapseHost ? 'pl-3 pr-8' : 'px-3'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 min-w-0">
                    <div className="min-w-0">
                      <div className="text-xs font-medium text-slate-500 dark:text-slate-400 truncate">
                        {fullWeekday}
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
                          <span className="text-[11px] font-medium text-emerald-700 dark:text-emerald-400 whitespace-nowrap">
                            Heute
                          </span>
                        )}
                      </div>
                    </div>

                    {wDay && wMeta && (
                      <span
                        role="button"
                        tabIndex={0}
                        title={`${wMeta.label} · ${formatTemp(wDay.tempMax, weatherUnit)} / ${formatTemp(wDay.tempMin, weatherUnit)}${wDay.precipitationProbabilityMax >= 30 ? ` · Regen ${Math.round(wDay.precipitationProbabilityMax)}%` : ''}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          onOpenWeatherForDate?.(dayKey);
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            e.stopPropagation();
                            onOpenWeatherForDate?.(dayKey);
                          }
                        }}
                        className="inline-flex flex-col items-end gap-0.5 px-1.5 py-1 rounded-md hover:bg-slate-200/70 dark:hover:bg-slate-700/70 transition-colors cursor-pointer shrink-0"
                      >
                        <span className="inline-flex items-center gap-1.5">
                          {wAlerts.length > 0 && (
                            <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0" />
                          )}
                          <WeatherIcon iconKey={wMeta.iconKey} className="w-6 h-6 shrink-0" />
                          <span className="font-mono tabular-nums text-[11px] font-semibold text-slate-800 dark:text-slate-200">
                            {formatTemp(wDay.tempMax, weatherUnit, false)}
                          </span>
                          <span className="font-mono tabular-nums text-[10px] text-slate-400 dark:text-slate-500">
                            /{formatTemp(wDay.tempMin, weatherUnit, false)}
                          </span>
                        </span>
                        {wDay.precipitationProbabilityMax >= 30 && (
                          <span className="font-mono tabular-nums text-[10px] leading-none text-sky-700 dark:text-sky-400">
                            {Math.round(wDay.precipitationProbabilityMax)}% Regen
                          </span>
                        )}
                      </span>
                    )}
                  </div>
                </button>
                {isSundayCollapseHost && (
                  <button
                    type="button"
                    onClick={() => setWeekendCollapsed(true)}
                    title="Samstag & Sonntag einklappen"
                    aria-label="Samstag und Sonntag einklappen"
                    className="absolute right-1.5 top-2 p-1 rounded text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-200/70 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                  >
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            );
          })}
        </div>

        {/* All-day strip */}
        <div
          className="grid border-b border-slate-200 dark:border-slate-800 bg-slate-50/40 dark:bg-[#111821]/40 shrink-0 pr-2"
          style={{
            gridTemplateColumns: `64px repeat(${visibleGridDays.length}, minmax(0, 1fr))`,
          }}
        >
          <div className="py-2 px-2 text-[11px] text-slate-500 dark:text-slate-400 border-r border-slate-200 dark:border-slate-800 flex items-center justify-end">
            Ganztägig
          </div>
          {visibleGridDays.map((day) => {
            const allDays = dayAllDayEvents(day);
            const dayKey = toDateKey(day);
            const isDropTarget = dragOverAllDayKey === dayKey;
            return (
              <div
                key={`allday_${dayKey}`}
                onDragOver={(e) => {
                  e.preventDefault();
                  e.dataTransfer.dropEffect = 'move';
                  if (dragOverAllDayKey !== dayKey) setDragOverAllDayKey(dayKey);
                }}
                onDragLeave={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                    setDragOverAllDayKey((prev) => (prev === dayKey ? null : prev));
                  }
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragOverAllDayKey(null);
                  const evId = e.dataTransfer.getData('text/plain');
                  if (evId) handleDropEventOnDay(evId, day, true);
                }}
                className={`p-1.5 border-r border-slate-200 dark:border-slate-800 last:border-r-0 space-y-1 min-h-[34px] transition-colors ${
                  isDropTarget ? 'ring-2 ring-inset ring-emerald-500 bg-emerald-50/70 dark:bg-emerald-950/35' : ''
                }`}
              >
                {(specialMarkersByDateKey.get(dayKey) || []).map((marker, mIdx) => (
                  <div
                    key={`${marker.dateKey}_${marker.subkind}_${mIdx}`}
                    title={marker.detail}
                    className="w-full px-2 py-0.5 rounded text-xs flex items-center gap-1.5 truncate border"
                    style={{
                      backgroundColor: `color-mix(in srgb, ${marker.color} 16%, var(--cn-surface))`,
                      borderColor: `color-mix(in srgb, ${marker.color} 45%, var(--cn-surface))`,
                      borderLeftWidth: '3px',
                      borderLeftColor: marker.color,
                    }}
                  >
                    {renderSpecialMarkerIcon(marker, 'w-3.5 h-3.5 shrink-0')}
                    <span className="font-medium text-slate-900 dark:text-slate-100 truncate">
                      {viewMode === 'day' ? marker.label : marker.shortLabel}
                    </span>
                    {viewMode === 'day' && marker.timeStr && (
                      <span className="font-mono tabular-nums text-[11px] text-slate-600 dark:text-slate-300 shrink-0">
                        · {marker.timeStr}
                      </span>
                    )}
                  </div>
                ))}

                {allDays.map((inst) => {
                  const color = getColor(inst.calendarId);
                  const descText = inst.description?.trim();
                  const locked = isEventLocked(inst.calendarId);
                  return (
                    <button
                      key={inst.instanceId}
                      type="button"
                      draggable={!locked}
                      onDragStart={(e) => {
                        if (locked) return;
                        e.dataTransfer.setData('text/plain', inst.eventId);
                        e.dataTransfer.effectAllowed = 'move';
                      }}
                      onDragEnd={() => setDragOverAllDayKey(null)}
                      onClick={() => onClickEvent(inst.eventId)}
                      className={`w-full text-left px-2 py-0.5 rounded text-xs font-medium truncate border transition-all hover:brightness-95 dark:hover:brightness-110 ${
                        locked ? 'cursor-pointer' : 'cursor-grab active:cursor-grabbing'
                      }`}
                      style={{
                        backgroundColor: `color-mix(in srgb, ${color} var(--cn-event-mix), var(--cn-surface))`,
                        borderColor: `color-mix(in srgb, ${color} var(--cn-event-border-mix), var(--cn-surface))`,
                        borderLeftWidth: '3px',
                        borderLeftColor: color,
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

        {/* Smooth 500ms sliding strip to re-collapse off-hours when expanded */}
        {collapseOffHours && (
          <div
            className="overflow-hidden shrink-0 transition-[max-height,opacity] duration-500 ease-[cubic-bezier(0.22,1,0.36,1)]"
            style={{
              maxHeight: !offHoursCollapsed ? '32px' : '0px',
              opacity: !offHoursCollapsed ? 1 : 0,
            }}
          >
            <button
              type="button"
              tabIndex={!offHoursCollapsed ? 0 : -1}
              onClick={() => {
                collapseAnchorRef.current = 'default';
                setOffHoursCollapsed(true);
              }}
              className="w-full px-3 py-1 border-b border-slate-200 dark:border-slate-800 bg-slate-50/80 dark:bg-[#111821] hover:bg-slate-100 dark:hover:bg-slate-800/60 flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400 transition-colors cursor-pointer"
            >
              <ChevronDown className="w-3.5 h-3.5" />
              <span>
                Randzeiten (00:00–{pad2(safeStart)}:00 &amp; {pad2(safeEnd)}:00–24:00) wieder einklappen
              </span>
            </button>
          </div>
        )}

        {/* Scrollable hourly grid */}
        <div
          ref={scrollContainerRef}
          className="flex-1 overflow-y-auto relative"
          style={{ scrollbarGutter: 'stable' }}
        >
          <div className="flex flex-col min-h-full">
            {/* Top collapsed bar (00:00 - workdayStartHour) with 500ms slide */}
            {safeStart > 0 && topBarHeight > 0.5 && (
              <button
                type="button"
                onClick={() => {
                  collapseAnchorRef.current = 'top';
                  setOffHoursCollapsed(false);
                }}
                style={{ height: `${topBarHeight}px`, opacity: p }}
                className="w-full shrink-0 overflow-hidden px-3 border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0B1117] hover:bg-slate-100 dark:hover:bg-slate-800/60 flex items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400 transition-colors cursor-pointer"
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
              ref={timelineGridRef}
              className={`grid relative shrink-0 ${timelineDrag?.active ? 'select-none cursor-grabbing' : ''}`}
              style={{
                gridTemplateColumns: `64px repeat(${visibleGridDays.length}, minmax(0, 1fr))`,
                height: `${gridHeightPx}px`,
              }}
            >
              {/* Hour labels column — positioned at exact animated coordinates */}
              <div
                className="border-r border-slate-200 dark:border-slate-800 relative bg-slate-50/30 dark:bg-[#111821]/30 select-none overflow-hidden"
                style={{ height: `${gridHeightPx}px` }}
              >
                {allHours.map((h) => {
                  const isCore = h >= safeStart && h < safeEnd;
                  const slotH = isCore ? coreHourHeight : offHourHeight;
                  if (slotH < 0.5) return null;
                  const topY = minuteToY(h * 60);
                  const isFirstVisible = isFullyCollapsed ? h === safeStart : h === 0;
                  const labelOpacity = isCore ? 1 : Math.max(0, 1 - p * 1.35);
                  return (
                    <div
                      key={h}
                      style={{
                        top: `${topY}px`,
                        height: `${slotH}px`,
                        opacity: labelOpacity,
                      }}
                      className="absolute inset-x-0 pr-2.5 text-right text-[11px] font-mono tabular-nums text-slate-400 dark:text-slate-500 border-t border-transparent overflow-hidden"
                    >
                      <span
                        className={`inline-block leading-none ${
                          isFirstVisible ? 'translate-y-1' : '-translate-y-1.5'
                        }`}
                      >
                        {pad2(h)}:00
                      </span>
                    </div>
                  );
                })}
              </div>

              {/* Day columns */}
              {visibleGridDays.map((day, dayIdx) => {
                const timed = computePositionedEvents(dayTimedEvents(day));
                const isToday = isSameDay(day, now);
                const showGhostInCol = Boolean(
                  timelineDrag?.active && timelineDrag.targetDayIdx === dayIdx
                );
                return (
                  <div
                    key={`col_${toDateKey(day)}`}
                    style={{ height: `${gridHeightPx}px` }}
                    className="relative border-r border-slate-200 dark:border-slate-800 last:border-r-0 overflow-hidden"
                  >
                    {/* Hour slots */}
                    {allHours.map((h) => {
                      const isWorkHour = h >= safeStart && h < safeEnd;
                      const slotH = isWorkHour ? coreHourHeight : offHourHeight;
                      if (slotH < 0.5) return null;
                      return (
                        <div
                          key={h}
                          onClick={() => {
                            if (suppressNextClickRef.current) return;
                            const s = new Date(day.getFullYear(), day.getMonth(), day.getDate(), h, 0);
                            const e = new Date(day.getFullYear(), day.getMonth(), day.getDate(), h + 1, 0);
                            onCreateAtSlot(s, e, false);
                          }}
                          style={{
                            height: `${slotH}px`,
                            opacity: isWorkHour ? 1 : Math.max(0, 1 - p * 1.15),
                          }}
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
                            top: `${minuteToY(currentMinutesOfDay)}px`,
                          }}
                          className="absolute left-0 right-0 z-20 pointer-events-none flex items-center"
                        >
                          <span className="w-2 h-2 rounded-full bg-rose-600 -ml-1 shrink-0" />
                          <div className="h-[1px] bg-rose-600 w-full" />
                        </div>
                      )}

                    {/* Timed event blocks */}
                    {timed.map(({ inst, col, totalCols, hasConflict }) => {
                      const startMin = isSameDay(inst.start, day)
                        ? inst.start.getHours() * 60 + inst.start.getMinutes()
                        : 0;
                      const rawEndMin = isSameDay(inst.end, day)
                        ? inst.end.getHours() * 60 + inst.end.getMinutes()
                        : 24 * 60;
                      const endMin = Math.min(24 * 60, Math.max(startMin + 25, rawEndMin));
                      const strictlyOffHours =
                        endMin <= safeStart * 60 || startMin >= safeEnd * 60;
                      if (isFullyCollapsed && strictlyOffHours) {
                        return null;
                      }
                      const drawStart = isFullyCollapsed
                        ? Math.max(visibleStartMin, startMin)
                        : startMin;
                      const drawEnd = isFullyCollapsed
                        ? Math.min(visibleEndMin, endMin)
                        : endMin;
                      const topPx = minuteToY(drawStart);
                      const bottomPx = minuteToY(drawEnd);
                      const rawHeightPx = bottomPx - topPx;
                      const heightPx = strictlyOffHours
                        ? Math.max(0, rawHeightPx - 2)
                        : Math.max(20, rawHeightPx - 2);
                      if (heightPx < 1) return null;

                      const widthPct = 100 / totalCols;
                      const leftPct = col * widthPct;
                      const color = getColor(inst.calendarId);
                      const locked = isEventLocked(inst.calendarId);
                      const isDraggingThis = Boolean(
                        timelineDrag?.active && timelineDrag.eventId === inst.eventId
                      );
                      const descText = inst.description?.trim() || '';
                      const showDescBlock = showDescriptionInTimeline && descText.length > 0;
                      const showSeparateDesc = showDescBlock && heightPx >= 44;
                      const showInlineDesc = showDescBlock && !showSeparateDesc && heightPx >= 28;
                      const blockOpacity = isDraggingThis
                        ? 0.35
                        : strictlyOffHours
                        ? Math.max(0, 1 - p * 1.25)
                        : 1;

                      return (
                        <button
                          key={`${inst.instanceId}_${toDateKey(day)}`}
                          type="button"
                          title={
                            descText
                              ? `${inst.title} (${formatTime(inst.start)}–${formatTime(inst.end)})\n${descText}`
                              : `${inst.title} (${formatTime(inst.start)}–${formatTime(inst.end)})`
                          }
                          onPointerDown={(e) => {
                            if (locked || e.button !== 0) return;
                            e.stopPropagation();
                            const btnRect = e.currentTarget.getBoundingClientRect();
                            const durationMin = Math.max(
                              15,
                              Math.round((inst.end.getTime() - inst.start.getTime()) / 60000)
                            );
                            const nextDrag: TimelineDragState = {
                              eventId: inst.eventId,
                              title: inst.title,
                              color,
                              origStart: inst.start,
                              origEnd: inst.end,
                              durationMin,
                              startClientX: e.clientX,
                              startClientY: e.clientY,
                              pointerOffsetY: Math.max(0, Math.min(btnRect.height, e.clientY - btnRect.top)),
                              active: false,
                              targetDayIdx: dayIdx,
                              targetStartMin: startMin,
                            };
                            timelineDragRef.current = nextDrag;
                            setTimelineDrag(nextDrag);
                          }}
                          onClick={(e) => {
                            e.stopPropagation();
                            if (suppressNextClickRef.current) return;
                            onClickEvent(inst.eventId);
                          }}
                          style={{
                            top: `${topPx}px`,
                            height: `${heightPx}px`,
                            left: `calc(${leftPct}% + 3px)`,
                            width: `calc(${widthPct}% - 6px)`,
                            backgroundColor: `color-mix(in srgb, ${color} var(--cn-event-mix), var(--cn-surface))`,
                            borderColor: hasConflict
                              ? '#D97706'
                              : `color-mix(in srgb, ${color} var(--cn-event-border-mix), var(--cn-surface))`,
                            borderLeftWidth: '3px',
                            borderLeftColor: hasConflict ? '#D97706' : color,
                            opacity: blockOpacity,
                          }}
                          className={`absolute z-10 rounded border px-1.5 py-0.5 text-left overflow-hidden flex flex-col transition-shadow hover:shadow-sm touch-none focus-visible:outline-2 focus-visible:outline-emerald-600 ${
                            showSeparateDesc ? 'justify-start pt-1' : 'justify-center'
                          } ${
                            locked
                              ? 'cursor-pointer'
                              : 'cursor-grab active:cursor-grabbing'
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

                    {/* Live snapped drag preview ghost */}
                    {showGhostInCol && timelineDrag && (() => {
                      const ghostStart = Math.max(visibleStartMin, timelineDrag.targetStartMin);
                      const ghostRawEnd = Math.min(24 * 60, timelineDrag.targetStartMin + timelineDrag.durationMin);
                      const ghostEnd = Math.min(visibleEndMin, Math.max(ghostStart + 15, ghostRawEnd));
                      const ghostTop = minuteToY(ghostStart);
                      const ghostHeight = Math.max(
                        24,
                        minuteToY(ghostEnd) - ghostTop - 2
                      );
                      const sh = Math.floor(timelineDrag.targetStartMin / 60);
                      const sm = timelineDrag.targetStartMin % 60;
                      const endMinClamped = Math.min(
                        23 * 60 + 59,
                        timelineDrag.targetStartMin + timelineDrag.durationMin
                      );
                      const eh = Math.floor(endMinClamped / 60);
                      const em = endMinClamped % 60;
                      return (
                        <div
                          aria-hidden="true"
                          style={{
                            top: `${ghostTop}px`,
                            height: `${ghostHeight}px`,
                            left: '3px',
                            right: '3px',
                            backgroundColor: `${timelineDrag.color}30`,
                            borderColor: timelineDrag.color,
                          }}
                          className="absolute z-30 rounded border-2 border-dashed px-1.5 py-0.5 pointer-events-none overflow-hidden shadow-sm"
                        >
                          <div className="text-[11px] font-semibold leading-tight text-slate-900 dark:text-slate-100 truncate">
                            <span className="font-mono tabular-nums">
                              {pad2(sh)}:{pad2(sm)}–{pad2(eh)}:{pad2(em)}
                            </span>{' '}
                            · {timelineDrag.title}
                          </div>
                        </div>
                      );
                    })()}
                  </div>
                );
              })}
            </div>

            {/* Bottom collapsed bar (workdayEndHour - 24:00) with 500ms slide */}
            {safeEnd < 24 && bottomBarHeight > 0.5 && (
              <button
                type="button"
                onClick={() => {
                  collapseAnchorRef.current = 'bottom';
                  setOffHoursCollapsed(false);
                }}
                style={{ height: `${bottomBarHeight}px`, opacity: p }}
                className="w-full shrink-0 mt-auto overflow-hidden px-3 border-t border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#0B1117] hover:bg-slate-100 dark:hover:bg-slate-800/60 flex items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400 transition-colors cursor-pointer"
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
      const weekendSpecials = weekendDays.flatMap(
        (d) => specialMarkersByDateKey.get(toDateKey(d)) || []
      );
      const weekendTitle =
        weekendDays.length === 2
          ? [
              `Samstag (${weekendDays[0].getDate()}.) & Sonntag (${weekendDays[1].getDate()}.) aufklappen`,
              ...weekendSpecials.map((m) => m.detail),
            ].join('\n')
          : 'Wochenende aufklappen';

      return (
        <div className="flex h-full min-h-0">
          <div className="flex-1 min-w-0 h-full">{timeline}</div>
          {isWeekWithWeekendCollapsed && weekendDays.length === 2 && (
            <button
              type="button"
              onClick={() => setWeekendCollapsed(false)}
              title={weekendTitle}
              aria-label="Samstag und Sonntag aufklappen"
              className={`w-11 shrink-0 border-l border-slate-200 dark:border-slate-800 flex flex-col items-center py-3.5 gap-3 transition-colors cursor-pointer ${
                isWeekendSelected
                  ? 'bg-emerald-50/70 dark:bg-emerald-950/30 hover:bg-emerald-100/70 dark:hover:bg-emerald-950/50'
                  : 'bg-slate-50/80 dark:bg-[#111821] hover:bg-slate-100 dark:hover:bg-slate-800/70'
              }`}
            >
              <ChevronLeft className="w-4 h-4 text-slate-500 dark:text-slate-400 shrink-0" />
              <span className="[writing-mode:vertical-rl] rotate-180 text-xs font-medium text-slate-600 dark:text-slate-300 tracking-wide whitespace-nowrap select-none">
                Samstag &amp; Sonntag
              </span>
              <span className="font-mono tabular-nums text-[11px] text-slate-400 dark:text-slate-500">
                {weekendDays[0].getDate()}–{weekendDays[1].getDate()}
              </span>
              {weekendEventCount > 0 && (
                <span
                  title={`${weekendEventCount} ${weekendEventCount === 1 ? 'Termin' : 'Termine'} am Wochenende`}
                  className="font-mono tabular-nums text-[11px] font-semibold px-1.5 py-0.5 rounded bg-emerald-100 dark:bg-emerald-950/70 text-emerald-800 dark:text-emerald-300"
                >
                  {weekendEventCount}
                </span>
              )}
              {weekendSpecials.length > 0 && (
                <span
                  title={weekendSpecials.map((m) => m.detail).join('\n')}
                  className="flex flex-col items-center gap-1 px-1 py-1 rounded bg-indigo-50 dark:bg-indigo-950/50 border border-indigo-200/70 dark:border-indigo-800/70"
                >
                  {weekendSpecials.slice(0, 2).map((m, i) => (
                    <span key={`${m.dateKey}_${m.subkind}_${i}`}>
                      {renderSpecialMarkerIcon(m, 'w-3.5 h-3.5')}
                    </span>
                  ))}
                </span>
              )}
            </button>
          )}
        </div>
      );
    }

    // Day view: Timeline + Right Free-Slot & Summary Rail
    const selectedDayEvents = instances;
    const selectedDaySpecials = specialMarkersByDateKey.get(toDateKey(selectedDate)) || [];
    return (
      <div className="flex flex-col xl:flex-row h-full min-h-0">
        <div className="flex-1 min-w-0 h-full">{timeline}</div>
        <aside className="w-full xl:w-[320px] shrink-0 border-t xl:border-t-0 xl:border-l border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-[#111821] p-5 overflow-y-auto space-y-6">
          <div className="space-y-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                Tagesübersicht
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                {formatGermanDate(selectedDate)} · {selectedDayEvents.length}{' '}
                {selectedDayEvents.length === 1 ? 'Termin' : 'Termine'}
              </p>
            </div>
            {selectedDaySpecials.length > 0 && (
              <div className="space-y-2">
                {selectedDaySpecials.map((marker, idx) => (
                  <div
                    key={`${marker.dateKey}_${marker.subkind}_${idx}`}
                    className="rounded-lg border px-3 py-2 text-xs space-y-0.5"
                    style={{
                      backgroundColor: `color-mix(in srgb, ${marker.color} 14%, var(--cn-surface))`,
                      borderColor: `color-mix(in srgb, ${marker.color} 45%, var(--cn-surface))`,
                      borderLeftWidth: '3px',
                      borderLeftColor: marker.color,
                    }}
                  >
                    <div className="flex items-center gap-1.5 font-semibold text-slate-900 dark:text-slate-100">
                      {renderSpecialMarkerIcon(marker, 'w-3.5 h-3.5 shrink-0')}
                      <span>{marker.label}</span>
                    </div>
                    <div className="text-[11px] text-slate-600 dark:text-slate-300">
                      {marker.detail}
                    </div>
                  </div>
                ))}
              </div>
            )}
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
                      {GERMAN_WEEKDAYS_FULL[(slot.start.getDay() + 6) % 7]},{' '}
                      {pad2(slot.start.getDate())}.{pad2(slot.start.getMonth() + 1)}.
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
  const agendaSearch = agendaQuery.trim().toLowerCase();
  const filteredInstances = instances.filter((inst) => {
    if (!agendaSearch) return true;
    return (
      inst.title.toLowerCase().includes(agendaSearch) ||
      (inst.location || '').toLowerCase().includes(agendaSearch) ||
      (inst.description || '').toLowerCase().includes(agendaSearch)
    );
  });

  const groupedByDay = new Map<
    string,
    { date: Date; events: ExpandedEventInstance[]; markers: CalendarSpecialMarker[] }
  >();

  for (const inst of filteredInstances) {
    const k = toDateKey(inst.start);
    const entry = groupedByDay.get(k) || {
      date: startOfDay(inst.start),
      events: [],
      markers: [],
    };
    entry.events.push(inst);
    groupedByDay.set(k, entry);
  }

  let matchingMarkersCount = 0;
  if (specialMarkersByDateKey.size > 0) {
    for (let offset = 0; offset <= 45; offset += 1) {
      const d = addDays(rangeStart, offset);
      const k = toDateKey(d);
      const rawMarkers = specialMarkersByDateKey.get(k);
      if (!rawMarkers || rawMarkers.length === 0) continue;
      const matched = agendaSearch
        ? rawMarkers.filter(
            (m) =>
              m.label.toLowerCase().includes(agendaSearch) ||
              m.shortLabel.toLowerCase().includes(agendaSearch) ||
              m.detail.toLowerCase().includes(agendaSearch) ||
              (m.kind === 'dst' && 'zeitumstellung sommerzeit winterzeit'.includes(agendaSearch)) ||
              (m.kind === 'season' &&
                'jahreszeit jahreszeiten tagundnachtgleiche sonnenwende'.includes(agendaSearch))
          )
        : rawMarkers;
      if (matched.length === 0) continue;
      matchingMarkersCount += matched.length;
      const entry = groupedByDay.get(k) || {
        date: d,
        events: [],
        markers: [],
      };
      entry.markers = matched;
      groupedByDay.set(k, entry);
    }
  }

  const sortedAgendaEntries = Array.from(groupedByDay.entries()).sort(([a], [b]) =>
    a.localeCompare(b)
  );
  const totalAgendaItems = filteredInstances.length + matchingMarkersCount;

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
              Ab {formatGermanDate(selectedDate, false)} · {totalAgendaItems} sichtbare Einträge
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

        {sortedAgendaEntries.length === 0 ? (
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
            {sortedAgendaEntries.map(([dateKey, { date: firstDate, events: dayList, markers: dayMarkers }]) => {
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

                  <div className="space-y-1.5">
                    {dayMarkers.map((marker, mIdx) => (
                      <div
                        key={`${marker.dateKey}_${marker.subkind}_${mIdx}`}
                        style={{
                          backgroundColor: `color-mix(in srgb, ${marker.color} 14%, var(--cn-surface))`,
                          borderColor: `color-mix(in srgb, ${marker.color} 45%, var(--cn-surface))`,
                          borderLeftWidth: '3px',
                          borderLeftColor: marker.color,
                        }}
                        className="w-full py-2.5 px-3 rounded-lg border flex flex-col sm:flex-row sm:items-start gap-2 sm:gap-5 text-left"
                      >
                        <div className="w-32 shrink-0 flex items-center gap-2 sm:pt-0.5">
                          {renderSpecialMarkerIcon(marker, 'w-3.5 h-3.5 shrink-0')}
                          <span className="text-xs font-mono tabular-nums text-slate-600 dark:text-slate-300">
                            {marker.timeStr || 'Hinweis'}
                          </span>
                        </div>
                        <div className="flex-1 min-w-0">
                          <div className="text-sm font-medium text-slate-900 dark:text-slate-100 truncate">
                            {marker.label}
                          </div>
                          <div className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                            {marker.kind === 'dst' ? 'Zeitumstellung' : 'Jahreszeit'} · {marker.detail}
                          </div>
                        </div>
                      </div>
                    ))}

                    {dayList.map((inst) => {
                      const src = sourceMap.get(inst.calendarId);
                      const color = src?.color || '#1E8E5A';
                      return (
                        <button
                          key={inst.instanceId}
                          type="button"
                          onClick={() => onClickEvent(inst.eventId)}
                          style={{
                            backgroundColor: `color-mix(in srgb, ${color} 16%, var(--cn-surface))`,
                            borderColor: `color-mix(in srgb, ${color} 48%, var(--cn-surface))`,
                            borderLeftWidth: '3px',
                            borderLeftColor: color,
                          }}
                          className="w-full py-2.5 px-3 rounded-lg border flex flex-col sm:flex-row sm:items-start gap-2 sm:gap-5 text-left transition-all hover:brightness-95 dark:hover:brightness-110 cursor-pointer"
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
