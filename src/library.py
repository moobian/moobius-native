from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
from typing import Callable, Dict, List, Optional, Tuple

from gi.repository import Gdk, GdkPixbuf, GLib

SUPPORTED_EXTENSIONS = (".mp3", ".flac")
DEFAULT_TEXTURE_CACHE = 12
GRID_TEXTURE_CACHE = 8
MAX_TEXTURE_CACHE = DEFAULT_TEXTURE_CACHE
_texture_cache: "OrderedDict[Tuple[str, int], Gdk.Texture]" = OrderedDict()


def trim_texture_cache(max_entries: Optional[int] = None) -> None:
    limit = MAX_TEXTURE_CACHE if max_entries is None else max(0, int(max_entries))
    evicted = False
    while len(_texture_cache) > limit:
        _texture_cache.popitem(last=False)
        evicted = True
    if evicted:
        import gc
        gc.collect()


def set_texture_cache_limit(limit: int) -> None:
    global MAX_TEXTURE_CACHE
    MAX_TEXTURE_CACHE = max(1, int(limit))
    trim_texture_cache(MAX_TEXTURE_CACHE)

_mutagen_loaded = False
ID3 = None
MP3 = None
FLAC = None


def _ensure_mutagen() -> None:
    global _mutagen_loaded, ID3, MP3, FLAC
    if _mutagen_loaded:
        return
    _mutagen_loaded = True
    try:
        from mutagen.id3 import ID3 as _ID3
        from mutagen.mp3 import MP3 as _MP3
        ID3 = _ID3
        MP3 = _MP3
    except ImportError:
        pass
    try:
        from mutagen.flac import FLAC as _FLAC
        FLAC = _FLAC
    except ImportError:
        pass


class Track:
    __slots__ = (
        "path",
        "title",
        "artist",
        "album",
        "genre",
        "year",
        "duration",
        "track_num",
        "total_tracks",
        "bitrate",
        "has_cover",
        "_title_low",
        "_artist_low",
        "_album_low",
        "_genre_low",
    )

    def __init__(
        self,
        path: str,
        title: str,
        artist: str,
        album: str,
        genre: str,
        year: int,
        duration: float,
        track_num: int = 0,
        total_tracks: int = 0,
        bitrate: int = 0,
        has_cover: bool = False,
    ):
        self.path = path
        self.title = title
        self.artist = sys.intern(artist) if artist else "Unknown Artist"
        self.album = sys.intern(album) if album else "Unknown Album"
        self.genre = sys.intern(genre) if genre else "Unknown Genre"
        self.year = year
        self.duration = duration
        self.track_num = track_num
        self.total_tracks = total_tracks
        self.bitrate = bitrate
        self.has_cover = has_cover
        self._title_low = title.lower()
        self._artist_low = sys.intern(self.artist.lower())
        self._album_low = sys.intern(self.album.lower())
        self._genre_low = sys.intern(self.genre.lower())

    def matches_query(self, q: str) -> bool:
        return (
            q in self._title_low
            or q in self._artist_low
            or q in self._album_low
            or q in self._genre_low
            or (self.year > 0 and q in str(self.year))
        )

    @property
    def _title_key(self) -> str:
        return self._title_low

    @property
    def _album_key(self) -> Tuple[str, int, str]:
        return (self._album_low, self.track_num, self._title_low)

    @property
    def _artist_key(self) -> Tuple[str, str, int]:
        return (self._artist_low, self._album_low, self.track_num)

    @property
    def _artist_chronological_key(self) -> Tuple[str, int, str, int, str]:
        return (self._artist_low, self.year, self._album_low, self.track_num, self._title_low)

    @property
    def _genre_key(self) -> Tuple[str, str, str]:
        return (self._genre_low, self._artist_low, self._title_low)

    @property
    def _year_key(self) -> Tuple[int, str, int]:
        return (self.year, self._album_low, self.track_num)

    def to_cache_list(self, mtime_ns: int, size: int) -> list:
        return [
            mtime_ns,
            size,
            self.title,
            self.artist,
            self.album,
            self.genre,
            self.year,
            round(self.duration, 3),
            self.track_num,
            self.total_tracks,
            self.bitrate,
            1 if self.has_cover else 0,
        ]

    @classmethod
    def from_cache_entry(cls, path: str, entry) -> "Track":
        if isinstance(entry, list) and len(entry) >= 12:
            return cls(
                path=path,
                title=entry[2] or Path(path).stem,
                artist=entry[3] or "Unknown Artist",
                album=entry[4] or "Unknown Album",
                genre=entry[5] or "Unknown Genre",
                year=int(entry[6] or 0),
                duration=float(entry[7] or 0.0),
                track_num=int(entry[8] or 0),
                total_tracks=int(entry[9] or 0),
                bitrate=int(entry[10] or 0),
                has_cover=bool(entry[11]),
            )
        # Backwards compatibility with dict cache format
        return cls(
            path=path,
            title=entry.get("title", Path(path).stem),
            artist=entry.get("artist", "Unknown Artist"),
            album=entry.get("album", "Unknown Album"),
            genre=entry.get("genre", "Unknown Genre"),
            year=int(entry.get("year", 0)),
            duration=float(entry.get("duration", 0.0)),
            track_num=int(entry.get("track_num", 0)),
            total_tracks=int(entry.get("total_tracks", 0)),
            bitrate=int(entry.get("bitrate", 0)),
            has_cover=bool(entry.get("has_cover", False)),
        )


def _cache_file_path() -> Path:
    cache_root = GLib.get_user_cache_dir() or os.path.expanduser("~/.cache")
    return Path(cache_root) / "moobius" / "library_cache.json"


def _playlists_file_path() -> Path:
    data_root = GLib.get_user_data_dir() or os.path.expanduser("~/.local/share")
    return Path(data_root) / "moobius" / "playlists.json"


def load_playlists() -> Dict[str, List[str]]:
    pf = _playlists_file_path()
    try:
        if pf.is_file():
            raw = json.loads(pf.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cleaned: Dict[str, List[str]] = {}
                for name, items in raw.items():
                    if isinstance(name, str) and name.strip() and isinstance(items, list):
                        cleaned[name.strip()] = [str(x) for x in items if isinstance(x, str)]
                return cleaned
    except Exception:
        pass
    return {}


def save_playlists(playlists: Dict[str, List[str]]) -> None:
    pf = _playlists_file_path()
    try:
        pf.parent.mkdir(parents=True, exist_ok=True)
        pf.write_text(json.dumps(playlists, indent=2), encoding="utf-8")
    except Exception:
        pass


def load_metadata_cache() -> dict:
    cf = _cache_file_path()
    try:
        if cf.is_file():
            data = json.loads(cf.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def save_metadata_cache(cache: dict) -> None:
    cf = _cache_file_path()
    try:
        cf.parent.mkdir(parents=True, exist_ok=True)
        cf.write_text(json.dumps(cache, separators=(",", ":")), encoding="utf-8")
    except Exception:
        pass


def clear_texture_cache() -> None:
    if _texture_cache:
        _texture_cache.clear()
        import gc
        gc.collect()


def _pixbuf_to_texture(img_bytes: bytes, size: int) -> Optional[Gdk.Texture]:
    if not img_bytes:
        return None
    loader = GdkPixbuf.PixbufLoader()
    if size > 0:
        loader.set_size(size, size)
    loader.write(img_bytes)
    loader.close()
    pixbuf = loader.get_pixbuf()
    if not pixbuf:
        return None
    tex = Gdk.Texture.new_for_pixbuf(pixbuf)
    del pixbuf
    return tex


def get_cover_texture(file_path: str, size: int = 128) -> Optional[Gdk.Texture]:
    if not file_path:
        return None
    cache_key = (file_path, size)
    cached = _texture_cache.get(cache_key)
    if cached is not None:
        _texture_cache.move_to_end(cache_key)
        return cached

    _ensure_mutagen()
    ext = Path(file_path).suffix.lower()
    try:
        if ext == ".flac" and FLAC is not None:
            audio = FLAC(file_path)
            pics = getattr(audio, "pictures", None) or []
            for pic in pics:
                if getattr(pic, "data", None):
                    tex = _pixbuf_to_texture(pic.data, size)
                    if tex:
                        _texture_cache[cache_key] = tex
                        if len(_texture_cache) > MAX_TEXTURE_CACHE:
                            _texture_cache.popitem(last=False)
                        return tex
        elif ID3 is not None or MP3 is not None:
            tags = ID3(file_path, translate=False) if ID3 is not None else MP3(file_path).tags
            if tags:
                for frame in tags.values():
                    if getattr(frame, "FrameID", "") == "APIC" and getattr(frame, "data", None):
                        tex = _pixbuf_to_texture(frame.data, size)
                        if tex:
                            _texture_cache[cache_key] = tex
                            if len(_texture_cache) > MAX_TEXTURE_CACHE:
                                _texture_cache.popitem(last=False)
                            return tex
    except Exception:
        pass
    return None


def _first_vc_tag(tags, *keys: str) -> Optional[str]:
    if not tags:
        return None
    for k in keys:
        vals = tags.get(k) or tags.get(k.lower()) or tags.get(k.upper())
        if vals and len(vals) > 0:
            s = str(vals[0]).strip()
            if s:
                return s
    return None


def parse_audio_file(file_path: str, st: Optional[os.stat_result] = None) -> Optional[Track]:
    _ensure_mutagen()
    p = Path(file_path)
    if st is None:
        try:
            st = p.stat()
        except OSError:
            return None
    ext = p.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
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

    if ext == ".flac" and FLAC is not None:
        try:
            audio = FLAC(file_path)
            duration = float(getattr(audio.info, "length", 0.0))
            raw_br = int(getattr(audio.info, "bitrate", 0))
            bitrate = raw_br // 1000 if raw_br > 0 else 0

            v_title = _first_vc_tag(audio, "TITLE")
            v_artist = _first_vc_tag(audio, "ARTIST", "ALBUMARTIST")
            v_album = _first_vc_tag(audio, "ALBUM")
            v_genre = _first_vc_tag(audio, "GENRE")
            v_date = _first_vc_tag(audio, "DATE", "YEAR")
            v_track = _first_vc_tag(audio, "TRACKNUMBER")
            v_total = _first_vc_tag(audio, "TOTALTRACKS", "TRACKTOTAL")

            if v_title:
                title = v_title
            if v_artist:
                artist = v_artist
            if v_album:
                album = v_album
            if v_genre:
                genre = v_genre
            if v_date:
                raw_y = v_date[:4]
                if raw_y.isdigit():
                    year = int(raw_y)
            if v_track:
                parts = v_track.split("/")
                raw_t = parts[0].strip()
                if raw_t.isdigit():
                    track_num = int(raw_t)
                if len(parts) > 1 and parts[1].strip().isdigit():
                    total_tracks = int(parts[1].strip())
            if v_total and v_total.isdigit():
                total_tracks = int(v_total)

            pics = getattr(audio, "pictures", None) or []
            has_cover = any(bool(getattr(pic, "data", None)) for pic in pics)
        except Exception:
            pass
    elif MP3 is not None:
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


parse_mp3_file = parse_audio_file


def populate_album_track_totals(tracks: List[Track]) -> None:
    album_counts: Counter = Counter()
    for t in tracks:
        if t.album and t.album != "Unknown Album":
            album_counts[(t._album_low, t._artist_low)] += 1
    for t in tracks:
        if t.total_tracks <= 0:
            cnt = album_counts.get((t._album_low, t._artist_low), 0)
            if cnt > 0:
                t.total_tracks = cnt


def _collect_audio_entries(paths: List[str]) -> List[Tuple[str, int, int]]:
    entries: List[Tuple[str, int, int]] = []
    seen = set()

    def _add_file(fp: str):
        if fp in seen:
            return
        try:
            st = os.stat(fp)
            if os.path.isfile(fp) and fp.lower().endswith(SUPPORTED_EXTENSIONS):
                seen.add(fp)
                entries.append((fp, st.st_mtime_ns, st.st_size))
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
                    if fn.lower().endswith(SUPPORTED_EXTENSIONS):
                        _add_file(os.path.join(root, fn))
    return entries


def scan_paths_for_audio(
    paths: List[str],
    on_batch: Optional[Callable[[List[Track]], None]] = None,
) -> List[Track]:
    entries = _collect_audio_entries(paths)
    if not entries:
        return []

    cache = load_metadata_cache()
    new_cache: dict = {}
    cached_tracks: List[Track] = []
    to_parse: List[Tuple[str, int, int]] = []

    for fp, mtime_ns, size in entries:
        c = cache.get(fp)
        if isinstance(c, list) and len(c) >= 12 and c[0] == mtime_ns and c[1] == size:
            cached_tracks.append(Track.from_cache_entry(fp, c))
            new_cache[fp] = c
        elif isinstance(c, dict) and c.get("mtime_ns") == mtime_ns and c.get("size") == size:
            tr = Track.from_cache_entry(fp, c)
            cached_tracks.append(tr)
            new_cache[fp] = tr.to_cache_list(mtime_ns, size)
        else:
            to_parse.append((fp, mtime_ns, size))

    del cache
    tracks: List[Track] = list(cached_tracks)
    if cached_tracks and on_batch:
        populate_album_track_totals(cached_tracks)
        on_batch(cached_tracks)

    if to_parse:
        _ensure_mutagen()
        workers = min(6, max(2, (os.cpu_count() or 4)))
        parsed_batch: List[Track] = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(parse_audio_file, fp): (fp, mtime_ns, size) for fp, mtime_ns, size in to_parse}
            for fut in futures:
                fp, mtime_ns, size = futures[fut]
                t = fut.result()
                if t:
                    tracks.append(t)
                    parsed_batch.append(t)
                    new_cache[fp] = t.to_cache_list(mtime_ns, size)
                    if len(parsed_batch) >= 64 and on_batch:
                        on_batch(list(parsed_batch))
                        parsed_batch.clear()
        if parsed_batch and on_batch:
            on_batch(parsed_batch)

    populate_album_track_totals(tracks)
    save_metadata_cache(new_cache)
    return tracks


scan_paths_for_mp3 = scan_paths_for_audio


def get_default_music_dir() -> Optional[str]:
    music_dir = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_MUSIC)
    if music_dir and os.path.isdir(music_dir):
        return music_dir
    fallback = os.path.expanduser("~/Music")
    return fallback if os.path.isdir(fallback) else None
