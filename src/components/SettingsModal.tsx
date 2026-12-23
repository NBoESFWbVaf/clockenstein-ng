import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlarmClock,
  Calendar as CalendarIcon,
  CheckSquare,
  CloudOff,
  Download,
  Globe,
  Lock,
  Monitor,
  Moon,
  Palette,
  Plus,
  RefreshCw,
  RotateCcw,
  Shuffle,
  SlidersHorizontal,
  Sun,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { CALENDAR_COLOR_PALETTE } from '../data/seedData';
import {
  AppSettings,
  CalendarEvent,
  CalendarProviderType,
  CalendarSource,
  ModuleSettings,
  TaskItem,
  ThemeMode,
} from '../types/clockenstein';
import {
  exportEventsToIcs,
  parseIcsComponents,
  triggerFileDownload,
} from '../utils/icsUtils';

type SettingsTab = 'modules' | 'appearance' | 'calendars';

interface SettingsModalProps {
  settings: AppSettings;
  systemPrefersDark: boolean;
  sources: CalendarSource[];
  events: CalendarEvent[];
  tasks: TaskItem[];
  isSyncingAll: boolean;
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
  onClose: () => void;
}

const PROVIDER_LABELS: Record<CalendarProviderType, string> = {
  local: 'Lokal (Offline)',
  caldav: 'CalDAV / Nextcloud',
  google: 'Google Kalender',
  webcal: 'WebCal-Abo (.ics)',
};

export const SettingsModal: React.FC<SettingsModalProps> = ({
  settings,
  systemPrefersDark,
  sources,
  events,
  tasks,
  isSyncingAll,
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
  onClose,
}) => {
  const [activeTab, setActiveTab] = useState<SettingsTab>('modules');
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
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [closing, setClosing] = useState(false);
  const closingRef = useRef(false);
  const closeTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (closeTimerRef.current !== null) {
        window.clearTimeout(closeTimerRef.current);
      }
    };
  }, []);

  const animateClose = useCallback(() => {
    if (closingRef.current) return;
    closingRef.current = true;
    setClosing(true);
    const reduced =
      typeof window !== 'undefined' &&
      window.matchMedia &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    closeTimerRef.current = window.setTimeout(() => {
      onClose();
    }, reduced ? 0 : 500);
  }, [onClose]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented) {
        animateClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [animateClose]);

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

  const tabs: { id: SettingsTab; label: string; icon: React.ReactNode }[] = [
    {
      id: 'modules',
      label: 'Module',
      icon: <SlidersHorizontal className="w-4 h-4 shrink-0" />,
    },
    {
      id: 'appearance',
      label: 'Theme & Darstellung',
      icon: <Palette className="w-4 h-4 shrink-0" />,
    },
    {
      id: 'calendars',
      label: 'Kalenderauswahl',
      icon: <CalendarIcon className="w-4 h-4 shrink-0" />,
    },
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

  return (
    <div
      className={`fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 backdrop-blur-[2px] p-4 ${
        closing ? 'cn-modal-backdrop-out' : 'cn-modal-backdrop-in'
      }`}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) animateClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-modal-title"
        className={`w-full max-w-3xl max-h-[88vh] flex flex-col rounded-xl bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 shadow-2xl overflow-hidden ${
          closing ? 'cn-modal-slide-out' : 'cn-modal-slide-in'
        }`}
      >
        {/* Header */}
        <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-4 shrink-0">
          <div>
            <h2
              id="settings-modal-title"
              className="text-base font-semibold text-slate-900 dark:text-slate-100"
            >
              Einstellungen
            </h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Module, Theme (GTK3-Vorrang) und Kalenderauswahl verwalten
            </p>
          </div>
          <button
            type="button"
            aria-label="Einstellungen schließen"
            onClick={animateClose}
            className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body: Left tab rail + Right content */}
        <div className="flex-1 flex flex-col sm:flex-row min-h-0 overflow-hidden">
          <nav
            aria-label="Einstellungsbereiche"
            className="sm:w-52 shrink-0 border-b sm:border-b-0 sm:border-r border-slate-200 dark:border-slate-800 p-3 flex sm:flex-col gap-1 bg-slate-50/60 dark:bg-[#0D131B] overflow-x-auto"
          >
            {tabs.map((tab) => {
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium whitespace-nowrap transition-colors cursor-pointer text-left ${
                    active
                      ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-900 dark:text-emerald-200'
                      : 'text-slate-700 dark:text-slate-300 hover:bg-slate-200/60 dark:hover:bg-slate-800/70'
                  }`}
                >
                  <span
                    className={
                      active
                        ? 'text-emerald-700 dark:text-emerald-400'
                        : 'text-slate-500 dark:text-slate-400'
                    }
                  >
                    {tab.icon}
                  </span>
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </nav>

          <div className="flex-1 overflow-y-auto p-5 space-y-5">
            {statusMessage && (
              <div className="px-3 py-2 rounded-lg bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 text-xs text-emerald-900 dark:text-emerald-200">
                {statusMessage}
              </div>
            )}

            {/* TAB 1: MODULE */}
            {activeTab === 'modules' && (
              <div className="space-y-4">
                <div>
                  <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                    Zuschaltbare Module
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                    Alle Module sind standardmäßig aktiv. Deaktivierte Module werden aus der Seitenleiste ausgeblendet; bestehende Einträge bleiben erhalten.
                  </p>
                </div>

                <div className="divide-y divide-slate-200 dark:divide-slate-800 rounded-lg border border-slate-200 dark:border-slate-800 overflow-hidden">
                  {moduleRows.map((mod) => {
                    const enabled = settings.modules[mod.key];
                    return (
                      <label
                        key={mod.key}
                        className="flex items-center justify-between gap-4 p-4 bg-white dark:bg-[#0F151D] hover:bg-slate-50/70 dark:hover:bg-slate-800/30 transition-colors cursor-pointer"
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

                        <button
                          type="button"
                          role="switch"
                          aria-checked={enabled}
                          onClick={() => toggleModule(mod.key)}
                          className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors cursor-pointer ${
                            enabled
                              ? 'bg-emerald-700 dark:bg-emerald-600'
                              : 'bg-slate-300 dark:bg-slate-700'
                          }`}
                        >
                          <span
                            className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                              enabled ? 'translate-x-6' : 'translate-x-1'
                            }`}
                          />
                        </button>
                      </label>
                    );
                  })}
                </div>
              </div>
            )}

            {/* TAB 2: THEME & DARSTELLUNG */}
            {activeTab === 'appearance' && (
              <div className="space-y-5">
                <section className="space-y-3">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                      Farbschema / Theme
                    </h3>
                    <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                      Im Systemmodus wird das bevorzugte GTK3-Desktop-Theme automatisch übernommen.
                    </p>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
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
                          className={`p-3 rounded-lg border text-left transition-colors cursor-pointer ${
                            selected
                              ? 'border-emerald-600 bg-emerald-50/60 dark:bg-emerald-950/40 text-emerald-950 dark:text-emerald-100'
                              : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0F151D] text-slate-800 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800/40'
                          }`}
                        >
                          <div className="flex items-center gap-2 font-medium text-sm">
                            {opt.icon}
                            <span>{opt.label}</span>
                          </div>
                          <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
                            {opt.sub}
                          </div>
                        </button>
                      );
                    })}
                  </div>

                  <label className="flex items-center gap-2.5 pt-1 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={settings.preferGtk3Theme}
                      onChange={(e) => onUpdateSettings({ preferGtk3Theme: e.target.checked })}
                      className="rounded border-slate-300 dark:border-slate-600 text-emerald-700 focus:ring-emerald-600"
                    />
                    <span className="text-sm text-slate-800 dark:text-slate-200">
                      GTK3-Systemtheme vor Desktop-Portalen priorisieren
                    </span>
                  </label>
                </section>

                <section className="pt-4 border-t border-slate-200 dark:border-slate-800 space-y-3.5">
                  <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                    Linke Seitenleiste
                  </h3>

                  <div className="space-y-1.5">
                    <div className="text-xs font-medium text-slate-600 dark:text-slate-300">
                      Anzahl der Mini-Kalender
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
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
                            className={`p-2.5 rounded-lg border text-left transition-colors cursor-pointer ${
                              active
                                ? 'border-emerald-600 bg-emerald-50/60 dark:bg-emerald-950/40 text-emerald-950 dark:text-emerald-100'
                                : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0F151D] text-slate-800 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800/40'
                            }`}
                          >
                            <div className="text-xs font-semibold">{opt.title}</div>
                            <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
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
                            className="text-[11px] text-emerald-700 dark:text-emerald-400 hover:underline cursor-pointer"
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
                    <div className="flex justify-between text-[10px] font-mono text-slate-400 dark:text-slate-500">
                      <span>220 px</span>
                      <span>264 px</span>
                      <span>420 px</span>
                    </div>
                  </div>
                </section>

                <section className="pt-4 border-t border-slate-200 dark:border-slate-800 space-y-3">
                  <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                    Kalender & Arbeitszeiten
                  </h3>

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
                      className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-mono text-slate-800 dark:text-slate-200"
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
                      className="px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-mono text-slate-800 dark:text-slate-200"
                    >
                      {Array.from({ length: 9 }, (_, i) => i + 14).map((h) => (
                        <option key={h} value={h}>
                          {String(h).padStart(2, '0')}:00 Uhr
                        </option>
                      ))}
                    </select>
                  </div>

                  <label className="flex items-center gap-2.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={settings.collapseOffHours}
                      onChange={(e) => onUpdateSettings({ collapseOffHours: e.target.checked })}
                      className="rounded border-slate-300 dark:border-slate-600 text-emerald-700 focus:ring-emerald-600"
                    />
                    <span className="text-sm text-slate-800 dark:text-slate-200">
                      Zeiten außerhalb der Kernzeiten in Tages- und Wochenansicht einklappen
                    </span>
                  </label>

                  <label className="flex items-center gap-2.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={settings.showWeekNumbers}
                      onChange={(e) => onUpdateSettings({ showWeekNumbers: e.target.checked })}
                      className="rounded border-slate-300 dark:border-slate-600 text-emerald-700 focus:ring-emerald-600"
                    />
                    <span className="text-sm text-slate-800 dark:text-slate-200">
                      Kalenderwochen (KW) in Monats-, Jahres- und 3-Monats-Ansicht anzeigen
                    </span>
                  </label>

                  <label className="flex items-center gap-2.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={settings.soundEnabled}
                      onChange={(e) => onUpdateSettings({ soundEnabled: e.target.checked })}
                      className="rounded border-slate-300 dark:border-slate-600 text-emerald-700 focus:ring-emerald-600"
                    />
                    <span className="text-sm text-slate-800 dark:text-slate-200">
                      Hinweistöne für Erinnerungen, Wecker und Timer aktivieren
                    </span>
                  </label>
                </section>

                <section className="pt-4 border-t border-slate-200 dark:border-slate-800 space-y-3">
                  <div>
                    <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                      Terminbeschreibungen anzeigen
                    </h3>
                    <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                      Legen Sie für jede Ansicht einzeln fest, ob gespeicherte Notizen und Beschreibungen direkt im Termin eingeblendet werden.
                    </p>
                  </div>

                  <div className="divide-y divide-slate-200 dark:divide-slate-800 rounded-lg border border-slate-200 dark:border-slate-800 overflow-hidden">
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
                        <label
                          key={item.key}
                          className="flex items-center justify-between gap-4 px-3.5 py-3 bg-white dark:bg-[#0F151D] hover:bg-slate-50/70 dark:hover:bg-slate-800/30 transition-colors cursor-pointer"
                        >
                          <div className="min-w-0">
                            <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                              {item.title}
                            </div>
                            <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                              {item.sub}
                            </div>
                          </div>
                          <button
                            type="button"
                            role="switch"
                            aria-checked={active}
                            aria-label={`Beschreibung in ${item.title} anzeigen`}
                            onClick={() => onUpdateSettings({ [item.key]: !active })}
                            className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors cursor-pointer ${
                              active
                                ? 'bg-emerald-700 dark:bg-emerald-600'
                                : 'bg-slate-300 dark:bg-slate-700'
                            }`}
                          >
                            <span
                              className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                                active ? 'translate-x-6' : 'translate-x-1'
                              }`}
                            />
                          </button>
                        </label>
                      );
                    })}
                  </div>
                </section>
              </div>
            )}

            {/* TAB 3: KALENDERAUSWAHL & QUELLEN */}
            {activeTab === 'calendars' && (
              <div className="space-y-5">
                <section className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                        Aktive Kalender auswählen
                      </h3>
                      <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                        Blenden Sie Kalender ein oder aus und steuern Sie den Offline-Nur-Lesen-Cache.
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={onSyncAll}
                      disabled={isSyncingAll}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer disabled:opacity-50"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${isSyncingAll ? 'animate-spin' : ''}`} />
                      <span>Synchronisieren</span>
                    </button>
                  </div>

                  <div className="divide-y divide-slate-200 dark:divide-slate-800 rounded-lg border border-slate-200 dark:border-slate-800 overflow-hidden">
                    {sources.map((src) => {
                      const count = events.filter((e) => e.calendarId === src.id).length;
                      const isOffline =
                        src.syncStatus === 'offline_readonly' || src.syncStatus === 'error';
                      return (
                        <div
                          key={src.id}
                          className="p-3 bg-white dark:bg-[#0F151D] flex flex-wrap items-center justify-between gap-3"
                        >
                          <button
                            type="button"
                            onClick={() => onToggleSourceVisibility(src.id)}
                            className="flex items-center gap-2.5 min-w-0 flex-1 text-left cursor-pointer"
                          >
                            <span
                              className="w-4 h-4 rounded shrink-0 flex items-center justify-center border transition-colors"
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
                                  <path
                                    d="M2.5 6.5L5 9L9.5 3.5"
                                    strokeLinecap="round"
                                    strokeLinejoin="round"
                                  />
                                </svg>
                              )}
                            </span>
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
                              <div className="text-[11px] text-slate-500 dark:text-slate-400">
                                {PROVIDER_LABELS[src.provider]} · {count}{' '}
                                {count === 1 ? 'Termin' : 'Termine'}
                                {isOffline ? ' · Offline (Nur-Lesen)' : ''}
                              </div>
                            </div>
                          </button>

                          <div className="flex items-center gap-1.5 shrink-0">
                            {src.provider !== 'local' && (
                              <button
                                type="button"
                                onClick={() => onToggleOfflineMode(src.id)}
                                className="px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 text-xs text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                              >
                                {isOffline ? 'Verbinden' : 'Offline-Cache'}
                              </button>
                            )}
                            {sources.length > 1 && (
                              <button
                                type="button"
                                aria-label={`${src.name} entfernen`}
                                onClick={() => onDeleteSource(src.id)}
                                className="p-1.5 rounded-md text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30 cursor-pointer"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </section>

                {/* System-Schnittstellen (Mint 27 Clockenstein & GOA) */}
                <section className="p-3.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-[#0D131B] space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                      System-Schnittstellen (Mint 27 Clockenstein &amp; GNOME Online Accounts)
                    </h4>
                    <span className="text-[11px] font-medium text-emerald-700 dark:text-emerald-400">
                      Nativ unter Linux GTK3
                    </span>
                  </div>
                  <p className="text-xs text-slate-600 dark:text-slate-400">
                    In der nativen Desktop-App erkennt <span className="font-medium">clockenstein-ng</span>{' '}
                    automatisch konfigurierte Nextcloud-Konten aus <em>GNOME Online Accounts</em> (Linux Mint 22.x / älter)
                    sowie die native <em>Clockenstein</em>-Schnittstelle unter Linux Mint 27 und synchronisiert bidirektional per CalDAV mit Linux-Schlüsselbund.
                  </p>
                </section>

                {/* Neuen Kalender anlegen (Nextcloud / CalDAV / WebCal / Lokal) */}
                <form
                  onSubmit={handleAddSource}
                  className="p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-[#0D131B] space-y-3"
                >
                  <h4 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                    Neue Kalenderquelle hinzufügen (Nextcloud / CalDAV / WebCal / Lokal)
                  </h4>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    <input
                      type="text"
                      value={newName}
                      onChange={(e) => setNewName(e.target.value)}
                      placeholder="Kalendername (z. B. Nextcloud Privat)"
                      className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100"
                    />
                    <select
                      aria-label="Anbieter"
                      value={newProvider}
                      onChange={(e) => setNewProvider(e.target.value as CalendarProviderType)}
                      className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100"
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
                      className="w-full px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100"
                    />
                  )}

                  {newProvider === 'caldav' && (
                    <div className="space-y-2">
                      <div className="grid grid-cols-1 sm:grid-cols-[1fr_1fr_auto] gap-2">
                        <input
                          type="text"
                          value={newUsername}
                          onChange={(e) => setNewUsername(e.target.value)}
                          placeholder="Nextcloud-Benutzername"
                          autoComplete="username"
                          className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100"
                        />
                        <input
                          type="password"
                          value={newPassword}
                          onChange={(e) => setNewPassword(e.target.value)}
                          placeholder="Nextcloud-App-Passwort"
                          autoComplete="current-password"
                          className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-sm text-slate-900 dark:text-slate-100"
                        />
                        <button
                          type="button"
                          onClick={handleDiscoverCaldav}
                          disabled={isDiscovering || !newUrl.trim()}
                          className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-40 cursor-pointer"
                        >
                          {isDiscovering ? 'Suche…' : 'Kalender laden'}
                        </button>
                      </div>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">
                        Passwörter werden in der Web-Vorschau niemals gespeichert und unter Linux sicher im System-Schlüsselbund (libsecret) abgelegt.
                      </p>

                      {discoveredCalendars.length > 0 && (
                        <div className="space-y-1.5 pt-1">
                          {discoveredCalendars.map((cal) => (
                            <div
                              key={cal.url}
                              className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-md bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700"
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
                                className="px-2.5 py-1 rounded-md bg-emerald-700 hover:bg-emerald-800 text-white text-[11px] font-medium cursor-pointer shrink-0"
                              >
                                + Einbinden
                              </button>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-2.5">
                    <div className="flex items-center gap-1.5">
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
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 disabled:opacity-40 text-white text-xs font-medium cursor-pointer"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      <span>Einzeln anlegen</span>
                    </button>
                  </div>
                </form>

                {/* ICS Import/Export + Demo Reset */}
                <section className="pt-3 border-t border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={handleExportIcs}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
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
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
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
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-200 dark:border-emerald-800/70 bg-emerald-50/70 dark:bg-emerald-950/30 text-xs font-medium text-emerald-800 dark:text-emerald-300 hover:bg-emerald-100 dark:hover:bg-emerald-900/40 cursor-pointer"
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
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-600 dark:text-slate-300 hover:text-rose-600 dark:hover:text-rose-400 cursor-pointer"
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                      <span>Beispieldaten zurücksetzen</span>
                    </button>
                  </div>
                </section>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
