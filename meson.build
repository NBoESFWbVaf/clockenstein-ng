project('clockenstein-ng',
  version: '1.13.0',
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
    'clockenstein_ng/daemon.py',
    'clockenstein_ng/dialogs.py',
    'clockenstein_ng/ics.py',
    'clockenstein_ng/storage.py',
    'clockenstein_ng/sync.py',
    'clockenstein_ng/theme.py',
    'clockenstein_ng/workspaces.py',
  ],
  subdir: 'clockenstein_ng',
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
