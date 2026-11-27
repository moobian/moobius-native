from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
import os

from gi.repository import Gdk, GdkPixbuf, GLib

try:
    from mutagen.mp3 import MP3
    from mutagen.id3 import ID3
except ImportError:
    MP3 = None
    ID3 = None


@dataclass
class Track:
    path: str
    title: str
    artist: str
    album: str
    year: int
    duration: float
    track_num: int = 0
    cover_texture: Optional[Gdk.Texture] = None


def _extract_cover_texture(id3_tags) -> Optional[Gdk.Texture]:
    if not id3_tags:
        return None
    for frame in id3_tags.values():
        if getattr(frame, "FrameID", "") == "APIC" and getattr(frame, "data", None):
            try:
                loader = GdkPixbuf.PixbufLoader()
                loader.write(frame.data)
                loader.close()
                pixbuf = loader.get_pixbuf()
                if pixbuf:
                    return Gdk.Texture.new_for_pixbuf(pixbuf)
            except Exception:
                continue
    return None


def parse_mp3_file(file_path: str) -> Optional[Track]:
    p = Path(file_path)
    if not p.is_file() or p.suffix.lower() != ".mp3":
        return None

    title = p.stem
    artist = "Unknown Artist"
    album = "Unknown Album"
    year = 0
    duration = 0.0
    track_num = 0
    cover_texture = None

    if MP3 is not None:
        try:
            audio = MP3(file_path)
            duration = float(getattr(audio.info, "length", 0.0))
            tags = audio.tags
            if tags:
                if "TIT2" in tags and tags["TIT2"].text:
                    title = str(tags["TIT2"].text[0]).strip() or title
                if "TPE1" in tags and tags["TPE1"].text:
                    artist = str(tags["TPE1"].text[0]).strip() or artist
                if "TALB" in tags and tags["TALB"].text:
                    album = str(tags["TALB"].text[0]).strip() or album
                for year_tag in ("TDRC", "TYER"):
                    if year_tag in tags and tags[year_tag].text:
                        raw_y = str(tags[year_tag].text[0])[:4]
                        if raw_y.isdigit():
                            year = int(raw_y)
                            break
                if "TRCK" in tags and tags["TRCK"].text:
                    raw_t = str(tags["TRCK"].text[0]).split("/")[0]
                    if raw_t.isdigit():
                        track_num = int(raw_t)
                cover_texture = _extract_cover_texture(tags)
        except Exception:
            pass

    return Track(
        path=str(p.resolve()),
        title=title,
        artist=artist,
        album=album,
        year=year,
        duration=duration,
        track_num=track_num,
        cover_texture=cover_texture,
    )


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
    return tracks


def get_default_music_dir() -> Optional[str]:
    music_dir = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_MUSIC)
    if music_dir and os.path.isdir(music_dir):
        return music_dir
    fallback = os.path.expanduser("~/Music")
    return fallback if os.path.isdir(fallback) else None
