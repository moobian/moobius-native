from typing import List, Optional
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Gtk, Adw, Gio, GLib, GObject
from .library import Track, scan_paths_for_mp3, get_default_music_dir, get_cover_texture
from .player import AudioPlayer


def format_time(sec: float) -> str:
    total = max(0, int(sec))
    return f"{total // 60}:{total % 60:02d}"


class RowItem(GObject.Object):
    def __init__(
        self,
        label: str,
        subtitle: str = "",
        album: str = "",
        year_text: str = "",
        duration_text: str = "",
        index_text: str = "",
        is_folder: bool = False,
        item_index: int = -1,
        track: Optional[Track] = None,
    ):
        super().__init__()
        self.label = label
        self.subtitle = subtitle
        self.album = album
        self.year_text = year_text
        self.duration_text = duration_text
        self.index_text = index_text
        self.is_folder = is_folder
        self.item_index = item_index
        self.track = track


class MoobiusWindow(Adw.ApplicationWindow):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.settings = Gio.Settings.new("io.github.moobius.Player")
        self.set_title("Moobius")
        self.set_default_size(
            self.settings.get_int("window-width"),
            self.settings.get_int("window-height"),
        )

        self.tracks: List[Track] = []
        self.queue: List[Track] = []
        self.queue_index: int = -1
        self._displayed_tracks: List[Track] = []
        self._displayed_folders: List[str] = []

        self.section = "songs"
        self.filter_value: Optional[str] = None
        self.view_mode = self.settings.get_string("view-mode")  # list | compact | grid
        self.sort_field = self.settings.get_string("sort-field")
        self.sort_asc = self.settings.get_boolean("sort-ascending")
        self.search_query = ""
        self._seeking = False

        self.player = AudioPlayer()
        self.player.set_volume(self.settings.get_double("volume"))
        self.player.connect("state-changed", self._on_player_state_changed)
        self.player.connect("position-updated", self._on_player_position)
        self.player.connect("track-ended", self._on_track_ended)

        self._build_ui()
        self._setup_shortcuts()
        self._load_initial_library()

        self.connect("close-request", self._on_close_request)

    def _build_ui(self):
        self.split_view = Adw.NavigationSplitView()
        self.set_content(self.split_view)

        # --- LEFT SIDEBAR ---
        sidebar_toolbar = Adw.ToolbarView()
        sidebar_header = Adw.HeaderBar()
        sidebar_header.set_title_widget(Gtk.Label(label="Moobius", css_classes=["title"]))

        add_btn = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add MP3 Folder or Files (Ctrl+O)")
        add_btn.connect("clicked", lambda *_: self._open_file_dialog())
        sidebar_header.pack_start(add_btn)

        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text="Main Menu")
        menu = Gio.Menu()
        menu.append("Open MP3 Files…", "win.open-files")
        menu.append("Open Music Folder…", "win.open-folder")
        menu.append("About Moobius", "app.about")
        menu_btn.set_menu_model(menu)
        sidebar_header.pack_end(menu_btn)
        sidebar_toolbar.add_top_bar(sidebar_header)

        sidebar_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sidebar_box.add_css_class("nautilus-sidebar")

        self.nav_list = Gtk.ListBox()
        self.nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.nav_list.add_css_class("navigation-sidebar")
        self.nav_list.connect("row-selected", self._on_nav_selected)

        nav_items = [
            ("songs", "All Songs", "folder-music-symbolic"),
            ("albums", "Albums", "media-optical-symbolic"),
            ("artists", "Artists", "avatar-default-symbolic"),
            ("years", "Years", "x-office-calendar-symbolic"),
            ("queue", "Play Queue", "view-list-symbolic"),
        ]
        self.nav_rows = {}
        for key, label_text, icon_name in nav_items:
            row = Gtk.ListBoxRow()
            row.section_key = key
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            hbox.set_margin_start(6)
            hbox.set_margin_end(6)
            hbox.append(Gtk.Image.new_from_icon_name(icon_name))
            hbox.append(Gtk.Label(label=label_text, xalign=0, hexpand=True))
            row.set_child(hbox)
            self.nav_list.append(row)
            self.nav_rows[key] = row

        sidebar_box.append(self.nav_list)

        # --- NOW PLAYING ALBUM ART CARD UNDER PLAY QUEUE ---
        self.np_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.np_card.add_css_class("now-playing-sidebar-card")

        art_overlay = Gtk.Overlay()
        self.np_picture = Gtk.Picture()
        self.np_picture.set_size_request(-1, 168)
        self.np_picture.set_content_fit(Gtk.ContentFit.COVER)
        self.np_picture.add_css_class("now-playing-art-frame")
        art_overlay.set_child(self.np_picture)

        self.np_fallback_icon = Gtk.Image.new_from_icon_name("audio-x-generic-symbolic")
        self.np_fallback_icon.set_pixel_size(56)
        self.np_fallback_icon.set_opacity(0.45)
        art_overlay.add_overlay(self.np_fallback_icon)

        self.np_status_badge = Gtk.Label(label="Stopped")
        self.np_status_badge.add_css_class("pill-badge")
        self.np_status_badge.set_halign(Gtk.Align.START)
        self.np_status_badge.set_valign(Gtk.Align.END)
        self.np_status_badge.set_margin_start(8)
        self.np_status_badge.set_margin_bottom(8)
        art_overlay.add_overlay(self.np_status_badge)

        self.np_card.append(art_overlay)

        self.np_title_lbl = Gtk.Label(label="No Track Playing", xalign=0, ellipsize=3)
        self.np_title_lbl.add_css_class("heading")
        self.np_card.append(self.np_title_lbl)

        self.np_sub_lbl = Gtk.Label(label="Select an MP3 to start listening", xalign=0, ellipsize=3)
        self.np_sub_lbl.add_css_class("dim-label")
        self.np_sub_lbl.add_css_class("caption")
        self.np_card.append(self.np_sub_lbl)

        click_gesture = Gtk.GestureClick.new()
        click_gesture.connect("released", lambda *_: self._navigate("queue", None))
        self.np_card.add_controller(click_gesture)

        sidebar_box.append(self.np_card)
        sidebar_toolbar.set_content(sidebar_box)

        sidebar_page = Adw.NavigationPage.new(sidebar_toolbar, "Library")
        self.split_view.set_sidebar(sidebar_page)

        # --- RIGHT CONTENT PANE ---
        content_toolbar = Adw.ToolbarView()
        content_header = Adw.HeaderBar()

        self.pathbar_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.pathbar_box.add_css_class("pathbar-box")
        content_header.set_title_widget(self.pathbar_box)

        self.search_btn = Gtk.ToggleButton(icon_name="system-search-symbolic", tooltip_text="Search (Ctrl+F)")
        self.search_btn.connect("toggled", self._on_search_toggled)
        content_header.pack_end(self.search_btn)

        view_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        view_box.add_css_class("linked")

        self.btn_list = Gtk.ToggleButton(icon_name="view-list-symbolic", tooltip_text="List View (Ctrl+1)")
        self.btn_compact = Gtk.ToggleButton(icon_name="view-list-compact-symbolic", tooltip_text="Compact List View (Ctrl+2)")
        self.btn_grid = Gtk.ToggleButton(icon_name="view-grid-symbolic", tooltip_text="Grid View (Ctrl+3)")

        self.btn_list.connect("toggled", lambda b: self._set_view_mode("list") if b.get_active() else None)
        self.btn_compact.connect("toggled", lambda b: self._set_view_mode("compact") if b.get_active() else None)
        self.btn_grid.connect("toggled", lambda b: self._set_view_mode("grid") if b.get_active() else None)

        view_box.append(self.btn_list)
        view_box.append(self.btn_compact)
        view_box.append(self.btn_grid)
        content_header.pack_end(view_box)

        sort_btn = Gtk.MenuButton(icon_name="view-sort-descending-symbolic", tooltip_text="Sort Options")
        sort_menu = Gio.Menu()
        sort_menu.append("Song Title", "win.sort::title")
        sort_menu.append("Album", "win.sort::album")
        sort_menu.append("Artist", "win.sort::artist")
        sort_menu.append("Release Year", "win.sort::year")
        sort_menu.append("Reverse Order", "win.sort-reverse")
        sort_btn.set_menu_model(sort_menu)
        content_header.pack_end(sort_btn)

        content_toolbar.add_top_bar(content_header)

        self.search_bar = Gtk.SearchBar()
        self.search_entry = Gtk.SearchEntry(placeholder_text="Filter songs, albums, artists, or year…")
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.search_bar.set_child(self.search_entry)
        self.search_bar.connect_entry(self.search_entry)
        content_toolbar.add_top_bar(self.search_bar)

        # Virtualized ListModel + ListView + GridView
        self.model = Gio.ListStore.new(RowItem)
        self.selection_model = Gtk.SingleSelection.new(self.model)

        self.list_factory = Gtk.SignalListItemFactory()
        self.list_factory.connect("setup", self._on_list_setup)
        self.list_factory.connect("bind", self._on_list_bind)

        self.list_view = Gtk.ListView.new(self.selection_model, self.list_factory)
        self.list_view.connect("activate", self._on_list_activate)

        self.grid_factory = Gtk.SignalListItemFactory()
        self.grid_factory.connect("setup", self._on_grid_setup)
        self.grid_factory.connect("bind", self._on_grid_bind)

        self.grid_view = Gtk.GridView.new(self.selection_model, self.grid_factory)
        self.grid_view.set_max_columns(6)
        self.grid_view.set_min_columns(2)
        self.grid_view.connect("activate", self._on_list_activate)

        self.content_stack = Gtk.Stack()
        self.content_stack.add_named(self.list_view, "list")
        self.content_stack.add_named(self.grid_view, "grid")

        self.scrolled = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        self.scrolled.set_child(self.content_stack)
        content_toolbar.set_content(self.scrolled)

        # --- BOTTOM TRANSPORT BAR ---
        transport = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        transport.add_css_class("player-transport-bar")

        controls_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.prev_btn = Gtk.Button(icon_name="media-skip-backward-symbolic", tooltip_text="Previous Track")
        self.prev_btn.connect("clicked", lambda *_: self.play_previous())

        self.play_btn = Gtk.Button(icon_name="media-playback-start-symbolic", tooltip_text="Play / Pause (Space)")
        self.play_btn.add_css_class("suggested-action")
        self.play_btn.add_css_class("circular")
        self.play_btn.connect("clicked", lambda *_: self.player.toggle_play_pause())

        self.next_btn = Gtk.Button(icon_name="media-skip-forward-symbolic", tooltip_text="Next Track")
        self.next_btn.connect("clicked", lambda *_: self.play_next())

        controls_box.append(self.prev_btn)
        controls_box.append(self.play_btn)
        controls_box.append(self.next_btn)
        transport.append(controls_box)

        self.elapsed_lbl = Gtk.Label(label="0:00", width_chars=5)
        self.elapsed_lbl.add_css_class("numeric")
        transport.append(self.elapsed_lbl)

        self.scrub_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.scrub_scale.set_draw_value(False)
        self.scrub_scale.set_hexpand(True)
        self.scrub_scale.connect("change-value", self._on_scrub_change_value)
        transport.append(self.scrub_scale)

        self.duration_lbl = Gtk.Label(label="0:00", width_chars=5)
        self.duration_lbl.add_css_class("numeric")
        transport.append(self.duration_lbl)

        transport.append(Gtk.Image.new_from_icon_name("audio-volume-high-symbolic"))

        self.vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.02)
        self.vol_scale.set_draw_value(False)
        self.vol_scale.set_size_request(100, -1)
        self.vol_scale.set_value(self.settings.get_double("volume"))
        self.vol_scale.connect("value-changed", self._on_volume_changed)
        transport.append(self.vol_scale)

        content_toolbar.add_bottom_bar(transport)

        content_page = Adw.NavigationPage.new(content_toolbar, "Tracks")
        self.split_view.set_content(content_page)

        self._sync_view_buttons()
        self.nav_list.select_row(self.nav_rows["songs"])

    def _on_list_setup(self, _factory, list_item):
        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hbox.set_margin_start(14)
        hbox.set_margin_end(14)

        idx_lbl = Gtk.Label(width_chars=3, xalign=1, css_classes=["dim-label", "numeric"])
        pic = Gtk.Picture()
        pic.set_content_fit(Gtk.ContentFit.COVER)
        icon = Gtk.Image()

        title_lbl = Gtk.Label(xalign=0, hexpand=True, ellipsize=3)
        sub_lbl = Gtk.Label(xalign=0, ellipsize=3, css_classes=["dim-label", "caption"])
        col2_lbl = Gtk.Label(xalign=0, width_chars=18, ellipsize=3, css_classes=["dim-label"])
        col3_lbl = Gtk.Label(xalign=0, width_chars=18, ellipsize=3, css_classes=["dim-label"])

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        vbox.append(title_lbl)
        vbox.append(sub_lbl)

        badge_lbl = Gtk.Label(css_classes=["pill-badge"])
        dur_lbl = Gtk.Label(width_chars=5, xalign=1, css_classes=["dim-label", "numeric"])

        hbox.append(idx_lbl)
        hbox.append(pic)
        hbox.append(icon)
        hbox.append(vbox)
        hbox.append(col2_lbl)
        hbox.append(col3_lbl)
        hbox.append(badge_lbl)
        hbox.append(dur_lbl)

        list_item.set_child(hbox)
        list_item._widgets = (hbox, idx_lbl, pic, icon, vbox, title_lbl, sub_lbl, col2_lbl, col3_lbl, badge_lbl, dur_lbl)

    def _on_list_bind(self, _factory, list_item):
        item: RowItem = list_item.get_item()
        hbox, idx_lbl, pic, icon, vbox, title_lbl, sub_lbl, col2_lbl, col3_lbl, badge_lbl, dur_lbl = list_item._widgets
        is_compact = self.view_mode == "compact"

        hbox.remove_css_class("compact-row")
        hbox.remove_css_class("standard-row")
        hbox.add_css_class("compact-row" if is_compact else "standard-row")

        title_lbl.set_label(item.label)
        idx_lbl.set_label(item.index_text)
        idx_lbl.set_visible(not item.is_folder and bool(item.index_text))

        if item.is_folder:
            pic.set_visible(False)
            icon.set_visible(True)
            icon.set_from_icon_name("folder-music-symbolic")
            icon.set_pixel_size(18 if is_compact else 30)
            vbox.set_visible(False)
            col2_lbl.set_visible(False)
            col3_lbl.set_visible(False)
            title_lbl.set_visible(True)
            badge_lbl.set_label(item.year_text)
            badge_lbl.set_visible(bool(item.year_text))
            dur_lbl.set_visible(False)
            return

        dur_lbl.set_visible(True)
        dur_lbl.set_label(item.duration_text)
        badge_lbl.set_label(item.year_text)
        badge_lbl.set_visible(bool(item.year_text))

        art_px = 20 if is_compact else 36
        tex = get_cover_texture(item.track.path, art_px) if (item.track and item.track.has_cover) else None
        if tex:
            pic.set_paintable(tex)
            pic.set_size_request(art_px, art_px)
            pic.set_visible(True)
            icon.set_visible(False)
        else:
            pic.set_paintable(None)
            pic.set_visible(False)
            icon.set_visible(True)
            icon.set_from_icon_name("audio-x-generic-symbolic")
            icon.set_pixel_size(16 if is_compact else 24)

        if is_compact:
            vbox.set_visible(False)
            title_lbl.set_visible(True)
            col2_lbl.set_label(item.subtitle)
            col2_lbl.set_visible(True)
            col3_lbl.set_label(item.album)
            col3_lbl.set_visible(True)
        else:
            title_lbl.set_visible(False)
            col2_lbl.set_visible(False)
            col3_lbl.set_visible(False)
            vbox.set_visible(True)
            sub_lbl.set_label(item.subtitle)

    def _on_grid_setup(self, _factory, list_item):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class("grid-card")
        pic = Gtk.Picture()
        pic.set_size_request(112, 112)
        pic.set_content_fit(Gtk.ContentFit.COVER)
        icon = Gtk.Image()
        title_lbl = Gtk.Label(ellipsize=3, max_width_chars=16)
        sub_lbl = Gtk.Label(ellipsize=3, max_width_chars=16, css_classes=["dim-label", "caption"])
        card.append(pic)
        card.append(icon)
        card.append(title_lbl)
        card.append(sub_lbl)
        list_item.set_child(card)
        list_item._grid_widgets = (pic, icon, title_lbl, sub_lbl)

    def _on_grid_bind(self, _factory, list_item):
        item: RowItem = list_item.get_item()
        pic, icon, title_lbl, sub_lbl = list_item._grid_widgets
        title_lbl.set_label(item.label)
        sub_lbl.set_label(item.subtitle or item.year_text)

        if item.is_folder:
            pic.set_visible(False)
            icon.set_visible(True)
            icon.set_from_icon_name("folder-music-symbolic")
            icon.set_pixel_size(64)
            return

        tex = get_cover_texture(item.track.path, 112) if (item.track and item.track.has_cover) else None
        if tex:
            pic.set_paintable(tex)
            pic.set_visible(True)
            icon.set_visible(False)
        else:
            pic.set_paintable(None)
            pic.set_visible(False)
            icon.set_visible(True)
            icon.set_from_icon_name("audio-x-generic-symbolic")
            icon.set_pixel_size(64)

    def _on_list_activate(self, _view, position: int):
        item: RowItem = self.model.get_item(position)
        if not item:
            return
        if item.is_folder:
            self._navigate(self.section, item.label)
        elif item.item_index >= 0:
            self._start_playback_from_displayed(item.item_index)

    def _setup_shortcuts(self):
        open_files_act = Gio.SimpleAction.new("open-files", None)
        open_files_act.connect("activate", lambda *_: self._open_file_dialog())
        self.add_action(open_files_act)

        open_folder_act = Gio.SimpleAction.new("open-folder", None)
        open_folder_act.connect("activate", lambda *_: self._open_folder_dialog())
        self.add_action(open_folder_act)

        sort_act = Gio.SimpleAction.new("sort", GLib.VariantType.new("s"))
        sort_act.connect("activate", self._on_sort_action)
        self.add_action(sort_act)

        rev_act = Gio.SimpleAction.new("sort-reverse", None)
        rev_act.connect("activate", lambda *_: self._toggle_sort_order())
        self.add_action(rev_act)

        app = self.get_application()
        if app:
            app.set_accels_for_action("win.open-files", ["<Primary>o"])

    def _load_initial_library(self):
        saved = list(self.settings.get_strv("music-folders"))
        default_dir = get_default_music_dir()
        if default_dir and default_dir not in saved:
            saved.append(default_dir)
        if saved:
            self.import_paths(saved, persist=False)

    def import_paths(self, paths: List[str], persist: bool = True):
        found = scan_paths_for_mp3(paths)
        existing_paths = {t.path for t in self.tracks}
        added = False
        for t in found:
            if t.path not in existing_paths:
                self.tracks.append(t)
                existing_paths.add(t.path)
                added = True
        if persist:
            saved = set(self.settings.get_strv("music-folders"))
            for p in paths:
                saved.add(p)
            self.settings.set_strv("music-folders", sorted(saved))
        if added:
            self._refresh_view()

    def _open_file_dialog(self):
        dialog = Gtk.FileDialog(title="Select MP3 Files")
        ff = Gtk.FileFilter()
        ff.set_name("MP3 Audio (*.mp3)")
        ff.add_pattern("*.mp3")
        ff.add_pattern("*.MP3")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(ff)
        dialog.set_filters(filters)
        dialog.open_multiple(self, None, self._on_files_chosen)

    def _on_files_chosen(self, dialog, result):
        try:
            files = dialog.open_multiple_finish(result)
            paths = [files.get_item(i).get_path() for i in range(files.get_n_items())]
            self.import_paths([p for p in paths if p], persist=False)
        except Exception:
            pass

    def _open_folder_dialog(self):
        dialog = Gtk.FileDialog(title="Select Music Folder")
        dialog.select_folder(self, None, self._on_folder_chosen)

    def _on_folder_chosen(self, dialog, result):
        try:
            folder = dialog.select_folder_finish(result)
            if folder and folder.get_path():
                self.import_paths([folder.get_path()], persist=True)
        except Exception:
            pass

    def _navigate(self, section: str, filter_value: Optional[str]):
        self.section = section
        self.filter_value = filter_value
        if section in self.nav_rows:
            self.nav_list.select_row(self.nav_rows[section])
        self._refresh_view()

    def _on_nav_selected(self, _listbox, row):
        if row is not None:
            self.section = row.section_key
            self.filter_value = None
            self._refresh_view()

    def _set_view_mode(self, mode: str):
        self.view_mode = mode
        self.settings.set_string("view-mode", mode)
        self._sync_view_buttons()
        self._refresh_view()

    def _sync_view_buttons(self):
        self.btn_list.set_active(self.view_mode == "list")
        self.btn_compact.set_active(self.view_mode == "compact")
        self.btn_grid.set_active(self.view_mode == "grid")

    def _on_sort_action(self, _action, param):
        field = param.get_string()
        if self.sort_field == field:
            self.sort_asc = not self.sort_asc
        else:
            self.sort_field = field
            self.sort_asc = True
        self.settings.set_string("sort-field", self.sort_field)
        self.settings.set_boolean("sort-ascending", self.sort_asc)
        self._refresh_view()

    def _toggle_sort_order(self):
        self.sort_asc = not self.sort_asc
        self.settings.set_boolean("sort-ascending", self.sort_asc)
        self._refresh_view()

    def _on_search_toggled(self, btn):
        self.search_bar.set_search_mode(btn.get_active())

    def _on_search_changed(self, entry):
        self.search_query = entry.get_text().strip().lower()
        self._refresh_view()

    def _sorted_tracks(self, items: List[Track]) -> List[Track]:
        q = self.search_query
        if q:
            items = [t for t in items if q in t._search_blob]
        key_attr = {
            "title": "_title_key",
            "album": "_album_key",
            "artist": "_artist_key",
            "year": "_year_key",
        }.get(self.sort_field, "_title_key")
        return sorted(items, key=lambda t: getattr(t, key_attr), reverse=not self.sort_asc)

    def _rebuild_pathbar(self):
        while child := self.pathbar_box.get_first_child():
            self.pathbar_box.remove(child)

        labels = {
            "songs": "All Songs",
            "albums": "Albums",
            "artists": "Artists",
            "years": "Years",
            "queue": "Play Queue",
        }
        root_btn = Gtk.Button(label=labels.get(self.section, "Music"), css_classes=["flat"])
        root_btn.connect("clicked", lambda *_: self._navigate(self.section, None))
        self.pathbar_box.append(root_btn)

        if self.filter_value:
            self.pathbar_box.append(Gtk.Label(label="/", css_classes=["dim-label"]))
            self.pathbar_box.append(Gtk.Button(label=self.filter_value, css_classes=["flat"]))

    def _refresh_view(self):
        self._rebuild_pathbar()
        self.content_stack.set_visible_child_name("grid" if self.view_mode == "grid" else "list")
        row_items: List[RowItem] = []

        if self.section in ("albums", "artists", "years") and self.filter_value is None:
            groups = {}
            for t in self.tracks:
                k = t.album if self.section == "albums" else (t.artist if self.section == "artists" else str(t.year or "Unknown"))
                if self.search_query and self.search_query not in k.lower():
                    continue
                groups.setdefault(k, []).append(t)

            sorted_keys = sorted(groups.keys(), reverse=not self.sort_asc)
            self._displayed_folders = sorted_keys
            self._displayed_tracks = []
            for k in sorted_keys:
                cnt = len(groups[k])
                row_items.append(
                    RowItem(
                        label=k,
                        subtitle=f"{cnt} tracks",
                        year_text=f"{cnt} items",
                        is_folder=True,
                    )
                )
        else:
            if self.section == "queue":
                items = list(self.queue)
            elif self.section == "albums" and self.filter_value:
                items = self._sorted_tracks([t for t in self.tracks if t.album == self.filter_value])
            elif self.section == "artists" and self.filter_value:
                items = self._sorted_tracks([t for t in self.tracks if t.artist == self.filter_value])
            elif self.section == "years" and self.filter_value:
                items = self._sorted_tracks([t for t in self.tracks if str(t.year or "Unknown") == self.filter_value])
            else:
                items = self._sorted_tracks(self.tracks)

            self._displayed_tracks = items
            for idx, track in enumerate(items):
                row_items.append(
                    RowItem(
                        label=track.title,
                        subtitle=track.artist if self.view_mode == "compact" else f"{track.artist} — {track.album}",
                        album=track.album,
                        year_text=str(track.year) if track.year else "",
                        duration_text=format_time(track.duration),
                        index_text=str(idx + 1),
                        is_folder=False,
                        item_index=idx,
                        track=track,
                    )
                )

        self.model.remove_all()
        if row_items:
            self.model.splice(0, 0, row_items)

    def _start_playback_from_displayed(self, index: int):
        if self.section != "queue":
            self.queue = list(self._displayed_tracks)
        self.queue_index = index
        self._play_queue_index(index)

    def _play_queue_index(self, index: int):
        if 0 <= index < len(self.queue):
            self.queue_index = index
            track = self.queue[index]
            self.player.load_and_play(track)
            self._update_now_playing_card(track)

    def play_next(self):
        if self.queue and self.queue_index + 1 < len(self.queue):
            self._play_queue_index(self.queue_index + 1)

    def play_previous(self):
        if self.queue and self.queue_index > 0:
            self._play_queue_index(self.queue_index - 1)

    def _update_now_playing_card(self, track: Track):
        self.np_title_lbl.set_label(track.title)
        year_str = f" ({track.year})" if track.year else ""
        self.np_sub_lbl.set_label(f"{track.artist} • {track.album}{year_str}")
        tex = get_cover_texture(track.path, 168) if track.has_cover else None
        if tex:
            self.np_picture.set_paintable(tex)
            self.np_fallback_icon.set_visible(False)
        else:
            self.np_picture.set_paintable(None)
            self.np_fallback_icon.set_visible(True)

    def _on_player_state_changed(self, _player, is_playing: bool):
        self.play_btn.set_icon_name("media-playback-pause-symbolic" if is_playing else "media-playback-start-symbolic")
        self.np_status_badge.set_label("Playing" if is_playing else "Paused")

    def _on_player_position(self, _player, pos: float, dur: float):
        self.elapsed_lbl.set_label(format_time(pos))
        self.duration_lbl.set_label(format_time(dur))
        if not self._seeking and dur > 0:
            self.scrub_scale.set_range(0, dur)
            self.scrub_scale.set_value(pos)

    def _on_scrub_change_value(self, _scale, _scroll, value: float):
        self.player.seek(value)
        return False

    def _on_volume_changed(self, scale):
        val = scale.get_value()
        self.player.set_volume(val)
        self.settings.set_double("volume", val)

    def _on_track_ended(self, _player):
        self.play_next()

    def _on_close_request(self, *_args):
        w, h = self.get_default_size()
        self.settings.set_int("window-width", w)
        self.settings.set_int("window-height", h)
        self.player.stop()
        return False
