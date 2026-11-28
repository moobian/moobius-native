from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple
import os

from gi.repository import Gdk, GdkPixbuf, GLib

try:
    from mutagen.mp3 import MP3
except ImportError:
    MP3 = None

MAX_TEXTURE_CACHE = 48
_texture_cache: "OrderedDict[Tuple[str, int], Gdk.Texture]" = OrderedDict()


@dataclass
class Track:
    path: str
    title: str
    artist: str
    album: str
    genre: str
    year: int
    duration: float
    track_num: int = 0
    total_tracks: int = 0
    bitrate: int = 0  # kbps
    has_cover: bool = False
    _search_blob: str = field(init=False, repr=False)
    _title_key: str = field(init=False, repr=False)
    _album_key: Tuple[str, int, str] = field(init=False, repr=False)
    _artist_key: Tuple[str, str, int] = field(init=False, repr=False)
    _genre_key: Tuple[str, str, int] = field(init=False, repr=False)
    _year_key: Tuple[int, str, int] = field(init=False, repr=False)

    def __post_init__(self):
        t_low = self.title.lower()
        ar_low = self.artist.lower()
        al_low = self.album.lower()
        g_low = self.genre.lower()
        self._search_blob = f"{t_low}\x00{ar_low}\x00{al_low}\x00{g_low}\x00{self.year}"
        self._title_key = t_low
        self._album_key = (al_low, self.track_num, t_low)
        self._artist_key = (ar_low, al_low, self.track_num)
        self._genre_key = (g_low, ar_low, t_low)
        self._year_key = (self.year, al_low, self.track_num)


def get_cover_texture(file_path: str, size: int = 128) -> Optional[Gdk.Texture]:
    if MP3 is None:
        return None
    cache_key = (file_path, size)
    cached = _texture_cache.get(cache_key)
    if cached is not None:
        _texture_cache.move_to_end(cache_key)
        return cached

    try:
        audio = MP3(file_path)
        tags = audio.tags
        if not tags:
            return None
        for frame in tags.values():
            if getattr(frame, "FrameID", "") == "APIC" and getattr(frame, "data", None):
                loader = GdkPixbuf.PixbufLoader()
                if size > 0:
                    loader.set_size(size, size)
                loader.write(frame.data)
                loader.close()
                pixbuf = loader.get_pixbuf()
                if pixbuf:
                    tex = Gdk.Texture.new_for_pixbuf(pixbuf)
                    _texture_cache[cache_key] = tex
                    if len(_texture_cache) > MAX_TEXTURE_CACHE:
                        _texture_cache.popitem(last=False)
                    return tex
    except Exception:
        pass
    return None


def parse_mp3_file(file_path: str) -> Optional[Track]:
    p = Path(file_path)
    if not p.is_file() or p.suffix.lower() != ".mp3":
        return None

    title = p.stem
    artist = "Unknown Artist"
    album = "Unknown Album"
    genre = "Unknown Genre"
    year = 0
    duration = 0.0
    track_num = 0
    total_tracks = 0
    bitrate = 0
    has_cover = False

    if MP3 is not None:
        try:
            audio = MP3(file_path)
            duration = float(getattr(audio.info, "length", 0.0))
            raw_br = int(getattr(audio.info, "bitrate", 0))
            bitrate = raw_br // 1000 if raw_br > 0 else 0
            tags = audio.tags
            if tags:
                if "TIT2" in tags and tags["TIT2"].text:
                    title = str(tags["TIT2"].text[0]).strip() or title
                if "TPE1" in tags and tags["TPE1"].text:
                    artist = str(tags["TPE1"].text[0]).strip() or artist
                if "TALB" in tags and tags["TALB"].text:
                    album = str(tags["TALB"].text[0]).strip() or album
                if "TCON" in tags and tags["TCON"].text:
                    genre = str(tags["TCON"].text[0]).strip() or genre
                for year_tag in ("TDRC", "TYER"):
                    if year_tag in tags and tags[year_tag].text:
                        raw_y = str(tags[year_tag].text[0])[:4]
                        if raw_y.isdigit():
                            year = int(raw_y)
                            break
                if "TRCK" in tags and tags["TRCK"].text:
                    parts = str(tags["TRCK"].text[0]).split("/")
                    raw_t = parts[0].strip()
                    if raw_t.isdigit():
                        track_num = int(raw_t)
                    if len(parts) > 1:
                        raw_tot = parts[1].strip()
                        if raw_tot.isdigit():
                            total_tracks = int(raw_tot)
                has_cover = any(
                    getattr(frame, "FrameID", "") == "APIC" and getattr(frame, "data", None)
                    for frame in tags.values()
                )
        except Exception:
            pass

    return Track(
        path=str(p.resolve()),
        title=title,
        artist=artist,
        album=album,
        genre=genre,
        year=year,
        duration=duration,
        track_num=track_num,
        total_tracks=total_tracks,
        bitrate=bitrate,
        has_cover=has_cover,
    )


def populate_album_track_totals(tracks: List[Track]) -> None:
    album_counts: Counter = Counter()
    for t in tracks:
        if t.album and t.album != "Unknown Album":
            album_counts[(t.album.lower(), t.artist.lower())] += 1
    for t in tracks:
        if t.total_tracks <= 0:
            cnt = album_counts.get((t.album.lower(), t.artist.lower()), 0)
            if cnt > 0:
                t.total_tracks = cnt


def scan_paths_for_mp3(paths: List[str]) -> List[Track]:
    tracks: List[Track] = []
    seen = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".mp3":
            resolved = str(p.resolve())
            if resolved not in seen:
                seen.add(resolved)
                t = parse_mp3_file(resolved)
                if t:
                    tracks.append(t)
        elif p.is_dir():
            for root, _dirs, filenames in os.walk(p):
                for fn in sorted(filenames):
                    if fn.lower().endswith(".mp3"):
                        full = str((Path(root) / fn).resolve())
                        if full not in seen:
                            seen.add(full)
                            t = parse_mp3_file(full)
                            if t:
                                tracks.append(t)
    populate_album_track_totals(tracks)
    return tracks


def get_default_music_dir() -> Optional[str]:
    music_dir = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_MUSIC)
    if music_dir and os.path.isdir(music_dir):
        return music_dir
    fallback = os.path.expanduser("~/Music")
    return fallback if os.path.isdir(fallback) else None
