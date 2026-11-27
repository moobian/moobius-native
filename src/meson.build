configure_file(
  input: 'moobius.in',
  output: 'moobius',
  configuration: {
    'PYTHON': py_installation.full_path(),
    'VERSION': meson.project_version(),
    'APP_ID': app_id,
    'pkgdatadir': pkgdatadir,
  },
  install: true,
  install_dir: get_option('bindir'),
  install_mode: 'rwxr-xr-x',
)

moobius_sources = [
  '__init__.py',
  'main.py',
  'window.py',
  'library.py',
  'player.py',
]

install_data(
  moobius_sources,
  install_dir: moduledir,
)
