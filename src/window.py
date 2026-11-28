from typing import Dict, List, Optional, Set, Tuple
import threading
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Gtk, Adw, Gio, GLib, GObject, Gdk
from .library import (
    Track,
    scan_paths_for_mp3,
    populate_album_track_totals,
    get_default_music_dir,
    get_cover_texture,
)
from .player import AudioPlayer


def format_time(sec: float) -> str:
    total = max(0, int(sec))
    return f"{total // 60}:{total % 60:02d}"


def format_track_number(track: Track) -> str:
    if track.track_num > 0 and track.total_tracks > 0:
        return f"{track.track_num} / {track.total_tracks}"
    if track.track_num > 0:
        return str(track.track_num)
    if track.total_tracks > 0:
        return f"0 / {track.total_tracks}"
    return ""


COLUMN_DEFS = [
    ("artist", "Artist", 165, True),
    ("title", "Song", 230, True),
    ("album", "Album", 175, True),
    ("genre", "Genre", 115, True),
    ("year", "Year", 70, False),
    ("duration", "Duration", 80, False),
    ("track_num", "Track", 95, False),
    ("bitrate", "Bit Rate", 90, False),
]


class RowItem(GObject.Object):
    is_playing_track = GObject.Property(type=bool, default=False)

    def __init__(
        self,
        artist: str = "",
        title: str = "",
        album: str = "",
        genre: str = "",
        year_text: str = "",
        duration_text: str = "",
        track_num_text: str = "",
        bitrate_text: str = "",
        is_folder: bool = False,
        item_index: int = -1,
        track: Optional[Track] = None,
        is_playing_track: bool = False,
    ):
        super().__init__(is_playing_track=is_playing_track)
        self.artist = artist
        self.title = title
        self.album = album
        self.genre = genre
        self.year_text = year_text
        self.duration_text = duration_text
        self.track_num_text = track_num_text
        self.bitrate_text = bitrate_text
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
        self._track_path_set: Set[str] = set()
        self.queue: List[Track] = []
        self.queue_index: int = -1
        self._displayed_tracks: List[Track] = []
        self._columns_by_id: Dict[str, Gtk.ColumnViewColumn] = {}
        self._col_sort_icons: Dict[str, Gtk.Image] = {}
        self._col_actions: Dict[str, Gio.SimpleAction] = {}
        self.active_track_path: Optional[str] = None
        self._syncing_nav = False
        self._scan_lock = threading.Lock()

        self.section = "songs"
        self.filter_value: Optional[str] = None
        self._nav_history: List[Tuple[str, Optional[str]]] = [("songs", None)]
        self._nav_history_idx: int = 0
        self.sort_field = self.settings.get_string("sort-field") or "artist_chronological"
        self.sort_asc = self.settings.get_boolean("sort-ascending")
        self.search_query = ""
        self._seeking = False
        self.repeat_mode: str = "off"  # "off", "album", "track"
        self.shuffle_enabled: bool = False

        valid_ids = {cid for cid, _, _, _ in COLUMN_DEFS}
        saved_vis = [cid for cid in self.settings.get_strv("visible-columns") if cid in valid_ids]
        self.visible_columns: Set[str] = set(saved_vis) if saved_vis else set(valid_ids)

        self.player = AudioPlayer()
        self.player.set_volume(self.settings.get_double("volume"))
        self.player.connect("state-changed", self._on_player_state_changed)
        self.player.connect("position-updated", self._on_player_position)
        self.player.connect("track-ended", self._on_track_ended)

        self._setup_actions()
        self._build_ui()
        self._update_sort_indicators()
        self._refresh_view()

        # Defer library scan until after first frame renders for snappy startup
        GLib.idle_add(self._schedule_initial_library_load)
        self.connect("close-request", self._on_close_request)

    def _build_columns_menu_model(self) -> Gio.Menu:
        menu = Gio.Menu()
        col_sec = Gio.Menu()
        for col_id, col_title, _, _ in COLUMN_DEFS:
            col_sec.append(col_title, f"win.toggle-col-{col_id}")
        menu.append_section("Visible Columns", col_sec)

        reset_sec = Gio.Menu()
        reset_sec.append("Reset Column Layout", "win.reset-columns")
        menu.append_section(None, reset_sec)
        return menu

    def _build_ui(self):
        self.split_view = Adw.NavigationSplitView()
        self.set_content(self.split_view)

        # --- LEFT SIDEBAR ---
        sidebar_toolbar = Adw.ToolbarView()
        sidebar_header = Adw.HeaderBar()
        sidebar_header.add_css_class("sidebar-headerbar")
        sidebar_header.set_title_widget(Gtk.Label(label="Moobius", css_classes=["title"]))

        add_btn = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add MP3 Folder or Files (Ctrl+O)")
        add_btn.connect("clicked", lambda *_: self._open_file_dialog())
        sidebar_header.pack_start(add_btn)

        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text="Main Menu")
        menu = Gio.Menu()
        menu.append("Open MP3 Files…", "win.open-files")
        menu.append("Open Music Folder…", "win.open-folder")
        menu.append("Reset Column Layout", "win.reset-columns")
        menu.append("About Moobius", "app.about")
        menu_btn.set_menu_model(menu)
        sidebar_header.pack_end(menu_btn)
        sidebar_toolbar.add_top_bar(sidebar_header)

        sidebar_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        sidebar_box.add_css_class("nautilus-sidebar")

        self.nav_list = Gtk.ListBox()
        self.nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.nav_list.add_css_class("navigation-sidebar")
        self.nav_list.connect("row-selected", self._on_nav_selected)

        nav_items = [
            ("songs", "All Songs", "folder-music-symbolic"),
            ("albums", "Albums", "media-optical-symbolic"),
            ("artists", "Artists", "avatar-default-symbolic"),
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

        # Separator line directly under Play Queue
        sidebar_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        sidebar_sep.add_css_class("sidebar-separator")
        sidebar_box.append(sidebar_sep)

        # Flexible spacer pushing album art card to the bottom of the left pane
        sidebar_spacer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        sidebar_box.append(sidebar_spacer)

        # --- NOW PLAYING ALBUM ART CARD AT BOTTOM OF SIDEBAR ---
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
        content_header.add_css_class("main-content-headerbar")
        content_header.set_centering_policy(Adw.CenteringPolicy.STRICT)

        nav_arrows_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        nav_arrows_box.add_css_class("nav-arrows-box")
        nav_arrows_box.set_margin_start(2)
        nav_arrows_box.set_valign(Gtk.Align.CENTER)

        self.back_btn = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text="Back")
        self.back_btn.add_css_class("flat")
        self.back_btn.add_css_class("nav-history-btn")
        self.back_btn.set_sensitive(False)
        self.back_btn.connect("clicked", lambda *_: self._navigate_back())

        self.forward_btn = Gtk.Button(icon_name="go-next-symbolic", tooltip_text="Forward")
        self.forward_btn.add_css_class("flat")
        self.forward_btn.add_css_class("nav-history-btn")
        self.forward_btn.set_sensitive(False)
        self.forward_btn.connect("clicked", lambda *_: self._navigate_forward())

        nav_arrows_box.append(self.back_btn)
        nav_arrows_box.append(self.forward_btn)
        content_header.pack_start(nav_arrows_box)

        # Wide search bar centered between history buttons and sort button
        search_center_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, hexpand=True)
        search_center_box.set_halign(Gtk.Align.CENTER)
        search_center_box.set_valign(Gtk.Align.CENTER)

        self.search_entry = Gtk.SearchEntry(placeholder_text="Search Library", hexpand=True)
        self.search_entry.add_css_class("nautilus-search-entry")
        self.search_entry.set_width_chars(38)
        self.search_entry.set_size_request(420, -1)
        self.search_entry.set_halign(Gtk.Align.CENTER)
        self.search_entry.set_valign(Gtk.Align.CENTER)
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.search_entry.connect("stop-search", self._on_search_stop)
        search_center_box.append(self.search_entry)
        content_header.set_title_widget(search_center_box)

        sort_btn = Gtk.MenuButton(icon_name="view-sort-descending-symbolic", tooltip_text="Sort Options")
        sort_menu = Gio.Menu()
        sort_menu.append("Artist Chronological", "win.sort::artist_chronological")
        sort_menu.append("Artist", "win.sort::artist")
        sort_menu.append("Song", "win.sort::title")
        sort_menu.append("Album", "win.sort::album")
        sort_menu.append("Genre", "win.sort::genre")
        sort_menu.append("Year", "win.sort::year")
        sort_menu.append("Duration", "win.sort::duration")
        sort_menu.append("Track", "win.sort::track_num")
        sort_menu.append("Bit Rate", "win.sort::bitrate")
        sort_menu.append("Reverse Order", "win.sort-reverse")
        sort_btn.set_menu_model(sort_menu)
        content_header.pack_end(sort_btn)

        content_toolbar.add_top_bar(content_header)

        # Shared Virtualized ListStore Model
        self.model = Gio.ListStore.new(RowItem)
        self.selection_model = Gtk.SingleSelection.new(self.model)

        # Ultra-Compact List View: Gtk.ColumnView with sticky headers, horizontal column drag, no vertical column lines
        self.column_view = Gtk.ColumnView.new(self.selection_model)
        self.column_view.set_reorderable(True)
        self.column_view.set_show_column_separators(False)
        self.column_view.set_show_row_separators(False)
        self.column_view.connect("activate", self._on_list_activate)
        self._build_columns()

        # Monitor column list order changes so horizontal dragging persists immediately
        self.column_view.get_columns().connect("items-changed", lambda *_: self._save_column_order())

        sorter = self.column_view.get_sorter()
        if sorter:
            sorter.connect("changed", self._on_column_sorter_changed)

        # Right-click context menu on column headers to add/remove columns
        self.col_header_popover = Gtk.PopoverMenu.new_from_model(self._build_columns_menu_model())
        self.col_header_popover.set_parent(self.column_view)
        self.col_header_popover.set_has_arrow(False)

        header_click = Gtk.GestureClick.new()
        header_click.set_button(Gdk.BUTTON_SECONDARY)
        header_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        header_click.connect("pressed", self._on_column_view_right_click)
        self.column_view.add_controller(header_click)

        # Horizontal drag gesture on column headers to smoothly reposition columns
        header_drag = Gtk.GestureDrag.new()
        header_drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        header_drag.connect("drag-begin", self._on_col_drag_begin)
        header_drag.connect("drag-update", self._on_col_drag_update)
        header_drag.connect("drag-end", self._on_col_drag_end)
        self.column_view.add_controller(header_drag)
        self._drag_col: Optional[Gtk.ColumnViewColumn] = None
        self._drag_start_x: float = 0.0
        self._drag_last_step: int = 0

        self.list_scrolled = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        self.list_scrolled.add_css_class("list-scrolled-window")
        self.list_scrolled.set_child(self.column_view)
        content_toolbar.set_content(self.list_scrolled)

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

        mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        mode_box.set_valign(Gtk.Align.CENTER)

        self.repeat_album_btn = Gtk.ToggleButton(
            icon_name="media-playlist-repeat-symbolic",
            tooltip_text="Repeat Album",
        )
        self.repeat_album_btn.add_css_class("flat")
        self.repeat_album_btn.add_css_class("transport-mode-btn")
        self.repeat_album_btn.connect("toggled", self._on_repeat_album_toggled)

        self.repeat_track_btn = Gtk.ToggleButton(
            icon_name="media-playlist-repeat-song-symbolic",
            tooltip_text="Repeat Track",
        )
        self.repeat_track_btn.add_css_class("flat")
        self.repeat_track_btn.add_css_class("transport-mode-btn")
        self.repeat_track_btn.connect("toggled", self._on_repeat_track_toggled)

        self.shuffle_btn = Gtk.ToggleButton(
            icon_name="media-playlist-shuffle-symbolic",
            tooltip_text="Shuffle",
        )
        self.shuffle_btn.add_css_class("flat")
        self.shuffle_btn.add_css_class("transport-mode-btn")
        self.shuffle_btn.connect("toggled", self._on_shuffle_toggled)

        mode_box.append(self.repeat_album_btn)
        mode_box.append(self.repeat_track_btn)
        mode_box.append(self.shuffle_btn)
        transport.append(mode_box)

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

        self._syncing_nav = True
        self.nav_list.select_row(self.nav_rows["songs"])
        self._syncing_nav = False

    def _make_header_widget(self, col_id: str, title: str) -> Gtk.Box:
        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        lbl = Gtk.Label(label=title, xalign=0, hexpand=True)
        icon = Gtk.Image.new_from_icon_name("pan-down-symbolic")
        icon.set_pixel_size(12)
        icon.add_css_class("sort-indicator-icon")
        icon.set_visible(False)
        hbox.append(lbl)
        hbox.append(icon)
        self._col_sort_icons[col_id] = icon
        return hbox

    def _update_sort_indicators(self):
        arrow = " ▲" if self.sort_asc else " ▼"
        for col_id, base_title, _, _ in COLUMN_DEFS:
            col = self._columns_by_id.get(col_id)
            if col is not None:
                if col_id == self.sort_field:
                    col.set_title(f"{base_title}{arrow}")
                else:
                    col.set_title(base_title)

    def _on_column_view_right_click(self, gesture, _n_press, x: float, y: float):
        picked = self.column_view.pick(x, y, Gtk.PickFlags.DEFAULT)
        in_header = y <= 34
        w = picked
        while w is not None and w != self.column_view:
            if w.get_css_name() == "header" or isinstance(w, Gtk.Button):
                in_header = True
                break
            w = w.get_parent()

        if in_header:
            rect = Gdk.Rectangle()
            rect.x = int(x)
            rect.y = int(y)
            rect.width = 1
            rect.height = 1
            self.col_header_popover.set_pointing_to(rect)
            self.col_header_popover.popup()
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def _build_columns(self):
        saved_order = list(self.settings.get_strv("column-order"))
        saved_widths = dict(self.settings.get_value("column-widths").unpack())
        def_map = {col_id: (title, width, expand) for col_id, title, width, expand in COLUMN_DEFS}

        ordered_ids = [cid for cid in saved_order if cid in def_map]
        for cid, _, _, _ in COLUMN_DEFS:
            if cid not in ordered_ids:
                ordered_ids.append(cid)

        for col_id in ordered_ids:
            col_title, default_w, can_expand = def_map[col_id]
            factory = Gtk.SignalListItemFactory()
            factory.connect("setup", self._on_col_setup, col_id)
            factory.connect("bind", self._on_col_bind, col_id)

            col = Gtk.ColumnViewColumn.new(col_title, factory)
            col.set_header_menu(None)
            col.set_id(col_id)
            col.set_resizable(True)
            col.set_expand(can_expand)
            col.set_fixed_width(saved_widths.get(col_id, default_w))
            col.set_visible(col_id in self.visible_columns)

            col_sorter = Gtk.CustomSorter.new(self._make_column_cmp(col_id))
            col.set_sorter(col_sorter)

            self.column_view.append_column(col)
            self._columns_by_id[col_id] = col

    def _attach_header_widget(self, col: Gtk.ColumnViewColumn, hdr_box: Gtk.Box) -> bool:
        # In Gtk.ColumnView, header buttons live inside the header box child of column_view
        child = self.column_view.get_first_child()
        while child is not None:
            if child.get_css_name() == "header":
                btn = child.get_first_child()
                idx = 0
                cols = self.column_view.get_columns()
                target_idx = -1
                for i in range(cols.get_n_items()):
                    if cols.get_item(i) is col:
                        target_idx = i
                        break
                while btn is not None and target_idx >= 0:
                    if isinstance(btn, Gtk.Button):
                        if idx == target_idx:
                            if hdr_box.get_parent() is None:
                                btn.set_child(hdr_box)
                            return False
                        idx += 1
                    btn = btn.get_next_sibling()
            child = child.get_next_sibling()
        return False

    def _on_toggle_column(self, action: Gio.SimpleAction, _param, col_id: str):
        current = action.get_state().get_boolean()
        new_state = not current
        if not new_state and len(self.visible_columns) <= 1:
            return
        action.set_state(GLib.Variant.new_boolean(new_state))
        if new_state:
            self.visible_columns.add(col_id)
        else:
            self.visible_columns.discard(col_id)

        col = self._columns_by_id.get(col_id)
        if col is not None:
            col.set_visible(new_state)

        self.settings.set_strv("visible-columns", [cid for cid, _, _, _ in COLUMN_DEFS if cid in self.visible_columns])

    def _make_column_cmp(self, col_id: str):
        def _cmp(a: RowItem, b: RowItem, _data=None) -> int:
            if a.is_folder or b.is_folder:
                va, vb = a.title.lower(), b.title.lower()
            elif col_id == "artist":
                va, vb = a.artist.lower(), b.artist.lower()
            elif col_id == "title":
                va, vb = a.title.lower(), b.title.lower()
            elif col_id == "album":
                va, vb = a.album.lower(), b.album.lower()
            elif col_id == "genre":
                va, vb = a.genre.lower(), b.genre.lower()
            elif col_id == "year":
                va, vb = (a.track.year if a.track else 0), (b.track.year if b.track else 0)
            elif col_id == "duration":
                va, vb = (a.track.duration if a.track else 0.0), (b.track.duration if b.track else 0.0)
            elif col_id == "track_num":
                va, vb = (a.track.track_num if a.track else 0), (b.track.track_num if b.track else 0)
            elif col_id == "bitrate":
                va, vb = (a.track.bitrate if a.track else 0), (b.track.bitrate if b.track else 0)
            else:
                va, vb = a.title.lower(), b.title.lower()
            return -1 if va < vb else (1 if va > vb else 0)
        return _cmp

    def _on_column_sorter_changed(self, sorter, _change):
        primary = sorter.get_primary_sort_column()
        if primary is not None:
            col_id = primary.get_id()
            order = sorter.get_primary_sort_order()
            if col_id:
                self.sort_field = col_id
                self.sort_asc = (order == Gtk.SortType.ASCENDING)
                self.settings.set_string("sort-field", self.sort_field)
                self.settings.set_boolean("sort-ascending", self.sort_asc)
                self._update_sort_indicators()
                self._refresh_view()

    def _reset_columns(self):
        while self.column_view.get_columns().get_n_items() > 0:
            col = self.column_view.get_columns().get_item(0)
            self.column_view.remove_column(col)
        self._columns_by_id.clear()
        self._col_sort_icons.clear()
        self.settings.reset("column-order")
        self.settings.reset("column-widths")
        self.settings.reset("visible-columns")
        self.visible_columns = {cid for cid, _, _, _ in COLUMN_DEFS}
        for col_id, act in self._col_actions.items():
            act.set_state(GLib.Variant.new_boolean(True))
        self._build_columns()
        self._update_sort_indicators()

    def _save_column_order(self):
        cols = self.column_view.get_columns()
        order = []
        for i in range(cols.get_n_items()):
            col = cols.get_item(i)
            cid = col.get_id()
            if cid:
                order.append(cid)
        if order:
            self.settings.set_strv("column-order", order)

    def _save_column_state(self):
        cols = self.column_view.get_columns()
        order = []
        widths = {}
        for i in range(cols.get_n_items()):
            col = cols.get_item(i)
            cid = col.get_id()
            if cid:
                order.append(cid)
                w = col.get_fixed_width()
                if w > 0:
                    widths[cid] = w
        if order:
            self.settings.set_strv("column-order", order)
        if widths:
            self.settings.set_value("column-widths", GLib.Variant("a{si}", widths))
        self.settings.set_strv("visible-columns", [cid for cid, _, _, _ in COLUMN_DEFS if cid in self.visible_columns])

    def _on_col_setup(self, _factory, list_item, col_id: str):
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        box.set_margin_start(4)
        box.set_margin_end(4)
        box.set_margin_top(0)
        box.set_margin_bottom(0)

        if col_id == "title":
            folder_icon = Gtk.Image.new_from_icon_name("folder-music-symbolic")
            folder_icon.set_pixel_size(14)
            lbl = Gtk.Label(xalign=0, hexpand=True, ellipsize=3)
            box.append(folder_icon)
            box.append(lbl)
            list_item.set_child(box)
            list_item._cell = (folder_icon, lbl)
        else:
            right_align = col_id in ("year", "duration", "track_num", "bitrate")
            lbl = Gtk.Label(xalign=1.0 if right_align else 0.0, hexpand=True, ellipsize=3)
            if right_align:
                lbl.add_css_class("numeric")
            if col_id in ("genre", "year", "track_num", "bitrate"):
                lbl.add_css_class("dim-label")
            box.append(lbl)
            list_item.set_child(box)
            list_item._cell = lbl

    def _set_row_playing_highlight(self, list_item, active: bool):
        row = list_item.get_child().get_parent() if list_item.get_child() else None
        if row is not None:
            if active:
                row.add_css_class("playing-row")
            else:
                row.remove_css_class("playing-row")

    def _on_col_bind(self, _factory, list_item, col_id: str):
        item: RowItem = list_item.get_item()
        is_playing = bool(item.is_playing_track)
        self._set_row_playing_highlight(list_item, is_playing)

        if col_id == "title":
            folder_icon, lbl = list_item._cell
            folder_icon.set_visible(item.is_folder)
            lbl.set_label(item.title)
            if is_playing:
                lbl.add_css_class("playing-label")
            else:
                lbl.remove_css_class("playing-label")
            return

        lbl: Gtk.Label = list_item._cell
        val_map = {
            "artist": item.artist,
            "album": item.album,
            "genre": item.genre,
            "year": item.year_text,
            "duration": item.duration_text,
            "track_num": item.track_num_text,
            "bitrate": item.bitrate_text,
        }
        lbl.set_label(val_map.get(col_id, ""))
        if is_playing:
            lbl.add_css_class("playing-label")
        else:
            lbl.remove_css_class("playing-label")

    def _update_playing_highlight_in_model(self):
        for i in range(self.model.get_n_items()):
            item: RowItem = self.model.get_item(i)
            should_highlight = bool(
                self.active_track_path
                and item.track
                and not item.is_folder
                and item.track.path == self.active_track_path
            )
            if item.is_playing_track != should_highlight:
                item.is_playing_track = should_highlight

    def _on_list_activate(self, _view, position: int):
        item: RowItem = self.model.get_item(position)
        if not item:
            return
        if item.is_folder:
            self._navigate(self.section, item.title)
        elif item.item_index >= 0:
            self._start_playback_from_displayed(item.item_index)

    def _setup_actions(self):
        open_files_act = Gio.SimpleAction.new("open-files", None)
        open_files_act.connect("activate", lambda *_: self._open_file_dialog())
        self.add_action(open_files_act)

        open_folder_act = Gio.SimpleAction.new("open-folder", None)
        open_folder_act.connect("activate", lambda *_: self._open_folder_dialog())
        self.add_action(open_folder_act)

        reset_cols_act = Gio.SimpleAction.new("reset-columns", None)
        reset_cols_act.connect("activate", lambda *_: self._reset_columns())
        self.add_action(reset_cols_act)

        focus_search_act = Gio.SimpleAction.new("focus-search", None)
        focus_search_act.connect("activate", lambda *_: self.search_entry.grab_focus())
        self.add_action(focus_search_act)

        sort_act = Gio.SimpleAction.new("sort", GLib.VariantType.new("s"))
        sort_act.connect("activate", self._on_sort_action)
        self.add_action(sort_act)

        rev_act = Gio.SimpleAction.new("sort-reverse", None)
        rev_act.connect("activate", lambda *_: self._toggle_sort_order())
        self.add_action(rev_act)

        for col_id, _, _, _ in COLUMN_DEFS:
            is_vis = col_id in self.visible_columns
            act = Gio.SimpleAction.new_stateful(
                f"toggle-col-{col_id}",
                None,
                GLib.Variant.new_boolean(is_vis),
            )
            act.connect("activate", self._on_toggle_column, col_id)
            self.add_action(act)
            self._col_actions[col_id] = act

        app = self.get_application()
        if app:
            app.set_accels_for_action("win.open-files", ["<Primary>o"])
            app.set_accels_for_action("win.focus-search", ["<Primary>f"])

    def _schedule_initial_library_load(self) -> bool:
        saved = list(self.settings.get_strv("music-folders"))
        default_dir = get_default_music_dir()
        if default_dir and default_dir not in saved:
            saved.append(default_dir)
        if saved:
            self.import_paths(saved, persist=False, background=True)
        return False

    def _consume_scanned_batch(self, batch: List[Track]):
        added = False
        with self._scan_lock:
            for t in batch:
                if t.path not in self._track_path_set:
                    self._track_path_set.add(t.path)
                    self.tracks.append(t)
                    added = True
            if added:
                populate_album_track_totals(self.tracks)
        if added:
            self._refresh_view()

    def import_paths(self, paths: List[str], persist: bool = True, background: bool = False):
        if persist:
            saved = set(self.settings.get_strv("music-folders"))
            for p in paths:
                saved.add(p)
            self.settings.set_strv("music-folders", sorted(saved))

        def _on_batch_ui(batch: List[Track]) -> bool:
            self._consume_scanned_batch(batch)
            return False

        def _worker():
            scan_paths_for_mp3(
                paths,
                on_batch=lambda b: GLib.idle_add(_on_batch_ui, b),
            )

        if background:
            threading.Thread(target=_worker, daemon=True).start()
        else:
            found = scan_paths_for_mp3(paths)
            if found:
                self._consume_scanned_batch(found)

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
            self.import_paths([p for p in paths if p], persist=False, background=True)
        except Exception:
            pass

    def _open_folder_dialog(self):
        dialog = Gtk.FileDialog(title="Select Music Folder")
        dialog.select_folder(self, None, self._on_folder_chosen)

    def _on_folder_chosen(self, dialog, result):
        try:
            folder = dialog.select_folder_finish(result)
            if folder and folder.get_path():
                self.import_paths([folder.get_path()], persist=True, background=True)
        except Exception:
            pass

    def _sync_nav_buttons(self):
        if hasattr(self, "back_btn"):
            self.back_btn.set_sensitive(self._nav_history_idx > 0)
        if hasattr(self, "forward_btn"):
            self.forward_btn.set_sensitive(self._nav_history_idx + 1 < len(self._nav_history))

    def _record_nav_state(self, section: str, filter_value: Optional[str]):
        target = (section, filter_value)
        if self._nav_history and self._nav_history[self._nav_history_idx] == target:
            self._sync_nav_buttons()
            return
        self._nav_history = self._nav_history[: self._nav_history_idx + 1]
        self._nav_history.append(target)
        self._nav_history_idx = len(self._nav_history) - 1
        self._sync_nav_buttons()

    def _apply_nav_state(self, section: str, filter_value: Optional[str]):
        self.section = section
        self.filter_value = filter_value
        if section in self.nav_rows:
            self._syncing_nav = True
            self.nav_list.select_row(self.nav_rows[section])
            self._syncing_nav = False
        self._refresh_view()
        self._sync_nav_buttons()

    def _navigate_back(self):
        if self._nav_history_idx > 0:
            self._nav_history_idx -= 1
            sec, fval = self._nav_history[self._nav_history_idx]
            self._apply_nav_state(sec, fval)

    def _navigate_forward(self):
        if self._nav_history_idx + 1 < len(self._nav_history):
            self._nav_history_idx += 1
            sec, fval = self._nav_history[self._nav_history_idx]
            self._apply_nav_state(sec, fval)

    def _navigate(self, section: str, filter_value: Optional[str]):
        self._record_nav_state(section, filter_value)
        self._apply_nav_state(section, filter_value)

    def _on_nav_selected(self, _listbox, row):
        if self._syncing_nav or row is None:
            return
        self.section = row.section_key
        self.filter_value = None
        self._record_nav_state(self.section, self.filter_value)
        self._refresh_view()

    def _on_sort_action(self, _action, param):
        field = param.get_string()
        if self.sort_field == field:
            self.sort_asc = not self.sort_asc
        else:
            self.sort_field = field
            self.sort_asc = True
        self.settings.set_string("sort-field", self.sort_field)
        self.settings.set_boolean("sort-ascending", self.sort_asc)
        self._update_sort_indicators()
        self._refresh_view()

    def _toggle_sort_order(self):
        self.sort_asc = not self.sort_asc
        self.settings.set_boolean("sort-ascending", self.sort_asc)
        self._update_sort_indicators()
        self._refresh_view()

    def _on_search_changed(self, entry):
        self.search_query = entry.get_text().strip().lower()
        self._refresh_view()

    def _on_search_stop(self, entry):
        entry.set_text("")
        self.search_query = ""
        self._refresh_view()

    def _sorted_tracks(self, items: List[Track]) -> List[Track]:
        q = self.search_query
        if q:
            items = [t for t in items if q in t._search_blob]
        key_fn = {
            "artist_chronological": lambda t: t._artist_chronological_key,
            "artist": lambda t: t._artist_key,
            "title": lambda t: t._title_key,
            "album": lambda t: t._album_key,
            "genre": lambda t: t._genre_key,
            "year": lambda t: t._year_key,
            "duration": lambda t: t.duration,
            "track_num": lambda t: t.track_num,
            "bitrate": lambda t: t.bitrate,
        }.get(self.sort_field, lambda t: t._artist_chronological_key)
        return sorted(items, key=key_fn, reverse=not self.sort_asc)

    def _find_header_button_at(self, x: float, y: float) -> Optional[Tuple[int, Gtk.ColumnViewColumn]]:
        if y > 36:
            return None
        child = self.column_view.get_first_child()
        while child is not None:
            if child.get_css_name() == "header":
                btn = child.get_first_child()
                vis_idx = 0
                while btn is not None:
                    if isinstance(btn, Gtk.Button) and btn.get_visible():
                        ok, rect = btn.compute_bounds(self.column_view)
                        if ok and rect.get_x() <= x <= rect.get_x() + rect.get_width():
                            # Map visible header index to model column index
                            cols = self.column_view.get_columns()
                            seen_vis = 0
                            for i in range(cols.get_n_items()):
                                c = cols.get_item(i)
                                if c.get_visible():
                                    if seen_vis == vis_idx:
                                        return (i, c)
                                    seen_vis += 1
                        vis_idx += 1
                    btn = btn.get_next_sibling()
            child = child.get_next_sibling()
        return None

    def _on_col_drag_begin(self, gesture, start_x: float, start_y: float):
        found = self._find_header_button_at(start_x, start_y)
        if found is not None:
            _idx, col = found
            self._drag_col = col
            self._drag_start_x = start_x
            self._drag_last_step = 0
        else:
            self._drag_col = None

    def _on_col_drag_update(self, _gesture, offset_x: float, _offset_y: float):
        if self._drag_col is None:
            return
        col_w = max(40, self._drag_col.get_fixed_width())
        step = int(offset_x / (col_w * 0.65))
        if step == self._drag_last_step:
            return
        delta = step - self._drag_last_step
        self._drag_last_step = step

        cols = self.column_view.get_columns()
        n = cols.get_n_items()
        cur_idx = -1
        for i in range(n):
            if cols.get_item(i) is self._drag_col:
                cur_idx = i
                break
        if cur_idx < 0:
            return
        target_idx = max(0, min(n - 1, cur_idx + delta))
        if target_idx != cur_idx:
            self.column_view.remove_column(self._drag_col)
            self.column_view.insert_column(target_idx, self._drag_col)
            self._save_column_order()

    def _on_col_drag_end(self, _gesture, _offset_x: float, _offset_y: float):
        self._drag_col = None
        self._drag_start_x = 0.0
        self._drag_last_step = 0
        self._save_column_order()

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
        row_items: List[RowItem] = []

        if self.section in ("albums", "artists", "years") and self.filter_value is None:
            groups = {}
            for t in self.tracks:
                k = t.album if self.section == "albums" else (t.artist if self.section == "artists" else str(t.year or "Unknown"))
                if self.search_query and self.search_query not in k.lower():
                    continue
                groups.setdefault(k, []).append(t)

            sorted_keys = sorted(groups.keys(), reverse=not self.sort_asc)
            self._displayed_tracks = []
            for k in sorted_keys:
                cnt = len(groups[k])
                row_items.append(
                    RowItem(
                        title=k,
                        artist=f"{cnt} tracks",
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
                is_playing_item = bool(self.active_track_path and track.path == self.active_track_path)
                row_items.append(
                    RowItem(
                        artist=track.artist,
                        title=track.title,
                        album=track.album,
                        genre=track.genre,
                        year_text=str(track.year) if track.year else "",
                        duration_text=format_time(track.duration),
                        track_num_text=format_track_number(track),
                        bitrate_text=f"{track.bitrate} kbps" if track.bitrate else "",
                        is_folder=False,
                        item_index=idx,
                        track=track,
                        is_playing_track=is_playing_item,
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
            self.active_track_path = track.path
            self._update_playing_highlight_in_model()
            self.player.load_and_play(track)
            self._update_now_playing_card(track)

    def _on_repeat_album_toggled(self, btn: Gtk.ToggleButton):
        if btn.get_active():
            if self.repeat_track_btn.get_active():
                self.repeat_track_btn.set_active(False)
            self.repeat_mode = "album"
        elif self.repeat_mode == "album":
            self.repeat_mode = "off"

    def _on_repeat_track_toggled(self, btn: Gtk.ToggleButton):
        if btn.get_active():
            if self.repeat_album_btn.get_active():
                self.repeat_album_btn.set_active(False)
            self.repeat_mode = "track"
        elif self.repeat_mode == "track":
            self.repeat_mode = "off"

    def _on_shuffle_toggled(self, btn: Gtk.ToggleButton):
        self.shuffle_enabled = btn.get_active()

    def _album_indices_in_queue(self, track: Track) -> List[int]:
        alb = (track.album or "").lower()
        art = (track.artist or "").lower()
        indices = [
            i for i, t in enumerate(self.queue)
            if (t.album or "").lower() == alb and (t.artist or "").lower() == art
        ]
        return indices if indices else list(range(len(self.queue)))

    def play_next(self, auto_advance: bool = False):
        if not self.queue:
            return
        if auto_advance and self.repeat_mode == "track" and 0 <= self.queue_index < len(self.queue):
            self._play_queue_index(self.queue_index)
            return

        if self.shuffle_enabled:
            import random
            pool = (
                self._album_indices_in_queue(self.queue[self.queue_index])
                if (self.repeat_mode == "album" and 0 <= self.queue_index < len(self.queue))
                else list(range(len(self.queue)))
            )
            candidates = [i for i in pool if i != self.queue_index] or pool
            self._play_queue_index(random.choice(candidates))
            return

        if self.repeat_mode == "album" and 0 <= self.queue_index < len(self.queue):
            alb_indices = self._album_indices_in_queue(self.queue[self.queue_index])
            if self.queue_index in alb_indices:
                pos = alb_indices.index(self.queue_index)
                next_pos = (pos + 1) % len(alb_indices)
                self._play_queue_index(alb_indices[next_pos])
                return

        if self.queue_index + 1 < len(self.queue):
            self._play_queue_index(self.queue_index + 1)

    def play_previous(self):
        if not self.queue:
            return
        if self.repeat_mode == "album" and 0 <= self.queue_index < len(self.queue):
            alb_indices = self._album_indices_in_queue(self.queue[self.queue_index])
            if self.queue_index in alb_indices:
                pos = alb_indices.index(self.queue_index)
                prev_pos = (pos - 1) % len(alb_indices)
                self._play_queue_index(alb_indices[prev_pos])
                return
        if self.queue_index > 0:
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
        if self.player.current_track:
            self.active_track_path = self.player.current_track.path
            self._update_playing_highlight_in_model()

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
        self.play_next(auto_advance=True)

    def _on_close_request(self, *_args):
        w, h = self.get_default_size()
        self.settings.set_int("window-width", w)
        self.settings.set_int("window-height", h)
        self._save_column_state()
        self.player.stop()
        return False
