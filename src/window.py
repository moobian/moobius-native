from typing import Any, Dict, List, Optional, Set, Tuple
import gc
import threading
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")

from gi.repository import Gtk, Adw, Gio, GLib, GObject, Gdk, Pango, PangoCairo
from .library import (
    Track,
    scan_paths_for_mp3,
    populate_album_track_totals,
    get_default_music_dir,
    get_cover_texture,
    clear_texture_cache,
    trim_texture_cache,
    set_texture_cache_limit,
    GRID_TEXTURE_CACHE,
    DEFAULT_TEXTURE_CACHE,
    load_playlists,
    save_playlists,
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
    playback_state = GObject.Property(type=str, default="none")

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
        playback_state: str = "none",
    ):
        super().__init__(playback_state=playback_state)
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




class AlbumGridItem(GObject.Object):
    playback_state = GObject.Property(type=str, default="none")

    def __init__(
        self,
        album: str,
        artist: str,
        year: int,
        tracks: List[Track],
        cover_path: Optional[str] = None,
        playback_state: str = "none",
    ):
        super().__init__(playback_state=playback_state)
        self.album = album
        self.artist = artist
        self.year = year
        self.tracks = tracks
        self.cover_path = cover_path




class ArtistListItem(GObject.Object):
    def __init__(self, artist: str, album_count: int, track_count: int):
        super().__init__()
        self.artist = artist
        self.album_count = album_count
        self.track_count = track_count




class RollingTrackLabel(Gtk.DrawingArea):
    """Smoothly rolling horizontal text label for artist, track, and album."""

    def __init__(self, text: str = "No Track Playing"):
        super().__init__()
        self._text = text or "No Track Playing"
        self._scroll_offset = 0.0
        self._timer_id = 0
        self._gap = 44.0
        self.set_hexpand(True)
        self.set_vexpand(False)
        self.set_size_request(120, 26)
        self.add_css_class("mini-player-rolling-text")
        self.set_draw_func(self._on_draw)
        self.connect("unrealize", self._on_unrealize)

    def set_track_info(self, artist: str = "", title: str = "", album: str = ""):
        parts = [p.strip() for p in (artist, title, album) if p and p.strip()]
        new_text = "  •  ".join(parts) if parts else "No Track Playing"
        if new_text != self._text:
            self._text = new_text
            self._scroll_offset = 0.0
            self.queue_draw()

    def _measure_text_width(self) -> Tuple[int, int]:
        layout = self.create_pango_layout(self._text)
        ink_rect, logical_rect = layout.get_pixel_extents()
        return max(1, logical_rect.width), max(1, logical_rect.height)

    def _ensure_timer(self, needs_scroll: bool):
        if needs_scroll and self._timer_id == 0:
            self._timer_id = GLib.timeout_add(30, self._on_tick)
        elif not needs_scroll and self._timer_id != 0:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0
            self._scroll_offset = 0.0

    def _on_tick(self) -> bool:
        alloc_w = self.get_width()
        text_w, _text_h = self._measure_text_width()
        if alloc_w <= 0 or text_w <= alloc_w:
            self._scroll_offset = 0.0
            self._timer_id = 0
            self.queue_draw()
            return False
        cycle_w = text_w + self._gap
        self._scroll_offset = (self._scroll_offset + 1.1) % cycle_w
        self.queue_draw()
        return True

    def _on_draw(self, _area, cr, width: int, height: int):
        layout = self.create_pango_layout(self._text)
        _ink, logical = layout.get_pixel_extents()
        text_w = logical.width
        text_h = logical.height
        y = max(0.0, (height - text_h) / 2.0)

        fg = self.get_color()
        cr.set_source_rgba(fg.red, fg.green, fg.blue, fg.alpha)

        cr.rectangle(0, 0, width, height)
        cr.clip()

        if text_w <= width:
            self._ensure_timer(False)
            x = max(0.0, (width - text_w) / 2.0)
            cr.move_to(x, y)
            PangoCairo.show_layout(cr, layout)
        else:
            self._ensure_timer(True)
            cycle_w = text_w + self._gap
            x = -self._scroll_offset
            while x < width:
                cr.move_to(x, y)
                PangoCairo.show_layout(cr, layout)
                x += cycle_w

    def _on_unrealize(self, *_args):
        if self._timer_id != 0:
            GLib.source_remove(self._timer_id)
            self._timer_id = 0


class MiniPlayerWindow(Gtk.Window):
    """Compact 500x100px mini-player window with horizontal expansion and uninterrupted playback."""

    def __init__(
        self,
        application: Adw.Application,
        player: AudioPlayer,
        tracks: List[Track],
        queue: List[Track],
        queue_index: int,
        active_track_path: Optional[str],
        playlists: Dict[str, List[str]],
        repeat_mode: str = "off",
        shuffle_enabled: bool = False,
        show_remaining_time: bool = False,
        last_pos: float = 0.0,
        last_dur: float = 0.0,
        **kwargs,
    ):
        super().__init__(application=application, **kwargs)
        self.settings = Gio.Settings.new("io.github.moobius.Player")
        self.player = player
        self.tracks = tracks
        self.queue = queue
        self.queue_index = queue_index
        self.active_track_path = active_track_path
        self.playlists = playlists
        self.repeat_mode = repeat_mode
        self.shuffle_enabled = shuffle_enabled
        self.show_remaining_time = show_remaining_time
        self._last_pos = last_pos
        self._last_dur = last_dur
        self._seeking = False
        self._returning_to_main = False
        self._quitting_app = False

        self.set_title("Moobius Mini Player")
        self.set_default_size(500, 100)
        self.set_size_request(500, 100)
        self.set_resizable(True)
        self.add_css_class("mini-player-window")
        self.connect("realize", self._on_realize_constraints)

        empty_titlebar = Gtk.Box()
        empty_titlebar.set_visible(False)
        self.set_titlebar(empty_titlebar)

        root_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        root_box.add_css_class("mini-player-body")
        root_box.set_hexpand(True)
        root_box.set_vexpand(True)

        # Compact left pane: back/play-pause/next buttons above volume slider
        self.left_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.left_pane.add_css_class("mini-player-controls-pane")
        self.left_pane.set_valign(Gtk.Align.END)
        self.left_pane.set_hexpand(False)
        self.left_pane.set_size_request(112, -1)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        btn_row.set_halign(Gtk.Align.CENTER)
        btn_row.set_valign(Gtk.Align.CENTER)

        self.prev_btn = Gtk.Button(icon_name="media-skip-backward-symbolic", tooltip_text="Previous Track")
        self.prev_btn.add_css_class("flat")
        self.prev_btn.add_css_class("mini-player-transport-btn")
        self.prev_btn.connect("clicked", lambda *_: self.play_previous())

        init_icon = "media-playback-pause-symbolic" if self.player.is_playing else "media-playback-start-symbolic"
        self.play_btn = Gtk.Button(icon_name=init_icon, tooltip_text="Play / Pause")
        self.play_btn.add_css_class("suggested-action")
        self.play_btn.add_css_class("circular")
        self.play_btn.add_css_class("mini-player-play-btn")
        self.play_btn.connect("clicked", lambda *_: self.player.toggle_play_pause())

        self.next_btn = Gtk.Button(icon_name="media-skip-forward-symbolic", tooltip_text="Next Track")
        self.next_btn.add_css_class("flat")
        self.next_btn.add_css_class("mini-player-transport-btn")
        self.next_btn.connect("clicked", lambda *_: self.play_next())

        btn_row.append(self.prev_btn)
        btn_row.append(self.play_btn)
        btn_row.append(self.next_btn)
        self.left_pane.append(btn_row)

        vol_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        vol_row.add_css_class("mini-player-bottom-row")
        vol_row.set_halign(Gtk.Align.FILL)
        vol_row.set_valign(Gtk.Align.CENTER)
        vol_icon = Gtk.Image.new_from_icon_name("audio-volume-high-symbolic")
        vol_icon.set_pixel_size(12)
        vol_icon.set_valign(Gtk.Align.CENTER)
        self.vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.02)
        self.vol_scale.add_css_class("volume-control-scale")
        self.vol_scale.add_css_class("mini-player-scale")
        self.vol_scale.add_css_class("mini-player-vol-scale")
        self.vol_scale.set_draw_value(False)
        self.vol_scale.set_hexpand(False)
        self.vol_scale.set_size_request(82, -1)
        self.vol_scale.set_valign(Gtk.Align.CENTER)
        self.vol_scale.set_value(self.settings.get_double("volume"))
        self.vol_scale.connect("value-changed", self._on_volume_changed)
        vol_row.append(vol_icon)
        vol_row.append(self.vol_scale)
        self.left_pane.append(vol_row)

        # Right remaining space: rolling artist/track/album text above elapsed/scrubber/total
        right_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        right_pane.set_hexpand(True)
        right_pane.set_valign(Gtk.Align.END)

        cur_track = self.player.current_track
        if cur_track is None and self.active_track_path:
            cur_track = next((t for t in self.tracks if t.path == self.active_track_path), None)

        self.rolling_label = RollingTrackLabel()
        self.rolling_label.set_valign(Gtk.Align.CENTER)
        if cur_track is not None:
            self.rolling_label.set_track_info(cur_track.artist, cur_track.title, cur_track.album)
            if self._last_dur <= 0 and cur_track.duration > 0:
                self._last_dur = cur_track.duration
        right_pane.append(self.rolling_label)

        scrub_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        scrub_row.add_css_class("mini-player-bottom-row")
        scrub_row.set_hexpand(True)
        scrub_row.set_valign(Gtk.Align.CENTER)

        self.elapsed_lbl = Gtk.Label(label="0:00", width_chars=5)
        self.elapsed_lbl.add_css_class("numeric")
        self.elapsed_lbl.set_valign(Gtk.Align.CENTER)

        self.scrub_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, max(1.0, self._last_dur), 1)
        self.scrub_scale.add_css_class("track-scrub-scale")
        self.scrub_scale.add_css_class("mini-player-scale")
        self.scrub_scale.set_draw_value(False)
        self.scrub_scale.set_hexpand(True)
        self.scrub_scale.set_valign(Gtk.Align.CENTER)
        if self._last_dur > 0:
            self.scrub_scale.set_range(0, self._last_dur)
            self.scrub_scale.set_value(self._last_pos)
        self.scrub_scale.connect("change-value", self._on_scrub_change_value)

        self.duration_lbl = Gtk.Label(label="0:00", width_chars=6)
        self.duration_lbl.add_css_class("numeric")
        self.duration_lbl.add_css_class("elapsed-toggle-label")
        self.duration_lbl.set_tooltip_text("Click to toggle Total / Remaining time")
        self.duration_lbl.set_valign(Gtk.Align.CENTER)
        duration_click = Gtk.GestureClick.new()
        duration_click.set_button(Gdk.BUTTON_PRIMARY)
        duration_click.connect("pressed", self._on_duration_clicked)
        self.duration_lbl.add_controller(duration_click)

        mini_mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        mini_mode_box.set_valign(Gtk.Align.CENTER)

        self.repeat_album_btn = Gtk.ToggleButton(
            icon_name="media-playlist-repeat-symbolic",
            tooltip_text="Repeat Album",
            active=(self.repeat_mode == "album"),
        )
        self.repeat_album_btn.add_css_class("flat")
        self.repeat_album_btn.add_css_class("transport-mode-btn")
        self.repeat_album_btn.add_css_class("mini-player-mode-btn")
        self.repeat_album_btn.connect("toggled", self._on_repeat_album_toggled)

        self.repeat_track_btn = Gtk.ToggleButton(
            icon_name="media-playlist-repeat-song-symbolic",
            tooltip_text="Repeat Track",
            active=(self.repeat_mode == "track"),
        )
        self.repeat_track_btn.add_css_class("flat")
        self.repeat_track_btn.add_css_class("transport-mode-btn")
        self.repeat_track_btn.add_css_class("mini-player-mode-btn")
        self.repeat_track_btn.connect("toggled", self._on_repeat_track_toggled)

        self.shuffle_btn = Gtk.ToggleButton(
            icon_name="media-playlist-shuffle-symbolic",
            tooltip_text="Shuffle",
            active=self.shuffle_enabled,
        )
        self.shuffle_btn.add_css_class("flat")
        self.shuffle_btn.add_css_class("transport-mode-btn")
        self.shuffle_btn.add_css_class("mini-player-mode-btn")
        self.shuffle_btn.connect("toggled", self._on_shuffle_toggled)

        mini_mode_box.append(self.repeat_album_btn)
        mini_mode_box.append(self.repeat_track_btn)
        mini_mode_box.append(self.shuffle_btn)

        scrub_row.append(self.elapsed_lbl)
        scrub_row.append(self.scrub_scale)
        scrub_row.append(self.duration_lbl)
        scrub_row.append(mini_mode_box)
        right_pane.append(scrub_row)

        top_row_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
        top_row_group.add_widget(btn_row)
        top_row_group.add_widget(self.rolling_label)

        bottom_row_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
        bottom_row_group.add_widget(vol_row)
        bottom_row_group.add_widget(scrub_row)

        root_box.append(self.left_pane)
        root_box.append(right_pane)

        overlay = Gtk.Overlay()
        overlay.set_child(root_box)

        close_btn = Gtk.Button(icon_name="window-close-symbolic", tooltip_text="Close Mini Player")
        close_btn.add_css_class("flat")
        close_btn.add_css_class("circular")
        close_btn.add_css_class("mini-player-close-btn")
        close_btn.set_halign(Gtk.Align.END)
        close_btn.set_valign(Gtk.Align.START)
        close_btn.set_margin_top(4)
        close_btn.set_margin_end(4)
        close_btn.connect("clicked", lambda *_: self.close())
        overlay.add_overlay(close_btn)

        win_handle = Gtk.WindowHandle()
        win_handle.set_child(overlay)
        self.set_child(win_handle)

        shortcut_ctrl = Gtk.ShortcutController()
        shortcut_ctrl.set_scope(Gtk.ShortcutScope.MANAGED)
        shortcut_ctrl.add_shortcut(
            Gtk.Shortcut.new(
                Gtk.ShortcutTrigger.parse_string("<Primary>m"),
                Gtk.CallbackAction.new(lambda *_: (self.close(), True)[1]),
            )
        )
        self.add_controller(shortcut_ctrl)

        self.connect("notify::default-width", self._on_width_changed)
        self.connect("close-request", self._on_close_request)

        self._sig_state = self.player.connect("state-changed", self._on_player_state_changed)
        self._sig_pos = self.player.connect("position-updated", self._on_player_position)
        self._sig_end = self.player.connect("track-ended", self._on_track_ended)

        self._update_time_labels()
        self._sync_left_third_width()

    def _on_realize_constraints(self, *_args):
        surface = self.get_surface()
        if surface is not None and hasattr(surface, "set_size_constraints"):
            try:
                surface.set_size_constraints(500, 100, 1200, 100)
            except Exception:
                pass
        elif surface is not None:
            try:
                from gi.repository import GdkX11
                if isinstance(surface, GdkX11.X11Surface):
                    surface.set_size_hints(500, 100, 1200, 100)
            except Exception:
                pass

    def _sync_left_third_width(self):
        w = self.get_width()
        if w <= 0:
            w = self.get_default_size()[0]
        left_w = max(112, min(140, int(w * 0.23)))
        self.left_pane.set_size_request(left_w, -1)

    def _on_width_changed(self, *_args):
        w = self.get_default_size()[0]
        if w > 1200:
            self.set_default_size(1200, 100)
        elif w > 0 and w < 500:
            self.set_default_size(500, 100)
        self._sync_left_third_width()

    def _disconnect_player_signals(self):
        for sid in (self._sig_state, self._sig_pos, self._sig_end):
            if sid:
                try:
                    self.player.disconnect(sid)
                except Exception:
                    pass
        self._sig_state = 0
        self._sig_pos = 0
        self._sig_end = 0

    def _on_player_state_changed(self, _player, is_playing: bool):
        icon_name = "media-playback-pause-symbolic" if is_playing else "media-playback-start-symbolic"
        self.play_btn.set_icon_name(icon_name)
        track = self.player.current_track
        if track is not None:
            self.active_track_path = track.path
            self.rolling_label.set_track_info(track.artist, track.title, track.album)

    def _on_player_position(self, _player, pos: float, dur: float):
        self._last_pos = pos
        self._last_dur = dur
        self._update_time_labels()
        if not self._seeking and dur > 0:
            self.scrub_scale.set_range(0, dur)
            self.scrub_scale.set_value(pos)

    def _update_time_labels(self):
        self.elapsed_lbl.set_label(format_time(self._last_pos))
        if self.show_remaining_time and self._last_dur > 0:
            rem = max(0.0, self._last_dur - self._last_pos)
            self.duration_lbl.set_label(f"-{format_time(rem)}")
        else:
            self.duration_lbl.set_label(format_time(self._last_dur))

    def _on_duration_clicked(self, _gesture, _n_press, _x: float, _y: float):
        self.show_remaining_time = not self.show_remaining_time
        self._update_time_labels()

    def _on_scrub_change_value(self, _scale, _scroll, value: float):
        self.player.seek(value)
        return False

    def _on_volume_changed(self, scale):
        val = scale.get_value()
        self.player.set_volume(val)
        self.settings.set_double("volume", val)

    def _play_queue_index(self, index: int):
        if 0 <= index < len(self.queue):
            self.queue_index = index
            track = self.queue[index]
            self.active_track_path = track.path
            self.rolling_label.set_track_info(track.artist, track.title, track.album)
            self.player.load_and_play(track)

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
                self._play_queue_index(alb_indices[(pos + 1) % len(alb_indices)])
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
                self._play_queue_index(alb_indices[(pos - 1) % len(alb_indices)])
                return
        if self.queue_index > 0:
            self._play_queue_index(self.queue_index - 1)

    def _on_track_ended(self, _player):
        self.play_next(auto_advance=True)

    def _on_close_request(self, *_args):
        self._disconnect_player_signals()
        app = self.get_application()
        if app is not None and not getattr(app, "_quitting", False) and not self._quitting_app:
            main_win = MoobiusWindow(
                application=app,
                existing_player=self.player,
                initial_tracks=self.tracks,
                initial_queue=self.queue,
                initial_queue_index=self.queue_index,
                initial_active_track_path=self.active_track_path,
                initial_playlists=self.playlists,
                initial_repeat_mode=self.repeat_mode,
                initial_shuffle_enabled=self.shuffle_enabled,
                initial_show_remaining_time=self.show_remaining_time,
                initial_last_pos=self._last_pos,
                initial_last_dur=self._last_dur,
            )
            main_win.present()
        else:
            self.player.stop()
            clear_texture_cache()
        return False


class MoobiusWindow(Adw.ApplicationWindow):
    def __init__(
        self,
        existing_player: Optional[AudioPlayer] = None,
        initial_tracks: Optional[List[Track]] = None,
        initial_queue: Optional[List[Track]] = None,
        initial_queue_index: int = -1,
        initial_active_track_path: Optional[str] = None,
        initial_playlists: Optional[Dict[str, List[str]]] = None,
        initial_repeat_mode: str = "off",
        initial_shuffle_enabled: bool = False,
        initial_show_remaining_time: bool = False,
        initial_last_pos: float = 0.0,
        initial_last_dur: float = 0.0,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.settings = Gio.Settings.new("io.github.moobius.Player")
        self.set_title("Moobius")
        self.set_default_size(
            self.settings.get_int("window-width"),
            self.settings.get_int("window-height"),
        )

        self.tracks: List[Track] = list(initial_tracks) if initial_tracks else []
        self._track_path_set: Set[str] = {t.path for t in self.tracks}
        self.queue: List[Track] = list(initial_queue) if initial_queue else []
        self.queue_index: int = initial_queue_index
        self._displayed_tracks: List[Track] = []
        self._columns_by_id: Dict[str, Gtk.ColumnViewColumn] = {}
        self._col_sort_icons: Dict[str, Gtk.Image] = {}
        self._col_actions: Dict[str, Gio.SimpleAction] = {}
        self.active_track_path: Optional[str] = initial_active_track_path
        self._syncing_nav = False
        self._syncing_sorter = False
        self._scan_lock = threading.Lock()
        self._switching_to_mini_player = False

        self.section = "songs"
        self.filter_value: Any = None
        self.playlists: Dict[str, List[str]] = dict(initial_playlists) if initial_playlists is not None else load_playlists()
        self._nav_history: List[Tuple[str, Any]] = [("songs", None)]
        self._nav_history_idx: int = 0
        self.sort_field = self.settings.get_string("sort-field") or "artist_chronological"
        self.sort_asc = self.settings.get_boolean("sort-ascending")
        self.search_query = ""
        self._seeking = False
        self.repeat_mode: str = initial_repeat_mode  # "off", "album", "track"
        self.shuffle_enabled: bool = initial_shuffle_enabled
        self.show_remaining_time: bool = initial_show_remaining_time
        self._last_pos: float = initial_last_pos
        self._last_dur: float = initial_last_dur
        self._all_songs_scroll_v: float = 0.0

        valid_ids = {cid for cid, _, _, _ in COLUMN_DEFS}
        saved_vis = [cid for cid in self.settings.get_strv("visible-columns") if cid in valid_ids]
        self.visible_columns: Set[str] = set(saved_vis) if saved_vis else set(valid_ids)

        if existing_player is not None:
            self.player = existing_player
            if self.player.current_track and not self.active_track_path:
                self.active_track_path = self.player.current_track.path
        else:
            self.player = AudioPlayer()
            self.player.set_volume(self.settings.get_double("volume"))

        self._sig_state = self.player.connect("state-changed", self._on_player_state_changed)
        self._sig_pos = self.player.connect("position-updated", self._on_player_position)
        self._sig_end = self.player.connect("track-ended", self._on_track_ended)

        self._setup_actions()
        self._build_ui()
        self._update_sort_indicators()
        self._refresh_view()
        self._sync_restored_player_ui()

        # Defer library scan until after first frame renders for snappy startup
        if not self.tracks:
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

        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text="Main Menu")
        menu = Gio.Menu()
        menu.append("Open MP3 or FLAC files…", "win.open-files")
        menu.append("Open Music Folder…", "win.open-folder")
        menu.append("Mini Player", "win.mini-player")
        menu.append("About Moobius", "app.about")
        menu.append("Quit", "app.quit")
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
            ("playlists", "Playlists", "emblem-documents-symbolic"),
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

        # Playlist action bar (Create / Rename / Delete / Add Track)
        playlist_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        playlist_bar.set_margin_start(10)
        playlist_bar.set_margin_end(10)
        playlist_bar.set_margin_top(4)
        playlist_bar.set_margin_bottom(2)

        new_pl_btn = Gtk.Button(label="New Playlist", tooltip_text="Create Playlist")
        new_pl_btn.add_css_class("flat")
        new_pl_btn.set_hexpand(True)
        new_pl_btn.connect("clicked", lambda *_: self._prompt_create_playlist())

        add_to_pl_btn = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add Selected Track to Playlist")
        add_to_pl_btn.add_css_class("flat")
        add_to_pl_btn.connect("clicked", lambda *_: self._prompt_add_selected_to_playlist())

        manage_pl_btn = Gtk.Button(icon_name="document-edit-symbolic", tooltip_text="Modify or Delete Playlists")
        manage_pl_btn.add_css_class("flat")
        manage_pl_btn.connect("clicked", lambda *_: self._prompt_manage_playlists())

        playlist_bar.append(new_pl_btn)
        playlist_bar.append(add_to_pl_btn)
        playlist_bar.append(manage_pl_btn)
        sidebar_box.append(playlist_bar)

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
        self.np_card.set_tooltip_text("Double-click to open album")
        np_double_click = Gtk.GestureClick.new()
        np_double_click.set_button(Gdk.BUTTON_PRIMARY)
        np_double_click.connect("pressed", self._on_np_card_pressed)
        self.np_card.add_controller(np_double_click)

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

        self.np_status_badge = Gtk.Image.new_from_icon_name("media-playback-start-symbolic")
        self.np_status_badge.set_pixel_size(13)
        self.np_status_badge.add_css_class("pill-badge")
        self.np_status_badge.set_halign(Gtk.Align.START)
        self.np_status_badge.set_valign(Gtk.Align.END)
        self.np_status_badge.set_margin_start(8)
        self.np_status_badge.set_margin_bottom(8)
        self.np_status_badge.set_visible(False)
        art_overlay.add_overlay(self.np_status_badge)

        self.np_card.append(art_overlay)

        self.np_title_lbl = Gtk.Label(label="No Track Playing", xalign=0, ellipsize=3)
        self.np_title_lbl.add_css_class("heading")
        self.np_card.append(self.np_title_lbl)

        self.np_sub_lbl = Gtk.Label(label="Select an MP3 to start listening", xalign=0, ellipsize=3)
        self.np_sub_lbl.add_css_class("dim-label")
        self.np_sub_lbl.add_css_class("caption")
        self.np_card.append(self.np_sub_lbl)

        sidebar_box.append(self.np_card)
        sidebar_toolbar.set_content(sidebar_box)

        sidebar_page = Adw.NavigationPage.new(sidebar_toolbar, "Library")
        self.split_view.set_sidebar(sidebar_page)

        # --- RIGHT CONTENT PANE ---
        content_toolbar = Adw.ToolbarView()
        content_header = Adw.HeaderBar()
        content_header.add_css_class("main-content-headerbar")
        content_header.set_centering_policy(Adw.CenteringPolicy.LOOSE)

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

        # Search bar positioned closer to history controls using loose centering
        search_center_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, hexpand=True)
        search_center_box.set_halign(Gtk.Align.FILL)
        search_center_box.set_valign(Gtk.Align.CENTER)
        search_center_box.set_margin_start(8)
        search_center_box.set_margin_end(8)

        self.search_entry = Gtk.SearchEntry(placeholder_text="Search Library", hexpand=True)
        self.search_entry.add_css_class("nautilus-search-entry")
        self.search_entry.set_width_chars(32)
        self.search_entry.set_size_request(320, -1)
        self.search_entry.set_halign(Gtk.Align.FILL)
        self.search_entry.set_valign(Gtk.Align.CENTER)
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.search_entry.connect("stop-search", self._on_search_stop)
        search_center_box.append(self.search_entry)
        content_header.set_title_widget(search_center_box)

        self.sort_btn = Gtk.MenuButton(icon_name="view-sort-descending-symbolic", tooltip_text="Sort Options")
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
        sort_menu.append("Fit Columns to Window", "win.fit-columns-to-window")
        sort_menu.append("Reset Column Layout", "win.reset-columns")
        self.sort_btn.set_menu_model(sort_menu)
        content_header.pack_end(self.sort_btn)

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

        self.content_stack = Gtk.Stack(vexpand=True, hexpand=True)
        self.content_stack.set_transition_type(Gtk.StackTransitionType.NONE)

        self.list_scrolled = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        self.list_scrolled.add_css_class("list-scrolled-window")
        self.list_scrolled.set_child(self.column_view)
        self.content_stack.add_named(self.list_scrolled, "list")

        # --- ALBUMS GRID VIEW (128x128 cards, no column headers) ---
        self.album_grid_model = Gio.ListStore.new(AlbumGridItem)
        self.album_grid_selection = Gtk.SingleSelection.new(self.album_grid_model)
        grid_factory = Gtk.SignalListItemFactory()
        grid_factory.connect("setup", self._on_album_grid_setup)
        grid_factory.connect("bind", self._on_album_grid_bind)
        grid_factory.connect("unbind", self._on_album_grid_unbind)

        self.album_grid_view = Gtk.GridView.new(self.album_grid_selection, grid_factory)
        self.album_grid_view.add_css_class("album-grid-view")
        self.album_grid_view.set_single_click_activate(False)
        self.album_grid_view.set_min_columns(2)
        self.album_grid_view.set_max_columns(12)
        self.album_grid_view.connect("activate", self._on_album_grid_activate)

        self.album_grid_scrolled = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        self.album_grid_scrolled.add_css_class("list-scrolled-window")
        self.album_grid_scrolled.set_child(self.album_grid_view)
        self.content_stack.add_named(self.album_grid_scrolled, "album_grid")

        # --- ALBUM DETAIL VIEW (Left: album card; Right: ordered track list with #, title, time) ---
        self.album_detail_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24, vexpand=True, hexpand=True)
        self.album_detail_box.add_css_class("album-detail-view")

        left_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        left_card.set_size_request(240, -1)
        left_card.set_valign(Gtk.Align.START)

        detail_overlay = Gtk.Overlay()
        self.detail_art_picture = Gtk.Picture()
        self.detail_art_picture.set_size_request(220, 220)
        self.detail_art_picture.set_content_fit(Gtk.ContentFit.COVER)
        self.detail_art_picture.add_css_class("album-detail-art")
        detail_overlay.set_child(self.detail_art_picture)

        self.detail_art_fallback = Gtk.Image.new_from_icon_name("media-optical-symbolic")
        self.detail_art_fallback.set_pixel_size(72)
        self.detail_art_fallback.set_opacity(0.45)
        detail_overlay.add_overlay(self.detail_art_fallback)
        left_card.append(detail_overlay)

        self.detail_album_lbl = Gtk.Label(xalign=0, wrap=True, max_width_chars=24)
        self.detail_album_lbl.add_css_class("title-2")
        left_card.append(self.detail_album_lbl)

        self.detail_artist_lbl = Gtk.Label(xalign=0, wrap=True, max_width_chars=26)
        self.detail_artist_lbl.add_css_class("heading")
        left_card.append(self.detail_artist_lbl)

        self.detail_year_lbl = Gtk.Label(xalign=0)
        self.detail_year_lbl.add_css_class("dim-label")
        left_card.append(self.detail_year_lbl)

        self.album_detail_box.append(left_card)

        right_tracks_scrolled = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        self.album_detail_listbox = Gtk.ListBox()
        self.album_detail_listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.album_detail_listbox.add_css_class("album-detail-track-list")
        self.album_detail_listbox.connect("row-activated", self._on_album_detail_row_activated)
        right_tracks_scrolled.set_child(self.album_detail_listbox)
        self.album_detail_box.append(right_tracks_scrolled)

        self.content_stack.add_named(self.album_detail_box, "album_detail")

        # --- ARTIST MEDIUM LIST VIEW (No column headers, sorted by artist name) ---
        self.artist_list_model = Gio.ListStore.new(ArtistListItem)
        self.artist_list_selection = Gtk.SingleSelection.new(self.artist_list_model)
        artist_factory = Gtk.SignalListItemFactory()
        artist_factory.connect("setup", self._on_artist_list_setup)
        artist_factory.connect("bind", self._on_artist_list_bind)

        self.artist_list_view = Gtk.ListView.new(self.artist_list_selection, artist_factory)
        self.artist_list_view.add_css_class("artist-list-view")
        self.artist_list_view.set_single_click_activate(False)
        self.artist_list_view.connect("activate", self._on_artist_list_activate)

        self.artist_list_scrolled = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        self.artist_list_scrolled.add_css_class("list-scrolled-window")
        self.artist_list_scrolled.set_child(self.artist_list_view)
        self.content_stack.add_named(self.artist_list_scrolled, "artist_list")

        content_toolbar.set_content(self.content_stack)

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
        self.scrub_scale.add_css_class("track-scrub-scale")
        self.scrub_scale.set_draw_value(False)
        self.scrub_scale.set_hexpand(True)
        self.scrub_scale.connect("change-value", self._on_scrub_change_value)
        transport.append(self.scrub_scale)

        self.duration_lbl = Gtk.Label(label="0:00", width_chars=6)
        self.duration_lbl.add_css_class("numeric")
        self.duration_lbl.add_css_class("elapsed-toggle-label")
        self.duration_lbl.set_tooltip_text("Click to toggle Total / Remaining time")
        duration_click = Gtk.GestureClick.new()
        duration_click.set_button(Gdk.BUTTON_PRIMARY)
        duration_click.connect("pressed", self._on_duration_clicked)
        self.duration_lbl.add_controller(duration_click)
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
        self.vol_scale.add_css_class("volume-control-scale")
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
        for col_id, base_title, _, _ in COLUMN_DEFS:
            col = self._columns_by_id.get(col_id)
            if col is not None:
                col.set_title(base_title)

        sorter = self.column_view.get_sorter()
        if sorter is not None:
            if self.sort_field in self._columns_by_id:
                target_col = self._columns_by_id[self.sort_field]
                gtk_order = Gtk.SortType.ASCENDING if self.sort_asc else Gtk.SortType.DESCENDING
                if (
                    sorter.get_primary_sort_column() is not target_col
                    or sorter.get_primary_sort_order() != gtk_order
                ):
                    self._syncing_sorter = True
                    try:
                        self.column_view.sort_by_column(target_col, gtk_order)
                    finally:
                        self._syncing_sorter = False
            else:
                if sorter.get_primary_sort_column() is not None:
                    self._syncing_sorter = True
                    try:
                        self.column_view.sort_by_column(None, Gtk.SortType.ASCENDING)
                    finally:
                        self._syncing_sorter = False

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
            factory.connect("unbind", self._on_col_unbind)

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

        self._ensure_edge_spacer_column()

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
        if getattr(self, "_syncing_sorter", False):
            return
        primary = sorter.get_primary_sort_column()
        if primary is not None:
            col_id = primary.get_id()
            order = sorter.get_primary_sort_order()
            if col_id:
                self.sort_field = col_id
                self.sort_asc = (order == Gtk.SortType.ASCENDING)
                self.settings.set_string("sort-field", self.sort_field)
                self.settings.set_boolean("sort-ascending", self.sort_asc)
                self._refresh_view()

    def _ensure_edge_spacer_column(self):
        edge_id = "__edge_spacer__"
        cols = self.column_view.get_columns()
        existing = self._columns_by_id.get(edge_id)
        if existing is None:
            factory = Gtk.SignalListItemFactory()
            factory.connect("setup", lambda _f, li: li.set_child(Gtk.Box(hexpand=False)))
            factory.connect("bind", lambda _f, _li: None)
            col = Gtk.ColumnViewColumn.new("", factory)
            col.set_id(edge_id)
            col.set_resizable(False)
            col.set_expand(False)
            col.set_fixed_width(2)
            col.set_visible(True)
            self.column_view.append_column(col)
            self._columns_by_id[edge_id] = col
        else:
            existing.set_resizable(False)
            existing.set_expand(False)
            existing.set_fixed_width(2)
            existing.set_visible(True)
            last_idx = cols.get_n_items() - 1
            if last_idx >= 0 and cols.get_item(last_idx) is not existing:
                self.column_view.remove_column(existing)
                self.column_view.append_column(existing)

    def _fit_columns_to_window(self):
        if self.section in ("albums", "artists"):
            return
        alloc_w = self.list_scrolled.get_width()
        if alloc_w <= 0:
            alloc_w = self.column_view.get_width()
        if alloc_w <= 0:
            alloc_w = max(600, self.get_default_size()[0] - 260)

        edge_col = self._columns_by_id.get("__edge_spacer__")
        edge_w = edge_col.get_fixed_width() if edge_col is not None else 2
        usable_w = max(240, alloc_w - max(0, edge_w) - 6)

        vis_cols: List[Gtk.ColumnViewColumn] = []
        cols = self.column_view.get_columns()
        for i in range(cols.get_n_items()):
            c = cols.get_item(i)
            cid = c.get_id() or ""
            if cid != "__edge_spacer__" and c.get_visible():
                vis_cols.append(c)

        if not vis_cols:
            return

        min_widths = {
            "artist": 90,
            "title": 120,
            "album": 90,
            "genre": 70,
            "year": 56,
            "duration": 64,
            "track_num": 64,
            "bitrate": 72,
        }
        weights = {
            "artist": 1.35,
            "title": 1.9,
            "album": 1.4,
            "genre": 0.9,
            "year": 0.55,
            "duration": 0.65,
            "track_num": 0.7,
            "bitrate": 0.75,
        }

        bases = {c.get_id(): min_widths.get(c.get_id(), 64) for c in vis_cols}
        total_base = sum(bases.values())
        extra = max(0, usable_w - total_base)
        total_weight = sum(weights.get(c.get_id(), 1.0) for c in vis_cols) or 1.0

        for c in vis_cols:
            cid = c.get_id() or ""
            share = int(extra * (weights.get(cid, 1.0) / total_weight))
            c.set_fixed_width(bases[cid] + share)

        self._ensure_edge_spacer_column()
        self._save_column_state()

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
            if cid and cid != "__edge_spacer__":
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
            if cid and cid != "__edge_spacer__":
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
            list_item._cell_lbl = lbl
        else:
            center_align = col_id in ("year", "track_num")
            right_align = col_id in ("duration", "bitrate")
            xalign = 0.5 if center_align else (1.0 if right_align else 0.0)
            lbl = Gtk.Label(xalign=xalign, hexpand=True, ellipsize=3)
            if center_align or right_align:
                lbl.add_css_class("numeric")
            if col_id in ("genre", "year", "track_num", "bitrate"):
                lbl.add_css_class("dim-label")
            box.append(lbl)
            list_item.set_child(box)
            list_item._cell = lbl
            list_item._cell_lbl = lbl

        box.connect("map", self._on_cell_box_mapped, list_item)

    def _on_cell_box_mapped(self, box: Gtk.Box, list_item):
        item = list_item.get_item()
        if item is not None:
            state = item.playback_state or "none"
            self._apply_row_state_classes(box.get_parent(), state)

    def _current_playback_state(self) -> str:
        if not self.active_track_path:
            return "none"
        return "playing" if self.player.is_playing else "paused"

    def _apply_row_state_classes(self, widget: Optional[Gtk.Widget], state: str):
        if widget is None:
            return
        widget.remove_css_class("active-playing-row")
        widget.remove_css_class("active-paused-row")
        if state == "playing":
            widget.add_css_class("active-playing-row")
        elif state == "paused":
            widget.add_css_class("active-paused-row")

    def _apply_label_state_classes(self, lbl: Gtk.Label, state: str):
        lbl.remove_css_class("active-playing-label")
        lbl.remove_css_class("active-paused-label")
        if state == "playing":
            lbl.add_css_class("active-playing-label")
        elif state == "paused":
            lbl.add_css_class("active-paused-label")

    def _sync_list_item_playback_style(self, list_item):
        item: Optional[RowItem] = list_item.get_item()
        state = (item.playback_state or "none") if item is not None else "none"
        box = list_item.get_child()
        row = box.get_parent() if box is not None else None
        self._apply_row_state_classes(row, state)
        lbl: Optional[Gtk.Label] = getattr(list_item, "_cell_lbl", None)
        if lbl is not None:
            self._apply_label_state_classes(lbl, state)

    def _on_col_unbind(self, _factory, list_item):
        old_item = getattr(list_item, "_bound_item", None)
        old_hid = getattr(list_item, "_bound_hid", None)
        if old_item is not None and old_hid:
            try:
                old_item.disconnect(old_hid)
            except Exception:
                pass
        list_item._bound_item = None
        list_item._bound_hid = None

    def _on_col_bind(self, _factory, list_item, col_id: str):
        self._on_col_unbind(_factory, list_item)
        item: RowItem = list_item.get_item()
        list_item._bound_item = item
        list_item._bound_hid = item.connect(
            "notify::playback-state",
            lambda *_args, li=list_item: self._sync_list_item_playback_style(li),
        )

        if col_id == "title":
            folder_icon, lbl = list_item._cell
            folder_icon.set_visible(item.is_folder)
            lbl.set_label(item.title)
        else:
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

        self._sync_list_item_playback_style(list_item)

    def _update_playing_highlight_in_model(self):
        cur_state = self._current_playback_state()
        for i in range(self.model.get_n_items()):
            item: RowItem = self.model.get_item(i)
            target_state = (
                cur_state
                if (
                    self.active_track_path
                    and item.track
                    and not item.is_folder
                    and item.track.path == self.active_track_path
                )
                else "none"
            )
            if item.playback_state != target_state:
                item.playback_state = target_state

        if hasattr(self, "album_detail_listbox"):
            row = self.album_detail_listbox.get_first_child()
            while row is not None:
                t_path = getattr(row, "track_path", None)
                row_state = cur_state if (self.active_track_path and t_path == self.active_track_path) else "none"
                self._apply_row_state_classes(row, row_state)
                hbox = row.get_child()
                if isinstance(hbox, Gtk.Box):
                    child_lbl = hbox.get_first_child()
                    while child_lbl is not None:
                        if isinstance(child_lbl, Gtk.Label) and child_lbl.get_hexpand():
                            self._apply_label_state_classes(child_lbl, row_state)
                        child_lbl = child_lbl.get_next_sibling()
                row = row.get_next_sibling()

        if hasattr(self, "album_grid_model"):
            self._update_album_grid_active_highlight()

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

        fit_cols_act = Gio.SimpleAction.new("fit-columns-to-window", None)
        fit_cols_act.connect("activate", lambda *_: self._fit_columns_to_window())
        self.add_action(fit_cols_act)

        focus_search_act = Gio.SimpleAction.new("focus-search", None)
        focus_search_act.connect("activate", lambda *_: self.search_entry.grab_focus())
        self.add_action(focus_search_act)

        mini_player_act = Gio.SimpleAction.new("mini-player", None)
        mini_player_act.connect("activate", lambda *_: self.open_mini_player())
        self.add_action(mini_player_act)

        self.sort_act = Gio.SimpleAction.new("sort", GLib.VariantType.new("s"))
        self.sort_act.connect("activate", self._on_sort_action)
        self.add_action(self.sort_act)

        self.rev_act = Gio.SimpleAction.new("sort-reverse", None)
        self.rev_act.connect("activate", lambda *_: self._toggle_sort_order())
        self.add_action(self.rev_act)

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
            app.set_accels_for_action("win.mini-player", ["<Primary>m"])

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
        ff.set_name("Audio Files (*.mp3, *.flac)")
        ff.add_pattern("*.mp3")
        ff.add_pattern("*.MP3")
        ff.add_pattern("*.flac")
        ff.add_pattern("*.FLAC")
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
        if self.section == "songs" and section != "songs":
            self._save_all_songs_scroll_position()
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
        if self.section == "songs" and row.section_key != "songs":
            self._save_all_songs_scroll_position()
        target_section = row.section_key
        self._record_nav_state(target_section, None)
        if self.section != target_section or self.filter_value is not None:
            self._apply_nav_state(target_section, None)
        else:
            self._refresh_view()

    def _on_sort_action(self, _action, param):
        if self.section in ("albums", "artists"):
            return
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
        if self.section in ("albums", "artists"):
            return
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
            items = [t for t in items if t.matches_query(q)]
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
        max_idx = max(0, n - 2) if self._columns_by_id.get("__edge_spacer__") else max(0, n - 1)
        target_idx = max(0, min(max_idx, cur_idx + delta))
        if target_idx != cur_idx:
            self.column_view.remove_column(self._drag_col)
            self.column_view.insert_column(target_idx, self._drag_col)
            self._ensure_edge_spacer_column()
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

    def _tracks_by_path(self) -> Dict[str, Track]:
        return {t.path: t for t in self.tracks}

    def _save_playlists_now(self):
        save_playlists(self.playlists)

    def _prompt_create_playlist(self):
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="New Playlist",
            body="Enter a name for the new playlist.",
        )
        entry = Gtk.Entry(placeholder_text="Playlist name")
        entry.set_activates_default(True)
        dialog.set_extra_child(entry)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("create", "Create")
        dialog.set_response_appearance("create", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("create")

        def _on_resp(_d, resp_id: str):
            if resp_id == "create":
                name = entry.get_text().strip()
                if name:
                    self.playlists.setdefault(name, [])
                    self._save_playlists_now()
                    self._navigate("playlists", name)

        dialog.connect("response", _on_resp)
        dialog.present()

    def _get_selected_track(self) -> Optional[Track]:
        pos = self.selection_model.get_selected()
        if pos != Gtk.INVALID_LIST_POSITION and pos < self.model.get_n_items():
            item: RowItem = self.model.get_item(pos)
            if item and item.track and not item.is_folder:
                return item.track
        return None

    def _prompt_add_selected_to_playlist(self):
        track = self._get_selected_track()
        if not track:
            track = self.player.current_track
        if not track:
            return
        if not self.playlists:
            self.playlists["Favorites"] = [track.path]
            self._save_playlists_now()
            return

        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="Add to Playlist",
            body=f"Choose a playlist for “{track.title}”.",
        )
        listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        pl_names = sorted(self.playlists.keys())
        for name in pl_names:
            row = Gtk.ListBoxRow(child=Gtk.Label(label=name, xalign=0, margin_start=8, margin_end=8, margin_top=6, margin_bottom=6))
            listbox.append(row)
        listbox.select_row(listbox.get_row_at_index(0))
        dialog.set_extra_child(listbox)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("add", "Add")
        dialog.set_response_appearance("add", Adw.ResponseAppearance.SUGGESTED)

        def _on_resp(_d, resp_id: str):
            if resp_id == "add":
                sel_row = listbox.get_selected_row()
                if sel_row is not None:
                    idx = sel_row.get_index()
                    if 0 <= idx < len(pl_names):
                        pl_name = pl_names[idx]
                        if track.path not in self.playlists[pl_name]:
                            self.playlists[pl_name].append(track.path)
                            self._save_playlists_now()
                            if self.section == "playlists" and self.filter_value == pl_name:
                                self._refresh_view()

        dialog.connect("response", _on_resp)
        dialog.present()

    def _prompt_manage_playlists(self):
        if not self.playlists:
            self._prompt_create_playlist()
            return

        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="Manage Playlists",
            body="Select a playlist to rename, remove a track, or delete.",
        )
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        pl_names = sorted(self.playlists.keys())
        pl_combo = Gtk.ComboBoxText()
        for name in pl_names:
            pl_combo.append_text(name)
        pl_combo.set_active(0)
        box.append(pl_combo)

        rename_entry = Gtk.Entry(placeholder_text="New playlist name (optional)")
        rename_entry.set_text(pl_names[0])
        box.append(rename_entry)

        def _on_combo_changed(cb):
            txt = cb.get_active_text()
            if txt:
                rename_entry.set_text(txt)

        pl_combo.connect("changed", _on_combo_changed)
        dialog.set_extra_child(box)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete")
        dialog.add_response("rename", "Save Name")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_response_appearance("rename", Adw.ResponseAppearance.SUGGESTED)

        def _on_resp(_d, resp_id: str):
            orig_name = pl_combo.get_active_text()
            if not orig_name or orig_name not in self.playlists:
                return
            if resp_id == "delete":
                del self.playlists[orig_name]
                self._save_playlists_now()
                if self.section == "playlists" and self.filter_value == orig_name:
                    self._navigate("playlists", None)
                else:
                    self._refresh_view()
            elif resp_id == "rename":
                new_name = rename_entry.get_text().strip()
                if new_name and new_name != orig_name:
                    tracks_list = self.playlists.pop(orig_name)
                    self.playlists[new_name] = tracks_list
                    self._save_playlists_now()
                    if self.section == "playlists" and self.filter_value == orig_name:
                        self._navigate("playlists", new_name)
                    else:
                        self._refresh_view()

        dialog.connect("response", _on_resp)
        dialog.present()

    def _sync_sort_controls_sensitivity(self):
        # In Album or Artist view mode, make the Sort Options button and function inactive and greyed out
        is_locked_view = self.section in ("albums", "artists")
        enabled = not is_locked_view
        if hasattr(self, "sort_btn"):
            self.sort_btn.set_sensitive(enabled)
        if hasattr(self, "sort_act"):
            self.sort_act.set_enabled(enabled)
        if hasattr(self, "rev_act"):
            self.rev_act.set_enabled(enabled)

    def _on_artist_list_setup(self, _factory, list_item):
        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hbox.set_margin_start(8)
        hbox.set_margin_end(8)

        icon = Gtk.Image.new_from_icon_name("avatar-default-symbolic")
        icon.set_pixel_size(24)
        icon.set_opacity(0.75)

        name_lbl = Gtk.Label(xalign=0, hexpand=True, ellipsize=3)
        name_lbl.add_css_class("artist-list-row-title")

        meta_lbl = Gtk.Label(xalign=1.0)
        meta_lbl.add_css_class("dim-label")
        meta_lbl.add_css_class("numeric")

        hbox.append(icon)
        hbox.append(name_lbl)
        hbox.append(meta_lbl)
        list_item.set_child(hbox)
        list_item._widgets = (name_lbl, meta_lbl)

    def _on_artist_list_bind(self, _factory, list_item):
        item: ArtistListItem = list_item.get_item()
        name_lbl, meta_lbl = list_item._widgets
        name_lbl.set_label(item.artist)
        alb_word = "album" if item.album_count == 1 else "albums"
        trk_word = "song" if item.track_count == 1 else "songs"
        meta_lbl.set_label(f"{item.album_count} {alb_word} • {item.track_count} {trk_word}")

    def _on_artist_list_activate(self, _list_view, position: int):
        item: ArtistListItem = self.artist_list_model.get_item(position)
        if item:
            self._navigate("artists", item.artist)

    def _clear_inactive_view_models(self, keep: str):
        if keep == "album_grid":
            set_texture_cache_limit(GRID_TEXTURE_CACHE)
        else:
            set_texture_cache_limit(DEFAULT_TEXTURE_CACHE)
        if keep != "list" and self.model.get_n_items() > 0:
            self.model.splice(0, self.model.get_n_items(), [])
        if keep != "album_grid":
            if self.album_grid_model.get_n_items() > 0:
                self.album_grid_model.splice(0, self.album_grid_model.get_n_items(), [])
            clear_texture_cache()
        if keep != "artist_list" and self.artist_list_model.get_n_items() > 0:
            self.artist_list_model.splice(0, self.artist_list_model.get_n_items(), [])
        if keep != "album_detail":
            while child := self.album_detail_listbox.get_first_child():
                self.album_detail_listbox.remove(child)
            self.detail_art_picture.set_paintable(None)
        gc.collect()

    def _album_item_playback_state(self, item: AlbumGridItem) -> str:
        if not self.active_track_path:
            return "none"
        if any(t.path == self.active_track_path for t in item.tracks):
            return self._current_playback_state()
        return "none"

    def _sync_album_grid_item_style(self, list_item):
        item: Optional[AlbumGridItem] = list_item.get_item()
        state = (item.playback_state or "none") if item is not None else "none"
        card = list_item.get_child()
        if card is not None:
            card.remove_css_class("active-playing-album-card")
            card.remove_css_class("active-paused-album-card")
            if state == "playing":
                card.add_css_class("active-playing-album-card")
            elif state == "paused":
                card.add_css_class("active-paused-album-card")
        if hasattr(list_item, "_widgets"):
            _pic, _fallback, title_lbl, _sub_lbl = list_item._widgets
            self._apply_label_state_classes(title_lbl, state)

    def _select_active_album_grid_item_idle(self) -> bool:
        if self.section not in ("albums", "artists") or self.content_stack.get_visible_child_name() != "album_grid":
            return False
        for i in range(self.album_grid_model.get_n_items()):
            item: AlbumGridItem = self.album_grid_model.get_item(i)
            if item.playback_state != "none":
                self.album_grid_selection.set_selected(i)
                break
        return False

    def _update_album_grid_active_highlight(self):
        has_active = False
        for i in range(self.album_grid_model.get_n_items()):
            item: AlbumGridItem = self.album_grid_model.get_item(i)
            target_state = self._album_item_playback_state(item)
            if item.playback_state != target_state:
                item.playback_state = target_state
            if target_state != "none":
                has_active = True
        if has_active:
            GLib.idle_add(self._select_active_album_grid_item_idle)

    def _on_album_grid_setup(self, _factory, list_item):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class("album-grid-card")
        card.set_size_request(144, -1)

        overlay = Gtk.Overlay()
        overlay.set_size_request(128, 128)
        overlay.set_halign(Gtk.Align.CENTER)

        pic = Gtk.Picture()
        pic.set_size_request(128, 128)
        pic.set_content_fit(Gtk.ContentFit.COVER)
        pic.add_css_class("album-grid-art")
        overlay.set_child(pic)

        fallback = Gtk.Image.new_from_icon_name("media-optical-symbolic")
        fallback.set_pixel_size(48)
        fallback.set_opacity(0.45)
        overlay.add_overlay(fallback)

        card.append(overlay)

        title_lbl = Gtk.Label(xalign=0.5, ellipsize=3, max_width_chars=16)
        title_lbl.add_css_class("heading")
        card.append(title_lbl)

        sub_lbl = Gtk.Label(xalign=0.5, ellipsize=3, max_width_chars=18)
        sub_lbl.add_css_class("dim-label")
        sub_lbl.add_css_class("caption")
        card.append(sub_lbl)

        list_item.set_child(card)
        list_item._widgets = (pic, fallback, title_lbl, sub_lbl)


    def _on_album_grid_unbind(self, _factory, list_item):
        old_item = getattr(list_item, "_bound_album_item", None)
        old_hid = getattr(list_item, "_bound_album_hid", None)
        if old_item is not None and old_hid:
            try:
                old_item.disconnect(old_hid)
            except Exception:
                pass
        list_item._bound_album_item = None
        list_item._bound_album_hid = None
        if hasattr(list_item, "_widgets"):
            pic, fallback, _title_lbl, _sub_lbl = list_item._widgets
            pic.set_paintable(None)
            fallback.set_visible(True)

    def _on_album_grid_bind(self, _factory, list_item):
        self._on_album_grid_unbind(_factory, list_item)
        item: AlbumGridItem = list_item.get_item()
        list_item._bound_album_item = item
        list_item._bound_album_hid = item.connect(
            "notify::playback-state",
            lambda *_args, li=list_item: self._sync_album_grid_item_style(li),
        )
        pic, fallback, title_lbl, sub_lbl = list_item._widgets
        title_lbl.set_label(item.album)
        year_part = f" ({item.year})" if item.year else ""
        sub_lbl.set_label(f"{item.artist}{year_part}")
        tex = get_cover_texture(item.cover_path, 128) if item.cover_path else None
        if tex:
            pic.set_paintable(tex)
            fallback.set_visible(False)
        else:
            pic.set_paintable(None)
            fallback.set_visible(True)
        self._sync_album_grid_item_style(list_item)

    def _on_album_grid_activate(self, _grid_view, position: int):
        item: AlbumGridItem = self.album_grid_model.get_item(position)
        if item:
            if self.section == "artists" and isinstance(self.filter_value, str):
                self._navigate("artists", (self.filter_value, item.album))
            else:
                self._navigate("albums", item.album)

    def _on_album_detail_row_activated(self, _listbox, row):
        idx = getattr(row, "track_index", -1)
        if 0 <= idx < len(self._displayed_tracks):
            self._start_playback_from_displayed(idx)

    def _populate_album_detail_view(self, album_name: str, tracks: List[Track]):
        ordered = sorted(
            tracks,
            key=lambda t: (t.track_num if t.track_num > 0 else 999999, t.title.lower()),
        )
        self._displayed_tracks = ordered

        first = ordered[0] if ordered else None
        artist_name = first.artist if first else "Unknown Artist"
        years = sorted({t.year for t in ordered if t.year})
        year_str = str(years[0]) if years else ""
        cover_track = next((t for t in ordered if t.has_cover), first)

        self.detail_album_lbl.set_label(album_name)
        self.detail_artist_lbl.set_label(artist_name)
        self.detail_year_lbl.set_label(year_str)
        self.detail_year_lbl.set_visible(bool(year_str))

        tex = get_cover_texture(cover_track.path, 220) if (cover_track and cover_track.has_cover) else None
        if tex:
            self.detail_art_picture.set_paintable(tex)
            self.detail_art_fallback.set_visible(False)
        else:
            self.detail_art_picture.set_paintable(None)
            self.detail_art_fallback.set_visible(True)

        while child := self.album_detail_listbox.get_first_child():
            self.album_detail_listbox.remove(child)

        for idx, trk in enumerate(ordered):
            row = Gtk.ListBoxRow()
            row.track_index = idx
            row.track_path = trk.path
            row_state = self._current_playback_state() if (self.active_track_path and trk.path == self.active_track_path) else "none"
            self._apply_row_state_classes(row, row_state)

            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            num_str = str(trk.track_num) if trk.track_num > 0 else str(idx + 1)
            num_lbl = Gtk.Label(label=num_str, xalign=1.0, width_chars=3)
            num_lbl.add_css_class("numeric")
            num_lbl.add_css_class("dim-label")

            title_lbl = Gtk.Label(label=trk.title, xalign=0, hexpand=True, ellipsize=3)
            self._apply_label_state_classes(title_lbl, row_state)

            dur_lbl = Gtk.Label(label=format_time(trk.duration), xalign=1.0, width_chars=5)
            dur_lbl.add_css_class("numeric")
            dur_lbl.add_css_class("dim-label")

            hbox.append(num_lbl)
            hbox.append(title_lbl)
            hbox.append(dur_lbl)
            row.set_child(hbox)
            self.album_detail_listbox.append(row)

    def _build_album_grid_cards(self, source_tracks: List[Track]) -> List[AlbumGridItem]:
        groups: Dict[Tuple[str, str], List[Track]] = {}
        q = self.search_query
        for t in source_tracks:
            if q and (q not in t._album_low and q not in t._artist_low and (not t.year or q not in str(t.year))):
                continue
            groups.setdefault((t.artist, t.album), []).append(t)

        album_cards: List[AlbumGridItem] = []
        for (artist_name, alb_name), trks in groups.items():
            years = sorted({t.year for t in trks if t.year})
            yr = years[0] if years else 0
            cover_trk = next((t for t in trks if t.has_cover), trks[0] if trks else None)
            cur_state = self._current_playback_state()
            is_active_alb = bool(self.active_track_path and any(t.path == self.active_track_path for t in trks))
            album_cards.append(
                AlbumGridItem(
                    album=alb_name,
                    artist=artist_name,
                    year=yr,
                    tracks=trks,
                    cover_path=cover_trk.path if (cover_trk and cover_trk.has_cover) else None,
                    playback_state=cur_state if is_active_alb else "none",
                )
            )

        # Always sorted using chronological artist sort logic (artist, year, album)
        album_cards.sort(key=lambda item: (item.artist.lower(), item.year, item.album.lower()))
        return album_cards

    def _save_all_songs_scroll_position(self):
        if (
            hasattr(self, "content_stack")
            and self.content_stack.get_visible_child_name() == "list"
            and hasattr(self, "list_scrolled")
        ):
            vadj = self.list_scrolled.get_vadjustment()
            if vadj is not None:
                self._all_songs_scroll_v = vadj.get_value()

    def _restore_all_songs_scroll_position(self) -> bool:
        if hasattr(self, "list_scrolled") and self.section == "songs":
            vadj = self.list_scrolled.get_vadjustment()
            if vadj is not None:
                max_val = max(0.0, vadj.get_upper() - vadj.get_page_size())
                vadj.set_value(min(self._all_songs_scroll_v, max_val))
        return False

    def _refresh_view(self):
        if self.section != "songs":
            self._save_all_songs_scroll_position()
        self._sync_sort_controls_sensitivity()
        q = self.search_query

        # 1. ALBUMS VIEW MODE
        if self.section == "albums":
            if self.filter_value is None:
                self.content_stack.set_visible_child_name("album_grid")
                self._clear_inactive_view_models("album_grid")
                album_cards = self._build_album_grid_cards(self.tracks)
                self._displayed_tracks = []
                self.album_grid_model.splice(0, self.album_grid_model.get_n_items(), album_cards)
                if any(c.playback_state != "none" for c in album_cards):
                    GLib.idle_add(self._select_active_album_grid_item_idle)
                return
            else:
                self._clear_inactive_view_models("album_detail")
                alb_tracks = [t for t in self.tracks if t.album == self.filter_value]
                if q:
                    alb_tracks = [t for t in alb_tracks if t.matches_query(q)]
                self._populate_album_detail_view(str(self.filter_value), alb_tracks)
                self.content_stack.set_visible_child_name("album_detail")
                return

        # 2. ARTISTS VIEW MODE
        if self.section == "artists":
            if self.filter_value is None:
                # Medium-size list of Artists sorted by name (no column headers)
                self._clear_inactive_view_models("artist_list")
                artist_albums: Dict[str, Set[str]] = {}
                artist_counts: Dict[str, int] = {}
                for t in self.tracks:
                    if q and q not in t._artist_low:
                        continue
                    artist_albums.setdefault(t.artist, set()).add(t.album)
                    artist_counts[t.artist] = artist_counts.get(t.artist, 0) + 1

                sorted_artists = sorted(artist_counts.keys(), key=lambda a: a.lower())
                artist_items = [
                    ArtistListItem(
                        artist=art,
                        album_count=len(artist_albums.get(art, ())),
                        track_count=artist_counts[art],
                    )
                    for art in sorted_artists
                ]
                self._displayed_tracks = []
                self.artist_list_model.remove_all()
                if artist_items:
                    self.artist_list_model.splice(0, 0, artist_items)
                self.content_stack.set_visible_child_name("artist_list")
                return
            elif isinstance(self.filter_value, tuple) and len(self.filter_value) == 2:
                # Double-clicked an album within an artist -> album detail view
                art_name, alb_name = self.filter_value
                self._clear_inactive_view_models("album_detail")
                alb_tracks = [t for t in self.tracks if t.artist == art_name and t.album == alb_name]
                if q:
                    alb_tracks = [t for t in alb_tracks if t.matches_query(q)]
                self._populate_album_detail_view(alb_name, alb_tracks)
                self.content_stack.set_visible_child_name("album_detail")
                return
            else:
                # Double-clicked an artist -> 128x128 album art card grid sorted chronologically
                art_name = str(self.filter_value)
                self.content_stack.set_visible_child_name("album_grid")
                self._clear_inactive_view_models("album_grid")
                art_tracks = [t for t in self.tracks if t.artist == art_name]
                album_cards = self._build_album_grid_cards(art_tracks)
                self._displayed_tracks = []
                self.album_grid_model.splice(0, self.album_grid_model.get_n_items(), album_cards)
                if any(c.playback_state != "none" for c in album_cards):
                    GLib.idle_add(self._select_active_album_grid_item_idle)
                return

        # 3. ALL SONGS & PLAYLISTS VIEW MODES (ColumnView)
        self._clear_inactive_view_models("list")
        self.content_stack.set_visible_child_name("list")
        row_items: List[RowItem] = []

        if self.section == "playlists" and self.filter_value is None:
            sorted_names = sorted(self.playlists.keys(), reverse=not self.sort_asc)
            self._displayed_tracks = []
            for pl_name in sorted_names:
                if q and q not in pl_name.lower():
                    continue
                cnt = len(self.playlists.get(pl_name, []))
                row_items.append(
                    RowItem(
                        title=pl_name,
                        artist=f"{cnt} tracks",
                        year_text=f"{cnt} items",
                        is_folder=True,
                    )
                )
        else:
            if self.section == "playlists" and self.filter_value:
                by_path = self._tracks_by_path()
                pl_paths = self.playlists.get(self.filter_value, [])
                pl_tracks = [by_path[p] for p in pl_paths if p in by_path]
                if q:
                    pl_tracks = [t for t in pl_tracks if t.matches_query(q)]
                items = pl_tracks
            else:
                items = self._sorted_tracks(self.tracks)

            self._displayed_tracks = items
            cur_state = self._current_playback_state()
            for idx, track in enumerate(items):
                row_state = cur_state if (self.active_track_path and track.path == self.active_track_path) else "none"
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
                        playback_state=row_state,
                    )
                )

        self.model.remove_all()
        if row_items:
            self.model.splice(0, 0, row_items)
        if self.section == "songs":
            GLib.idle_add(self._restore_all_songs_scroll_position)

    def _start_playback_from_displayed(self, index: int):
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

    def _playback_state_icon(self, is_playing: bool) -> str:
        return "media-playback-start-symbolic" if is_playing else "media-playback-pause-symbolic"

    def _update_now_playing_badge(self):
        track = self.player.current_track
        if track is None and self.active_track_path:
            track = self._tracks_by_path().get(self.active_track_path)
        if track is None:
            self.np_status_badge.set_visible(False)
            return
        icon_name = self._playback_state_icon(self.player.is_playing)
        self.np_status_badge.set_from_icon_name(icon_name)
        self.np_status_badge.set_visible(True)

    def _on_np_card_pressed(self, _gesture, n_press: int, _x: float, _y: float):
        if n_press == 2:
            track = self.player.current_track
            if track is None and self.active_track_path:
                track = self._tracks_by_path().get(self.active_track_path)
            if track is not None and track.album:
                self._navigate("albums", track.album)

    def _update_now_playing_card(self, track: Track):
        self.np_title_lbl.set_label(track.title)
        year_str = f" ({track.year})" if track.year else ""
        self.np_sub_lbl.set_label(f"{track.artist} • {track.album}{year_str}")
        self._update_now_playing_badge()
        tex = get_cover_texture(track.path, 168) if track.has_cover else None
        if tex:
            self.np_picture.set_paintable(tex)
            self.np_fallback_icon.set_visible(False)
        else:
            self.np_picture.set_paintable(None)
            self.np_fallback_icon.set_visible(True)

    def _on_player_state_changed(self, _player, is_playing: bool):
        self.play_btn.set_icon_name(self._playback_state_icon(is_playing))
        if self.player.current_track:
            self.active_track_path = self.player.current_track.path
            self._update_now_playing_badge()
            self._update_playing_highlight_in_model()
        else:
            self._update_now_playing_badge()

    def _update_time_labels(self):
        self.elapsed_lbl.set_label(format_time(self._last_pos))
        if self.show_remaining_time and self._last_dur > 0:
            rem = max(0.0, self._last_dur - self._last_pos)
            self.duration_lbl.set_label(f"-{format_time(rem)}")
        else:
            self.duration_lbl.set_label(format_time(self._last_dur))

    def _on_duration_clicked(self, _gesture, _n_press, _x: float, _y: float):
        self.show_remaining_time = not self.show_remaining_time
        self._update_time_labels()

    def _on_player_position(self, _player, pos: float, dur: float):
        self._last_pos = pos
        self._last_dur = dur
        self._update_time_labels()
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

    def _sync_restored_player_ui(self):
        self.repeat_album_btn.set_active(self.repeat_mode == "album")
        self.repeat_track_btn.set_active(self.repeat_mode == "track")
        self.shuffle_btn.set_active(self.shuffle_enabled)
        self.vol_scale.set_value(self.settings.get_double("volume"))
        self.play_btn.set_icon_name(self._playback_state_icon(self.player.is_playing))
        track = self.player.current_track
        if track is None and self.active_track_path:
            track = self._tracks_by_path().get(self.active_track_path)
        if track is not None:
            self.active_track_path = track.path
            self._update_now_playing_card(track)
        else:
            self._update_now_playing_badge()
        self._update_time_labels()
        if self._last_dur > 0:
            self.scrub_scale.set_range(0, self._last_dur)
            self.scrub_scale.set_value(self._last_pos)
        self._update_playing_highlight_in_model()

    def open_mini_player(self):
        if self._switching_to_mini_player:
            return
        app = self.get_application()
        if app is None:
            return
        self._switching_to_mini_player = True
        for sid in (self._sig_state, self._sig_pos, self._sig_end):
            if sid:
                try:
                    self.player.disconnect(sid)
                except Exception:
                    pass
        self._sig_state = 0
        self._sig_pos = 0
        self._sig_end = 0

        mini = MiniPlayerWindow(
            application=app,
            player=self.player,
            tracks=self.tracks,
            queue=self.queue,
            queue_index=self.queue_index,
            active_track_path=self.active_track_path,
            playlists=self.playlists,
            repeat_mode=self.repeat_mode,
            shuffle_enabled=self.shuffle_enabled,
            show_remaining_time=self.show_remaining_time,
            last_pos=self._last_pos,
            last_dur=self._last_dur,
        )
        mini.present()
        self.close()

    def _on_close_request(self, *_args):
        w, h = self.get_default_size()
        self.settings.set_int("window-width", w)
        self.settings.set_int("window-height", h)
        self._save_column_state()
        if not self._switching_to_mini_player:
            self.player.stop()
        clear_texture_cache()
        return False
