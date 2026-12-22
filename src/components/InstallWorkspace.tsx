import React, { useMemo, useState } from 'react';
import {
  Check,
  Copy,
  Download,
  FileCode2,
  Monitor,
  Moon,
  Sun,
  Terminal,
} from 'lucide-react';
import { AppSettings, ThemeMode } from '../types/clockenstein';
import { triggerFileDownload } from '../utils/icsUtils';
import { getAllInstallerArtifacts } from '../utils/linuxInstallerUtils';

interface InstallWorkspaceProps {
  settings: AppSettings;
  systemPrefersDark: boolean;
  onUpdateSettings: (partial: Partial<AppSettings>) => void;
}

export const InstallWorkspace: React.FC<InstallWorkspaceProps> = ({
  settings,
  systemPrefersDark,
  onUpdateSettings,
}) => {
  const [appUrl, setAppUrl] = useState<string>(() =>
    typeof window !== 'undefined' ? window.location.origin : 'https://localhost:3000'
  );
  const [selectedId, setSelectedId] = useState<string>('gtk3_install_sh');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [downloadNote, setDownloadNote] = useState<string | null>(null);

  const artifacts = useMemo(
    () => getAllInstallerArtifacts(appUrl, settings.theme, settings.preferGtk3Theme),
    [appUrl, settings.theme, settings.preferGtk3Theme]
  );

  const activeArtifact =
    artifacts.find((a) => a.id === selectedId) || artifacts[0];

  const handleDownloadOne = (filename: string, content: string, mimeType: string) => {
    triggerFileDownload(filename, content, mimeType);
    setDownloadNote(`Datei „${filename}“ wurde heruntergeladen.`);
    window.setTimeout(() => setDownloadNote(null), 4000);
  };

  const handleDownloadAll = () => {
    artifacts.forEach((art, idx) => {
      window.setTimeout(() => {
        triggerFileDownload(art.filename, art.content, art.mimeType);
      }, idx * 180);
    });
    setDownloadNote(`Alle ${artifacts.length} Installationsdateien werden heruntergeladen.`);
    window.setTimeout(() => setDownloadNote(null), 5000);
  };

  const handleCopy = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId(null), 2000);
    } catch {
      // Clipboard blocked in restricted context
    }
  };

  const resolvedThemeLabel =
    settings.theme === 'system'
      ? systemPrefersDark
        ? 'Dunkel (vom System / GTK3 erkannt)'
        : 'Hell (vom System / GTK3 erkannt)'
      : settings.theme === 'dark'
      ? 'Dunkel (manuell festgelegt)'
      : 'Hell (manuell festgelegt)';

  return (
    <div className="h-full overflow-y-auto bg-white dark:bg-[#0F151D] p-6">
      <div className="max-w-5xl mx-auto space-y-8">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-4 border-b border-slate-200 dark:border-slate-800">
          <div>
            <h2 className="text-xl font-semibold text-slate-900 dark:text-slate-100">
              Linux-Installation & GTK3-Theme
            </h2>
            <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
              Laden Sie fertige Installationsskripte, das GTK3-Theme-Modul und den XDG-Desktop-Starter direkt für Linux Mint, Debian oder Ubuntu herunter.
            </p>
          </div>
          <button
            type="button"
            onClick={handleDownloadAll}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white text-sm font-medium transition-colors cursor-pointer whitespace-nowrap shrink-0 self-start"
          >
            <Download className="w-4 h-4" />
            <span>Alle Installationsdateien laden</span>
          </button>
        </div>

        {downloadNote && (
          <div className="p-3.5 rounded-lg border border-emerald-300 dark:border-emerald-800 bg-emerald-50 dark:bg-emerald-950/40 text-sm text-emerald-900 dark:text-emerald-200">
            {downloadNote}
          </div>
        )}

        {/* Theme Priority Control (GTK3 first) */}
        <section className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-[#111821] space-y-4">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div>
              <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Bevorzugtes Farbschema (GTK3 hat Vorrang)
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                Aktiv: <span className="font-medium text-slate-800 dark:text-slate-200">{resolvedThemeLabel}</span>
              </p>
            </div>

            <div className="flex items-center gap-1 p-1 rounded-lg bg-slate-200/70 dark:bg-slate-800 self-start shrink-0">
              {(
                [
                  ['system', 'System / GTK3', <Monitor key="m" className="w-3.5 h-3.5" />],
                  ['light', 'Hell', <Sun key="s" className="w-3.5 h-3.5" />],
                  ['dark', 'Dunkel', <Moon key="d" className="w-3.5 h-3.5" />],
                ] as [ThemeMode, string, React.ReactNode][]
              ).map(([mode, label, icon]) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => onUpdateSettings({ theme: mode })}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap cursor-pointer ${
                    settings.theme === mode
                      ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-xs'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100'
                  }`}
                >
                  {icon}
                  <span>{label}</span>
                </button>
              ))}
            </div>
          </div>

          <label className="flex items-center justify-between gap-3 pt-3 border-t border-slate-200 dark:border-slate-800 text-sm text-slate-700 dark:text-slate-300 cursor-pointer">
            <span>
              GTK3-Konfiguration (<span className="font-mono text-xs">GTK_THEME</span> &amp;{' '}
              <span className="font-mono text-xs">~/.config/gtk-3.0/settings.ini</span>) im Linux-Installer vor Desktop-Portalen priorisieren
            </span>
            <input
              type="checkbox"
              checked={settings.preferGtk3Theme}
              onChange={(e) => onUpdateSettings({ preferGtk3Theme: e.target.checked })}
              className="rounded border-slate-300 text-emerald-700 focus:ring-emerald-600 shrink-0"
            />
          </label>
        </section>

        {/* Two Installation Paths Quick Guide */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] space-y-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
              <Terminal className="w-4 h-4 text-emerald-700 dark:text-emerald-400" />
              <span>Weg A: Natives GTK3-Paket (.deb) bauen &amp; installieren</span>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
              Laden Sie <span className="font-mono text-slate-700 dark:text-slate-300">install-clockenstein-gtk3.sh</span> und{' '}
              <span className="font-mono text-slate-700 dark:text-slate-300">clockenstein_gtk3_theme.py</span> in denselben Ordner herunter und starten Sie:
            </p>
            <div className="relative p-3 rounded-lg bg-slate-900 text-slate-100 font-mono text-xs overflow-x-auto">
              <code>chmod +x install-clockenstein-gtk3.sh &amp;&amp; ./install-clockenstein-gtk3.sh</code>
            </div>
          </div>

          <div className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111821] space-y-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
              <FileCode2 className="w-4 h-4 text-emerald-700 dark:text-emerald-400" />
              <span>Weg B: Erweiterte App ins Linux-Startmenü einbinden</span>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
              Erstellt eine <span className="font-mono text-slate-700 dark:text-slate-300">.desktop</span>-Datei in{' '}
              <span className="font-mono text-slate-700 dark:text-slate-300">~/.local/share/applications/</span> für Cinnamon, MATE oder XFCE:
            </p>
            <div className="flex items-center gap-2">
              <label htmlFor="launcher-url" className="text-xs text-slate-500 dark:text-slate-400 shrink-0">
                App-URL:
              </label>
              <input
                id="launcher-url"
                type="url"
                value={appUrl}
                onChange={(e) => setAppUrl(e.target.value)}
                className="flex-1 min-w-0 px-2.5 py-1 text-xs font-mono rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-800 dark:text-slate-200"
              />
            </div>
            <div className="relative p-3 rounded-lg bg-slate-900 text-slate-100 font-mono text-xs overflow-x-auto">
              <code>chmod +x install-clockenstein-desktop.sh &amp;&amp; ./install-clockenstein-desktop.sh</code>
            </div>
          </div>
        </div>

        {/* Downloadable Files List & Live Code Inspector */}
        <section className="space-y-4">
          <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
            Installationsdateien prüfen &amp; herunterladen
          </h3>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
            {/* File Selector List */}
            <div className="lg:col-span-5 divide-y divide-slate-200 dark:divide-slate-800 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden bg-white dark:bg-[#111821]">
              {artifacts.map((art) => {
                const isSelected = art.id === activeArtifact.id;
                return (
                  <div
                    key={art.id}
                    className={`p-4 transition-colors ${
                      isSelected
                        ? 'bg-emerald-50/70 dark:bg-emerald-950/30'
                        : 'hover:bg-slate-50 dark:hover:bg-slate-800/40'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedId(art.id)}
                      className="w-full text-left cursor-pointer"
                    >
                      <div className="text-xs font-mono font-semibold text-emerald-800 dark:text-emerald-400">
                        {art.filename}
                      </div>
                      <div className="text-sm font-medium text-slate-900 dark:text-slate-100 mt-0.5">
                        {art.title}
                      </div>
                      <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 leading-relaxed">
                        {art.description}
                      </p>
                    </button>

                    <div className="mt-3 flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          handleDownloadOne(art.filename, art.content, art.mimeType)
                        }
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 hover:border-emerald-600 text-xs font-medium text-slate-800 dark:text-slate-200 transition-colors cursor-pointer whitespace-nowrap"
                      >
                        <Download className="w-3.5 h-3.5" />
                        <span>Herunterladen</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => handleCopy(art.id, art.content)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer whitespace-nowrap"
                      >
                        {copiedId === art.id ? (
                          <>
                            <Check className="w-3.5 h-3.5 text-emerald-600" />
                            <span>Kopiert</span>
                          </>
                        ) : (
                          <>
                            <Copy className="w-3.5 h-3.5" />
                            <span>Kopieren</span>
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Code Preview */}
            <div className="lg:col-span-7 rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden bg-[#0D131A] text-slate-100">
              <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between gap-3 bg-[#111821]">
                <span className="text-xs font-mono text-slate-200 truncate">
                  {activeArtifact.filename}
                </span>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => handleCopy(activeArtifact.id, activeArtifact.content)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs text-slate-300 hover:text-white hover:bg-slate-800 transition-colors cursor-pointer whitespace-nowrap"
                  >
                    {copiedId === activeArtifact.id ? (
                      <>
                        <Check className="w-3.5 h-3.5 text-emerald-400" />
                        <span>Kopiert</span>
                      </>
                    ) : (
                      <>
                        <Copy className="w-3.5 h-3.5" />
                        <span>Kopieren</span>
                      </>
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      handleDownloadOne(
                        activeArtifact.filename,
                        activeArtifact.content,
                        activeArtifact.mimeType
                      )
                    }
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-xs font-medium text-white transition-colors cursor-pointer whitespace-nowrap"
                  >
                    <Download className="w-3.5 h-3.5" />
                    <span>Speichern</span>
                  </button>
                </div>
              </div>
              <pre className="p-4 text-xs font-mono leading-relaxed overflow-x-auto max-h-[540px] overflow-y-auto text-slate-200">
                <code>{activeArtifact.content}</code>
              </pre>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
};
