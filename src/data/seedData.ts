import {
  AlarmItem,
  AppSettings,
  CalendarEvent,
  CalendarSource,
  ContactItem,
  ContactSource,
  NoteItem,
  NoteSource,
  TaskItem,
  WeatherLocation,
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

interface RandomEventTemplate {
  title: string;
  description?: string;
  location?: string;
  category: 'work' | 'personal' | 'family';
  durations: number[];
  allDay?: boolean;
  preferredHours?: number[];
}

const RANDOM_EVENT_TEMPLATES: RandomEventTemplate[] = [
  {
    title: 'Sprint-Planung KW',
    description: 'Priorisierung der nächsten Tickets und Kapazitätsabgleich im Team.',
    location: 'Konferenzraum Süd',
    category: 'work',
    durations: [60, 90],
    preferredHours: [9, 10, 11],
  },
  {
    title: 'Code-Review: CalDAV & Synchronisation',
    description: 'Gemeinsame Durchsicht offener Pull Requests und Edge-Cases beim Offline-Cache.',
    location: 'Jitsi Raum #dev-review',
    category: 'work',
    durations: [45, 60],
    preferredHours: [10, 11, 14, 15],
  },
  {
    title: 'Kunden-Demo & Feedbackrunde',
    description: 'Vorstellung der neuen Drag-&-Drop-Funktionen und Aufgabenbearbeitung.',
    location: 'Online (BigBlueButton)',
    category: 'work',
    durations: [45, 60],
    preferredHours: [11, 14, 15, 16],
  },
  {
    title: 'Architektur-Workshop',
    description: 'Diskussion zu Paketierung, Performance und barrierefreier Bedienung.',
    location: 'Raum 3.04',
    category: 'work',
    durations: [90, 120],
    preferredHours: [9, 10, 13, 14],
  },
  {
    title: '1:1 Abstimmung Projektleitung',
    description: 'Kurzer Statusbericht zu Meilensteinen, Risiken und nächsten Schritten.',
    location: 'Büro 2.12',
    category: 'work',
    durations: [30, 45],
    preferredHours: [9, 11, 15, 16],
  },
  {
    title: 'Infrastruktur & Backup-Check',
    description: 'Prüfung der automatischen Sicherungen und Server-Updates.',
    location: 'Remote / VPN',
    category: 'work',
    durations: [30, 60],
    preferredHours: [7, 8, 17, 18],
  },
  {
    title: 'UI/UX-Feinschliff',
    description: 'Abgleich von Kontrasten, Abständen und responsiven Ansichten.',
    location: 'Design-Desk',
    category: 'work',
    durations: [60, 90],
    preferredHours: [10, 13, 14, 15],
  },
  {
    title: 'Release-Retrospektive',
    description: 'Was lief gut im letzten Zyklus und welche Abläufe verbessern wir?',
    location: 'Konferenzraum Nord',
    category: 'work',
    durations: [60],
    preferredHours: [14, 15, 16],
  },
  {
    title: 'Frühsport: Laufrunde im Park',
    description: 'Lockere 6-km-Runde vor dem Arbeitstag.',
    location: 'Stadtpark Eingang Ost',
    category: 'personal',
    durations: [45, 60],
    preferredHours: [6, 7],
  },
  {
    title: 'Krafttraining im Studio',
    description: 'Ganzkörper-Einheit + Mobility.',
    location: 'FitPark Zentrum',
    category: 'personal',
    durations: [60, 75],
    preferredHours: [17, 18, 19],
  },
  {
    title: 'Steuerbelege & Buchhaltung sortieren',
    description: 'Quittungen digitalisieren und im Monatsordner ablegen.',
    category: 'personal',
    durations: [45, 60],
    preferredHours: [16, 17, 18],
  },
  {
    title: 'Kaffee mit Lukas',
    description: 'Austausch über gemeinsame Open-Source-Projekte.',
    location: 'Café Rösterei am Markt',
    category: 'personal',
    durations: [45, 60],
    preferredHours: [12, 13, 15, 16],
  },
  {
    title: 'Fahrrad-Inspektion abholen',
    description: 'Bremsen und Schaltung wurden neu eingestellt.',
    location: 'Radwerkstatt Bergmann',
    category: 'personal',
    durations: [30],
    preferredHours: [15, 16, 17],
  },
  {
    title: 'Sprachkurs Englisch (Konversation)',
    description: 'Wöchentliche Übungsstunde zu technischen Themen.',
    location: 'VHS Raum 108',
    category: 'personal',
    durations: [60, 90],
    preferredHours: [18, 19],
  },
  {
    title: 'Arzttermin Hausarzt',
    description: 'Routine-Checkup und Impfpass mitbringen.',
    location: 'Gemeinschaftspraxis Lindenallee',
    category: 'personal',
    durations: [45],
    preferredHours: [8, 9, 10, 14],
  },
  {
    title: 'Familienbrunch',
    description: 'Brötchen beim Bäcker vorbestellen.',
    location: 'Zuhause',
    category: 'family',
    durations: [120],
    preferredHours: [10, 11],
  },
  {
    title: 'Elternabend Schule',
    description: 'Planung für Klassenfahrt und Sommerfest.',
    location: 'Aula, Gebäude B',
    category: 'family',
    durations: [90],
    preferredHours: [18, 19],
  },
  {
    title: 'Spieleabend mit Freunden',
    description: 'Snacks und Brettspiele vorbereiten.',
    location: 'Bei Anna & Tom',
    category: 'family',
    durations: [120, 150],
    preferredHours: [19, 20],
  },
  {
    title: 'Wocheneinkauf & Markt',
    description: 'Frisches Obst, Gemüse und Vorräte für die Woche.',
    location: 'Wochenmarkt Innenstadt',
    category: 'family',
    durations: [60],
    preferredHours: [9, 10, 16, 17],
  },
  {
    title: 'Kinoabend',
    description: 'Tickets 15 Minuten vorher an der Kasse abholen.',
    location: 'Programmkino Passage',
    category: 'family',
    durations: [120],
    preferredHours: [19, 20],
  },
  {
    title: 'Homeoffice-Tag',
    description: 'Konzentriertes Arbeiten von zuhause, erreichbar per Chat & Video.',
    category: 'work',
    durations: [1440],
    allDay: true,
  },
  {
    title: 'Linux-Anwendertreffen',
    description: 'Ganztägige Community-Veranstaltung mit Vorträgen und Workshops.',
    location: 'Bürgerhaus Mitte',
    category: 'personal',
    durations: [1440],
    allDay: true,
  },
  {
    title: 'Team-Offsite & Jahresplanung',
    description: 'Strategie-Tag mit dem gesamten Produktteam.',
    location: 'Tagungshaus am See',
    category: 'work',
    durations: [1440],
    allDay: true,
  },
  {
    title: 'Besuch von Freunden',
    description: 'Gästezimmer vorbereiten und Ausflugstipps sammeln.',
    location: 'Zuhause',
    category: 'family',
    durations: [1440],
    allDay: true,
  },
];

function pickRandom<T>(arr: T[]): T {
  return arr[Math.floor(Math.random() * arr.length)];
}

export function generateRandomTestEvents(
  sources: CalendarSource[],
  count = 18,
  anchorDate: Date = new Date()
): CalendarEvent[] {
  const writable = sources.filter(
    (s) => !s.readOnly && s.syncStatus !== 'offline_readonly' && s.syncStatus !== 'error'
  );
  const pool = writable.length > 0 ? writable : sources;
  if (pool.length === 0) return [];

  const resolveCalendarId = (category: 'work' | 'personal' | 'family'): string => {
    const preferredId =
      category === 'work'
        ? 'cal_work'
        : category === 'family'
        ? 'cal_family'
        : 'cal_personal';
    const exact = pool.find((s) => s.id === preferredId);
    if (exact) return exact.id;
    return pickRandom(pool).id;
  };

  const today = startOfDay(anchorDate);
  const minuteChoices = [0, 15, 30, 45];
  const reminderChoices = [0, 5, 10, 15, 30, 60];
  const usedSlots = new Set<string>();
  const generated: CalendarEvent[] = [];

  for (let i = 0; i < count; i++) {
    const tpl = pickRandom(RANDOM_EVENT_TEMPLATES);
    // Concentrate roughly half in the current week (-3..+6 days) and spread the rest across -10..+32 days
    const dayOffset =
      i < Math.ceil(count * 0.55)
        ? Math.floor(Math.random() * 10) - 3
        : Math.floor(Math.random() * 43) - 10;
    const targetDay = addDays(today, dayOffset);
    const dateKey = toDateKey(targetDay);
    const calId = resolveCalendarId(tpl.category);

    if (tpl.allDay) {
      const slotKey = `allday_${dateKey}_${tpl.title}`;
      if (usedSlots.has(slotKey)) continue;
      usedSlots.add(slotKey);
      generated.push({
        id: `ev_rnd_${Date.now()}_${i}_${Math.random().toString(36).slice(2, 6)}`,
        calendarId: calId,
        title: tpl.title,
        description: tpl.description,
        location: tpl.location,
        start: `${dateKey}T00:00`,
        end: `${dateKey}T23:59`,
        allDay: true,
        reminderMinutes: 1440,
      });
      continue;
    }

    const hour = tpl.preferredHours
      ? pickRandom(tpl.preferredHours)
      : 8 + Math.floor(Math.random() * 10);
    const minute = pickRandom(minuteChoices);
    const duration = pickRandom(tpl.durations);
    const startDt = new Date(
      targetDay.getFullYear(),
      targetDay.getMonth(),
      targetDay.getDate(),
      hour,
      minute
    );
    const endDt = new Date(startDt.getTime() + duration * 60000);
    // Keep within same day
    const dayEnd = new Date(
      targetDay.getFullYear(),
      targetDay.getMonth(),
      targetDay.getDate(),
      23,
      45
    );
    const clampedEnd = endDt > dayEnd ? dayEnd : endDt;

    const slotKey = `${dateKey}_${hour}_${minute}_${tpl.title}`;
    if (usedSlots.has(slotKey)) continue;
    usedSlots.add(slotKey);

    generated.push({
      id: `ev_rnd_${Date.now()}_${i}_${Math.random().toString(36).slice(2, 6)}`,
      calendarId: calId,
      title: tpl.title,
      description: tpl.description,
      location: tpl.location,
      start: toLocalDateTimeInput(startDt),
      end: toLocalDateTimeInput(clampedEnd),
      allDay: false,
      reminderMinutes: pickRandom(reminderChoices),
    });
  }

  return generated;
}

export function createInitialEvents(): CalendarEvent[] {
  const today = startOfDay(new Date());
  const tomorrow = addDays(today, 1);
  const inTwoDays = addDays(today, 2);
  const inThreeDays = addDays(today, 3);
  const yesterday = addDays(today, -1);

  const baseEvents: CalendarEvent[] = [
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

  return [...baseEvents, ...generateRandomTestEvents(createInitialSources(), 18, today)];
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

export function createInitialWeatherLocations(): WeatherLocation[] {
  return [
    {
      id: 'wloc_berlin',
      name: 'Berlin',
      admin1: 'Berlin',
      country: 'Deutschland',
      countryCode: 'DE',
      latitude: 52.52,
      longitude: 13.405,
      timeZone: 'Europe/Berlin',
      isDefault: true,
    },
  ];
}

export function createInitialContactSources(): ContactSource[] {
  return [
    {
      id: 'csrc_local',
      name: 'Lokales Adressbuch',
      provider: 'local',
      syncStatus: 'local',
    },
  ];
}

export function createInitialContacts(): ContactItem[] {
  const nowIso = new Date().toISOString();
  return [
    {
      id: 'cnt_anna_bergmann',
      sourceId: 'csrc_local',
      uid: 'clockenstein-cnt-anna-bergmann@local',
      firstName: 'Anna',
      lastName: 'Bergmann',
      displayName: 'Anna Bergmann',
      organization: 'Nordlicht Werkstätten GmbH',
      jobTitle: 'Projektleitung',
      emails: [{ type: 'work', value: 'a.bergmann@nordlicht-werkstaetten.de' }],
      phones: [
        { type: 'mobile', value: '+49 170 4829103' },
        { type: 'work', value: '+49 30 9018240' },
      ],
      addresses: [
        {
          type: 'work',
          street: 'Torstraße 118',
          postalCode: '10119',
          city: 'Berlin',
          country: 'Deutschland',
        },
      ],
      birthday: '1988-05-14',
      website: 'https://nordlicht-werkstaetten.de',
      groups: ['Arbeit', 'Projekt'],
      notes: 'Bevorzugt kurze Abstimmungen am Vormittag.',
      favorite: true,
      createdAt: nowIso,
      updatedAt: nowIso,
    },
    {
      id: 'cnt_lukas_weber',
      sourceId: 'csrc_local',
      uid: 'clockenstein-cnt-lukas-weber@local',
      firstName: 'Lukas',
      lastName: 'Weber',
      displayName: 'Lukas Weber',
      organization: 'Praxis am Park',
      jobTitle: 'Hausarzt',
      emails: [{ type: 'work', value: 'termin@praxis-am-park.example' }],
      phones: [{ type: 'work', value: '+49 40 2841900' }],
      addresses: [
        {
          type: 'work',
          street: 'Parkallee 22',
          postalCode: '20144',
          city: 'Hamburg',
          country: 'Deutschland',
        },
      ],
      groups: ['Gesundheit'],
      notes: 'Sprechzeiten Mo–Fr 08:00–12:30 Uhr, Di & Do auch nachmittags.',
      favorite: false,
      createdAt: nowIso,
      updatedAt: nowIso,
    },
    {
      id: 'cnt_clara_hoffmann',
      sourceId: 'csrc_local',
      uid: 'clockenstein-cnt-clara-hoffmann@local',
      firstName: 'Clara',
      lastName: 'Hoffmann',
      displayName: 'Clara Hoffmann',
      emails: [{ type: 'home', value: 'clara.hoffmann@posteo.example' }],
      phones: [{ type: 'mobile', value: '+49 151 77420911' }],
      addresses: [
        {
          type: 'home',
          street: 'Lindenweg 7',
          postalCode: '04109',
          city: 'Leipzig',
          country: 'Deutschland',
        },
      ],
      birthday: '1991-11-03',
      groups: ['Familie & Freunde'],
      notes: 'Gemeinsame Wanderung im Herbst planen.',
      favorite: true,
      createdAt: nowIso,
      updatedAt: nowIso,
    },
  ];
}

export function createInitialNoteSources(): NoteSource[] {
  return [
    {
      id: 'nsrc_local',
      name: 'Lokale Notizen',
      provider: 'local',
      syncStatus: 'local',
    },
  ];
}

export function createInitialNotes(): NoteItem[] {
  const now = new Date();
  const todayKey = `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
  const nowIso = now.toISOString();
  return [
    {
      id: 'note_welcome_checklist',
      sourceId: 'nsrc_local',
      title: 'Willkommen in den Notizen',
      content:
        '# Schnellstart\n\nHier lassen sich **Markdown-Notizen**, Kategorien, Tags und anklickbare Checklisten lokal verwalten – oder direkt mit **Nextcloud Notes** abgleichen.\n\n- [x] Notizen-Modul in den Einstellungen aktiviert\n- [ ] Erste eigene Kategorie anlegen\n- [ ] Checklisten-Eintrag direkt in der Vorschau abhaken\n- [ ] Bei Bedarf als `.md`-Datei exportieren\n\n> Tipp: Über den Umschalter oben links lässt sich jederzeit zwischen *Notizen* und *Tagesjournal* wechseln.',
      category: 'Allgemein',
      tags: ['einstieg', 'checkliste'],
      pinned: true,
      favorite: true,
      createdAt: nowIso,
      updatedAt: nowIso,
    },
    {
      id: 'note_journal_today',
      sourceId: 'nsrc_local',
      title: `Tagesnotiz ${pad2(now.getDate())}.${pad2(now.getMonth() + 1)}.${now.getFullYear()}`,
      content:
        '## Fokus heute\n\n- [ ] Wichtigste Aufgabe des Tages festlegen\n- [ ] Offene Rückmeldungen prüfen\n- [ ] Kurze Notizen zum Tagesabschluss festhalten\n\n## Gedanken & Notizen\n\nRuhiger Start in den Tag.',
      category: 'Tagesjournal',
      tags: ['journal', 'fokus'],
      pinned: false,
      favorite: false,
      journalDate: todayKey,
      createdAt: nowIso,
      updatedAt: nowIso,
    },
  ];
}

export const DEFAULT_SETTINGS: AppSettings = {
  theme: 'system',
  preferGtk3Theme: true,
  weekStartsOnMonday: true,
  showWeekNumbers: true,
  showMoonPhasesInMonth: false,
  showLeapYearInYear: false,
  showDstChanges: false,
  showSeasons: false,
  soundEnabled: true,
  workdayStartHour: 8,
  workdayEndHour: 18,
  collapseOffHours: false,
  collapseWeekend: false,
  showDescriptionDay: true,
  showDescriptionWeek: false,
  showDescriptionAgenda: true,
  sidebarCalendarCount: 3,
  sidebarWidth: 264,
  weatherShowInCalendar: true,
  weatherAlertsEnabled: true,
  weatherAlertMinSeverity: 'moderate',
  weatherUnit: 'celsius',
  modules: {
    tasks: true,
    deck: true,
    contacts: false,
    notes: false,
    weather: false,
    clocks: true,
    worldclock: true,
  },
};

export function formatCurrentClockTime(date: Date): string {
  return `${pad2(date.getHours())}:${pad2(date.getMinutes())}:${pad2(date.getSeconds())}`;
}
