import React, { useRef, useState } from 'react';
import {
  Cloud,
  CloudOff,
  Download,
  HardDrive,
  Lock,
  Plus,
  RefreshCw,
  RotateCcw,
  Trash2,
  Upload,
} from 'lucide-react';
import { CALENDAR_COLOR_PALETTE } from '../data/seedData';
import {
  AppSettings,
  CalendarEvent,
  CalendarProviderType,
  CalendarSource,
  ThemeMode,
} from '../types/clockenstein';
import {
  exportEventsToIcs,
  parseIcsToEvents,
  triggerFileDownload,
} from '../utils/icsUtils';

interface SourcesWorkspaceProps {
  sources: CalendarSource[];
  events: CalendarEvent[];
  settings: AppSettings;
  onAddSource: (source: CalendarSource) => void;
  onDeleteSource: (sourceId: string) => void;
  onToggleOfflineMode: (sourceId: string) => void;
  onSyncSource: (sourceId: string) => void;
  onImportEvents: (events: CalendarEvent[]) => void;
  onUpdateSettings: (partial: Partial<AppSettings>) => void;
  onResetDemoData: () => void;
}

const PROVIDER_LABELS: Record<CalendarProviderType, string> = {
  local: 'Lokal (Offline)',
  caldav: 'CalDAV / Nextcloud',
  google: 'Google Kalender',
  webcal: 'WebCal-Abo (.ics)',
};

export const SourcesWorkspace: React.FC<SourcesWorkspaceProps> = ({
  sources,
  events,
  settings,
  onAddSource,
  onDeleteSource,
  onToggleOfflineMode,
  onSyncSource,
  onImportEvents,
  onUpdateSettings,
  onResetDemoData,
}) => {
  const [name, setName] = useState('');
  const [provider, setProvider] = useState<CalendarProviderType>('local');
  const [color, setColor] = useState(CALENDAR_COLOR_PALETTE[0].hex);
  const [remoteUrl, setRemoteUrl] = useState('');
  const [accountEmail, setAccountEmail] = useState('');
  const [importTargetCal, setImportTargetCal] = useState(
    sources.find((s) => !s.readOnly)?.id || sources[0]?.id || ''
  );
  const [exportSourceId, setExportSourceId] = useState<string>('all');
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const showStatus = (msg: string) => {
    setStatusMessage(msg);
    window.setTimeout(() => setStatusMessage(null), 5000);
  };

  const handleAddSource = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    const isWebcal = provider === 'webcal';
    const isLocal = provider === 'local';
    onAddSource({
      id: `cal_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      name: name.trim(),
      provider,
      color,
      visible: true,
      readOnly: isWebcal,
      syncStatus: isLocal ? 'local' : 'synced',
      lastSyncedAt: isLocal ? undefined : new Date().toISOString(),
      remoteUrl: remoteUrl.trim() || undefined,
      accountEmail: accountEmail.trim() || undefined,
    });
    setName('');
    setRemoteUrl('');
    setAccountEmail('');
    showStatus(`Kalenderquelle „${name.trim()}“ wurde angelegt.`);
  };

  const handleExportIcs = () => {
    const filtered =
      exportSourceId === 'all'
        ? events
        : events.filter((ev) => ev.calendarId === exportSourceId);
    const calName =
      exportSourceId === 'all'
        ? 'Clockenstein Alle Kalender'
        : sources.find((s) => s.id === exportSourceId)?.name || 'Clockenstein';
    const ics = exportEventsToIcs(filtered, calName, sources);
    const safeFile = calName.toLowerCase().replace(/[^a-z0-9]+/gi, '-') + '.ics';
    triggerFileDownload(safeFile, ics);
    showStatus(`${filtered.length} Termine als ${safeFile} exportiert.`);
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const text = typeof reader.result === 'string' ? reader.result : '';
      const targetId =
        importTargetCal || sources.find((s) => !s.readOnly)?.id || sources[0]?.id;
      const parsed = parseIcsToEvents(text, targetId);
      if (parsed.length === 0) {
        showStatus('Keine gültigen VEVENT-Einträge in der gewählten .ics-Datei gefunden.');
      } else {
        onImportEvents(parsed);
        showStatus(`${parsed.length} Termine aus „${file.name}“ importiert.`);
      }
      if (fileInputRef.current) fileInputRef.current.value = '';
    };
    reader.readAsText(file);
  };

  const renderStatusText = (src: CalendarSource) => {
    if (src.syncStatus === 'local') {
      return <span className="text-slate-600 dark:text-slate-400">Lokal gespeichert</span>;
    }
    if (src.syncStatus === 'syncing') {
      return <span className="text-emerald-700 dark:text-emerald-400">Synchronisiere…</span>;
    }
    if (src.syncStatus === 'offline_readonly') {
      return (
        <span className="text-amber-700 dark:text-amber-400 font-medium">
          Offline · Nur-Lesen-Cache aktiv
        </span>
      );
    }
    if (src.syncStatus === 'error') {
      return (
        <span className="text-rose-700 dark:text-rose-400 font-medium">
          Verbindungsfehler · Cache schreibgeschützt
        </span>
      );
    }
    const timeStr = src.lastSyncedAt
      ? new Date(src.lastSyncedAt).toLocaleTimeString('de-DE', {
          hour: '2-digit',
          minute: '2-digit',
        })
      : '';
    return (
      <span className="text-emerald-700 dark:text-emerald-400">
        Verbunden{timeStr ? ` · Zuletzt ${timeStr} Uhr` : ''}
      </span>
    );
  };

  return (
    <div className="h-full overflow-y-auto bg-white dark:bg-[#0F151D] p-6">
      <div className="max-w-5xl mx-auto space-y-8">
        {/* Header */}
        <div className="pb-4 border-b border-slate-200 dark:border-slate-800">
          <h2 className="text-xl font-semibold text-slate-900 dark:text-slate-100">
            Kalenderquellen, Synchronisation & ICS
          </h2>
          <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
            Verwalten Sie lokale Kalender, CalDAV-, Google- und WebCal-Quellen inklusive Clockensteins Offline-Nur-Lesen-Schutz sowie RFC-5545-Import/Export.
          </p>
        </div>

        {statusMessage && (
          <div className="p-3.5 rounded-lg border border-emerald-300 dark:border-emerald-800 bg-emerald-50 dark:bg-emerald-950/40 text-sm text-emerald-900 dark:text-emerald-200">
            {statusMessage}
          </div>
        )}

        {/* Active Sources Table */}
        <section className="space-y-4">
          <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
            Verbundene & lokale Kalender ({sources.length})
          </h3>

          <div className="divide-y divide-slate-200 dark:divide-slate-800 border-t border-b border-slate-200 dark:border-slate-800">
            {sources.map((src) => {
              const count = events.filter((e) => e.calendarId === src.id).length;
              const isRemote = src.provider !== 'local';
              const isOffline =
                src.syncStatus === 'offline_readonly' || src.syncStatus === 'error';

              return (
                <div
                  key={src.id}
                  className="py-4 flex flex-col md:flex-row md:items-center justify-between gap-4"
                >
                  <div className="flex items-start gap-3 min-w-0">
                    <span
                      className="w-3.5 h-3.5 rounded-sm mt-1 shrink-0"
                      style={{ backgroundColor: src.color }}
                    />
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold text-slate-900 dark:text-slate-100 truncate">
                          {src.name}
                        </span>
                        {src.readOnly && (
                          <Lock className="w-3.5 h-3.5 text-slate-400 shrink-0" aria-label="Schreibgeschützt" />
                        )}
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-slate-500 dark:text-slate-400">
                        <span className="inline-flex items-center gap-1">
                          {isRemote ? (
                            isOffline ? (
                              <CloudOff className="w-3 h-3 text-amber-600" />
                            ) : (
                              <Cloud className="w-3 h-3" />
                            )
                          ) : (
                            <HardDrive className="w-3 h-3" />
                          )}
                          {PROVIDER_LABELS[src.provider]}
                        </span>
                        <span aria-hidden="true">·</span>
                        <span className="font-mono tabular-nums">{count} Termine</span>
                        <span aria-hidden="true">·</span>
                        {renderStatusText(src)}
                      </div>
                      {(src.remoteUrl || src.accountEmail) && (
                        <div className="text-[11px] font-mono text-slate-400 dark:text-slate-500 mt-0.5 truncate max-w-xl">
                          {src.remoteUrl || src.accountEmail}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    {isRemote && (
                      <>
                        <button
                          type="button"
                          onClick={() => onSyncSource(src.id)}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:border-emerald-600 transition-colors cursor-pointer whitespace-nowrap"
                        >
                          <RefreshCw
                            className={`w-3.5 h-3.5 ${
                              src.syncStatus === 'syncing' ? 'animate-spin' : ''
                            }`}
                          />
                          <span>Synchronisieren</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => onToggleOfflineMode(src.id)}
                          className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:border-amber-600 transition-colors cursor-pointer whitespace-nowrap"
                        >
                          {isOffline ? 'Wieder verbinden' : 'Offline-Cache testen'}
                        </button>
                      </>
                    )}
                    {sources.length > 1 && (
                      <button
                        type="button"
                        aria-label={`Kalender ${src.name} entfernen`}
                        onClick={() => onDeleteSource(src.id)}
                        className="p-1.5 rounded-md text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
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

        {/* Add New Source + ICS Import/Export Grid */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Add Calendar Source */}
          <form
            onSubmit={handleAddSource}
            className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-[#111821] space-y-4"
          >
            <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Neue Kalenderquelle hinzufügen
            </h3>

            <div className="space-y-3">
              <div>
                <label htmlFor="src-name" className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
                  Kalendername
                </label>
                <input
                  id="src-name"
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="z. B. Verein, Nextcloud Privat oder Studium"
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="src-provider" className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
                    Typ / Protokoll
                  </label>
                  <select
                    id="src-provider"
                    value={provider}
                    onChange={(e) => setProvider(e.target.value as CalendarProviderType)}
                    className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                  >
                    <option value="local">Lokal (Offline)</option>
                    <option value="caldav">CalDAV / Nextcloud</option>
                    <option value="google">Google Kalender</option>
                    <option value="webcal">WebCal-Abo (Nur-Lesen)</option>
                  </select>
                </div>

                <div>
                  <span className="block text-xs text-slate-500 dark:text-slate-400 mb-1.5">
                    Farbe
                  </span>
                  <div className="flex items-center gap-1.5 pt-0.5">
                    {CALENDAR_COLOR_PALETTE.map((c) => (
                      <button
                        key={c.hex}
                        type="button"
                        aria-label={c.name}
                        onClick={() => setColor(c.hex)}
                        className={`w-6 h-6 rounded-md transition-transform cursor-pointer ${
                          color === c.hex ? 'ring-2 ring-offset-2 ring-slate-900 dark:ring-white dark:ring-offset-slate-900 scale-105' : ''
                        }`}
                        style={{ backgroundColor: c.hex }}
                      />
                    ))}
                  </div>
                </div>
              </div>

              {(provider === 'caldav' || provider === 'webcal') && (
                <div>
                  <label htmlFor="src-url" className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
                    Server- / Feed-URL
                  </label>
                  <input
                    id="src-url"
                    type="text"
                    value={remoteUrl}
                    onChange={(e) => setRemoteUrl(e.target.value)}
                    placeholder={
                      provider === 'caldav'
                        ? 'https://cloud.meinedomain.de/remote.php/dav/calendars/...'
                        : 'webcal://example.de/kalender.ics'
                    }
                    className="w-full px-3 py-2 text-xs font-mono rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                  />
                </div>
              )}

              {provider === 'google' && (
                <div>
                  <label htmlFor="src-email" className="block text-xs text-slate-500 dark:text-slate-400 mb-1">
                    Konto-Bezeichnung
                  </label>
                  <input
                    id="src-email"
                    type="email"
                    value={accountEmail}
                    onChange={(e) => setAccountEmail(e.target.value)}
                    placeholder="name@gmail.com"
                    className="w-full px-3 py-2 text-sm rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                  />
                </div>
              )}
            </div>

            <button
              type="submit"
              disabled={!name.trim()}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-sm font-medium bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white transition-colors disabled:opacity-40 cursor-pointer whitespace-nowrap"
            >
              <Plus className="w-4 h-4" />
              <span>Kalenderquelle anlegen</span>
            </button>
          </form>

          {/* ICS Import & Export + Workspace Settings */}
          <div className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-[#111821] space-y-6">
            {/* ICS Section */}
            <div className="space-y-3">
              <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                iCalendar (.ics) Import & Export
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Standardkonformer RFC-5545-Austausch mit dem nativen Clockenstein, Thunderbird, Nextcloud oder Apple Kalender.
              </p>

              {/* Export */}
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <select
                  aria-label="Kalender für Export wählen"
                  value={exportSourceId}
                  onChange={(e) => setExportSourceId(e.target.value)}
                  className="flex-1 min-w-[160px] px-2.5 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
                >
                  <option value="all">Alle Kalender ({events.length} Termine)</option>
                  {sources.map((src) => (
                    <option key={src.id} value={src.id}>
                      {src.name}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={handleExportIcs}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 hover:border-emerald-600 text-xs font-medium text-slate-800 dark:text-slate-200 transition-colors cursor-pointer whitespace-nowrap"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>Als .ics exportieren</span>
                </button>
              </div>

              {/* Import */}
              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Zielkalender für Import"
                  value={importTargetCal}
                  onChange={(e) => setImportTargetCal(e.target.value)}
                  className="flex-1 min-w-[160px] px-2.5 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200"
                >
                  {sources
                    .filter((s) => !s.readOnly)
                    .map((src) => (
                      <option key={src.id} value={src.id}>
                        Ziel: {src.name}
                      </option>
                    ))}
                </select>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".ics,text/calendar"
                  onChange={handleFileChange}
                  className="hidden"
                />
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 hover:border-emerald-600 text-xs font-medium text-slate-800 dark:text-slate-200 transition-colors cursor-pointer whitespace-nowrap"
                >
                  <Upload className="w-3.5 h-3.5" />
                  <span>.ics-Datei importieren</span>
                </button>
              </div>
            </div>

            {/* Settings */}
            <div className="pt-5 border-t border-slate-200 dark:border-slate-800 space-y-3">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                Anzeige & Benachrichtigungs-Agent
              </h3>

              <div className="space-y-2.5 text-sm text-slate-700 dark:text-slate-300">
                <div className="flex items-center justify-between gap-3">
                  <span>Farbschema (GTK3-Vorrang)</span>
                  <select
                    aria-label="Bevorzugtes Farbschema"
                    value={settings.theme}
                    onChange={(e) =>
                      onUpdateSettings({ theme: e.target.value as ThemeMode })
                    }
                    className="px-2 py-1 text-xs rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                  >
                    <option value="system">System / GTK3 bevorzugt</option>
                    <option value="light">Hell (Light Mode)</option>
                    <option value="dark">Dunkel (Dark Mode)</option>
                  </select>
                </div>

                <label className="flex items-center justify-between gap-3 cursor-pointer">
                  <span>Kalenderwochen (ISO KW) anzeigen</span>
                  <input
                    type="checkbox"
                    checked={settings.showWeekNumbers}
                    onChange={(e) => onUpdateSettings({ showWeekNumbers: e.target.checked })}
                    className="rounded border-slate-300 text-emerald-700 focus:ring-emerald-600"
                  />
                </label>

                <label className="flex items-center justify-between gap-3 cursor-pointer">
                  <span>Akustische Signale für Erinnerungen & Wecker</span>
                  <input
                    type="checkbox"
                    checked={settings.soundEnabled}
                    onChange={(e) => onUpdateSettings({ soundEnabled: e.target.checked })}
                    className="rounded border-slate-300 text-emerald-700 focus:ring-emerald-600"
                  />
                </label>

                <div className="flex items-center justify-between gap-3">
                  <span>Arbeitszeiten (Freie-Zeit-Finder)</span>
                  <div className="flex items-center gap-1.5 font-mono tabular-nums text-xs">
                    <select
                      aria-label="Arbeitsbeginn"
                      value={settings.workdayStartHour}
                      onChange={(e) =>
                        onUpdateSettings({ workdayStartHour: Number(e.target.value) })
                      }
                      className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                    >
                      {[6, 7, 8, 9, 10].map((h) => (
                        <option key={h} value={h}>
                          {String(h).padStart(2, '0')}:00
                        </option>
                      ))}
                    </select>
                    <span>–</span>
                    <select
                      aria-label="Arbeitsende"
                      value={settings.workdayEndHour}
                      onChange={(e) =>
                        onUpdateSettings({ workdayEndHour: Number(e.target.value) })
                      }
                      className="px-2 py-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900"
                    >
                      {[16, 17, 18, 19, 20, 21].map((h) => (
                        <option key={h} value={h}>
                          {String(h).padStart(2, '0')}:00
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              </div>

              <div className="pt-3 flex justify-end">
                <button
                  type="button"
                  onClick={onResetDemoData}
                  className="inline-flex items-center gap-1.5 text-xs text-slate-500 hover:text-rose-600 dark:text-slate-400 dark:hover:text-rose-400 transition-colors cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>Beispieldaten zurücksetzen</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
