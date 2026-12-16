project(
  'moobius',
  version: '2.1.9.1',
  meson_version: '>= 1.1.0',
  default_options: [
    'warning_level=2',
    'werror=false',
  ],
)

i18n = import('i18n')
gnome = import('gnome')
python = import('python')

app_id = 'io.github.moobius.Player'
pkgdatadir = join_paths(get_option('prefix'), get_option('datadir'), meson.project_name())
moduledir = join_paths(pkgdatadir, 'moobius')

py_installation = python.find_installation('python3', required: true)
if not py_installation.language_version().version_compare('>= 3.11')
  error('Python 3.11 or newer is required')
endif

dependency('glib-2.0', version: '>= 2.80')
dependency('gtk4', version: '>= 4.22')
dependency('libadwaita-1', version: '>= 1.10')
dependency('gstreamer-1.0', version: '>= 1.24')
dependency('gstreamer-player-1.0', version: '>= 1.24')

subdir('data')
subdir('src')
subdir('po')

gnome.post_install(
  glib_compile_schemas: true,
  gtk_update_icon_cache: true,
  update_desktop_database: true,
)
