import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Menu,
  Plus,
  Settings,
  Zap,
} from 'lucide-react';
import { CalendarViews } from './components/CalendarViews';
import { ClocksWorkspace } from './components/ClocksWorkspace';
import { ContactsWorkspace, ContactsWorkspaceHandle } from './components/ContactsWorkspace';
import { DeckWorkspace } from './components/DeckWorkspace';
import { EventModal } from './components/EventModal';
import { InstallWorkspace } from './components/InstallWorkspace';
import { NotesWorkspace, NotesWorkspaceHandle } from './components/NotesWorkspace';
import { NotificationBanner } from './components/NotificationBanner';
import { QuickAddModal } from './components/QuickAddModal';
import { SettingsTab, SettingsWorkspace } from './components/SettingsWorkspace';
import { Sidebar } from './components/Sidebar';
import { TasksWorkspace } from './components/TasksWorkspace';
import { WeatherWorkspace } from './components/WeatherWorkspace';
import { WorldClockWorkspace } from './components/WorldClockWorkspace';
import {
  createInitialAlarms,
  createInitialContacts,
  createInitialContactSources,
  createInitialEvents,
  createInitialNotes,
  createInitialNoteSources,
  createInitialSources,
  createInitialTasks,
  createInitialWeatherLocations,
  createInitialWorldClocks,
  DEFAULT_SETTINGS,
  generateRandomTestEvents,
} from './data/seedData';
import { INITIAL_BOARDS } from './data/deckInitialData';
import { DeckBoard } from './types/deck';
import {
  ActiveNotification,
  AlarmItem,
  AppSettings,
  CalendarEvent,
  CalendarSource,
  CalendarViewMode,
  ContactItem,
  ContactSource,
  NoteItem,
  NoteSource,
  TaskItem,
  WeatherAlert,
  WeatherDailyForecast,
  WeatherLocation,
  WeatherSnapshot,
  WorkspaceSection,
  WorldClockCity,
} from './types/clockenstein';
import {
  addDays,
  addMonths,
  advanceRecurringTask,
  computeAlarmFireTimes,
  endOfDay,
  expandEventsInRange,
  formatGermanDate,
  formatTime,
  GERMAN_MONTHS,
  getIsoWeekday,
  getIsoWeekNumber,
  pad2,
  parseLocalDateTime,
  startOfDay,
  startOfWeek,
  toDateKey,
  toLocalDateTimeInput,
} from './utils/dateUtils';
import { getEffectiveAlarms, touchSyncMetadata } from './utils/icsUtils';
import { playNotificationSound } from './utils/soundUtils';
import {
  safeGetStorage,
  safeLoadJson,
  safeSaveJson,
  safeSetStorage,
} from './utils/storageUtils';
import {
  syncCardDavSourceWeb,
  syncNextcloudNotesSourceWeb,
} from './utils/contactsNotesUtils';
import {
  alertMeetsMinSeverity,
  fetchWeatherSnapshot,
  formatTemp,
  getAlertSeverityMeta,
} from './utils/weatherService';

const STORAGE_KEYS = {
  sources: 'clockenstein_sources_v1',
  events: 'clockenstein_events_v1',
  tasks: 'clockenstein_tasks_v1',
  alarms: 'clockenstein_alarms_v1',
  worldClocks: 'clockenstein_worldclocks_v1',
  deckBoards: 'clockenstein_deck_boards_v1',
  contactSources: 'clockenstein_contact_sources_v1',
  contacts: 'clockenstein_contacts_v1',
  noteSources: 'clockenstein_note_sources_v1',
  notes: 'clockenstein_notes_v1',
  weatherLocations: 'clockenstein_weather_locations_v1',
  weatherCache: 'clockenstein_weather_cache_v1',
  weatherSeenAlerts: 'clockenstein_weather_seen_alerts_v1',
  settings: 'clockenstein_settings_v2',
  randomTestSeed: 'clockenstein_random_test_seed_v1',
};

export default function App() {
  const [sources, setSources] = useState<CalendarSource[]>(() =>
    safeLoadJson(STORAGE_KEYS.sources, createInitialSources)
  );
  const [events, setEvents] = useState<CalendarEvent[]>(() => {
    const existingRaw = safeGetStorage(STORAGE_KEYS.events);
    if (!existingRaw) {
      safeSetStorage(STORAGE_KEYS.randomTestSeed, '1');
      return createInitialEvents();
    }
    const loaded = safeLoadJson(STORAGE_KEYS.events, createInitialEvents);
    if (!safeGetStorage(STORAGE_KEYS.randomTestSeed)) {
      const currentSources = safeLoadJson(STORAGE_KEYS.sources, createInitialSources);
      const extra = generateRandomTestEvents(currentSources, 18, new Date());
      safeSetStorage(STORAGE_KEYS.randomTestSeed, '1');
      return [...loaded, ...extra];
    }
    return loaded;
  });
  const [tasks, setTasks] = useState<TaskItem[]>(() =>
    safeLoadJson(STORAGE_KEYS.tasks, createInitialTasks)
  );
  const [alarms, setAlarms] = useState<AlarmItem[]>(() =>
    safeLoadJson(STORAGE_KEYS.alarms, createInitialAlarms)
  );
  const [worldClocks, setWorldClocks] = useState<WorldClockCity[]>(() =>
    safeLoadJson(STORAGE_KEYS.worldClocks, createInitialWorldClocks)
  );
  const [deckBoards, setDeckBoards] = useState<DeckBoard[]>(() =>
    safeLoadJson(STORAGE_KEYS.deckBoards, () => INITIAL_BOARDS)
  );
  const [contactSources, setContactSources] = useState<ContactSource[]>(() =>
    safeLoadJson(STORAGE_KEYS.contactSources, createInitialContactSources)
  );
  const [contacts, setContacts] = useState<ContactItem[]>(() =>
    safeLoadJson(STORAGE_KEYS.contacts, createInitialContacts)
  );
  const [noteSources, setNoteSources] = useState<NoteSource[]>(() =>
    safeLoadJson(STORAGE_KEYS.noteSources, createInitialNoteSources)
  );
  const [notes, setNotes] = useState<NoteItem[]>(() =>
    safeLoadJson(STORAGE_KEYS.notes, createInitialNotes)
  );
  // Sitzungs-Passwörter für CardDAV / Nextcloud Notes (niemals in localStorage!)
  const sessionPasswordsRef = useRef<Record<string, string>>({});
  const [settingsInitialTab, setSettingsInitialTab] = useState<SettingsTab | undefined>(undefined);
  const [weatherLocations, setWeatherLocations] = useState<WeatherLocation[]>(() =>
    safeLoadJson(STORAGE_KEYS.weatherLocations, createInitialWeatherLocations)
  );
  const [weatherSnapshots, setWeatherSnapshots] = useState<Record<string, WeatherSnapshot>>(() =>
    safeLoadJson(STORAGE_KEYS.weatherCache, () => ({}))
  );
  const [weatherLoadingIds, setWeatherLoadingIds] = useState<Record<string, boolean>>({});
  const [weatherErrors, setWeatherErrors] = useState<Record<string, string | null>>({});
  const [weatherFocusDate, setWeatherFocusDate] = useState<string | null>(null);
  const [settings, setSettings] = useState<AppSettings>(() => {
    const loaded = safeLoadJson(STORAGE_KEYS.settings, () => DEFAULT_SETTINGS);
    return {
      ...DEFAULT_SETTINGS,
      ...loaded,
      modules: {
        ...DEFAULT_SETTINGS.modules,
        ...(loaded.modules || {}),
      },
    };
  });
  const [systemPrefersDark, setSystemPrefersDark] = useState<boolean>(() =>
    typeof window !== 'undefined' && window.matchMedia
      ? window.matchMedia('(prefers-color-scheme: dark)').matches
      : false
  );

  const [activeSection, setActiveSection] = useState<WorkspaceSection>('calendar');
  const [viewMode, setViewMode] = useState<CalendarViewMode>('week');
  const [selectedDate, setSelectedDate] = useState<Date>(() => new Date());
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [deckSidebarSlot, setDeckSidebarSlot] = useState<HTMLDivElement | null>(null);
  const [weatherSidebarSlot, setWeatherSidebarSlot] = useState<HTMLDivElement | null>(null);

  // Modals
  const [editingEventId, setEditingEventId] = useState<string | null>(null);
  const [newEventSlot, setNewEventSlot] = useState<{
    start: Date;
    end: Date;
    allDay?: boolean;
  } | null>(null);
  const [quickAddOpen, setQuickAddOpen] = useState(false);

  // Sync & Notifications
  const [isSyncingAll, setIsSyncingAll] = useState(false);
  const [notifications, setNotifications] = useState<ActiveNotification[]>([]);
  const firedEventRemindersRef = useRef<Set<string>>(new Set());
  const firedAlarmKeysRef = useRef<Set<string>>(new Set());
  const snoozeTimeoutsRef = useRef<number[]>([]);
  const contactsWorkspaceRef = useRef<ContactsWorkspaceHandle | null>(null);
  const notesWorkspaceRef = useRef<NotesWorkspaceHandle | null>(null);

  // Focus Timer (runs globally in background across sections)
  const [timerTotalSeconds, setTimerTotalSeconds] = useState(25 * 60);
  const [timerSecondsLeft, setTimerSecondsLeft] = useState(25 * 60);
  const [timerRunning, setTimerRunning] = useState(false);
  const [timerLabel, setTimerLabel] = useState('Fokus (25 Min.)');

  // Persist to localStorage (crash-proof with weather-cache eviction on QuotaExceededError)
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.sources, sources);
  }, [sources]);
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.events, events);
  }, [events]);
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.tasks, tasks);
  }, [tasks]);
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.alarms, alarms);
  }, [alarms]);
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.worldClocks, worldClocks);
  }, [worldClocks]);
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.deckBoards, deckBoards);
  }, [deckBoards]);
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.contactSources, contactSources);
  }, [contactSources]);
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.contacts, contacts);
  }, [contacts]);
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.noteSources, noteSources);
  }, [noteSources]);
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.notes, notes);
  }, [notes]);
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.weatherLocations, weatherLocations);
  }, [weatherLocations]);
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.weatherCache, weatherSnapshots);
  }, [weatherSnapshots]);
  useEffect(() => {
    safeSaveJson(STORAGE_KEYS.settings, settings);
  }, [settings]);

  // Subscribe to OS / GTK3 preferred color scheme changes live
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    setSystemPrefersDark(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setSystemPrefersDark(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  // Apply resolved Dark/Light theme class on <html> (System/GTK3 preferred by default)
  const effectiveDark =
    settings.theme === 'dark' || (settings.theme === 'system' && systemPrefersDark);

  useEffect(() => {
    const root = document.documentElement;
    if (effectiveDark) {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
  }, [effectiveDark]);

  // If the currently open optional module is turned off in Settings, return to Calendar
  useEffect(() => {
    if (
      (activeSection === 'tasks' && !settings.modules.tasks) ||
      (activeSection === 'deck' && !settings.modules.deck) ||
      (activeSection === 'contacts' && !settings.modules.contacts) ||
      (activeSection === 'notes' && !settings.modules.notes) ||
      (activeSection === 'weather' && !settings.modules.weather) ||
      (activeSection === 'clocks' && !settings.modules.clocks) ||
      (activeSection === 'worldclock' && !settings.modules.worldclock)
    ) {
      setActiveSection('calendar');
    }
  }, [activeSection, settings.modules]);

  // Cleanup snooze timeouts on unmount
  useEffect(() => {
    return () => {
      snoozeTimeoutsRef.current.forEach((id) => window.clearTimeout(id));
    };
  }, []);

  const pushNotification = useCallback(
    (notif: ActiveNotification) => {
      setNotifications((prev) => [notif, ...prev.filter((x) => x.id !== notif.id)].slice(0, 4));
      if (settings.soundEnabled) {
        playNotificationSound(notif.sound);
      }
    },
    [settings.soundEnabled]
  );

  // Weather Module: default location, lazy Open-Meteo fetch, periodic refresh & severe weather alert triggers
  const defaultWeatherLocation = useMemo(
    () => weatherLocations.find((l) => l.isDefault) || weatherLocations[0] || null,
    [weatherLocations]
  );

  const seenWeatherAlertIdsRef = useRef<Set<string>>(
    new Set(safeLoadJson<string[]>(STORAGE_KEYS.weatherSeenAlerts, () => []))
  );

  const refreshWeatherForLocation = useCallback(async (loc: WeatherLocation) => {
    setWeatherLoadingIds((prev) => ({ ...prev, [loc.id]: true }));
    setWeatherErrors((prev) => ({ ...prev, [loc.id]: null }));
    try {
      const snap = await fetchWeatherSnapshot(loc);
      setWeatherSnapshots((prev) => ({ ...prev, [loc.id]: snap }));
    } catch (err) {
      setWeatherErrors((prev) => ({
        ...prev,
        [loc.id]: err instanceof Error ? err.message : 'Wetterabruf fehlgeschlagen.',
      }));
    } finally {
      setWeatherLoadingIds((prev) => ({ ...prev, [loc.id]: false }));
    }
  }, []);

  // Only poll Open-Meteo / Bright Sky when Weather module is enabled!
  useEffect(() => {
    if (!settings.modules.weather || !defaultWeatherLocation) return;
    const cached = weatherSnapshots[defaultWeatherLocation.id];
    const ageMs = cached ? Date.now() - Date.parse(cached.fetchedAt) : Infinity;
    if (
      !cached ||
      (cached.schemaVersion ?? 0) < 2 ||
      Number.isNaN(ageMs) ||
      ageMs > 15 * 60 * 1000
    ) {
      void refreshWeatherForLocation(defaultWeatherLocation);
    }
    const intervalId = window.setInterval(() => {
      void refreshWeatherForLocation(defaultWeatherLocation);
    }, 15 * 60 * 1000);
    return () => window.clearInterval(intervalId);
  }, [
    settings.modules.weather,
    defaultWeatherLocation?.id,
    refreshWeatherForLocation,
  ]);

  // Trigger severe weather desktop notifications for unseen alerts on default location
  useEffect(() => {
    if (!settings.modules.weather || !settings.weatherAlertsEnabled || !defaultWeatherLocation) {
      return;
    }
    const snap = weatherSnapshots[defaultWeatherLocation.id];
    if (!snap || snap.alerts.length === 0) return;

    let added = false;
    for (const alert of snap.alerts) {
      if (!alertMeetsMinSeverity(alert.severity, settings.weatherAlertMinSeverity)) continue;
      if (seenWeatherAlertIdsRef.current.has(alert.id)) continue;
      seenWeatherAlertIdsRef.current.add(alert.id);
      added = true;
      const meta = getAlertSeverityMeta(alert.severity);
      pushNotification({
        id: `weather_alert_${alert.id}`,
        kind: 'weather',
        title: `${meta.label}: ${alert.event}`,
        subtitle: `${defaultWeatherLocation.name} · ${alert.headline}`,
        triggeredAt: new Date().toISOString(),
        snoozeMinutes: 15,
        sound: alert.severity === 'severe' || alert.severity === 'extreme' ? 'bell' : 'chime',
        sourceId: alert.id,
      });
    }
    if (added) {
      const persisted = Array.from(seenWeatherAlertIdsRef.current).slice(-80);
      safeSaveJson(STORAGE_KEYS.weatherSeenAlerts, persisted);
    }
  }, [
    settings.modules.weather,
    settings.weatherAlertsEnabled,
    settings.weatherAlertMinSeverity,
    defaultWeatherLocation,
    weatherSnapshots,
    pushNotification,
  ]);

  const handleAddWeatherLocation = useCallback((loc: Omit<WeatherLocation, 'isDefault'>) => {
    setWeatherLocations((prev) => {
      if (prev.some((x) => x.id === loc.id)) return prev;
      return [...prev, { ...loc, isDefault: prev.length === 0 }];
    });
  }, []);

  const handleRemoveWeatherLocation = useCallback((locationId: string) => {
    setWeatherLocations((prev) => {
      const next = prev.filter((x) => x.id !== locationId);
      if (next.length > 0 && !next.some((x) => x.isDefault)) {
        next[0] = { ...next[0], isDefault: true };
      }
      return next;
    });
  }, []);

  const handleSetDefaultWeatherLocation = useCallback((locationId: string) => {
    setWeatherLocations((prev) =>
      prev.map((x) => ({ ...x, isDefault: x.id === locationId }))
    );
  }, []);

  // Calendar compact weather lookup maps (only active when module & calendar preview are enabled)
  const defaultWeatherSnapshot = defaultWeatherLocation
    ? weatherSnapshots[defaultWeatherLocation.id]
    : undefined;

  const calendarWeatherDailyByDate = useMemo(() => {
    if (!settings.modules.weather || !settings.weatherShowInCalendar || !defaultWeatherSnapshot) {
      return undefined;
    }
    const map: Record<string, WeatherDailyForecast> = {};
    for (const day of defaultWeatherSnapshot.daily) {
      map[day.date] = day;
    }
    return map;
  }, [settings.modules.weather, settings.weatherShowInCalendar, defaultWeatherSnapshot]);

  const calendarWeatherAlertsByDate = useMemo(() => {
    if (!settings.modules.weather || !settings.weatherShowInCalendar || !defaultWeatherSnapshot) {
      return undefined;
    }
    const map: Record<string, WeatherAlert[]> = {};
    const todayKey = toDateKey(new Date());
    for (const alert of defaultWeatherSnapshot.alerts) {
      const onsetKey = alert.onset?.slice(0, 10) || todayKey;
      const expiresKey = alert.expires?.slice(0, 10) || onsetKey;
      for (const day of defaultWeatherSnapshot.daily) {
        if (day.date >= onsetKey && day.date <= expiresKey) {
          if (!map[day.date]) map[day.date] = [];
          map[day.date].push(alert);
        }
      }
    }
    return map;
  }, [settings.modules.weather, settings.weatherShowInCalendar, defaultWeatherSnapshot]);

  const sidebarWeatherTemp = useMemo(() => {
    if (!settings.modules.weather || !defaultWeatherSnapshot) return undefined;
    return formatTemp(defaultWeatherSnapshot.current.temperature, settings.weatherUnit, false);
  }, [settings.modules.weather, defaultWeatherSnapshot, settings.weatherUnit]);

  // Background Focus Timer tick
  useEffect(() => {
    if (!timerRunning) return;
    const id = window.setInterval(() => {
      setTimerSecondsLeft((prev) => {
        if (prev <= 1) {
          setTimerRunning(false);
          pushNotification({
            id: `timer_${Date.now()}`,
            kind: 'timer',
            title: 'Timer abgelaufen',
            subtitle: `${timerLabel} wurde abgeschlossen.`,
            triggeredAt: new Date().toISOString(),
            snoozeMinutes: 5,
            sound: 'bell',
          });
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [timerRunning, timerLabel, pushNotification]);

  // Clockenstein Background Notification & Alarm Agent (checks every 10s)
  useEffect(() => {
    const checkRemindersAndAlarms = () => {
      const now = new Date();
      const todayKey = toDateKey(now);
      const currentHHMM = `${pad2(now.getHours())}:${pad2(now.getMinutes())}`;
      const currentIsoDay = getIsoWeekday(now);

      // 1. Check active alarms
      for (const alarm of alarms) {
        if (!alarm.enabled) continue;
        if (!alarm.days.includes(currentIsoDay)) continue;
        if (alarm.time === currentHHMM) {
          const fireKey = `${alarm.id}_${todayKey}_${currentHHMM}`;
          if (!firedAlarmKeysRef.current.has(fireKey)) {
            firedAlarmKeysRef.current.add(fireKey);
            pushNotification({
              id: fireKey,
              kind: 'alarm',
              title: alarm.label,
              subtitle: `Wecker · ${alarm.time} Uhr`,
              triggeredAt: now.toISOString(),
              snoozeMinutes: alarm.snoozeMinutes,
              sound: alarm.sound,
              sourceId: alarm.id,
            });
          }
        }
      }

      // 2. Check VEVENT reminders (multi-VALARM, RELATED=START/END, absolute, REPEAT/DURATION)
      const visibleIds = new Set(sources.filter((s) => s.visible).map((s) => s.id));
      const eventById = new Map(events.map((ev) => [ev.id, ev]));
      const upcoming = expandEventsInRange(
        events,
        visibleIds,
        startOfDay(addDays(now, -1)),
        endOfDay(addDays(now, 1))
      );

      for (const inst of upcoming) {
        const baseEv = eventById.get(inst.eventId);
        const effAlarms = getEffectiveAlarms(baseEv || inst, false);
        if (effAlarms.length === 0) continue;

        for (let alIdx = 0; alIdx < effAlarms.length; alIdx++) {
          const al = effAlarms[alIdx];
          if (al.triggerType === 'absolute') continue; // evaluated independently below
          for (const { fireAt, repeatIndex } of computeAlarmFireTimes(al, inst.start, inst.end)) {
            const diffMs = now.getTime() - fireAt.getTime();
            if (diffMs >= 0 && diffMs < 60000) {
              const fireKey = `evrem_${inst.instanceId}_${al.id || alIdx}_${repeatIndex}`;
              if (!firedEventRemindersRef.current.has(fireKey)) {
                firedEventRemindersRef.current.add(fireKey);
                const repSuffix = repeatIndex > 0 ? ` (Wiederholung ${repeatIndex + 1})` : '';
                const timeInfo = inst.allDay
                  ? 'Ganztägig'
                  : al.related === 'END'
                    ? `Endet um ${formatTime(inst.end)} Uhr`
                    : `Beginnt um ${formatTime(inst.start)} Uhr`;
                pushNotification({
                  id: fireKey,
                  kind: 'event',
                  title: inst.title,
                  subtitle: `${timeInfo}${inst.location ? ` · ${inst.location}` : ''}${repSuffix}`,
                  triggeredAt: now.toISOString(),
                  snoozeMinutes: 5,
                  sound: al.action === 'AUDIO' ? 'bell' : 'chime',
                  sourceId: inst.eventId,
                });
              }
            }
          }
        }
      }

      // 2b. Absolute DATE-TIME VALARM triggers on visible VEVENTs (independent of event day window)
      for (const ev of events) {
        if (!visibleIds.has(ev.calendarId)) continue;
        if (ev.status && ev.status.toUpperCase() === 'CANCELLED') continue;
        const effAlarms = getEffectiveAlarms(ev, false);
        for (let alIdx = 0; alIdx < effAlarms.length; alIdx++) {
          const al = effAlarms[alIdx];
          if (al.triggerType !== 'absolute') continue;
          for (const { fireAt, repeatIndex } of computeAlarmFireTimes(al, null, null)) {
            const diffMs = now.getTime() - fireAt.getTime();
            if (diffMs >= 0 && diffMs < 60000) {
              const fireKey = `evabs_${ev.id}_${al.id || alIdx}_${repeatIndex}`;
              if (!firedEventRemindersRef.current.has(fireKey)) {
                firedEventRemindersRef.current.add(fireKey);
                const repSuffix = repeatIndex > 0 ? ` (Wiederholung ${repeatIndex + 1})` : '';
                pushNotification({
                  id: fireKey,
                  kind: 'event',
                  title: ev.title,
                  subtitle: `Erinnerung · ${formatTime(fireAt)} Uhr${
                    ev.location ? ` · ${ev.location}` : ''
                  }${repSuffix}`,
                  triggeredAt: now.toISOString(),
                  snoozeMinutes: 5,
                  sound: al.action === 'AUDIO' ? 'bell' : 'chime',
                  sourceId: ev.id,
                });
              }
            }
          }
        }
      }

      // 3. Check open VTODO task reminders (multi-VALARM, START/DUE, absolute, REPEAT/DURATION)
      for (const task of tasks) {
        if (task.completed || task.status === 'COMPLETED') continue;
        const effAlarms = getEffectiveAlarms(task, true);
        if (effAlarms.length === 0) continue;

        const startDt = task.startDate
          ? new Date(
              parseLocalDateTime(task.startDate).getFullYear(),
              parseLocalDateTime(task.startDate).getMonth(),
              parseLocalDateTime(task.startDate).getDate(),
              9,
              0,
              0,
              0
            )
          : null;
        const dueDt = task.dueDate
          ? new Date(
              parseLocalDateTime(task.dueDate).getFullYear(),
              parseLocalDateTime(task.dueDate).getMonth(),
              parseLocalDateTime(task.dueDate).getDate(),
              9,
              0,
              0,
              0
            )
          : null;

        for (let alIdx = 0; alIdx < effAlarms.length; alIdx++) {
          const al = effAlarms[alIdx];
          for (const { fireAt, repeatIndex } of computeAlarmFireTimes(al, startDt, dueDt)) {
            const diffMs = now.getTime() - fireAt.getTime();
            if (diffMs >= 0 && diffMs < 60000) {
              const fireKey = `taskrem_${task.id}_${al.id || alIdx}_${repeatIndex}_${toLocalDateTimeInput(fireAt)}`;
              if (!firedEventRemindersRef.current.has(fireKey)) {
                firedEventRemindersRef.current.add(fireKey);
                const repSuffix = repeatIndex > 0 ? ` (Wiederholung ${repeatIndex + 1})` : '';
                const dueInfo = task.dueDate ? ` · Fällig ${task.dueDate}` : '';
                pushNotification({
                  id: fireKey,
                  kind: 'event',
                  title: `Aufgabe: ${task.title}`,
                  subtitle: `Erinnerung${dueInfo}${repSuffix}`,
                  triggeredAt: now.toISOString(),
                  snoozeMinutes: 5,
                  sound: al.action === 'AUDIO' ? 'bell' : 'chime',
                  sourceId: task.id,
                });
              }
            }
          }
        }
      }
    };

    checkRemindersAndAlarms();
    const intervalId = window.setInterval(checkRemindersAndAlarms, 10000);
    return () => window.clearInterval(intervalId);
  }, [alarms, events, tasks, sources, pushNotification]);

  // Keyboard shortcuts (when not typing in inputs)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isInput =
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable);

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setQuickAddOpen((v) => !v);
        return;
      }

      if ((e.metaKey || e.ctrlKey) && e.key === ',') {
        e.preventDefault();
        setActiveSection((prev) => (prev === 'settings' ? 'calendar' : 'settings'));
        return;
      }

      if (isInput || editingEventId || newEventSlot || quickAddOpen) return;

      if (e.key === 'Escape' && activeSection === 'settings') {
        e.preventDefault();
        setActiveSection('calendar');
        return;
      }

      if (activeSection === 'settings' || activeSection === 'deck') return;

      const key = e.key.toLowerCase();
      if (key === 't') {
        setSelectedDate(new Date());
      } else if (key === 'n') {
        e.preventDefault();
        setQuickAddOpen(true);
      } else if (activeSection === 'calendar') {
        if (key === 'd') setViewMode('day');
        else if (key === 'w') setViewMode('week');
        else if (key === 'm') setViewMode('month');
        else if (key === 'a') setViewMode('agenda');
        else if (key === 'j' || key === 'y') setViewMode('year');
        else if (e.key === 'ArrowLeft') handleNavigatePeriod(-1);
        else if (e.key === 'ArrowRight') handleNavigatePeriod(1);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  });

  // Compute event date keys for mini calendar dots (current +/- 2 months)
  const eventDateKeys = useMemo(() => {
    const visibleIds = new Set(sources.filter((s) => s.visible).map((s) => s.id));
    const start = addMonths(startOfDay(selectedDate), -2);
    const end = addMonths(endOfDay(selectedDate), 2);
    const list = expandEventsInRange(events, visibleIds, start, end);
    const keys = new Set<string>();
    for (const inst of list) {
      keys.add(toDateKey(inst.start));
    }
    return keys;
  }, [events, sources, selectedDate]);

  const handleNavigatePeriod = (direction: -1 | 1) => {
    setSelectedDate((prev) => {
      if (viewMode === 'year') return addMonths(prev, direction * 12);
      if (viewMode === 'month') return addMonths(prev, direction);
      if (viewMode === 'week') return addDays(prev, direction * 7);
      if (viewMode === 'day') return addDays(prev, direction);
      return addDays(prev, direction * 14);
    });
  };

  const handleOpenNewEvent = (start?: Date, end?: Date, allDay = false) => {
    const base = start || new Date(selectedDate.getFullYear(), selectedDate.getMonth(), selectedDate.getDate(), 10, 0);
    const endDt = end || new Date(base.getTime() + 60 * 60000);
    setEditingEventId(null);
    setNewEventSlot({ start: base, end: endDt, allDay });
  };

  const handleSaveEvent = (ev: CalendarEvent) => {
    setEvents((prev) => {
      const exists = prev.some((x) => x.id === ev.id);
      return exists ? prev.map((x) => (x.id === ev.id ? ev : x)) : [...prev, ev];
    });
    setEditingEventId(null);
    setNewEventSlot(null);
  };

  const handleDeleteEvent = (eventId: string) => {
    setEvents((prev) => prev.filter((e) => e.id !== eventId));
    setEditingEventId(null);
  };

  const handleMoveEvent = (
    eventId: string,
    newStart: Date,
    newEnd: Date,
    newAllDay?: boolean
  ) => {
    setEvents((prev) =>
      prev.map((ev) => {
        if (ev.id !== eventId) return ev;
        const src = sources.find((s) => s.id === ev.calendarId);
        if (src?.readOnly || src?.syncStatus === 'offline_readonly') return ev;
        const allDay = newAllDay !== undefined ? newAllDay : ev.allDay;
        return touchSyncMetadata(
          {
            ...ev,
            allDay,
            start: allDay ? `${toDateKey(newStart)}T00:00` : toLocalDateTimeInput(newStart),
            end: allDay ? `${toDateKey(newEnd)}T23:59` : toLocalDateTimeInput(newEnd),
          },
          { isNew: false, prev: ev, isTask: false }
        );
      })
    );
  };

  const handleDuplicateEvent = (ev: CalendarEvent) => {
    const copy: CalendarEvent = touchSyncMetadata(
      {
        ...ev,
        id: `ev_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        title: `${ev.title} (Kopie)`,
        remoteUid: undefined,
        recurrenceId: undefined,
        extraIcsSiblings: undefined,
        sequence: undefined,
        createdAt: undefined,
        lastModified: undefined,
      },
      { isNew: true, isTask: false }
    );
    setEvents((prev) => [...prev, copy]);
    setEditingEventId(null);
  };

  const handleSyncAll = () => {
    setIsSyncingAll(true);
    setSources((prev) =>
      prev.map((s) =>
        s.provider !== 'local' && s.syncStatus !== 'offline_readonly'
          ? { ...s, syncStatus: 'syncing' }
          : s
      )
    );
    window.setTimeout(() => {
      const nowIso = new Date().toISOString();
      setSources((prev) =>
        prev.map((s) =>
          s.syncStatus === 'syncing'
            ? { ...s, syncStatus: 'synced', lastSyncedAt: nowIso }
            : s
        )
      );
      setIsSyncingAll(false);
    }, 650);
  };

  const handleSyncSingleSource = (sourceId: string) => {
    setSources((prev) =>
      prev.map((s) => (s.id === sourceId ? { ...s, syncStatus: 'syncing' } : s))
    );
    window.setTimeout(() => {
      const nowIso = new Date().toISOString();
      setSources((prev) =>
        prev.map((s) =>
          s.id === sourceId
            ? { ...s, syncStatus: 'synced', lastSyncedAt: nowIso }
            : s
        )
      );
    }, 550);
  };

  const handleToggleOfflineMode = (sourceId: string) => {
    setSources((prev) =>
      prev.map((s) => {
        if (s.id !== sourceId) return s;
        const goingOnline = s.syncStatus === 'offline_readonly' || s.syncStatus === 'error';
        return {
          ...s,
          syncStatus: goingOnline ? 'synced' : 'offline_readonly',
          lastSyncedAt: goingOnline ? new Date().toISOString() : s.lastSyncedAt,
        };
      })
    );
  };

  const handleSnoozeNotification = (notif: ActiveNotification, minutes: number) => {
    setNotifications((prev) => prev.filter((x) => x.id !== notif.id));
    const timeoutId = window.setTimeout(() => {
      pushNotification({
        ...notif,
        id: `${notif.id}_snooze_${Date.now()}`,
        subtitle: `Erneut erinnert nach ${minutes} Min. · ${notif.subtitle}`,
        triggeredAt: new Date().toISOString(),
      });
    }, minutes * 60000);
    snoozeTimeoutsRef.current.push(timeoutId);
  };

  const handleResetDemoData = () => {
    setSources(createInitialSources());
    setEvents(createInitialEvents());
    setTasks(createInitialTasks());
    setAlarms(createInitialAlarms());
    setWorldClocks(createInitialWorldClocks());
    setDeckBoards(INITIAL_BOARDS);
    setContactSources(createInitialContactSources());
    setContacts(createInitialContacts());
    setNoteSources(createInitialNoteSources());
    setNotes(createInitialNotes());
    sessionPasswordsRef.current = {};
    setWeatherLocations(createInitialWeatherLocations());
    setWeatherSnapshots({});
    setSettings(DEFAULT_SETTINGS);
  };

  const contactsCountBySource = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const c of contacts) counts[c.sourceId] = (counts[c.sourceId] ?? 0) + 1;
    return counts;
  }, [contacts]);

  const notesCountBySource = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const n of notes) counts[n.sourceId] = (counts[n.sourceId] ?? 0) + 1;
    return counts;
  }, [notes]);

  const handleSyncSingleContactSource = async (sourceId: string): Promise<string> => {
    const src = contactSources.find((s) => s.id === sourceId);
    if (!src || src.provider !== 'carddav') return 'Kein CardDAV-Adressbuch.';
    const pwd = sessionPasswordsRef.current[sourceId] ?? '';
    const res = await syncCardDavSourceWeb(src, pwd, contacts);
    setContacts(res.contacts);
    setContactSources((prev) =>
      prev.map((s) =>
        s.id === sourceId
          ? { ...s, syncStatus: 'synced', lastSyncedAt: new Date().toISOString(), errorMessage: undefined }
          : s
      )
    );
    return `CardDAV abgeglichen: ${res.pulled} Kontakt(e) geladen.`;
  };

  const handleSyncAllCardDav = async (): Promise<string> => {
    const cdav = contactSources.filter((s) => s.provider === 'carddav');
    if (cdav.length === 0) return 'Noch kein CardDAV-Konto konfiguriert.';
    let totalPulled = 0;
    let working = contacts;
    for (const src of cdav) {
      const res = await syncCardDavSourceWeb(src, sessionPasswordsRef.current[src.id] ?? '', working);
      working = res.contacts;
      totalPulled += res.pulled;
    }
    setContacts(working);
    return `CardDAV abgeglichen: ${totalPulled} Kontakt(e) geladen.`;
  };

  const handleSyncSingleNoteSource = async (sourceId: string): Promise<string> => {
    const src = noteSources.find((s) => s.id === sourceId);
    if (!src || src.provider !== 'nextcloud_notes') return 'Kein Nextcloud-Notes-Konto.';
    const pwd = sessionPasswordsRef.current[sourceId] ?? '';
    const res = await syncNextcloudNotesSourceWeb(src, pwd, notes);
    setNotes(res.notes);
    setNoteSources((prev) =>
      prev.map((s) =>
        s.id === sourceId
          ? { ...s, syncStatus: 'synced', lastSyncedAt: new Date().toISOString(), errorMessage: undefined }
          : s
      )
    );
    return `Nextcloud Notes abgeglichen: ${res.pulled} empfangen, ${res.pushed} gesendet.`;
  };

  const handleSyncAllNextcloudNotes = async (): Promise<string> => {
    const nc = noteSources.filter((s) => s.provider === 'nextcloud_notes');
    if (nc.length === 0) return 'Noch kein Nextcloud-Notes-Konto konfiguriert.';
    let totalPulled = 0;
    let totalPushed = 0;
    let working = notes;
    for (const src of nc) {
      const res = await syncNextcloudNotesSourceWeb(src, sessionPasswordsRef.current[src.id] ?? '', working);
      working = res.notes;
      totalPulled += res.pulled;
      totalPushed += res.pushed;
    }
    setNotes(working);
    return `Nextcloud Notes abgeglichen: ${totalPulled} empfangen, ${totalPushed} gesendet.`;
  };

  // Current period title for Calendar Top Bar
  const periodTitle = useMemo(() => {
    if (viewMode === 'year') {
      return `Jahr ${selectedDate.getFullYear()}`;
    }
    if (viewMode === 'month') {
      return `${GERMAN_MONTHS[selectedDate.getMonth()]} ${selectedDate.getFullYear()}`;
    }
    if (viewMode === 'week') {
      const start = startOfWeek(selectedDate, true);
      const end = addDays(start, 6);
      const kw = getIsoWeekNumber(start);
      if (start.getMonth() === end.getMonth()) {
        return `${start.getDate()}.–${end.getDate()}. ${GERMAN_MONTHS[start.getMonth()]} ${start.getFullYear()} · KW ${kw}`;
      }
      return `${start.getDate()}. ${GERMAN_MONTHS[start.getMonth()].slice(0, 3)} – ${end.getDate()}. ${GERMAN_MONTHS[end.getMonth()].slice(0, 3)} ${end.getFullYear()} · KW ${kw}`;
    }
    if (viewMode === 'day') {
      return formatGermanDate(selectedDate);
    }
    return `Agenda · ${GERMAN_MONTHS[selectedDate.getMonth()]} ${selectedDate.getFullYear()}`;
  }, [viewMode, selectedDate]);

  const editingEvent = editingEventId
    ? events.find((e) => e.id === editingEventId) || null
    : null;

  const openTasksCount = tasks.filter((t) => !t.completed).length;
  const openDeckCardsCount = useMemo(
    () =>
      deckBoards
        .filter((b) => !b.archived)
        .reduce((sum, b) => sum + b.cards.filter((c) => !c.archived).length, 0),
    [deckBoards]
  );
  const activeAlarmsCount = alarms.filter((a) => a.enabled).length;

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col bg-slate-50 dark:bg-[#0B1117] text-slate-900 dark:text-slate-100">
      {/* Top Bar: Clean 3-zone header */}
      <header className="h-14 shrink-0 px-4 lg:px-6 bg-white dark:bg-[#111821] border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-4">
        {/* Zone 1: Back Arrow (in Settings) or Neuer Termin */}
        <div className="flex items-center gap-2.5 shrink-0">
          {activeSection === 'settings' ? (
            <button
              type="button"
              onClick={() => setActiveSection('calendar')}
              title="Zurück zur Kalenderansicht (Esc)"
              aria-label="Zurück zur Kalenderansicht"
              className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs sm:text-sm font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 hover:border-slate-300 dark:hover:border-slate-600 transition-colors whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-600"
            >
              <ArrowLeft className="w-4 h-4 shrink-0" />
              <span className="hidden sm:inline">Kalender</span>
            </button>
          ) : (
            <>
              <button
                type="button"
                aria-label="Seitenleiste öffnen"
                onClick={() => setMobileSidebarOpen(true)}
                className="lg:hidden p-1.5 -ml-1.5 rounded-md text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
              >
                <Menu className="w-5 h-5" />
              </button>
              <button
                type="button"
                onClick={() => {
                  if (activeSection === 'contacts') {
                    contactsWorkspaceRef.current?.startNewContact();
                  } else if (activeSection === 'notes') {
                    notesWorkspaceRef.current?.createNewNote();
                  } else {
                    handleOpenNewEvent();
                  }
                }}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white text-xs sm:text-sm font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-600"
              >
                <Plus className="w-4 h-4 shrink-0" />
                <span>
                  {activeSection === 'contacts'
                    ? 'Neuer Kontakt'
                    : activeSection === 'notes'
                      ? 'Neue Notiz'
                      : 'Neuer Termin'}
                </span>
              </button>
            </>
          )}
        </div>

        {/* Zone 2: Contextual Navigation */}
        {activeSection === 'calendar' ? (
          <div className="flex items-center gap-3 min-w-0">
            <div className="flex items-center gap-1 shrink-0">
              <button
                type="button"
                onClick={() => setSelectedDate(new Date())}
                className="px-3 py-1.5 rounded-md border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer whitespace-nowrap"
              >
                Heute
              </button>
              <button
                type="button"
                aria-label="Vorheriger Zeitraum"
                onClick={() => handleNavigatePeriod(-1)}
                className="p-1.5 rounded-md text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <button
                type="button"
                aria-label="Nächster Zeitraum"
                onClick={() => handleNavigatePeriod(1)}
                className="p-1.5 rounded-md text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            <h1 className="hidden sm:block text-sm font-semibold text-slate-900 dark:text-slate-100 truncate">
              {periodTitle}
            </h1>

            <div className="hidden md:flex items-center gap-0.5 p-0.5 rounded-lg bg-slate-100 dark:bg-slate-800/90 shrink-0 ml-2">
              {(
                [
                  ['day', 'Tag'],
                  ['week', 'Woche'],
                  ['month', 'Monat'],
                  ['agenda', 'Agenda'],
                  ['year', 'Jahr'],
                ] as const
              ).map(([mode, label]) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => setViewMode(mode)}
                  className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors whitespace-nowrap cursor-pointer ${
                    viewMode === mode
                      ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="text-sm font-semibold text-slate-800 dark:text-slate-200 truncate">
            {activeSection === 'tasks' && 'Aufgaben & Zeitblockung'}
            {activeSection === 'deck' && 'Deck Kanban'}
            {activeSection === 'contacts' && 'Adressbuch'}
            {activeSection === 'notes' && 'Notizen & Tagesjournal'}
            {activeSection === 'weather' && 'Wetter & Vorhersage'}
            {activeSection === 'clocks' && 'Wecker & Fokus-Timer'}
            {activeSection === 'worldclock' && 'Weltzeituhr & Zeitzonen-Planer'}
            {activeSection === 'install' && 'Linux-Installation & GTK3-Theme'}
            {activeSection === 'settings' && 'Einstellungen'}
          </div>
        )}

        {/* Zone 3: Quick Add + Settings */}
        <div className="flex items-center gap-2 shrink-0">
          {timerRunning && settings.modules.clocks && activeSection !== 'clocks' && (
            <button
              type="button"
              onClick={() => setActiveSection('clocks')}
              className="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md border border-emerald-600/40 bg-emerald-50 dark:bg-emerald-950/40 text-xs font-mono tabular-nums font-medium text-emerald-800 dark:text-emerald-300 cursor-pointer whitespace-nowrap"
            >
              {pad2(Math.floor(timerSecondsLeft / 60))}:{pad2(timerSecondsLeft % 60)}
            </button>
          )}

          {activeSection !== 'settings' && (
            <button
              type="button"
              onClick={() => setQuickAddOpen(true)}
              title="Schnelleingabe (Strg+K oder N)"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:border-emerald-600 hover:text-emerald-700 dark:hover:text-emerald-400 transition-colors cursor-pointer whitespace-nowrap"
            >
              <Zap className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Schnelleingabe</span>
            </button>
          )}

          <button
            type="button"
            title={
              activeSection === 'settings'
                ? 'Zurück zur Kalenderansicht (Strg+,)'
                : 'Einstellungen öffnen (Strg+,)'
            }
            aria-label={
              activeSection === 'settings'
                ? 'Einstellungen schließen'
                : 'Einstellungen öffnen'
            }
            aria-pressed={activeSection === 'settings'}
            onClick={() => {
              setSettingsInitialTab(undefined);
              setActiveSection((prev) => (prev === 'settings' ? 'calendar' : 'settings'));
            }}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition-colors cursor-pointer whitespace-nowrap ${
              activeSection === 'settings'
                ? 'border-emerald-600 bg-emerald-50 dark:bg-emerald-950/50 text-emerald-900 dark:text-emerald-200'
                : 'border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            <Settings className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Einstellungen</span>
          </button>
        </div>
      </header>

      {/* Mobile Calendar View Switcher */}
      {activeSection === 'calendar' && (
        <div className="md:hidden px-4 py-2 bg-white dark:bg-[#111821] border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-2">
          <span className="text-xs font-semibold text-slate-800 dark:text-slate-200 truncate">
            {periodTitle}
          </span>
          <div className="flex items-center gap-0.5 p-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 shrink-0">
            {(
              [
                ['day', 'Tag'],
                ['week', 'Woche'],
                ['month', 'Monat'],
                ['agenda', 'Agenda'],
                ['year', 'Jahr'],
              ] as const
            ).map(([mode, label]) => (
              <button
                key={mode}
                type="button"
                onClick={() => setViewMode(mode)}
                className={`px-2 py-1 rounded text-[11px] font-medium whitespace-nowrap cursor-pointer ${
                  viewMode === mode
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100'
                    : 'text-slate-600 dark:text-slate-400'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Main Workspace Area */}
      <div className="flex-1 flex min-h-0 overflow-hidden">
        {activeSection !== 'settings' && (
          <Sidebar
            activeSection={activeSection}
            onSelectSection={setActiveSection}
            selectedDate={selectedDate}
            onSelectDate={setSelectedDate}
            modules={settings.modules}
            openTasksCount={openTasksCount}
            openDeckCardsCount={openDeckCardsCount}
            contactsCount={contacts.length}
            notesCount={notes.length}
            activeAlarmsCount={activeAlarmsCount}
            weatherCurrentTemp={sidebarWeatherTemp}
            eventDateKeys={eventDateKeys}
            showWeekNumbers={settings.showWeekNumbers}
            sidebarCalendarCount={settings.sidebarCalendarCount}
            sidebarWidth={settings.sidebarWidth}
            mobileOpen={mobileSidebarOpen}
            onCloseMobile={() => setMobileSidebarOpen(false)}
            deckSidebarSlotRef={setDeckSidebarSlot}
            weatherSidebarSlotRef={setWeatherSidebarSlot}
          />
        )}

        <main className="flex-1 min-w-0 h-full overflow-hidden">
          {activeSection === 'calendar' && (
            <CalendarViews
              viewMode={viewMode}
              selectedDate={selectedDate}
              events={events}
              sources={sources}
              showWeekNumbers={settings.showWeekNumbers}
              showMoonPhasesInMonth={Boolean(settings.showMoonPhasesInMonth)}
              showLeapYearInYear={Boolean(settings.showLeapYearInYear)}
              showDstChanges={Boolean(settings.showDstChanges)}
              showSeasons={Boolean(settings.showSeasons)}
              moonLatitude={defaultWeatherLocation?.latitude}
              workdayStartHour={settings.workdayStartHour}
              workdayEndHour={settings.workdayEndHour}
              collapseOffHours={settings.collapseOffHours}
              collapseWeekend={Boolean(settings.collapseWeekend)}
              showDescriptionDay={settings.showDescriptionDay}
              showDescriptionWeek={settings.showDescriptionWeek}
              showDescriptionAgenda={settings.showDescriptionAgenda}
              onSelectDate={setSelectedDate}
              onChangeView={setViewMode}
              onClickEvent={(id) => {
                setNewEventSlot(null);
                setEditingEventId(id);
              }}
              onCreateAtSlot={(start, end, allDay) => handleOpenNewEvent(start, end, allDay)}
              onMoveEvent={handleMoveEvent}
              weatherDailyByDate={calendarWeatherDailyByDate}
              weatherAlertsByDate={calendarWeatherAlertsByDate}
              weatherUnit={settings.weatherUnit}
              onOpenWeatherForDate={(dateKey) => {
                setWeatherFocusDate(dateKey);
                setActiveSection('weather');
              }}
            />
          )}

          {activeSection === 'tasks' && (
            <TasksWorkspace
              tasks={tasks}
              events={events}
              sources={sources}
              workdayStartHour={settings.workdayStartHour}
              workdayEndHour={settings.workdayEndHour}
              onAddTask={(task) => setTasks((prev) => [task, ...prev])}
              onUpdateTask={(updated) =>
                setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)))
              }
              onToggleTask={(taskId) =>
                setTasks((prev) =>
                  prev.map((t) => {
                    if (t.id !== taskId) return t;
                    const nextCompleted = !t.completed;
                    if (nextCompleted) {
                      const res = advanceRecurringTask(t);
                      if (res.advanced) {
                        return touchSyncMetadata(res.updatedTask, {
                          isNew: false,
                          prev: t,
                          isTask: true,
                        });
                      }
                    }
                    const nowUtc = new Date()
                      .toISOString()
                      .replace(/[-:]/g, '')
                      .replace(/\.\d{3}Z$/, 'Z');
                    return touchSyncMetadata(
                      {
                        ...t,
                        completed: nextCompleted,
                        status: (nextCompleted
                          ? 'COMPLETED'
                          : 'NEEDS-ACTION') as typeof t.status,
                        percentComplete: nextCompleted ? 100 : 0,
                        completedAt: nextCompleted ? nowUtc : undefined,
                      },
                      { isNew: false, prev: t, isTask: true }
                    );
                  })
                )
              }
              onDeleteTask={(taskId) =>
                setTasks((prev) => prev.filter((t) => t.id !== taskId))
              }
              onScheduleTaskAsEvent={(task, ev) => {
                setEvents((prev) => [...prev, ev]);
                setTasks((prev) =>
                  prev.map((t) =>
                    t.id === task.id ? { ...t, scheduledEventId: ev.id } : t
                  )
                );
              }}
            />
          )}

          {activeSection === 'deck' && (
            <DeckWorkspace
              boards={deckBoards}
              onChangeBoards={setDeckBoards}
              resolvedTheme={effectiveDark ? 'dark' : 'light'}
              onToggleTheme={(mode) =>
                setSettings((prev) => ({ ...prev, theme: mode }))
              }
              sidebarPortalTarget={deckSidebarSlot}
              onCloseMobileSidebar={() => setMobileSidebarOpen(false)}
            />
          )}

          {activeSection === 'contacts' && (
            <ContactsWorkspace
              ref={contactsWorkspaceRef}
              contacts={contacts}
              sources={contactSources}
              onSaveContact={(contact, isNew) => {
                setContacts((prev) =>
                  isNew ? [contact, ...prev] : prev.map((c) => (c.id === contact.id ? contact : c))
                );
              }}
              onDeleteContact={(contactId) =>
                setContacts((prev) => prev.filter((c) => c.id !== contactId))
              }
              onToggleFavorite={(contactId) =>
                setContacts((prev) =>
                  prev.map((c) =>
                    c.id === contactId
                      ? { ...c, favorite: !c.favorite, updatedAt: new Date().toISOString() }
                      : c
                  )
                )
              }
              onImportContacts={(imported) => {
                const next = [...contacts];
                const indexByUid = new Map(next.map((c, idx) => [c.uid, idx]));
                let added = 0;
                let updated = 0;
                for (const item of imported) {
                  const existingIdx = indexByUid.get(item.uid);
                  if (existingIdx !== undefined) {
                    next[existingIdx] = { ...item, id: next[existingIdx].id };
                    updated++;
                  } else {
                    next.push(item);
                    indexByUid.set(item.uid, next.length - 1);
                    added++;
                  }
                }
                setContacts(next);
                return { added, updated };
              }}
              onSyncCardDav={handleSyncAllCardDav}
              onOpenSyncSettings={() => {
                setSettingsInitialTab('contacts_sync');
                setActiveSection('settings');
              }}
            />
          )}

          {activeSection === 'notes' && (
            <NotesWorkspace
              ref={notesWorkspaceRef}
              notes={notes}
              sources={noteSources}
              onCreateNote={(note) => setNotes((prev) => [note, ...prev])}
              onUpdateNote={(noteId, patch) => {
                setNotes((prev) =>
                  prev.map((n) => {
                    if (n.id !== noteId) return n;
                    const src = noteSources.find((s) => s.id === (patch.sourceId ?? n.sourceId));
                    return {
                      ...n,
                      ...patch,
                      updatedAt: new Date().toISOString(),
                      syncDirty: src?.provider === 'nextcloud_notes' ? true : n.syncDirty,
                    };
                  })
                );
              }}
              onDeleteNote={(noteId) =>
                setNotes((prev) => prev.filter((n) => n.id !== noteId))
              }
              onSyncNextcloudNotes={handleSyncAllNextcloudNotes}
              onOpenSyncSettings={() => {
                setSettingsInitialTab('notes_sync');
                setActiveSection('settings');
              }}
            />
          )}

          {activeSection === 'weather' && (
            <WeatherWorkspace
              locations={weatherLocations}
              snapshots={weatherSnapshots}
              loadingIds={weatherLoadingIds}
              errors={weatherErrors}
              unit={settings.weatherUnit}
              focusDate={weatherFocusDate}
              onClearFocusDate={() => setWeatherFocusDate(null)}
              onRefreshLocation={(loc) => void refreshWeatherForLocation(loc)}
              onAddLocation={handleAddWeatherLocation}
              onRemoveLocation={handleRemoveWeatherLocation}
              onSetDefaultLocation={handleSetDefaultWeatherLocation}
              sidebarPortalTarget={weatherSidebarSlot}
              onCloseMobileSidebar={() => setMobileSidebarOpen(false)}
            />
          )}

          {activeSection === 'clocks' && (
            <ClocksWorkspace
              alarms={alarms}
              onAddAlarm={(alarm) => setAlarms((prev) => [...prev, alarm])}
              onToggleAlarm={(id) =>
                setAlarms((prev) =>
                  prev.map((a) => (a.id === id ? { ...a, enabled: !a.enabled } : a))
                )
              }
              onDeleteAlarm={(id) =>
                setAlarms((prev) => prev.filter((a) => a.id !== id))
              }
              onTestAlarm={(alarm) =>
                pushNotification({
                  id: `test_alarm_${Date.now()}`,
                  kind: 'alarm',
                  title: alarm.label,
                  subtitle: `Wecker-Test · ${alarm.time} Uhr`,
                  triggeredAt: new Date().toISOString(),
                  snoozeMinutes: alarm.snoozeMinutes,
                  sound: alarm.sound,
                  sourceId: alarm.id,
                })
              }
              timerSecondsLeft={timerSecondsLeft}
              timerTotalSeconds={timerTotalSeconds}
              timerRunning={timerRunning}
              timerLabel={timerLabel}
              onStartPauseTimer={() => {
                if (timerSecondsLeft === 0) {
                  setTimerSecondsLeft(timerTotalSeconds);
                }
                setTimerRunning((r) => !r);
              }}
              onResetTimer={() => {
                setTimerRunning(false);
                setTimerSecondsLeft(timerTotalSeconds);
              }}
              onSelectTimerPreset={(minutes, label) => {
                setTimerRunning(false);
                setTimerTotalSeconds(minutes * 60);
                setTimerSecondsLeft(minutes * 60);
                setTimerLabel(label);
              }}
            />
          )}

          {activeSection === 'worldclock' && (
            <WorldClockWorkspace
              cities={worldClocks}
              onAddCity={(city) => setWorldClocks((prev) => [...prev, city])}
              onRemoveCity={(id) =>
                setWorldClocks((prev) => prev.filter((c) => c.id !== id))
              }
              onScheduleAtHour={(date) => {
                const start = new Date(date);
                start.setMinutes(0, 0, 0);
                const end = new Date(start.getTime() + 60 * 60000);
                setSelectedDate(start);
                setActiveSection('calendar');
                handleOpenNewEvent(start, end, false);
              }}
            />
          )}

          {activeSection === 'install' && (
            <InstallWorkspace
              settings={settings}
              systemPrefersDark={systemPrefersDark}
              onUpdateSettings={(partial) =>
                setSettings((prev) => ({ ...prev, ...partial }))
              }
            />
          )}

          {activeSection === 'settings' && (
            <SettingsWorkspace
              initialTab={settingsInitialTab}
              settings={settings}
              systemPrefersDark={systemPrefersDark}
              sources={sources}
              events={events}
              tasks={tasks}
              isSyncingAll={isSyncingAll}
              weatherLocations={weatherLocations}
              contactSources={contactSources}
              noteSources={noteSources}
              contactsCountBySource={contactsCountBySource}
              notesCountBySource={notesCountBySource}
              onAddContactSource={(src, pwd) => {
                sessionPasswordsRef.current[src.id] = pwd;
                setContactSources((prev) => [...prev, src]);
              }}
              onRemoveContactSource={(id) => {
                delete sessionPasswordsRef.current[id];
                setContactSources((prev) => prev.filter((s) => s.id !== id));
                setContacts((prev) => prev.filter((c) => c.sourceId !== id));
              }}
              onSyncContactSource={handleSyncSingleContactSource}
              onAddNoteSource={(src, pwd) => {
                sessionPasswordsRef.current[src.id] = pwd;
                setNoteSources((prev) => [...prev, src]);
              }}
              onRemoveNoteSource={(id) => {
                delete sessionPasswordsRef.current[id];
                setNoteSources((prev) => prev.filter((s) => s.id !== id));
                setNotes((prev) => prev.filter((n) => n.sourceId !== id));
              }}
              onSyncNoteSource={handleSyncSingleNoteSource}
              onAddWeatherLocation={handleAddWeatherLocation}
              onRemoveWeatherLocation={handleRemoveWeatherLocation}
              onSetDefaultWeatherLocation={handleSetDefaultWeatherLocation}
              onUpdateSettings={(partial) =>
                setSettings((prev) => ({ ...prev, ...partial }))
              }
              onToggleSourceVisibility={(id) =>
                setSources((prev) =>
                  prev.map((s) => (s.id === id ? { ...s, visible: !s.visible } : s))
                )
              }
              onAddSource={(src) => setSources((prev) => [...prev, src])}
              onDeleteSource={(id) => {
                setSources((prev) => prev.filter((s) => s.id !== id));
                setEvents((prev) => prev.filter((e) => e.calendarId !== id));
                setTasks((prev) => prev.filter((t) => t.calendarId !== id));
              }}
              onToggleOfflineMode={handleToggleOfflineMode}
              onSyncAll={handleSyncAll}
              onImportEvents={(imported) => setEvents((prev) => [...prev, ...imported])}
              onImportTasks={(imported) => setTasks((prev) => [...imported, ...prev])}
              onGenerateTestEvents={(count = 12) => {
                const extra = generateRandomTestEvents(sources, count, selectedDate);
                setEvents((prev) => [...prev, ...extra]);
                return extra.length;
              }}
              onResetDemoData={handleResetDemoData}
            />
          )}
        </main>
      </div>

      {/* Event Editor Modal */}
      {(editingEvent || newEventSlot) && (
        <EventModal
          event={editingEvent}
          initialSlot={newEventSlot || undefined}
          sources={sources}
          allEvents={events}
          onSave={handleSaveEvent}
          onDelete={handleDeleteEvent}
          onDuplicate={handleDuplicateEvent}
          onCreateTaskFromEvent={(task, sourceEventId) => {
            setTasks((prev) => [task, ...prev]);
            if (sourceEventId) {
              setEvents((prev) =>
                prev.map((ev) =>
                  ev.id === sourceEventId ? { ...ev, linkedTaskId: task.id } : ev
                )
              );
            }
          }}
          onOpenTasks={() => {
            setSettings((prev) =>
              prev.modules.tasks
                ? prev
                : { ...prev, modules: { ...prev.modules, tasks: true } }
            );
            setActiveSection('tasks');
          }}
          onClose={() => {
            setEditingEventId(null);
            setNewEventSlot(null);
          }}
        />
      )}

      {/* Quick Add Modal */}
      {quickAddOpen && (
        <QuickAddModal
          sources={sources}
          selectedDate={selectedDate}
          onCreate={(ev) => {
            const stamped = touchSyncMetadata(ev, { isNew: true, isTask: false });
            setEvents((prev) => [...prev, stamped]);
            setSelectedDate(parseLocalDateTime(stamped.start));
          }}
          onClose={() => setQuickAddOpen(false)}
        />
      )}

      {/* Active Notification & Alarm Agent */}
      <NotificationBanner
        notifications={notifications}
        onDismiss={(id) =>
          setNotifications((prev) => prev.filter((n) => n.id !== id))
        }
        onSnooze={handleSnoozeNotification}
      />
    </div>
  );
}
