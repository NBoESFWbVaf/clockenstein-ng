export type WorkspaceSection =
  | 'calendar'
  | 'tasks'
  | 'deck'
  | 'contacts'
  | 'notes'
  | 'weather'
  | 'clocks'
  | 'worldclock'
  | 'install'
  | 'settings';

export type CalendarViewMode = 'day' | 'week' | 'month' | 'agenda' | 'year';

export type CalendarProviderType = 'local' | 'caldav' | 'google' | 'webcal';

export type SyncStatus = 'local' | 'synced' | 'syncing' | 'offline_readonly' | 'error';

export type RecurrenceFrequency = 'none' | 'daily' | 'weekdays' | 'weekly' | 'monthly' | 'yearly';

export interface RecurrenceRule {
  frequency: RecurrenceFrequency;
  interval?: number;
  until?: string; // YYYY-MM-DD or YYYY-MM-DDTHH:mm
  count?: number;
  rrule?: string; // Raw RFC 5545 RRULE string
}

export type AlarmAction = 'DISPLAY' | 'EMAIL' | 'AUDIO';

export type EventTransparency = 'OPAQUE' | 'TRANSPARENT';

export type AttendeePartstat =
  | 'NEEDS-ACTION'
  | 'ACCEPTED'
  | 'DECLINED'
  | 'TENTATIVE'
  | 'DELEGATED';

export type AttendeeRole =
  | 'CHAIR'
  | 'REQ-PARTICIPANT'
  | 'OPT-PARTICIPANT'
  | 'NON-PARTICIPANT';

export interface EventOrganizer {
  email: string;
  cn?: string;
  uri?: string;
  extraParams?: Record<string, string>;
}

export interface EventAttendee {
  email: string;
  cn?: string;
  partstat?: AttendeePartstat;
  role?: AttendeeRole;
  rsvp?: boolean;
  cutype?: string;
  uri?: string;
  extraParams?: Record<string, string>;
}

export interface CalendarAttachment {
  id: string;
  uri?: string;
  filename?: string;
  fmttype?: string;
  isBinary?: boolean;
  rawLine?: string;
  extraParams?: Record<string, string>;
}

export interface CalendarAlarm {
  id: string;
  action: AlarmAction;
  triggerType: 'relative' | 'absolute';
  offsetMinutes?: number; // signed minutes (negative = before, positive = after)
  related?: 'START' | 'END';
  absoluteAt?: string; // local YYYY-MM-DDTHH:mm
  repeat?: number; // RFC 5545 REPEAT (>= 1)
  repeatDurationMinutes?: number; // RFC 5545 DURATION in minutes (>= 1)
  description?: string;
  summary?: string;
  attendees?: string[];
  extraLines?: string[];
}

export interface CalendarSource {
  id: string;
  name: string;
  provider: CalendarProviderType;
  color: string; // hex color
  visible: boolean;
  readOnly: boolean;
  syncStatus: SyncStatus;
  lastSyncedAt?: string; // ISO string
  remoteUrl?: string;
  username?: string;
  syncBackend?: 'direct' | 'goa' | 'mint_clockenstein';
  accountEmail?: string;
  errorMessage?: string;
}

export interface CalendarEvent {
  id: string;
  calendarId: string;
  title: string;
  description?: string;
  location?: string;
  start: string; // ISO string (YYYY-MM-DDTHH:mm or full ISO)
  end: string; // ISO string
  allDay: boolean;
  reminderMinutes?: number; // Legacy compatibility: first simple DISPLAY START offset
  alarms?: CalendarAlarm[];
  recurrence?: RecurrenceRule;
  exdates?: string[];
  rdates?: string[];
  remoteUid?: string;
  recurrenceId?: string;
  status?: string;
  categories?: string[];
  classification?: string; // RFC 5545 CLASS (PUBLIC / PRIVATE / CONFIDENTIAL)
  transp?: EventTransparency; // RFC 5545 TRANSP (OPAQUE / TRANSPARENT)
  url?: string; // RFC 5545 URL
  resources?: string[]; // RFC 5545 RESOURCES
  sequence?: number; // RFC 5545 SEQUENCE
  createdAt?: string; // RFC 5545 CREATED (UTC ICS or ISO)
  lastModified?: string; // RFC 5545 LAST-MODIFIED (UTC ICS or ISO)
  organizer?: EventOrganizer; // RFC 5545 ORGANIZER
  attendees?: EventAttendee[]; // RFC 5545 ATTENDEE
  attachments?: CalendarAttachment[]; // RFC 5545 ATTACH
  linkedTaskId?: string;
  extraIcsLines?: string[];
  extraIcsSubcomponents?: string[][];
  extraIcsSiblings?: string[][];
}

export interface ExpandedEventInstance {
  instanceId: string;
  eventId: string;
  calendarId: string;
  title: string;
  description?: string;
  location?: string;
  start: Date;
  end: Date;
  allDay: boolean;
  reminderMinutes?: number;
  alarms?: CalendarAlarm[];
  isRecurring: boolean;
  recurrence?: RecurrenceRule;
  transp?: EventTransparency;
  categories?: string[];
  classification?: string;
  url?: string;
  linkedTaskId?: string;
}

export type TaskPriority = 'high' | 'medium' | 'low';

export type TaskStatus = 'NEEDS-ACTION' | 'IN-PROCESS' | 'COMPLETED';

export interface TaskItem {
  id: string;
  title: string;
  notes?: string;
  completed: boolean;
  status?: TaskStatus;
  percentComplete?: number;
  priority: TaskPriority;
  startDate?: string; // YYYY-MM-DD (VTODO DTSTART)
  dueDate?: string; // YYYY-MM-DD
  durationMinutes: number;
  calendarId: string;
  scheduledEventId?: string;
  createdAt: string;
  remoteUid?: string;
  parentUid?: string; // RELATED-TO;RELTYPE=PARENT
  completedAt?: string;
  recurrence?: RecurrenceRule;
  exdates?: string[];
  rdates?: string[];
  alarms?: CalendarAlarm[];
  categories?: string[];
  classification?: string;
  url?: string;
  resources?: string[];
  sequence?: number;
  lastModified?: string;
  organizer?: EventOrganizer;
  attendees?: EventAttendee[];
  attachments?: CalendarAttachment[];
  extraIcsLines?: string[];
  extraIcsSubcomponents?: string[][];
}

export type AlarmSoundType = 'chime' | 'bell' | 'pulse';

export interface AlarmItem {
  id: string;
  label: string;
  time: string; // HH:mm
  days: number[]; // 1 = Mon .. 7 = Sun (ISO)
  enabled: boolean;
  snoozeMinutes: number;
  sound: AlarmSoundType;
  lastTriggeredKey?: string; // YYYY-MM-DD-HH:mm
}

export interface WorldClockCity {
  id: string;
  city: string;
  country: string;
  timeZone: string;
}

export interface ActiveNotification {
  id: string;
  kind: 'event' | 'alarm' | 'timer' | 'weather';
  title: string;
  subtitle: string;
  triggeredAt: string;
  snoozeMinutes: number;
  sound: AlarmSoundType;
  sourceId?: string;
}

export type ThemeMode = 'system' | 'light' | 'dark';

export type WeatherAlertSeverity = 'minor' | 'moderate' | 'severe' | 'extreme';

export type WeatherUnit = 'celsius' | 'fahrenheit';

export interface WeatherLocation {
  id: string;
  name: string;
  admin1?: string;
  country: string;
  countryCode?: string;
  latitude: number;
  longitude: number;
  timeZone?: string;
  isDefault: boolean;
}

export interface WeatherCurrent {
  time: string;
  temperature: number;
  apparentTemperature: number;
  humidity: number;
  pressure: number;
  cloudCover: number;
  precipitation: number;
  weatherCode: number;
  isDay: boolean;
  windSpeed: number;
  windGusts: number;
  windDirection: number;
}

export interface WeatherHourlyPoint {
  time: string; // YYYY-MM-DDTHH:mm
  temperature: number;
  apparentTemperature: number;
  precipitationProbability: number;
  precipitation: number;
  weatherCode: number;
  windSpeed: number;
  windGusts: number;
  uvIndex: number;
  isDay: boolean;
}

export interface WeatherDailyForecast {
  date: string; // YYYY-MM-DD
  weatherCode: number;
  tempMax: number;
  tempMin: number;
  sunrise: string; // ISO
  sunset: string; // ISO
  uvIndexMax: number;
  precipitationSum: number;
  precipitationProbabilityMax: number;
  windSpeedMax: number;
  windGustsMax: number;
}

export interface WeatherPollenItem {
  key: 'alder' | 'birch' | 'grass' | 'mugwort' | 'olive' | 'ragweed';
  label: string;
  value: number | null; // grains/m³
}

export interface WeatherAirQuality {
  europeanAqi: number | null;
  pm25: number | null;
  pm10: number | null;
  ozone: number | null;
  nitrogenDioxide: number | null;
  uvIndex: number | null;
  pollen: WeatherPollenItem[];
}

export interface WeatherAlert {
  id: string;
  severity: WeatherAlertSeverity;
  event: string;
  headline: string;
  description: string;
  instruction?: string;
  onset?: string;
  expires?: string;
  source: 'dwd_brightsky' | 'open_meteo_wmo';
}

export interface WeatherSnapshot {
  schemaVersion?: number;
  locationId: string;
  fetchedAt: string;
  timeZone: string;
  utcOffsetSeconds?: number;
  modelLabel: string;
  current: WeatherCurrent;
  hourly: WeatherHourlyPoint[];
  daily: WeatherDailyForecast[];
  airQuality: WeatherAirQuality | null;
  alerts: WeatherAlert[];
}

export type ContactProviderType = 'local' | 'carddav';

export interface ContactSource {
  id: string;
  name: string;
  provider: ContactProviderType;
  remoteUrl?: string;
  username?: string;
  readOnly?: boolean;
  syncStatus: SyncStatus;
  lastSyncedAt?: string;
  ctag?: string;
  errorMessage?: string;
}

export interface ContactEmail {
  type: 'work' | 'home' | 'other';
  value: string;
}

export interface ContactPhone {
  type: 'mobile' | 'work' | 'home' | 'other';
  value: string;
}

export interface ContactAddress {
  type: 'home' | 'work' | 'other';
  street: string;
  postalCode: string;
  city: string;
  country: string;
}

export interface ContactItem {
  id: string;
  sourceId: string;
  uid: string;
  firstName: string;
  lastName: string;
  displayName: string;
  organization?: string;
  jobTitle?: string;
  emails: ContactEmail[];
  phones: ContactPhone[];
  addresses: ContactAddress[];
  birthday?: string; // ISO YYYY-MM-DD (hook-ready for later calendar integration)
  website?: string;
  groups: string[];
  notes?: string;
  favorite: boolean;
  createdAt: string;
  updatedAt: string;
  remoteHref?: string;
  etag?: string;
  syncDirty?: boolean;
}

export type NoteProviderType = 'local' | 'nextcloud_notes';

export interface NoteSource {
  id: string;
  name: string;
  provider: NoteProviderType;
  serverUrl?: string;
  username?: string;
  syncStatus: SyncStatus;
  lastSyncedAt?: string;
  errorMessage?: string;
}

export interface NoteItem {
  id: string;
  sourceId: string;
  remoteId?: number;
  title: string;
  content: string; // Markdown
  category: string;
  tags: string[];
  pinned: boolean;
  favorite: boolean;
  journalDate?: string; // Optional ISO YYYY-MM-DD for Daily Journal view
  linkedEventId?: string; // Reserved hook for future calendar integration
  createdAt: string;
  updatedAt: string;
  etag?: string;
  syncDirty?: boolean;
}

export interface ModuleSettings {
  tasks: boolean;
  deck: boolean;
  contacts: boolean;
  notes: boolean;
  weather: boolean;
  clocks: boolean;
  worldclock: boolean;
}

export interface AppSettings {
  theme: ThemeMode;
  preferGtk3Theme: boolean;
  weekStartsOnMonday: boolean;
  showWeekNumbers: boolean;
  showMoonPhasesInMonth: boolean;
  showLeapYearInYear: boolean;
  showDstChanges: boolean;
  showSeasons: boolean;
  soundEnabled: boolean;
  workdayStartHour: number;
  workdayEndHour: number;
  collapseOffHours: boolean;
  collapseWeekend: boolean;
  showDescriptionDay: boolean;
  showDescriptionWeek: boolean;
  showDescriptionAgenda: boolean;
  sidebarCalendarCount: 1 | 3;
  sidebarWidth: number;
  weatherShowInCalendar: boolean;
  weatherAlertsEnabled: boolean;
  weatherAlertMinSeverity: WeatherAlertSeverity;
  weatherUnit: WeatherUnit;
  modules: ModuleSettings;
}
