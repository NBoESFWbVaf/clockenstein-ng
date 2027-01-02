project('clockenstein-ng',
  version: '1.29.0',
  meson_version: '>= 0.59.0',
)

python = import('python')
py_inst = python.find_installation('python3', required: true)

py_inst.install_sources(
  [
    'clockenstein_ng/__init__.py',
    'clockenstein_ng/__main__.py',
    'clockenstein_ng/app.py',
    'clockenstein_ng/calendar_views.py',
    'clockenstein_ng/contacts_notes_io.py',
    'clockenstein_ng/contacts_workspace.py',
    'clockenstein_ng/daemon.py',
    'clockenstein_ng/deck_workspace.py',
    'clockenstein_ng/dialogs.py',
    'clockenstein_ng/ics.py',
    'clockenstein_ng/notes_markdown.py',
    'clockenstein_ng/notes_workspace.py',
    'clockenstein_ng/storage.py',
    'clockenstein_ng/sync.py',
    'clockenstein_ng/theme.py',
    'clockenstein_ng/weather.py',
    'clockenstein_ng/workspaces.py',
  ],
  subdir: 'clockenstein_ng',
)

py_inst.install_sources(
  ['clockenstein_ng/deck_kanban/__init__.py'],
  subdir: 'clockenstein_ng/deck_kanban',
)

py_inst.install_sources(
  [
    'clockenstein_ng/deck_kanban/core/__init__.py',
    'clockenstein_ng/deck_kanban/core/cache.py',
    'clockenstein_ng/deck_kanban/core/deck_api.py',
    'clockenstein_ng/deck_kanban/core/goa_client.py',
    'clockenstein_ng/deck_kanban/core/i18n.py',
    'clockenstein_ng/deck_kanban/core/sync_engine.py',
    'clockenstein_ng/deck_kanban/core/theme_monitor.py',
  ],
  subdir: 'clockenstein_ng/deck_kanban/core',
)

py_inst.install_sources(
  [
    'clockenstein_ng/deck_kanban/plugins/__init__.py',
    'clockenstein_ng/deck_kanban/plugins/base.py',
    'clockenstein_ng/deck_kanban/plugins/manager.py',
  ],
  subdir: 'clockenstein_ng/deck_kanban/plugins',
)

py_inst.install_sources(
  [
    'clockenstein_ng/deck_kanban/plugins/builtin/__init__.py',
    'clockenstein_ng/deck_kanban/plugins/builtin/due_date_notifier.py',
    'clockenstein_ng/deck_kanban/plugins/builtin/markdown_preview.py',
    'clockenstein_ng/deck_kanban/plugins/builtin/wip_limits.py',
  ],
  subdir: 'clockenstein_ng/deck_kanban/plugins/builtin',
)

py_inst.install_sources(
  [
    'clockenstein_ng/deck_kanban/ui/__init__.py',
    'clockenstein_ng/deck_kanban/ui/base.py',
  ],
  subdir: 'clockenstein_ng/deck_kanban/ui',
)

py_inst.install_sources(
  [
    'clockenstein_ng/deck_kanban/ui/gtk3/__init__.py',
    'clockenstein_ng/deck_kanban/ui/gtk3/board_view.py',
    'clockenstein_ng/deck_kanban/ui/gtk3/card_dialog.py',
    'clockenstein_ng/deck_kanban/ui/gtk3/window.py',
  ],
  subdir: 'clockenstein_ng/deck_kanban/ui/gtk3',
)

install_data(
  ['bin/clockenstein-ng', 'bin/clockenstein-ng-agent'],
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)

install_data(
  'data/clockenstein-ng.desktop',
  install_dir: join_paths(get_option('datadir'), 'applications'),
)

install_data(
  'data/clockenstein-ng-agent.service',
  install_dir: join_paths(get_option('prefix'), 'lib', 'systemd', 'user'),
)
