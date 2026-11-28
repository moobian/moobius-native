from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from gi.repository import Gdk, GdkPixbuf, GLib

try:
    from mutagen.id3 import ID3
    from mutagen.mp3 import MP3
except ImportError:
    ID3 = None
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
    _artist_chronological_key: Tuple[str, int, str, int, str] = field(init=False, repr=False)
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
        self._artist_chronological_key = (ar_low, self.year, al_low, self.track_num, t_low)
        self._genre_key = (g_low, ar_low, t_low)
        self._year_key = (self.year, al_low, self.track_num)

    def to_cache_dict(self, mtime_ns: int, size: int) -> dict:
        return {
            "mtime_ns": mtime_ns,
            "size": size,
            "title": self.title,
            "artist": self.artist,
            "album": self.album,
            "genre": self.genre,
            "year": self.year,
            "duration": self.duration,
            "track_num": self.track_num,
            "total_tracks": self.total_tracks,
            "bitrate": self.bitrate,
            "has_cover": self.has_cover,
        }

    @classmethod
    def from_cache_dict(cls, path: str, d: dict) -> "Track":
        return cls(
            path=path,
            title=d.get("title", Path(path).stem),
            artist=d.get("artist", "Unknown Artist"),
            album=d.get("album", "Unknown Album"),
            genre=d.get("genre", "Unknown Genre"),
            year=int(d.get("year", 0)),
            duration=float(d.get("duration", 0.0)),
            track_num=int(d.get("track_num", 0)),
            total_tracks=int(d.get("total_tracks", 0)),
            bitrate=int(d.get("bitrate", 0)),
            has_cover=bool(d.get("has_cover", False)),
        )


def _cache_file_path() -> Path:
    cache_root = GLib.get_user_cache_dir() or os.path.expanduser("~/.cache")
    return Path(cache_root) / "moobius" / "library_cache.json"


def load_metadata_cache() -> Dict[str, dict]:
    cf = _cache_file_path()
    try:
        if cf.is_file():
            data = json.loads(cf.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def save_metadata_cache(cache: Dict[str, dict]) -> None:
    cf = _cache_file_path()
    try:
        cf.parent.mkdir(parents=True, exist_ok=True)
        cf.write_text(json.dumps(cache, separators=(",", ":")), encoding="utf-8")
    except Exception:
        pass


def get_cover_texture(file_path: str, size: int = 128) -> Optional[Gdk.Texture]:
    if ID3 is None and MP3 is None:
        return None
    cache_key = (file_path, size)
    cached = _texture_cache.get(cache_key)
    if cached is not None:
        _texture_cache.move_to_end(cache_key)
        return cached

    try:
        tags = ID3(file_path, translate=False) if ID3 is not None else MP3(file_path).tags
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


def parse_mp3_file(file_path: str, st: Optional[os.stat_result] = None) -> Optional[Track]:
    p = Path(file_path)
    if st is None:
        try:
            st = p.stat()
        except OSError:
            return None
    if not p.suffix.lower() == ".mp3":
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
        path=file_path,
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


def _collect_mp3_entries(paths: List[str]) -> List[Tuple[str, os.stat_result]]:
    entries: List[Tuple[str, os.stat_result]] = []
    seen = set()

    def _add_file(fp: str):
        if fp in seen:
            return
        try:
            st = os.stat(fp)
            if os.path.isfile(fp) and fp.lower().endswith(".mp3"):
                seen.add(fp)
                entries.append((fp, st))
        except OSError:
            pass

    for raw in paths:
        if not raw:
            continue
        if os.path.isfile(raw):
            _add_file(os.path.abspath(raw))
        elif os.path.isdir(raw):
            abs_root = os.path.abspath(raw)
            for root, _dirs, filenames in os.walk(abs_root):
                filenames.sort()
                for fn in filenames:
                    if fn.lower().endswith(".mp3"):
                        _add_file(os.path.join(root, fn))
    return entries


def scan_paths_for_mp3(
    paths: List[str],
    on_batch: Optional[Callable[[List[Track]], None]] = None,
) -> List[Track]:
    entries = _collect_mp3_entries(paths)
    if not entries:
        return []

    cache = load_metadata_cache()
    new_cache: Dict[str, dict] = {}
    cached_tracks: List[Track] = []
    to_parse: List[Tuple[str, os.stat_result]] = []

    for fp, st in entries:
        c = cache.get(fp)
        if c and c.get("mtime_ns") == st.st_mtime_ns and c.get("size") == st.st_size:
            cached_tracks.append(Track.from_cache_dict(fp, c))
            new_cache[fp] = c
        else:
            to_parse.append((fp, st))

    tracks: List[Track] = list(cached_tracks)
    if cached_tracks and on_batch:
        populate_album_track_totals(cached_tracks)
        on_batch(cached_tracks)

    if to_parse:
        workers = min(8, max(2, (os.cpu_count() or 4)))
        parsed_batch: List[Track] = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(parse_mp3_file, fp, st): (fp, st) for fp, st in to_parse}
            for fut in futures:
                fp, st = futures[fut]
                t = fut.result()
                if t:
                    tracks.append(t)
                    parsed_batch.append(t)
                    new_cache[fp] = t.to_cache_dict(st.st_mtime_ns, st.st_size)
                    if len(parsed_batch) >= 64 and on_batch:
                        on_batch(list(parsed_batch))
                        parsed_batch.clear()
        if parsed_batch and on_batch:
            on_batch(parsed_batch)

    populate_album_track_totals(tracks)
    save_metadata_cache(new_cache)
    return tracks


def get_default_music_dir() -> Optional[str]:
    music_dir = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_MUSIC)
    if music_dir and os.path.isdir(music_dir):
        return music_dir
    fallback = os.path.expanduser("~/Music")
    return fallback if os.path.isdir(fallback) else None
