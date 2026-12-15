import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('Gst', '1.0')

from gi.repository import Gtk, Adw, Gio, Gdk, Gst


class MoobiusApplication(Adw.Application):
    def __init__(self, version: str, app_id: str):
        super().__init__(
            application_id=app_id,
            flags=Gio.ApplicationFlags.HANDLES_OPEN,
        )
        self.version = version
        self._quitting = False
        self._create_actions()

    def _create_actions(self):
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", self._on_quit)
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Primary>q"])

        about_action = Gio.SimpleAction.new("about", None)
        about_action.connect("activate", self._on_about)
        self.add_action(about_action)

    def _on_quit(self, *_args):
        self._quitting = True
        for win in list(self.get_windows()):
            if hasattr(win, "_quitting_app"):
                win._quitting_app = True
        self.quit()

    def do_startup(self):
        Adw.Application.do_startup(self)
        Gst.init(None)
        css_provider = Gtk.CssProvider()
        css_provider.load_from_resource("/io/github/moobius/Player/style.css")
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def do_activate(self):
        win = self.props.active_window
        if not win:
            from .window import MoobiusWindow
            win = MoobiusWindow(application=self)
        win.present()

    def do_open(self, files, n_files, hint):
        self.do_activate()
        win = self.props.active_window
        paths = [f.get_path() for f in files if f.get_path()]
        if paths and win and hasattr(win, "import_paths"):
            win.import_paths(paths)

    def _on_about(self, *_args):
        dialog = Adw.AboutDialog(
            application_name="Moobius",
            application_icon="io.github.moobius.Player",
            developer_name="Moobian",
            website="https://github.com/moobian/moobius-native",
            issue_url="https://github.com/moobian/moobius-native/issues",
            version="2.1.9.1",
            comments="A Nautilus-inspired offline music player for GNOME.",
            license_type=Gtk.License.GPL_3_0,
        )
        dialog.present(self.props.active_window)


def main(version: str, app_id: str) -> int:
    app = MoobiusApplication(version=version, app_id=app_id)
    return app.run(None)
