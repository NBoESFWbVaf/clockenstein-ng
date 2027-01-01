import React, { useEffect, useRef, useState } from 'react';
import {
  AlarmClock,
  BookUser,
  Calendar as CalendarIcon,
  CheckSquare,
  CloudOff,
  CloudSun,
  Download,
  Globe,
  LayoutGrid,
  Loader2,
  Lock,
  MapPin,
  Monitor,
  Moon,
  NotebookPen,
  Palette,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Shuffle,
  SlidersHorizontal,
  Star,
  Sun,
  Trash2,
  Upload,
} from 'lucide-react';
import { CALENDAR_COLOR_PALETTE } from '../data/seedData';
import {
  AppSettings,
  CalendarEvent,
  CalendarProviderType,
  CalendarSource,
  ContactSource,
  ModuleSettings,
  NoteSource,
  TaskItem,
  ThemeMode,
  WeatherAlertSeverity,
  WeatherLocation,
  WeatherUnit,
} from '../types/clockenstein';
import { sanitizeSafeUrl } from '../utils/contactsNotesUtils';
import {
  exportEventsToIcs,
  parseIcsComponents,
  triggerFileDownload,
} from '../utils/icsUtils';
import {
  searchWeatherLocations,
  type WeatherGeocodingResult,
} from '../utils/weatherService';

export type SettingsTab =
  | 'modules'
  | 'appearance'
  | 'calendars'
  | 'contacts_sync'
  | 'notes_sync'
  | 'weather';

interface ToggleSwitchProps {
  checked: boolean;
  onToggle: () => void;
  ariaLabel: string;
}

const ToggleSwitch: React.FC<ToggleSwitchProps> = ({ checked, onToggle, ariaLabel }) => (
  <button
    type="button"
    role="switch"
    aria-checked={checked}
    aria-label={ariaLabel}
    onClick={onToggle}
    className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-600 ${
      checked
        ? 'bg-emerald-700 dark:bg-emerald-600'
        : 'bg-slate-300 dark:bg-slate-700'
    }`}
  >
    <span
      className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
        checked ? 'translate-x-6' : 'translate-x-1'
      }`}
    />
  </button>
);

interface SettingsWorkspaceProps {
  initialTab?: SettingsTab;
  settings: AppSettings;
  systemPrefersDark: boolean;
  sources: CalendarSource[];
  events: CalendarEvent[];
  tasks: TaskItem[];
  isSyncingAll: boolean;
  weatherLocations: WeatherLocation[];
  contactSources: ContactSource[];
  noteSources: NoteSource[];
  contactsCountBySource: Record<string, number>;
  notesCountBySource: Record<string, number>;
  onAddContactSource: (source: ContactSource, password: string) => void;
  onRemoveContactSource: (sourceId: string) => void;
  onSyncContactSource: (sourceId: string) => Promise<string>;
  onAddNoteSource: (source: NoteSource, password: string) => void;
  onRemoveNoteSource: (sourceId: string) => void;
  onSyncNoteSource: (sourceId: string) => Promise<string>;
  onAddWeatherLocation: (loc: Omit<WeatherLocation, 'isDefault'>) => void;
  onRemoveWeatherLocation: (locationId: string) => void;
  onSetDefaultWeatherLocation: (locationId: string) => void;
  onUpdateSettings: (partial: Partial<AppSettings>) => void;
  onToggleSourceVisibility: (sourceId: string) => void;
  onAddSource: (source: CalendarSource) => void;
  onDeleteSource: (sourceId: string) => void;
  onToggleOfflineMode: (sourceId: string) => void;
  onSyncAll: () => void;
  onImportEvents: (events: CalendarEvent[]) => void;
  onImportTasks: (tasks: TaskItem[]) => void;
  onGenerateTestEvents: (count?: number) => number;
  onResetDemoData: () => void;
}

const PROVIDER_LABELS: Record<CalendarProviderType, string> = {
  local: 'Lokal (Offline)',
  caldav: 'CalDAV / Nextcloud',
  google: 'Google Kalender',
  webcal: 'WebCal-Abo (.ics)',
};

export const SettingsWorkspace: React.FC<SettingsWorkspaceProps> = ({
  initialTab,
  settings,
  systemPrefersDark,
  sources,
  events,
  tasks,
  isSyncingAll,
  weatherLocations,
  contactSources,
  noteSources,
  contactsCountBySource,
  notesCountBySource,
  onAddContactSource,
  onRemoveContactSource,
  onSyncContactSource,
  onAddNoteSource,
  onRemoveNoteSource,
  onSyncNoteSource,
  onAddWeatherLocation,
  onRemoveWeatherLocation,
  onSetDefaultWeatherLocation,
  onUpdateSettings,
  onToggleSourceVisibility,
  onAddSource,
  onDeleteSource,
  onToggleOfflineMode,
  onSyncAll,
  onImportEvents,
  onImportTasks,
  onGenerateTestEvents,
  onResetDemoData,
}) => {
  const [activeTab, setActiveTab] = useState<SettingsTab>(initialTab ?? 'modules');
  const [newName, setNewName] = useState('');
  const [newProvider, setNewProvider] = useState<CalendarProviderType>('caldav');
  const [newColor, setNewColor] = useState(CALENDAR_COLOR_PALETTE[0].hex);
  const [newUrl, setNewUrl] = useState('');
  const [newUsername, setNewUsername] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [isDiscovering, setIsDiscovering] = useState(false);
  const [discoveredCalendars, setDiscoveredCalendars] = useState<
    { name: string; url: string; color: string; readOnly: boolean }[]
  >([]);
  const [weatherQuery, setWeatherQuery] = useState('');
  const [weatherResults, setWeatherResults] = useState<WeatherGeocodingResult[]>([]);
  const [weatherSearching, setWeatherSearching] = useState(false);
  const [weatherSearchErr, setWeatherSearchErr] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // CardDAV & Nextcloud Notes Form-States
  const [cdavName, setCdavName] = useState('');
  const [cdavUrl, setCdavUrl] = useState('');
  const [cdavUser, setCdavUser] = useState('');
  const [cdavPass, setCdavPass] = useState('');
  const [syncingContactSourceId, setSyncingContactSourceId] = useState<string | null>(null);

  const [ncNotesName, setNcNotesName] = useState('');
  const [ncNotesUrl, setNcNotesUrl] = useState('');
  const [ncNotesUser, setNcNotesUser] = useState('');
  const [ncNotesPass, setNcNotesPass] = useState('');
  const [syncingNoteSourceId, setSyncingNoteSourceId] = useState<string | null>(null);

  useEffect(() => {
    if (initialTab) setActiveTab(initialTab);
  }, [initialTab]);

  // If an optional module is turned off while viewing its settings tab, fall back cleanly
  useEffect(() => {
    if (
      (activeTab === 'weather' && !settings.modules.weather) ||
      (activeTab === 'contacts_sync' && !settings.modules.contacts) ||
      (activeTab === 'notes_sync' && !settings.modules.notes)
    ) {
      setActiveTab('modules');
    }
  }, [activeTab, settings.modules.contacts, settings.modules.notes, settings.modules.weather]);

  // Debounced geocoding search inside Weather settings tab
  useEffect(() => {
    if (activeTab !== 'weather') return;
    const q = weatherQuery.trim();
    if (q.length < 2) {
      setWeatherResults([]);
      setWeatherSearchErr(null);
      setWeatherSearching(false);
      return;
    }
    const ctrl = new AbortController();
    setWeatherSearching(true);
    setWeatherSearchErr(null);
    const tid = window.setTimeout(async () => {
      try {
        const list = await searchWeatherLocations(q, ctrl.signal);
        setWeatherResults(list);
      } catch (err) {
        if ((err as Error).name !== 'AbortError') {
          setWeatherSearchErr(err instanceof Error ? err.message : 'Ortssuche fehlgeschlagen.');
        }
      } finally {
        setWeatherSearching(false);
      }
    }, 300);
    return () => {
      window.clearTimeout(tid);
      ctrl.abort();
    };
  }, [activeTab, weatherQuery]);

  const showStatus = (msg: string) => {
    setStatusMessage(msg);
    window.setTimeout(() => setStatusMessage(null), 4000);
  };

  const toggleModule = (key: keyof ModuleSettings) => {
    onUpdateSettings({
      modules: {
        ...settings.modules,
        [key]: !settings.modules[key],
      },
    });
  };

  const validateRemoteUrl = (raw: string): string | null => {
    const trimmed = raw.trim();
    if (!trimmed) return null;
    try {
      const normalized = trimmed.toLowerCase().startsWith('webcal://')
        ? `https://${trimmed.slice('webcal://'.length)}`
        : trimmed;
      const parsed = new URL(normalized);
      if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') {
        return null;
      }
      return trimmed;
    } catch {
      return null;
    }
  };

  const handleDiscoverCaldav = async () => {
    const validUrl = validateRemoteUrl(newUrl);
    if (!validUrl) {
      showStatus('Ungültige Server-URL: Bitte https:// oder http:// angeben.');
      return;
    }
    setIsDiscovering(true);
    setDiscoveredCalendars([]);
    try {
      const target = validUrl.replace(/\/+$/, '') + '/';
      const headers: Record<string, string> = {
        Depth: '1',
        'Content-Type': 'application/xml; charset=utf-8',
      };
      if (newUsername.trim() || newPassword) {
        const bytes = new TextEncoder().encode(`${newUsername.trim()}:${newPassword}`);
        let bin = '';
        bytes.forEach((b) => {
          bin += String.fromCharCode(b);
        });
        headers.Authorization = `Basic ${btoa(bin)}`;
      }
      const resp = await fetch(target, {
        method: 'PROPFIND',
        headers,
        body:
          '<?xml version="1.0" encoding="utf-8"?>' +
          '<D:propfind xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav" xmlns:A="http://apple.com/ns/ical/">' +
          '<D:prop><D:resourcetype/><D:displayname/><A:calendar-color/></D:prop></D:propfind>',
      });
      if (resp.status === 401 || resp.status === 403) {
        showStatus('Anmeldung fehlgeschlagen (HTTP 401/403). Bitte Benutzername & App-Passwort prüfen.');
        return;
      }
      if (!resp.ok && resp.status !== 207) {
        showStatus(`CalDAV-Server antwortete mit HTTP ${resp.status}.`);
        return;
      }
      const xmlText = await resp.text();
      const doc = new DOMParser().parseFromString(xmlText, 'application/xml');
      const responses = Array.from(doc.getElementsByTagNameNS('DAV:', 'response'));
      const found: { name: string; url: string; color: string; readOnly: boolean }[] = [];
      for (const r of responses) {
        const hasCal = r.getElementsByTagNameNS('urn:ietf:params:xml:ns:caldav', 'calendar').length > 0;
        if (!hasCal) continue;
        const href = r.getElementsByTagNameNS('DAV:', 'href')[0]?.textContent?.trim();
        if (!href) continue;
        const absUrl = new URL(href, target).toString();
        const name =
          r.getElementsByTagNameNS('DAV:', 'displayname')[0]?.textContent?.trim() ||
          decodeURIComponent(absUrl.replace(/\/+$/, '').split('/').pop() || 'Nextcloud');
        const rawColor = r.getElementsByTagNameNS('http://apple.com/ns/ical/', 'calendar-color')[0]?.textContent?.trim();
        const color = rawColor && /^#[0-9A-Fa-f]{6}/.test(rawColor) ? rawColor.slice(0, 7) : newColor;
        found.push({ name, url: absUrl, color, readOnly: false });
      }
      if (found.length === 0) {
        showStatus('Keine CalDAV-Kalender unter dieser Adresse gefunden.');
      } else {
        setDiscoveredCalendars(found);
        showStatus(`${found.length} Kalender auf dem Server gefunden.`);
      }
    } catch {
      showStatus(
        'Direkter Browser-Abruf durch Nextcloud-CORS blockiert. In der nativen Linux-GTK3-App (Mint 22.3 / 27) funktioniert der volle CalDAV- & GOA-Sync direkt ohne CORS.'
      );
    } finally {
      setIsDiscovering(false);
    }
  };

  const handleAddSource = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    const isWebcal = newProvider === 'webcal';
    const isLocal = newProvider === 'local';
    let validUrl: string | undefined;
    if (newProvider === 'caldav' || newProvider === 'webcal') {
      const checked = validateRemoteUrl(newUrl);
      if (!checked) {
        showStatus('Ungültige URL: Nur https://, http:// oder webcal:// zulässig.');
        return;
      }
      validUrl = checked;
    }
    onAddSource({
      id: `cal_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      name: newName.trim(),
      provider: newProvider,
      color: newColor,
      visible: true,
      readOnly: isWebcal,
      syncStatus: isLocal ? 'local' : 'synced',
      lastSyncedAt: isLocal ? undefined : new Date().toISOString(),
      remoteUrl: validUrl,
      username: newProvider === 'caldav' && newUsername.trim() ? newUsername.trim() : undefined,
      syncBackend: newProvider === 'caldav' ? 'direct' : undefined,
    });
    setNewName('');
    setNewUrl('');
    setNewUsername('');
    setNewPassword('');
    setDiscoveredCalendars([]);
    showStatus(`Kalender „${newName.trim()}“ wurde angelegt.`);
  };

  const handleExportIcs = () => {
    const ics = exportEventsToIcs(events, 'clockenstein-ng', sources, tasks);
    triggerFileDownload('clockenstein-ng.ics', ics);
    showStatus(`${events.length} Termine und ${tasks.length} Aufgaben als clockenstein-ng.ics exportiert.`);
  };

  const handleImportFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const text = typeof reader.result === 'string' ? reader.result : '';
      const targetId = sources.find((s) => !s.readOnly)?.id || sources[0]?.id || 'cal_personal';
      const { events: importedEvents, tasks: importedTasks } = parseIcsComponents(text, targetId);
      if (importedEvents.length > 0 || importedTasks.length > 0) {
        if (importedEvents.length > 0) onImportEvents(importedEvents);
        if (importedTasks.length > 0) onImportTasks(importedTasks);
        showStatus(
          `${importedEvents.length} Termine und ${importedTasks.length} Aufgaben aus ${file.name} importiert.`
        );
      } else {
        showStatus(`Keine gültigen Termine oder Aufgaben in ${file.name} gefunden.`);
      }
    };
    reader.readAsText(file);
    e.target.value = '';
  };

  const tabs: {
    id: SettingsTab;
    label: string;
    subtitle: string;
    icon: React.ReactNode;
  }[] = [
    {
      id: 'modules',
      label: 'Module',
      subtitle: 'Aufgaben, Deck, Wetter, Uhren',
      icon: <SlidersHorizontal className="w-4 h-4 shrink-0" />,
    },
    {
      id: 'appearance',
      label: 'Theme & Darstellung',
      subtitle: 'Farbschema, Leiste, Zeiten',
      icon: <Palette className="w-4 h-4 shrink-0" />,
    },
    {
      id: 'calendars',
      label: 'Kalenderauswahl',
      subtitle: 'Quellen, Nextcloud, .ics',
      icon: <CalendarIcon className="w-4 h-4 shrink-0" />,
    },
    ...(settings.modules.contacts
      ? [
          {
            id: 'contacts_sync' as SettingsTab,
            label: 'Adressbuch & CardDAV',
            subtitle: 'Nextcloud CardDAV, Konten',
            icon: <BookUser className="w-4 h-4 shrink-0" />,
          },
        ]
      : []),
    ...(settings.modules.notes
      ? [
          {
            id: 'notes_sync' as SettingsTab,
            label: 'Notizen & Nextcloud',
            subtitle: 'Nextcloud Notes REST API',
            icon: <NotebookPen className="w-4 h-4 shrink-0" />,
          },
        ]
      : []),
    ...(settings.modules.weather
      ? [
          {
            id: 'weather' as SettingsTab,
            label: 'Wetter',
            subtitle: 'Standorte, Warnungen, Einheit',
            icon: <CloudSun className="w-4 h-4 shrink-0" />,
          },
        ]
      : []),
  ];

  const moduleRows: {
    key: keyof ModuleSettings;
    title: string;
    description: string;
    icon: React.ReactNode;
  }[] = [
    {
      key: 'tasks',
      title: 'Aufgaben & Zeitblockung',
      description: 'Aufgabenliste mit Prioritäten, Filtern und Ein-Klick-Zeitblockung im Kalender.',
      icon: <CheckSquare className="w-4 h-4 text-emerald-700 dark:text-emerald-400" />,
    },
    {
      key: 'deck',
      title: 'Deck Kanban (Nextcloud Deck)',
      description: 'Kanban-Boards mit Spalten, WIP-Splits („Zu klären“), Spaltengruppe, Markdown-Editor, Suche & GOA-Sync.',
      icon: <LayoutGrid className="w-4 h-4 text-emerald-700 dark:text-emerald-400" />,
    },
    {
      key: 'contacts',
      title: 'Adressbuch',
      description: 'Kontaktverwaltung mit Gruppen, Favoriten, vCard-Import/Export (.vcf) und Nextcloud-CardDAV-Sync. Standardmäßig deaktiviert.',
      icon: <BookUser className="w-4 h-4 text-emerald-700 dark:text-emerald-400" />,
    },
    {
      key: 'notes',
      title: 'Notizen & Tagesjournal',
      description: 'Markdown-Notizen mit Kategorien, Tags, anklickbaren Checklisten, Tagesjournal, .md-Export und Nextcloud-Notes-Sync. Standardmäßig deaktiviert.',
      icon: <NotebookPen className="w-4 h-4 text-emerald-700 dark:text-emerald-400" />,
    },
    {
      key: 'weather',
      title: 'Wetter & Vorhersage (Open-Meteo / DWD)',
      description: 'Aktuelles Wetter, 24h- & 7-Tage-Prognose, Pollenflug, Luftqualität, Unwetterwarnungen sowie kompakte Kalender-Vorschau. Standardmäßig deaktiviert.',
      icon: <CloudSun className="w-4 h-4 text-emerald-700 dark:text-emerald-400" />,
    },
    {
      key: 'clocks',
      title: 'Wecker & Fokus-Timer',
      description: 'Wiederkehrende Desktop-Wecker (Mo–So) sowie Hintergrund-Pomodoro-Timer.',
      icon: <AlarmClock className="w-4 h-4 text-emerald-700 dark:text-emerald-400" />,
    },
    {
      key: 'worldclock',
      title: 'Weltzeit',
      description: 'Zeitzonen-Übersicht mit interaktivem Zeitversatz-Regler für globale Meetings.',
      icon: <Globe className="w-4 h-4 text-emerald-700 dark:text-emerald-400" />,
    },
  ];

  const inputClass =
    'px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 transition-colors focus:outline-none focus:border-emerald-600 focus:ring-2 focus:ring-emerald-600/15';

  return (
    <div className="h-full flex bg-slate-50/50 dark:bg-[#0B1117] overflow-hidden">
      {/* Left Vertical Tab Navigation (always vertical) */}
      <aside className="w-56 sm:w-64 shrink-0 border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] flex flex-col overflow-y-auto">
        <div className="px-4 pt-5 pb-3 border-b border-slate-200/70 dark:border-slate-800/80">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Einstellungen
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Arbeitsbereich &amp; Kalender anpassen
          </p>
        </div>

        <nav
          aria-label="Einstellungsbereiche"
          role="tablist"
          aria-orientation="vertical"
          className="p-3 flex flex-col gap-1"
        >
          {tabs.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setActiveTab(tab.id)}
                className={`w-full flex items-start gap-3 px-3 py-2.5 rounded-lg text-left transition-colors cursor-pointer ${
                  active
                    ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-950 dark:text-emerald-100'
                    : 'text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800/70'
                }`}
              >
                <span
                  className={`mt-0.5 ${
                    active
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : 'text-slate-500 dark:text-slate-400'
                  }`}
                >
                  {tab.icon}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium leading-snug truncate">
                    {tab.label}
                  </span>
                  <span className="block text-[11px] text-slate-500 dark:text-slate-400 truncate mt-0.5">
                    {tab.subtitle}
                  </span>
                </span>
              </button>
            );
          })}
        </nav>
      </aside>

      {/* Right Content Area */}
      <div
        role="tabpanel"
        className="flex-1 min-w-0 overflow-y-auto overflow-x-hidden [scrollbar-gutter:stable] px-6 sm:px-10 py-6 sm:py-8"
      >
        <div className="max-w-3xl space-y-6">
          {statusMessage && (
            <div className="px-3.5 py-2.5 rounded-lg bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 text-xs text-emerald-900 dark:text-emerald-200">
              {statusMessage}
            </div>
          )}

          {/* TAB 1: MODULE */}
          {activeTab === 'modules' && (
            <div className="space-y-5">
              <div>
                <h3 className="text-lg font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                  Zuschaltbare Module
                </h3>
                <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                  Wähle aus, welche Bereiche in der Seitenleiste erscheinen. Deaktivierte Module senden keine Hintergrundabfragen; bestehende Daten bleiben erhalten.
                </p>
              </div>

              <div className="divide-y divide-slate-200 dark:divide-slate-800 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] overflow-hidden">
                {moduleRows.map((mod) => {
                  const enabled = settings.modules[mod.key];
                  return (
                    <div
                      key={mod.key}
                      onClick={() => toggleModule(mod.key)}
                      className="flex items-center justify-between gap-4 p-4 hover:bg-slate-50/70 dark:hover:bg-slate-800/30 transition-colors cursor-pointer"
                    >
                      <div className="flex items-start gap-3 min-w-0">
                        <div className="mt-0.5 p-2 rounded-lg bg-emerald-50 dark:bg-emerald-950/40 shrink-0">
                          {mod.icon}
                        </div>
                        <div className="min-w-0">
                          <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                            {mod.title}
                          </div>
                          <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                            {mod.description}
                          </div>
                        </div>
                      </div>

                      <div onClick={(e) => e.stopPropagation()}>
                        <ToggleSwitch
                          checked={enabled}
                          onToggle={() => toggleModule(mod.key)}
                          ariaLabel={mod.title}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* TAB 2: THEME & DARSTELLUNG */}
          {activeTab === 'appearance' && (
            <div className="space-y-7">
              <div>
                <h3 className="text-lg font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                  Theme &amp; Darstellung
                </h3>
                <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                  Farbschema mit GTK3-Vorrang, Seitenleiste, Arbeitszeiten und Terminbeschreibungen konfigurieren.
                </p>
              </div>

              <section className="space-y-3">
                <div>
                  <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                    Farbschema / Theme
                  </h4>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Im Systemmodus wird das bevorzugte GTK3-Desktop-Theme automatisch übernommen.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  {(
                    [
                      {
                        id: 'system' as ThemeMode,
                        label: 'GTK3 / System',
                        sub: `Aktuell ${systemPrefersDark ? 'Dunkel' : 'Hell'}`,
                        icon: <Monitor className="w-4 h-4" />,
                      },
                      {
                        id: 'light' as ThemeMode,
                        label: 'Hell',
                        sub: 'Helles Theme erzwingen',
                        icon: <Sun className="w-4 h-4" />,
                      },
                      {
                        id: 'dark' as ThemeMode,
                        label: 'Dunkel',
                        sub: 'Dunkles Theme erzwingen',
                        icon: <Moon className="w-4 h-4" />,
                      },
                    ]
                  ).map((opt) => {
                    const selected = settings.theme === opt.id;
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => onUpdateSettings({ theme: opt.id })}
                        className={`p-3.5 rounded-xl border text-left transition-colors cursor-pointer ${
                          selected
                            ? 'border-emerald-600 bg-emerald-50/70 dark:bg-emerald-950/40 text-emerald-950 dark:text-emerald-100'
                            : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] text-slate-800 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800/40'
                        }`}
                      >
                        <div className="flex items-center gap-2 font-medium text-sm">
                          {opt.icon}
                          <span>{opt.label}</span>
                        </div>
                        <div className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                          {opt.sub}
                        </div>
                      </button>
                    );
                  })}
                </div>

                <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] overflow-hidden">
                  <div
                    onClick={() =>
                      onUpdateSettings({ preferGtk3Theme: !settings.preferGtk3Theme })
                    }
                    className="flex items-center justify-between gap-4 px-4 py-3.5 hover:bg-slate-50/70 dark:hover:bg-slate-800/30 transition-colors cursor-pointer"
                  >
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                        GTK3-Systemtheme priorisieren
                      </div>
                      <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                        GTK3-Systemtheme vor Desktop-Portalen bevorzugen
                      </div>
                    </div>
                    <div onClick={(e) => e.stopPropagation()}>
                      <ToggleSwitch
                        checked={settings.preferGtk3Theme}
                        onToggle={() =>
                          onUpdateSettings({ preferGtk3Theme: !settings.preferGtk3Theme })
                        }
                        ariaLabel="GTK3-Systemtheme vor Desktop-Portalen priorisieren"
                      />
                    </div>
                  </div>
                </div>
              </section>

              <section className="pt-6 border-t border-slate-200 dark:border-slate-800 space-y-4">
                <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Linke Seitenleiste
                </h4>

                <div className="space-y-1.5">
                  <div className="text-xs font-medium text-slate-600 dark:text-slate-300">
                    Anzahl der Mini-Kalender
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {(
                      [
                        {
                          count: 1 as const,
                          title: '1 Kalender',
                          sub: 'Nur der aktuelle Monat',
                        },
                        {
                          count: 3 as const,
                          title: '3 Kalender',
                          sub: 'Vor-, aktueller & Folgemonat',
                        },
                      ]
                    ).map((opt) => {
                      const active = settings.sidebarCalendarCount === opt.count;
                      return (
                        <button
                          key={opt.count}
                          type="button"
                          onClick={() =>
                            onUpdateSettings({ sidebarCalendarCount: opt.count })
                          }
                          className={`p-3 rounded-xl border text-left transition-colors cursor-pointer ${
                            active
                              ? 'border-emerald-600 bg-emerald-50/70 dark:bg-emerald-950/40 text-emerald-950 dark:text-emerald-100'
                              : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] text-slate-800 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800/40'
                          }`}
                        >
                          <div className="text-sm font-medium">{opt.title}</div>
                          <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                            {opt.sub}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <label
                      htmlFor="sidebar-width-range"
                      className="text-xs font-medium text-slate-600 dark:text-slate-300"
                    >
                      Breite der linken Spalte
                    </label>
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono tabular-nums font-semibold text-slate-900 dark:text-slate-100">
                        {settings.sidebarWidth} px
                      </span>
                      {settings.sidebarWidth !== 264 && (
                        <button
                          type="button"
                          onClick={() => onUpdateSettings({ sidebarWidth: 264 })}
                          className="text-xs text-emerald-700 dark:text-emerald-400 hover:underline cursor-pointer"
                        >
                          Standard
                        </button>
                      )}
                    </div>
                  </div>
                  <input
                    id="sidebar-width-range"
                    type="range"
                    min={220}
                    max={420}
                    step={8}
                    value={settings.sidebarWidth}
                    onChange={(e) =>
                      onUpdateSettings({ sidebarWidth: Number(e.target.value) })
                    }
                    className="w-full accent-emerald-700 dark:accent-emerald-500 cursor-pointer"
                  />
                  <div className="flex justify-between text-[11px] font-mono tabular-nums text-slate-400 dark:text-slate-500">
                    <span>220 px</span>
                    <span>264 px</span>
                    <span>420 px</span>
                  </div>
                </div>
              </section>

              <section className="pt-6 border-t border-slate-200 dark:border-slate-800 space-y-3.5">
                <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Kalender &amp; Arbeitszeiten
                </h4>

                <div className="flex flex-wrap items-center gap-3">
                  <span className="text-xs font-medium text-slate-600 dark:text-slate-300">
                    Kernarbeitszeit:
                  </span>
                  <select
                    aria-label="Arbeitsbeginn"
                    value={settings.workdayStartHour}
                    onChange={(e) =>
                      onUpdateSettings({ workdayStartHour: Number(e.target.value) })
                    }
                    className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-mono tabular-nums text-slate-800 dark:text-slate-200"
                  >
                    {Array.from({ length: 8 }, (_, i) => i + 5).map((h) => (
                      <option key={h} value={h}>
                        {String(h).padStart(2, '0')}:00 Uhr
                      </option>
                    ))}
                  </select>
                  <span className="text-xs text-slate-500">bis</span>
                  <select
                    aria-label="Arbeitsende"
                    value={settings.workdayEndHour}
                    onChange={(e) =>
                      onUpdateSettings({ workdayEndHour: Number(e.target.value) })
                    }
                    className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-mono tabular-nums text-slate-800 dark:text-slate-200"
                  >
                    {Array.from({ length: 9 }, (_, i) => i + 14).map((h) => (
                      <option key={h} value={h}>
                        {String(h).padStart(2, '0')}:00 Uhr
                      </option>
                    ))}
                  </select>
                </div>

                <div className="divide-y divide-slate-200 dark:divide-slate-800 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] overflow-hidden">
                  {(
                    [
                      {
                        key: 'collapseWeekend' as const,
                        title: 'Wochenende in der Wochenansicht einklappen',
                        sub: 'Samstag und Sonntag in der Wochenansicht standardmäßig einklappen (auf Klick aufklappbar)',
                        checked: Boolean(settings.collapseWeekend),
                      },
                      {
                        key: 'collapseOffHours' as const,
                        title: 'Randzeiten einklappen',
                        sub: 'Zeiten außerhalb der Kernarbeitszeiten in Tages- und Wochenansicht einklappen',
                        checked: Boolean(settings.collapseOffHours),
                      },
                      {
                        key: 'showWeekNumbers' as const,
                        title: 'Kalenderwochen (KW) anzeigen',
                        sub: 'Kalenderwochen in Monats-, Jahres- und 3-Monats-Ansicht einblenden',
                        checked: Boolean(settings.showWeekNumbers),
                      },
                      {
                        key: 'showMoonPhasesInMonth' as const,
                        title: 'Mondphasen im Monatskalender anzeigen',
                        sub: 'Tägliche Mondphase als Symbol in jeder Tageszelle der Monatsansicht einblenden',
                        checked: Boolean(settings.showMoonPhasesInMonth),
                      },
                      {
                        key: 'showLeapYearInYear' as const,
                        title: 'Schaltjahr-Hinweis im Jahreskalender anzeigen',
                        sub: 'Zeile über dem Jahreskalender einblenden, wenn das angezeigte Jahr ein Schaltjahr ist',
                        checked: Boolean(settings.showLeapYearInYear),
                      },
                      {
                        key: 'showDstChanges' as const,
                        title: 'Zeitumstellungen im Kalender anzeigen',
                        sub: 'Hinweis für Sommer- und Winterzeit in allen Kalenderansichten einblenden',
                        checked: Boolean(settings.showDstChanges),
                      },
                      {
                        key: 'showSeasons' as const,
                        title: 'Jahreszeiten im Kalender anzeigen',
                        sub: 'Frühlings-, Sommer-, Herbst- und Winteranfang in allen Kalenderansichten einblenden',
                        checked: Boolean(settings.showSeasons),
                      },
                      {
                        key: 'soundEnabled' as const,
                        title: 'Hinweistöne aktivieren',
                        sub: 'Akustische Signale für Erinnerungen, Wecker, Timer und Warnungen abspielen',
                        checked: Boolean(settings.soundEnabled),
                      },
                    ]
                  ).map((item) => (
                    <div
                      key={item.key}
                      onClick={() => onUpdateSettings({ [item.key]: !item.checked })}
                      className="flex items-center justify-between gap-4 px-4 py-3.5 hover:bg-slate-50/70 dark:hover:bg-slate-800/30 transition-colors cursor-pointer"
                    >
                      <div className="min-w-0">
                        <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                          {item.title}
                        </div>
                        <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                          {item.sub}
                        </div>
                      </div>
                      <div onClick={(e) => e.stopPropagation()}>
                        <ToggleSwitch
                          checked={item.checked}
                          onToggle={() => onUpdateSettings({ [item.key]: !item.checked })}
                          ariaLabel={item.title}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </section>

              <section className="pt-6 border-t border-slate-200 dark:border-slate-800 space-y-3.5">
                <div>
                  <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                    Terminbeschreibungen anzeigen
                  </h4>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Legen Sie für jede Ansicht einzeln fest, ob gespeicherte Notizen und Beschreibungen direkt im Termin eingeblendet werden.
                  </p>
                </div>

                <div className="divide-y divide-slate-200 dark:divide-slate-800 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] overflow-hidden">
                  {(
                    [
                      {
                        key: 'showDescriptionDay' as const,
                        title: 'Tagesansicht',
                        sub: 'Beschreibung direkt in den Terminblöcken der Tagesansicht anzeigen',
                      },
                      {
                        key: 'showDescriptionWeek' as const,
                        title: 'Wochenansicht',
                        sub: 'Beschreibung in den Terminblöcken der Wochenansicht anzeigen',
                      },
                      {
                        key: 'showDescriptionAgenda' as const,
                        title: 'Agendaansicht',
                        sub: 'Beschreibung unterhalb der Termindetails in der Agenda anzeigen',
                      },
                    ]
                  ).map((item) => {
                    const active = settings[item.key];
                    return (
                      <div
                        key={item.key}
                        onClick={() => onUpdateSettings({ [item.key]: !active })}
                        className="flex items-center justify-between gap-4 px-4 py-3.5 hover:bg-slate-50/70 dark:hover:bg-slate-800/30 transition-colors cursor-pointer"
                      >
                        <div className="min-w-0">
                          <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                            {item.title}
                          </div>
                          <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                            {item.sub}
                          </div>
                        </div>
                        <div onClick={(e) => e.stopPropagation()}>
                          <ToggleSwitch
                            checked={active}
                            onToggle={() => onUpdateSettings({ [item.key]: !active })}
                            ariaLabel={`Beschreibung in ${item.title} anzeigen`}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            </div>
          )}

          {/* TAB 3: KALENDERAUSWAHL & QUELLEN */}
          {activeTab === 'calendars' && (
            <div className="space-y-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 className="text-lg font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                    Kalenderauswahl &amp; Quellen
                  </h3>
                  <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                    Kalender ein- oder ausblenden, Nextcloud-/CalDAV-Konten verbinden und Daten per .ics austauschen.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={onSyncAll}
                  disabled={isSyncingAll}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-[#111821] text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer disabled:opacity-50 whitespace-nowrap shrink-0"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${isSyncingAll ? 'animate-spin' : ''}`} />
                  <span>Synchronisieren</span>
                </button>
              </div>

              <section className="space-y-3">
                <div className="divide-y divide-slate-200 dark:divide-slate-800 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] overflow-hidden">
                  {sources.map((src) => {
                    const count = events.filter((e) => e.calendarId === src.id).length;
                    const isOffline =
                      src.syncStatus === 'offline_readonly' || src.syncStatus === 'error';
                    return (
                      <div
                        key={src.id}
                        className="p-3.5 flex flex-wrap items-center justify-between gap-3"
                      >
                        <div
                          onClick={() => onToggleSourceVisibility(src.id)}
                          className="flex items-center gap-3 min-w-0 flex-1 text-left cursor-pointer"
                        >
                          <span
                            aria-hidden="true"
                            className="w-3 h-3 rounded-full shrink-0"
                            style={{
                              backgroundColor: src.color,
                              opacity: src.visible ? 1 : 0.35,
                            }}
                          />
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5">
                              <span
                                className={`text-sm font-medium truncate ${
                                  src.visible
                                    ? 'text-slate-900 dark:text-slate-100'
                                    : 'text-slate-400 dark:text-slate-500 line-through'
                                }`}
                              >
                                {src.name}
                              </span>
                              {src.readOnly && (
                                <Lock className="w-3 h-3 text-slate-400 shrink-0" />
                              )}
                              {isOffline && (
                                <CloudOff className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400 shrink-0" />
                              )}
                            </div>
                            <div className="text-xs text-slate-500 dark:text-slate-400">
                              {PROVIDER_LABELS[src.provider]} ·{' '}
                              <span className="font-mono tabular-nums">{count}</span>{' '}
                              {count === 1 ? 'Termin' : 'Termine'}
                              {isOffline ? ' · Offline (Nur-Lesen)' : ''}
                            </div>
                          </div>
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          {src.provider !== 'local' && (
                            <button
                              type="button"
                              onClick={() => onToggleOfflineMode(src.id)}
                              className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer whitespace-nowrap"
                            >
                              {isOffline ? 'Verbinden' : 'Offline-Cache'}
                            </button>
                          )}
                          <ToggleSwitch
                            checked={src.visible}
                            onToggle={() => onToggleSourceVisibility(src.id)}
                            ariaLabel={`Kalender ${src.name} ein- oder ausblenden`}
                          />
                          {sources.length > 1 && (
                            <button
                              type="button"
                              aria-label={`${src.name} entfernen`}
                              onClick={() => onDeleteSource(src.id)}
                              className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30 cursor-pointer"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>

              {/* System-Schnittstellen */}
              <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h4 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                    System-Schnittstellen (Mint 27 Clockenstein &amp; GNOME Online Accounts)
                  </h4>
                  <span className="text-xs font-medium text-emerald-700 dark:text-emerald-400">
                    Nativ unter Linux GTK3
                  </span>
                </div>
                <p className="text-xs text-slate-600 dark:text-slate-400 leading-relaxed">
                  In der nativen Desktop-App erkennt <span className="font-medium">clockenstein-ng</span>{' '}
                  automatisch konfigurierte Nextcloud-Konten aus <em>GNOME Online Accounts</em> (Linux Mint 22.x / älter)
                  sowie die native <em>Clockenstein</em>-Schnittstelle unter Linux Mint 27 und synchronisiert bidirektional per CalDAV mit Linux-Schlüsselbund.
                </p>
              </section>

              {/* Neuen Kalender anlegen */}
              <form
                onSubmit={handleAddSource}
                className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] space-y-3.5"
              >
                <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Neue Kalenderquelle hinzufügen
                </h4>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <input
                    type="text"
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    placeholder="Kalendername (z. B. Nextcloud Privat)"
                    className={`${inputClass} w-full`}
                  />
                  <select
                    aria-label="Anbieter"
                    value={newProvider}
                    onChange={(e) => setNewProvider(e.target.value as CalendarProviderType)}
                    className={`${inputClass} w-full`}
                  >
                    <option value="caldav">CalDAV / Nextcloud</option>
                    <option value="local">Lokal (Offline)</option>
                    <option value="webcal">WebCal-Abo (Nur-Lesen)</option>
                    <option value="google">Google Kalender</option>
                  </select>
                </div>

                {(newProvider === 'caldav' || newProvider === 'webcal') && (
                  <input
                    type="url"
                    value={newUrl}
                    onChange={(e) => setNewUrl(e.target.value)}
                    placeholder={
                      newProvider === 'webcal'
                        ? 'WebCal- / .ics-Feed-URL (z. B. https://…/kalender.ics)'
                        : 'Nextcloud-Server-URL (z. B. https://cloud.beispiel.de) oder direkte CalDAV-URL'
                    }
                    className={`${inputClass} w-full`}
                  />
                )}

                {newProvider === 'caldav' && (
                  <div className="space-y-2.5">
                    <div className="grid grid-cols-1 sm:grid-cols-[1fr_1fr_auto] gap-3">
                      <input
                        type="text"
                        value={newUsername}
                        onChange={(e) => setNewUsername(e.target.value)}
                        placeholder="Nextcloud-Benutzername"
                        autoComplete="username"
                        className={`${inputClass} w-full`}
                      />
                      <input
                        type="password"
                        value={newPassword}
                        onChange={(e) => setNewPassword(e.target.value)}
                        placeholder="Nextcloud-App-Passwort"
                        autoComplete="current-password"
                        className={`${inputClass} w-full`}
                      />
                      <button
                        type="button"
                        onClick={handleDiscoverCaldav}
                        disabled={isDiscovering || !newUrl.trim()}
                        className="px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-40 cursor-pointer whitespace-nowrap"
                      >
                        {isDiscovering ? 'Suche…' : 'Kalender laden'}
                      </button>
                    </div>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      Passwörter werden in der Web-Vorschau niemals gespeichert und unter Linux sicher im System-Schlüsselbund (libsecret) abgelegt.
                    </p>

                    {discoveredCalendars.length > 0 && (
                      <div className="space-y-2 pt-1">
                        {discoveredCalendars.map((cal) => (
                          <div
                            key={cal.url}
                            className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700"
                          >
                            <div className="flex items-center gap-2 min-w-0">
                              <span
                                className="w-2.5 h-2.5 rounded-full shrink-0"
                                style={{ backgroundColor: cal.color }}
                              />
                              <span className="text-xs font-medium text-slate-900 dark:text-slate-100 truncate">
                                {cal.name}
                              </span>
                            </div>
                            <button
                              type="button"
                              onClick={() => {
                                onAddSource({
                                  id: `cal_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
                                  name: cal.name,
                                  provider: 'caldav',
                                  color: cal.color,
                                  visible: true,
                                  readOnly: cal.readOnly,
                                  syncStatus: 'synced',
                                  lastSyncedAt: new Date().toISOString(),
                                  remoteUrl: cal.url,
                                  username: newUsername.trim() || undefined,
                                  syncBackend: 'direct',
                                });
                                showStatus(`Nextcloud-Kalender „${cal.name}“ eingebunden.`);
                              }}
                              className="px-2.5 py-1 rounded-md bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-medium cursor-pointer shrink-0 whitespace-nowrap"
                            >
                              + Einbinden
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                  <div className="flex items-center gap-2">
                    {CALENDAR_COLOR_PALETTE.map((c) => (
                      <button
                        key={c.hex}
                        type="button"
                        title={c.name}
                        onClick={() => setNewColor(c.hex)}
                        className={`w-5 h-5 rounded-full cursor-pointer transition-transform ${
                          newColor === c.hex
                            ? 'ring-2 ring-offset-2 ring-emerald-600 dark:ring-offset-slate-900 scale-110'
                            : ''
                        }`}
                        style={{ backgroundColor: c.hex }}
                      />
                    ))}
                  </div>
                  <button
                    type="submit"
                    disabled={!newName.trim()}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 disabled:opacity-40 text-white text-xs font-medium cursor-pointer whitespace-nowrap"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Einzeln anlegen</span>
                  </button>
                </div>
              </form>

              {/* ICS Import/Export + Demo Reset */}
              <section className="pt-4 border-t border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={handleExportIcs}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-[#111821] text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer whitespace-nowrap"
                  >
                    <Download className="w-3.5 h-3.5" />
                    <span>Als .ics exportieren</span>
                  </button>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".ics,text/calendar"
                    onChange={handleImportFile}
                    className="hidden"
                  />
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-[#111821] text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer whitespace-nowrap"
                  >
                    <Upload className="w-3.5 h-3.5" />
                    <span>.ics importieren</span>
                  </button>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      const added = onGenerateTestEvents(12);
                      showStatus(`${added} zufällige Testtermine hinzugefügt.`);
                    }}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-emerald-200 dark:border-emerald-800/70 bg-emerald-50/70 dark:bg-emerald-950/30 text-xs font-medium text-emerald-800 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900/40 cursor-pointer whitespace-nowrap"
                  >
                    <Shuffle className="w-3.5 h-3.5" />
                    <span>+ 12 Testtermine</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      onResetDemoData();
                      showStatus('Beispieldaten wurden zurückgesetzt.');
                    }}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-[#111821] text-xs font-medium text-slate-600 dark:text-slate-300 hover:text-rose-600 dark:hover:text-rose-400 cursor-pointer whitespace-nowrap"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    <span>Beispieldaten zurücksetzen</span>
                  </button>
                </div>
              </section>
            </div>
          )}

          {/* TAB 4: WETTER (erscheint dynamisch nur bei aktiviertem Wettermodul) */}
          {activeTab === 'weather' && settings.modules.weather && (
            <div className="space-y-6">
              <div>
                <h3 className="text-lg font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                  Wetter &amp; Vorhersage
                </h3>
                <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                  Datenquelle: Open-Meteo (DWD ICON) &amp; Bright Sky DWD-Warnungen ohne API-Schlüssel.
                </p>
              </div>

              {/* Verhalten & Benachrichtigungen */}
              <section className="space-y-3">
                <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Anzeige &amp; Warnungen
                </h4>

                <div className="divide-y divide-slate-200 dark:divide-slate-800 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] overflow-hidden">
                  <div
                    onClick={() =>
                      onUpdateSettings({
                        weatherShowInCalendar: !settings.weatherShowInCalendar,
                      })
                    }
                    className="flex items-center justify-between gap-4 px-4 py-3.5 hover:bg-slate-50/70 dark:hover:bg-slate-800/30 transition-colors cursor-pointer"
                  >
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                        Kompakte Wettervorschau im Kalender anzeigen
                      </div>
                      <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                        Zeigt Icon, Höchst-/Tiefsttemperatur und Regenwahrscheinlichkeit des Standard-Standorts in Tages-, Wochen- und Monatsansicht.
                      </div>
                    </div>
                    <div onClick={(e) => e.stopPropagation()}>
                      <ToggleSwitch
                        checked={settings.weatherShowInCalendar}
                        onToggle={() =>
                          onUpdateSettings({
                            weatherShowInCalendar: !settings.weatherShowInCalendar,
                          })
                        }
                        ariaLabel="Kompakte Wettervorschau im Kalender anzeigen"
                      />
                    </div>
                  </div>

                  <div
                    onClick={() =>
                      onUpdateSettings({
                        weatherAlertsEnabled: !settings.weatherAlertsEnabled,
                      })
                    }
                    className="flex items-center justify-between gap-4 px-4 py-3.5 hover:bg-slate-50/70 dark:hover:bg-slate-800/30 transition-colors cursor-pointer"
                  >
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                        Desktop-Benachrichtigungen bei Unwetterwarnungen
                      </div>
                      <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                        Informiert automatisch bei neuen amtlichen DWD- oder Unwetterwarnungen für den Standard-Standort.
                      </div>
                    </div>
                    <div onClick={(e) => e.stopPropagation()}>
                      <ToggleSwitch
                        checked={settings.weatherAlertsEnabled}
                        onToggle={() =>
                          onUpdateSettings({
                            weatherAlertsEnabled: !settings.weatherAlertsEnabled,
                          })
                        }
                        ariaLabel="Desktop-Benachrichtigungen bei Unwetterwarnungen"
                      />
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                  <div className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] space-y-2">
                    <label
                      htmlFor="weather-min-severity"
                      className="block text-xs font-medium text-slate-600 dark:text-slate-300"
                    >
                      Mindest-Warnstufe für Benachrichtigungen
                    </label>
                    <select
                      id="weather-min-severity"
                      disabled={!settings.weatherAlertsEnabled}
                      value={settings.weatherAlertMinSeverity}
                      onChange={(e) =>
                        onUpdateSettings({
                          weatherAlertMinSeverity: e.target.value as WeatherAlertSeverity,
                        })
                      }
                      className={`${inputClass} w-full disabled:opacity-50`}
                    >
                      <option value="minor">Ab Stufe 1 (Wetterwarnung)</option>
                      <option value="moderate">Ab Stufe 2 (Markantes Wetter)</option>
                      <option value="severe">Ab Stufe 3 (Unwetter)</option>
                      <option value="extreme">Nur Stufe 4 (Extremes Unwetter)</option>
                    </select>
                  </div>

                  <div className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] space-y-2">
                    <label
                      htmlFor="weather-unit-select"
                      className="block text-xs font-medium text-slate-600 dark:text-slate-300"
                    >
                      Temperatureinheit
                    </label>
                    <select
                      id="weather-unit-select"
                      value={settings.weatherUnit}
                      onChange={(e) =>
                        onUpdateSettings({
                          weatherUnit: e.target.value as WeatherUnit,
                        })
                      }
                      className={`${inputClass} w-full`}
                    >
                      <option value="celsius">Grad Celsius (°C)</option>
                      <option value="fahrenheit">Grad Fahrenheit (°F)</option>
                    </select>
                  </div>
                </div>
              </section>

              {/* Gespeicherte Standorte */}
              <section className="pt-6 border-t border-slate-200 dark:border-slate-800 space-y-3.5">
                <div>
                  <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                    Gespeicherte Standorte
                  </h4>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Der mit einem Stern markierte Standard-Standort wird für die Kalender-Vorschau und Unwetterwarnungen verwendet.
                  </p>
                </div>

                <div className="divide-y divide-slate-200 dark:divide-slate-800 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] overflow-hidden">
                  {weatherLocations.map((loc) => (
                    <div
                      key={loc.id}
                      className="px-4 py-3 flex items-center justify-between gap-3"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <MapPin className="w-4 h-4 text-emerald-700 dark:text-emerald-400 shrink-0" />
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="text-sm font-medium text-slate-900 dark:text-slate-100 truncate">
                              {loc.name}
                            </span>
                            {loc.isDefault && (
                              <span className="text-[11px] font-medium text-emerald-700 dark:text-emerald-400">
                                Standard
                              </span>
                            )}
                          </div>
                          <div className="text-xs text-slate-500 dark:text-slate-400 truncate">
                            {[loc.admin1, loc.country].filter(Boolean).join(' · ')} ·{' '}
                            <span className="font-mono tabular-nums">
                              {loc.latitude.toFixed(2)}°, {loc.longitude.toFixed(2)}°
                            </span>
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => onSetDefaultWeatherLocation(loc.id)}
                          disabled={loc.isDefault}
                          title={
                            loc.isDefault
                              ? 'Aktueller Standard-Standort'
                              : 'Als Standard-Standort festlegen'
                          }
                          className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition-colors cursor-pointer disabled:cursor-default ${
                            loc.isDefault
                              ? 'border-amber-300 dark:border-amber-800 bg-amber-50/70 dark:bg-amber-950/30 text-amber-800 dark:text-amber-300'
                              : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                          }`}
                        >
                          <Star
                            className={`w-3.5 h-3.5 ${
                              loc.isDefault ? 'fill-amber-500 text-amber-500' : ''
                            }`}
                          />
                          <span>{loc.isDefault ? 'Standard' : 'Als Standard'}</span>
                        </button>
                        {weatherLocations.length > 1 && (
                          <button
                            type="button"
                            aria-label={`${loc.name} entfernen`}
                            onClick={() => onRemoveWeatherLocation(loc.id)}
                            className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30 cursor-pointer"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>

                {/* Ort suchen & hinzufügen */}
                <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] space-y-2.5">
                  <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                    Weiteren Standort hinzufügen
                  </div>
                  <div className="relative">
                    <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                    <input
                      type="text"
                      value={weatherQuery}
                      onChange={(e) => setWeatherQuery(e.target.value)}
                      placeholder="Stadt oder Ort suchen (z. B. Köln, München, Wien)..."
                      className={`${inputClass} w-full pl-9`}
                    />
                  </div>

                  {weatherSearching && (
                    <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>Suche Orte…</span>
                    </div>
                  )}

                  {weatherSearchErr && (
                    <div className="text-xs text-rose-600 dark:text-rose-400">
                      {weatherSearchErr}
                    </div>
                  )}

                  {!weatherSearching && weatherResults.length > 0 && (
                    <div className="divide-y divide-slate-200/80 dark:divide-slate-800 rounded-lg border border-slate-200 dark:border-slate-800 overflow-hidden">
                      {weatherResults.map((res) => {
                        const exists = weatherLocations.some((l) => l.id === res.id);
                        return (
                          <button
                            key={res.id}
                            type="button"
                            disabled={exists}
                            onClick={() => {
                              onAddWeatherLocation({
                                id: res.id,
                                name: res.name,
                                admin1: res.admin1,
                                country: res.country,
                                countryCode: res.countryCode,
                                latitude: res.latitude,
                                longitude: res.longitude,
                                timeZone: res.timeZone,
                              });
                              setWeatherQuery('');
                              setWeatherResults([]);
                              showStatus(`Standort „${res.name}“ wurde hinzugefügt.`);
                            }}
                            className="w-full px-3 py-2 text-left flex items-center justify-between gap-2 hover:bg-slate-50 dark:hover:bg-slate-800/60 disabled:opacity-50 cursor-pointer"
                          >
                            <div className="min-w-0">
                              <div className="text-sm font-medium text-slate-900 dark:text-slate-100 truncate">
                                {res.name}
                              </div>
                              <div className="text-xs text-slate-500 dark:text-slate-400 truncate">
                                {[res.admin1, res.country].filter(Boolean).join(' · ')}
                              </div>
                            </div>
                            <span className="text-xs font-medium text-emerald-700 dark:text-emerald-400 shrink-0">
                              {exists ? 'Gespeichert' : '+ Hinzufügen'}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </section>
            </div>
          )}

          {/* TAB: ADRESSBUCH & CARDDAV */}
          {activeTab === 'contacts_sync' && settings.modules.contacts && (
            <div className="space-y-6">
              <div>
                <h3 className="text-lg font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                  Adressbuch &amp; CardDAV
                </h3>
                <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                  Verbinde Nextcloud- oder Standard-CardDAV-Adressbücher. Im Browser werden App-Passwörter nur für die aktuelle Sitzung im Arbeitsspeicher gehalten (niemals im Browser-Speicher); im nativen Linux-Client erfolgt die Ablage im System-Schlüsselbund.
                </p>
              </div>

              <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] overflow-hidden">
                <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  Konfigurierte Adressbücher
                </div>
                <div className="divide-y divide-slate-200 dark:divide-slate-800">
                  {contactSources.map((src) => {
                    const count = contactsCountBySource[src.id] ?? 0;
                    const busy = syncingContactSourceId === src.id;
                    return (
                      <div key={src.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
                        <div className="min-w-0">
                          <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                            {src.name}
                          </div>
                          <div className="text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                            {src.provider === 'carddav' ? 'CardDAV' : 'Lokal'} · {count} Kontakte
                            {src.remoteUrl ? ` · ${src.remoteUrl}` : ''}
                          </div>
                        </div>
                        {src.provider === 'carddav' && (
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              disabled={busy}
                              onClick={async () => {
                                setSyncingContactSourceId(src.id);
                                try {
                                  const msg = await onSyncContactSource(src.id);
                                  showStatus(msg);
                                } catch (err) {
                                  showStatus(err instanceof Error ? err.message : 'CardDAV-Fehler.');
                                } finally {
                                  setSyncingContactSourceId(null);
                                }
                              }}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 dark:border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-50"
                            >
                              <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />
                              Abgleichen
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                onRemoveContactSource(src.id);
                                showStatus(`Adressbuch „${src.name}“ entfernt.`);
                              }}
                              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-700 px-2.5 py-1.5 text-xs font-medium text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                              Entfernen
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const safeUrl = sanitizeSafeUrl(cdavUrl);
                  if (!safeUrl || safeUrl.startsWith('mailto:')) {
                    showStatus('Bitte eine gültige https://- oder http://-CardDAV-URL angeben.');
                    return;
                  }
                  const src: ContactSource = {
                    id: `csrc_${Math.random().toString(36).slice(2, 10)}`,
                    name: cdavName.trim() || 'Nextcloud Kontakte',
                    provider: 'carddav',
                    remoteUrl: safeUrl,
                    username: cdavUser.trim(),
                    readOnly: false,
                    syncStatus: 'synced',
                  };
                  onAddContactSource(src, cdavPass);
                  setCdavName('');
                  setCdavUrl('');
                  setCdavUser('');
                  setCdavPass('');
                  showStatus(`CardDAV-Adressbuch „${src.name}“ hinzugefügt.`);
                }}
                className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] p-5 space-y-4"
              >
                <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  CardDAV-Adressbuch hinzufügen
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <input
                    type="text"
                    value={cdavName}
                    onChange={(e) => setCdavName(e.target.value)}
                    placeholder="Bezeichnung (z. B. Nextcloud Kontakte)"
                    className={inputClass}
                  />
                  <input
                    type="url"
                    value={cdavUrl}
                    onChange={(e) => setCdavUrl(e.target.value)}
                    placeholder="https://cloud.beispiel.de/remote.php/dav/addressbooks/users/name/contacts/"
                    className={inputClass}
                  />
                  <input
                    type="text"
                    value={cdavUser}
                    onChange={(e) => setCdavUser(e.target.value)}
                    placeholder="Benutzername"
                    className={inputClass}
                  />
                  <input
                    type="password"
                    value={cdavPass}
                    onChange={(e) => setCdavPass(e.target.value)}
                    placeholder="App-Passwort"
                    className={inputClass}
                  />
                </div>
                <button
                  type="submit"
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E8E5A] px-4 py-2 text-xs font-medium text-white hover:bg-[#18754A]"
                >
                  <Plus className="w-3.5 h-3.5" />
                  CardDAV-Quelle verbinden
                </button>
              </form>
            </div>
          )}

          {/* TAB: NOTIZEN & NEXTCLOUD NOTES */}
          {activeTab === 'notes_sync' && settings.modules.notes && (
            <div className="space-y-6">
              <div>
                <h3 className="text-lg font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                  Notizen &amp; Nextcloud Notes
                </h3>
                <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
                  Synchronisiere Markdown-Notizen über die Nextcloud Notes REST API v1. Passwörter bleiben im Browser auf die aktive Sitzung begrenzt und liegen im nativen Linux-Client im System-Schlüsselbund.
                </p>
              </div>

              <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] overflow-hidden">
                <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                  Konfigurierte Notizquellen
                </div>
                <div className="divide-y divide-slate-200 dark:divide-slate-800">
                  {noteSources.map((src) => {
                    const count = notesCountBySource[src.id] ?? 0;
                    const busy = syncingNoteSourceId === src.id;
                    return (
                      <div key={src.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
                        <div className="min-w-0">
                          <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                            {src.name}
                          </div>
                          <div className="text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                            {src.provider === 'nextcloud_notes' ? 'Nextcloud Notes' : 'Lokal'} · {count} Notizen
                            {src.serverUrl ? ` · ${src.serverUrl}` : ''}
                          </div>
                        </div>
                        {src.provider === 'nextcloud_notes' && (
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              disabled={busy}
                              onClick={async () => {
                                setSyncingNoteSourceId(src.id);
                                try {
                                  const msg = await onSyncNoteSource(src.id);
                                  showStatus(msg);
                                } catch (err) {
                                  showStatus(err instanceof Error ? err.message : 'Nextcloud-Notes-Fehler.');
                                } finally {
                                  setSyncingNoteSourceId(null);
                                }
                              }}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 dark:border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-50"
                            >
                              <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />
                              Abgleichen
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                onRemoveNoteSource(src.id);
                                showStatus(`Notizquelle „${src.name}“ entfernt.`);
                              }}
                              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-700 px-2.5 py-1.5 text-xs font-medium text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                              Entfernen
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const safeUrl = sanitizeSafeUrl(ncNotesUrl);
                  if (!safeUrl || safeUrl.startsWith('mailto:')) {
                    showStatus('Bitte eine gültige https://- oder http://-Nextcloud-URL angeben.');
                    return;
                  }
                  const src: NoteSource = {
                    id: `nsrc_${Math.random().toString(36).slice(2, 10)}`,
                    name: ncNotesName.trim() || 'Nextcloud Notizen',
                    provider: 'nextcloud_notes',
                    serverUrl: safeUrl,
                    username: ncNotesUser.trim(),
                    syncStatus: 'synced',
                  };
                  onAddNoteSource(src, ncNotesPass);
                  setNcNotesName('');
                  setNcNotesUrl('');
                  setNcNotesUser('');
                  setNcNotesPass('');
                  showStatus(`Nextcloud-Notes-Konto „${src.name}“ hinzugefügt.`);
                }}
                className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] p-5 space-y-4"
              >
                <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Nextcloud-Notes-Konto hinzufügen
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <input
                    type="text"
                    value={ncNotesName}
                    onChange={(e) => setNcNotesName(e.target.value)}
                    placeholder="Bezeichnung (z. B. Nextcloud Notizen)"
                    className={inputClass}
                  />
                  <input
                    type="url"
                    value={ncNotesUrl}
                    onChange={(e) => setNcNotesUrl(e.target.value)}
                    placeholder="https://cloud.beispiel.de"
                    className={inputClass}
                  />
                  <input
                    type="text"
                    value={ncNotesUser}
                    onChange={(e) => setNcNotesUser(e.target.value)}
                    placeholder="Benutzername"
                    className={inputClass}
                  />
                  <input
                    type="password"
                    value={ncNotesPass}
                    onChange={(e) => setNcNotesPass(e.target.value)}
                    placeholder="App-Passwort"
                    className={inputClass}
                  />
                </div>
                <button
                  type="submit"
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E8E5A] px-4 py-2 text-xs font-medium text-white hover:bg-[#18754A]"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Nextcloud-Notes verbinden
                </button>
              </form>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
