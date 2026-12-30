import { ArrowLeft, Bell, Code2, Puzzle } from 'lucide-react';
import type { TranslationCatalog } from '../../i18n/deckTranslations';
import type { AppletPlugin, LanguageCode } from '../../types/deck';

interface PluginManagerViewProps {
  plugins: AppletPlugin[];
  language: LanguageCode;
  onTogglePlugin: (pluginId: string) => void;
  onUpdatePluginConfig: (
    pluginId: string,
    patch: NonNullable<AppletPlugin['config']>
  ) => void;
  onOpenSourceFile?: (path: string) => void;
  onBackToBoard?: () => void;
  onTestDueNotification: () => void;
  t: TranslationCatalog;
}

const LIFECYCLE_HOOKS = [
  {
    hook: 'on_load',
    stage: 'Startup',
    signature: '(self) -> None',
    purpose: 'Initialize plugin state when enabled inside PluginManager.',
  },
  {
    hook: 'on_toolbar_build',
    stage: 'GTK3 HeaderBar',
    signature: '(self, header: Gtk.HeaderBar) -> None',
    purpose: 'Append custom buttons or menus into the main window header.',
  },
  {
    hook: 'on_stack_render',
    stage: 'Kanban Column',
    signature: '(self, stack, card_count, header_widget) -> None',
    purpose: 'Annotate column headers (used by Stack WIP Limits).',
  },
  {
    hook: 'on_card_render',
    stage: 'Card ListBoxRow',
    signature: '(self, card, container: Gtk.Box) -> None',
    purpose: 'Inject lightweight Pango labels or indicators inside cards.',
  },
  {
    hook: 'on_card_moved',
    stage: 'Drag-and-Drop',
    signature: '(self, board_id, card_id, source_stack_id, target_stack_id)',
    purpose: 'React to stack transitions before/after PUT /reorder.',
  },
  {
    hook: 'on_sync_complete',
    stage: 'GLib/GIO Sync',
    signature: '(self, board_id, stacks) -> None',
    purpose: 'Process synced Deck snapshots (used by Due Date Notifier).',
  },
];

/**
 * Interactive manager for toggling and configuring modular Python plugins
 * and observing their real-time behavior on the Kanban board.
 */
export function PluginManagerView({
  plugins,
  language,
  onTogglePlugin,
  onUpdatePluginConfig,
  onOpenSourceFile,
  onBackToBoard,
  onTestDueNotification,
  t,
}: PluginManagerViewProps) {
  return (
    <div className="h-full overflow-y-auto bg-slate-50 dark:bg-[#0B1117] text-slate-900 dark:text-slate-100">
      <div className="max-w-[1200px] mx-auto px-6 py-8 space-y-8">
        {onBackToBoard && (
          <div>
            <button
              type="button"
              onClick={onBackToBoard}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-md text-slate-900 dark:text-slate-100 transition-colors cursor-pointer"
            >
              <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{language === 'de' ? 'Zurück zum Kanban-Board' : 'Back to Kanban Board'}</span>
            </button>
          </div>
        )}
        <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 border-b border-slate-200 dark:border-slate-800 pb-6">
          <div className="space-y-1.5 max-w-2xl">
            <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
              {t.plugins.heading}
            </h1>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              {t.plugins.subtitle}
            </p>
          </div>

          <div className="text-xs text-slate-500 dark:text-slate-400 shrink-0">
            <span>{t.plugins.pluginDirectoryLabel}</span>
            <p className="font-mono text-slate-900 dark:text-slate-100 mt-0.5">
              ~/.local/share/clockenstein-ng/deck-plugins/
            </p>
          </div>
        </div>

      {/* Plugin cards — single elevation, hairline border, zero pill sandwiches */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {plugins.map((plugin) => {
          const summary = language === 'de' ? plugin.summaryDe : plugin.summaryEn;
          return (
            <section
              key={plugin.id}
              className="flex flex-col justify-between bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-xl p-5"
            >
              <div className="space-y-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                      {plugin.name}
                    </h2>
                    <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 font-mono tabular-nums">
                      v{plugin.version} · {plugin.author}
                    </p>
                  </div>

                  <button
                    type="button"
                    role="switch"
                    aria-checked={plugin.enabled}
                    onClick={() => onTogglePlugin(plugin.id)}
                    className={`px-3 py-1.5 text-xs font-semibold rounded-md transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                      plugin.enabled
                        ? 'bg-emerald-700 hover:bg-emerald-800 dark:bg-emerald-600 dark:hover:bg-emerald-500 text-white'
                        : 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100'
                    }`}
                  >
                    {plugin.enabled ? t.plugins.enabled : t.plugins.disabled}
                  </button>
                </div>

                <p className="text-sm leading-relaxed text-slate-700 dark:text-slate-300">
                  {summary}
                </p>

                <div className="pt-3 border-t border-slate-100 dark:border-slate-800">
                  <p className="text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">
                    {t.plugins.hooksLabel}
                  </p>
                  <p className="text-xs font-mono text-slate-800 dark:text-slate-200">
                    {plugin.hooks.join(' · ')}
                  </p>
                </div>

                {/* Live plugin-specific configuration controls */}
                {plugin.id === 'wip_limits' && plugin.config && (
                  <div className="pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between gap-3">
                    <label
                      htmlFor="wip-limit-input"
                      className="text-xs text-slate-600 dark:text-slate-400"
                    >
                      {t.plugins.wipThreshold}
                    </label>
                    <input
                      id="wip-limit-input"
                      type="number"
                      min={1}
                      max={10}
                      disabled={!plugin.enabled}
                      value={plugin.config.wipLimit ?? 3}
                      onChange={(e) =>
                        onUpdatePluginConfig('wip_limits', {
                          wipLimit: Math.max(1, Math.min(10, Number(e.target.value) || 1)),
                        })
                      }
                      className="w-16 px-2 py-1 text-xs font-mono tabular-nums text-right bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md text-slate-900 dark:text-slate-100 disabled:opacity-50 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
                    />
                  </div>
                )}

                {plugin.id === 'due_date_notifier' && plugin.config && (
                  <div className="pt-3 border-t border-slate-100 dark:border-slate-800 space-y-2.5">
                    <div className="flex items-center justify-between gap-3">
                      <label
                        htmlFor="notify-hours-input"
                        className="text-xs text-slate-600 dark:text-slate-400"
                      >
                        {t.plugins.notifyWindow}
                      </label>
                      <div className="flex items-center gap-1.5">
                        <input
                          id="notify-hours-input"
                          type="number"
                          min={1}
                          max={72}
                          disabled={!plugin.enabled}
                          value={plugin.config.notifyHoursBefore ?? 24}
                          onChange={(e) =>
                            onUpdatePluginConfig('due_date_notifier', {
                              notifyHoursBefore: Math.max(
                                1,
                                Math.min(72, Number(e.target.value) || 24)
                              ),
                            })
                          }
                          className="w-16 px-2 py-1 text-xs font-mono tabular-nums text-right bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md text-slate-900 dark:text-slate-100 disabled:opacity-50 focus:outline-none focus:border-emerald-600 dark:focus:border-emerald-500"
                        />
                        <span className="text-xs text-slate-500 dark:text-slate-400">
                          {t.plugins.hoursSuffix}
                        </span>
                      </div>
                    </div>
                    <button
                      type="button"
                      disabled={!plugin.enabled}
                      onClick={onTestDueNotification}
                      className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-slate-50 dark:bg-slate-900 hover:bg-slate-100 dark:hover:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-md text-slate-900 dark:text-slate-100 disabled:opacity-50 transition-colors cursor-pointer"
                    >
                      <Bell className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>{t.plugins.testNotification}</span>
                    </button>
                  </div>
                )}
              </div>

              <div className="pt-4 mt-5 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between gap-2">
                <span className="text-[11px] font-mono text-slate-400 dark:text-slate-500 truncate">
                  {plugin.sourcePath}
                </span>
                {onOpenSourceFile && (
                  <button
                    type="button"
                    onClick={() => onOpenSourceFile(plugin.sourcePath)}
                    className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 dark:text-emerald-400 hover:underline whitespace-nowrap shrink-0 cursor-pointer"
                  >
                    <Code2 className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{t.plugins.viewSource}</span>
                  </button>
                )}
              </div>
            </section>
          );
        })}
      </div>

      {/* Hook Execution Reference Table */}
      <section className="bg-white dark:bg-[#111821] border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <Puzzle className="w-4 h-4 text-emerald-700 dark:text-emerald-400" aria-hidden="true" />
            <span>{t.plugins.hookLifecycleHeading}</span>
          </h2>
          {onOpenSourceFile ? (
            <button
              type="button"
              onClick={() => onOpenSourceFile('deck_kanban/plugins/manager.py')}
              className="text-xs font-medium text-emerald-700 dark:text-emerald-400 hover:underline cursor-pointer"
            >
              clockenstein_ng/deck_kanban/plugins/manager.py
            </button>
          ) : (
            <span className="text-xs font-mono text-slate-400 dark:text-slate-500">
              clockenstein_ng/deck_kanban/plugins/manager.py
            </span>
          )}
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#141C26] text-slate-500 dark:text-slate-400">
                <th className="py-2.5 px-4 font-semibold">Hook</th>
                <th className="py-2.5 px-4 font-semibold">Dispatch Stage</th>
                <th className="py-2.5 px-4 font-semibold">Signature</th>
                <th className="py-2.5 px-4 font-semibold">Responsibility</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {LIFECYCLE_HOOKS.map((row) => (
                <tr
                  key={row.hook}
                  className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors"
                >
                  <td className="py-2.5 px-4 font-mono font-medium text-slate-900 dark:text-slate-100 whitespace-nowrap">
                    {row.hook}
                  </td>
                  <td className="py-2.5 px-4 text-slate-500 dark:text-slate-400 whitespace-nowrap">
                    {row.stage}
                  </td>
                  <td className="py-2.5 px-4 font-mono text-slate-500 dark:text-slate-400">
                    {row.signature}
                  </td>
                  <td className="py-2.5 px-4 text-slate-700 dark:text-slate-300">
                    {row.purpose}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      </div>
    </div>
  );
}
