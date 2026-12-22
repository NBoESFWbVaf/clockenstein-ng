import {
  AlarmItem,
  AppSettings,
  CalendarEvent,
  CalendarSource,
  TaskItem,
  WorldClockCity,
} from '../types/clockenstein';
import { addDays, pad2, startOfDay, toDateKey, toLocalDateTimeInput } from '../utils/dateUtils';

export const CALENDAR_COLOR_PALETTE = [
  { name: 'Smaragd (Mint)', hex: '#1E8E5A' },
  { name: 'Kobaltblau', hex: '#2563EB' },
  { name: 'Bernstein', hex: '#D97706' },
  { name: 'Schieferviolett', hex: '#7C3AED' },
  { name: 'Karmesin', hex: '#DC2626' },
  { name: 'Petrol', hex: '#0891B2' },
  { name: 'Graphit', hex: '#475569' },
];

export function createInitialSources(): CalendarSource[] {
  const nowIso = new Date().toISOString();
  return [
    {
      id: 'cal_personal',
      name: 'Persönlich',
      provider: 'local',
      color: '#1E8E5A',
      visible: true,
      readOnly: false,
      syncStatus: 'local',
    },
    {
      id: 'cal_work',
      name: 'Arbeit & Projekte',
      provider: 'caldav',
      color: '#2563EB',
      visible: true,
      readOnly: false,
      syncStatus: 'synced',
      lastSyncedAt: nowIso,
      remoteUrl: 'https://cloud.example.de/remote.php/dav/calendars/team/',
      accountEmail: 'team@nextcloud.local',
    },
    {
      id: 'cal_family',
      name: 'Familie (Google)',
      provider: 'google',
      color: '#D97706',
      visible: true,
      readOnly: false,
      syncStatus: 'synced',
      lastSyncedAt: nowIso,
      accountEmail: 'familie@gmail.com',
    },
    {
      id: 'cal_holidays',
      name: 'Feiertage DE (WebCal)',
      provider: 'webcal',
      color: '#475569',
      visible: true,
      readOnly: true,
      syncStatus: 'synced',
      lastSyncedAt: nowIso,
      remoteUrl: 'webcal://feiertage.example.de/deutschland.ics',
    },
  ];
}

function makeDateTime(baseDay: Date, hour: number, minute: number): string {
  const d = new Date(baseDay.getFullYear(), baseDay.getMonth(), baseDay.getDate(), hour, minute);
  return toLocalDateTimeInput(d);
}

export function createInitialEvents(): CalendarEvent[] {
  const today = startOfDay(new Date());
  const tomorrow = addDays(today, 1);
  const inTwoDays = addDays(today, 2);
  const inThreeDays = addDays(today, 3);
  const yesterday = addDays(today, -1);

  return [
    {
      id: 'ev_standup',
      calendarId: 'cal_work',
      title: 'Tägliches Entwickler-Standup',
      description: 'Kurzer Abgleich zu offenen Pull Requests, CalDAV-Sync und Release-Planung.',
      location: 'Jitsi Raum #xapp-dev',
      start: makeDateTime(yesterday, 9, 30),
      end: makeDateTime(yesterday, 10, 0),
      allDay: false,
      reminderMinutes: 10,
      recurrence: { frequency: 'weekdays' },
    },
    {
      id: 'ev_architecture',
      calendarId: 'cal_work',
      title: 'Clockenstein Feature-Review',
      description: 'Besprechung der neuen Funktionen: Serientermine, ICS-Export und Aufgaben-Zeitblockung.',
      location: 'Konferenzraum Nord',
      start: makeDateTime(today, 11, 0),
      end: makeDateTime(today, 12, 15),
      allDay: false,
      reminderMinutes: 15,
    },
    {
      id: 'ev_deepwork',
      calendarId: 'cal_personal',
      title: 'Fokusblock: Dokumentation & Tests',
      description: 'Ungestörte Arbeitszeit für Testfälle und Benutzerhandbuch.',
      start: makeDateTime(today, 14, 0),
      end: makeDateTime(today, 15, 30),
      allDay: false,
      reminderMinutes: 5,
    },
    {
      id: 'ev_dentist',
      calendarId: 'cal_personal',
      title: 'Zahnarzt-Vorsorge',
      location: 'Praxis Dr. Weber, Hauptstraße 14',
      start: makeDateTime(tomorrow, 15, 0),
      end: makeDateTime(tomorrow, 16, 0),
      allDay: false,
      reminderMinutes: 30,
    },
    {
      id: 'ev_family_dinner',
      calendarId: 'cal_family',
      title: 'Abendessen mit der Familie',
      location: 'Zuhause',
      start: makeDateTime(inTwoDays, 18, 30),
      end: makeDateTime(inTwoDays, 20, 30),
      allDay: false,
      reminderMinutes: 60,
    },
    {
      id: 'ev_release_milestone',
      calendarId: 'cal_work',
      title: 'Meilenstein: Beta-Freigabe',
      description: 'Abschluss der Paketierung und Upload der Release-Notes.',
      start: `${toDateKey(inThreeDays)}T00:00`,
      end: `${toDateKey(inThreeDays)}T23:59`,
      allDay: true,
      reminderMinutes: 1440,
    },
    {
      id: 'ev_holiday_sample',
      calendarId: 'cal_holidays',
      title: 'Winter-Sonnenwende',
      description: 'Astronomischer Winterbeginn',
      start: `${today.getFullYear()}-12-21T00:00`,
      end: `${today.getFullYear()}-12-21T23:59`,
      allDay: true,
    },
  ];
}

export function createInitialTasks(): TaskItem[] {
  const today = startOfDay(new Date());
  return [
    {
      id: 'task_1',
      title: 'CalDAV-Offline-Modus mit Nextcloud-Kalender prüfen',
      notes: 'Verifizieren, dass schreibgeschützte Cache-Einträge sauber markiert werden.',
      completed: false,
      priority: 'high',
      dueDate: toDateKey(today),
      durationMinutes: 45,
      calendarId: 'cal_work',
      createdAt: new Date().toISOString(),
    },
    {
      id: 'task_2',
      title: 'Jahreskalender als .ics-Backup exportieren',
      notes: 'Monatliche Sicherung der lokalen Termine auf dem NAS ablegen.',
      completed: false,
      priority: 'medium',
      dueDate: toDateKey(addDays(today, 2)),
      durationMinutes: 30,
      calendarId: 'cal_personal',
      createdAt: new Date().toISOString(),
    },
    {
      id: 'task_3',
      title: 'Wochenplanung & Erinnerungen abgleichen',
      completed: true,
      priority: 'low',
      dueDate: toDateKey(addDays(today, -1)),
      durationMinutes: 20,
      calendarId: 'cal_personal',
      createdAt: new Date().toISOString(),
    },
  ];
}

export function createInitialAlarms(): AlarmItem[] {
  return [
    {
      id: 'alarm_morning',
      label: 'Aufstehen (Werktags)',
      time: '07:00',
      days: [1, 2, 3, 4, 5],
      enabled: true,
      snoozeMinutes: 10,
      sound: 'chime',
    },
    {
      id: 'alarm_standup_prep',
      label: 'Vorbereitung Standup',
      time: '09:20',
      days: [1, 2, 3, 4, 5],
      enabled: false,
      snoozeMinutes: 5,
      sound: 'bell',
    },
    {
      id: 'alarm_weekend',
      label: 'Wochenende gemütlich',
      time: '09:00',
      days: [6, 7],
      enabled: false,
      snoozeMinutes: 15,
      sound: 'chime',
    },
  ];
}

export function createInitialWorldClocks(): WorldClockCity[] {
  return [
    { id: 'wc_berlin', city: 'Berlin', country: 'Deutschland', timeZone: 'Europe/Berlin' },
    { id: 'wc_london', city: 'London', country: 'Vereinigtes Königreich', timeZone: 'Europe/London' },
    { id: 'wc_ny', city: 'New York', country: 'USA', timeZone: 'America/New_York' },
    { id: 'wc_tokyo', city: 'Tokio', country: 'Japan', timeZone: 'Asia/Tokyo' },
  ];
}

export const WORLD_CLOCK_DIRECTORY: Omit<WorldClockCity, 'id'>[] = [
  { city: 'Berlin', country: 'Deutschland', timeZone: 'Europe/Berlin' },
  { city: 'Zürich', country: 'Schweiz', timeZone: 'Europe/Zurich' },
  { city: 'Wien', country: 'Österreich', timeZone: 'Europe/Vienna' },
  { city: 'London', country: 'Vereinigtes Königreich', timeZone: 'Europe/London' },
  { city: 'Dublin', country: 'Irland', timeZone: 'Europe/Dublin' },
  { city: 'Paris', country: 'Frankreich', timeZone: 'Europe/Paris' },
  { city: 'New York', country: 'USA', timeZone: 'America/New_York' },
  { city: 'San Francisco', country: 'USA', timeZone: 'America/Los_Angeles' },
  { city: 'Chicago', country: 'USA', timeZone: 'America/Chicago' },
  { city: 'Toronto', country: 'Kanada', timeZone: 'America/Toronto' },
  { city: 'São Paulo', country: 'Brasilien', timeZone: 'America/Sao_Paulo' },
  { city: 'Dubai', country: 'VAE', timeZone: 'Asia/Dubai' },
  { city: 'Bengaluru', country: 'Indien', timeZone: 'Asia/Kolkata' },
  { city: 'Singapur', country: 'Singapur', timeZone: 'Asia/Singapore' },
  { city: 'Tokio', country: 'Japan', timeZone: 'Asia/Tokyo' },
  { city: 'Sydney', country: 'Australien', timeZone: 'Australia/Sydney' },
  { city: 'Auckland', country: 'Neuseeland', timeZone: 'Pacific/Auckland' },
];

export const DEFAULT_SETTINGS: AppSettings = {
  theme: 'system',
  preferGtk3Theme: true,
  weekStartsOnMonday: true,
  showWeekNumbers: true,
  soundEnabled: true,
  workdayStartHour: 8,
  workdayEndHour: 18,
  collapseOffHours: false,
  showDescriptionDay: true,
  showDescriptionWeek: false,
  showDescriptionAgenda: true,
  sidebarCalendarCount: 3,
  sidebarWidth: 264,
  modules: {
    tasks: true,
    clocks: true,
    worldclock: true,
  },
};

export function formatCurrentClockTime(date: Date): string {
  return `${pad2(date.getHours())}:${pad2(date.getMinutes())}:${pad2(date.getSeconds())}`;
}
