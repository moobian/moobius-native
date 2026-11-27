from gi.repository import GObject, Gst, GLib
from typing import Optional
from .library import Track


class AudioPlayer(GObject.Object):
    __gsignals__ = {
        "state-changed": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),
        "position-updated": (GObject.SignalFlags.RUN_FIRST, None, (float, float)),
        "track-ended": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self):
        super().__init__()
        self.playbin = Gst.ElementFactory.make("playbin", "moobius-playbin")
        self.is_playing = False
        self.current_track: Optional[Track] = None
        self._poll_id = 0
        self._last_sec = -1

        bus = self.playbin.get_bus()
        bus.add_signal_watch()
        bus.connect("message::eos", self._on_eos)
        bus.connect("message::state-changed", self._on_bus_state_changed)

    def load_and_play(self, track: Track):
        self.stop()
        self.current_track = track
        self._last_sec = -1
        uri = Gst.filename_to_uri(track.path)
        self.playbin.set_property("uri", uri)
        self.play()

    def play(self):
        if not self.current_track:
            return
        self.playbin.set_state(Gst.State.PLAYING)
        self.is_playing = True
        self._start_polling()
        self.emit("state-changed", True)

    def pause(self):
        self.playbin.set_state(Gst.State.PAUSED)
        self.is_playing = False
        self._stop_polling()
        self.emit("state-changed", False)

    def toggle_play_pause(self):
        if self.is_playing:
            self.pause()
        else:
            self.play()

    def stop(self):
        self._stop_polling()
        self.playbin.set_state(Gst.State.NULL)
        self.is_playing = False
        self._last_sec = -1
        self.emit("state-changed", False)

    def seek(self, seconds: float):
        if not self.current_track:
            return
        ns = max(0, int(seconds * Gst.SECOND))
        self.playbin.seek_simple(
            Gst.Format.TIME,
            Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
            ns,
        )
        self._last_sec = -1

    def set_volume(self, value: float):
        clamped = max(0.0, min(1.0, value))
        self.playbin.set_property("volume", clamped)

    def _start_polling(self):
        if self._poll_id == 0:
            self._poll_id = GLib.timeout_add(500, self._poll_position)

    def _stop_polling(self):
        if self._poll_id != 0:
            GLib.source_remove(self._poll_id)
            self._poll_id = 0

    def _poll_position(self) -> bool:
        if not self.is_playing:
            self._poll_id = 0
            return False
        ok_pos, pos_ns = self.playbin.query_position(Gst.Format.TIME)
        ok_dur, dur_ns = self.playbin.query_duration(Gst.Format.TIME)
        pos = (pos_ns / Gst.SECOND) if ok_pos else 0.0
        dur = (dur_ns / Gst.SECOND) if ok_dur else (self.current_track.duration if self.current_track else 0.0)
        whole_sec = int(pos)
        if whole_sec != self._last_sec:
            self._last_sec = whole_sec
            self.emit("position-updated", pos, dur)
        return True

    def _on_eos(self, *_args):
        self._stop_polling()
        self.is_playing = False
        self._last_sec = -1
        self.emit("state-changed", False)
        self.emit("track-ended")

    def _on_bus_state_changed(self, _bus, msg):
        if msg.src != self.playbin:
            return
        _old, new, _pending = msg.parse_state_changed()
        playing = new == Gst.State.PLAYING
        if playing != self.is_playing:
            self.is_playing = playing
            self.emit("state-changed", playing)
