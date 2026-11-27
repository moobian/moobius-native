# Moobius — Native GNOME 50 / Libadwaita 1.9 MP3 Player

**Moobius** (`io.github.moobius.Player`) is an offline, native desktop music player modeled after **GNOME Files (Nautilus)** and built with **Python 3**, **GTK 4**, **Libadwaita 1.9**, and **GStreamer**.

## Key Features
- **Nautilus-Inspired Interface**: `AdwNavigationSplitView` sidebar, interactive pathbar breadcrumbs, Adwaita Light & Dark support, and rounded pill navigation rows.
- **Three View Modes**:
  - **List View** (`Ctrl+1`): Standard two-line rows with album cover art, title, artist/album subtitle, release year badge, and track duration.
  - **Compact List View** (`Ctrl+2`): High-density single-line rows with 20px micro artwork and folder item count badges.
  - **Grid View** (`Ctrl+3`): Card-based folder and album cover grid.
- **Now Playing Sidebar Card**: Displays the active square album cover, live `Playing` / `Paused` status badge, and track metadata directly underneath **Play Queue**.
- **100% Offline MP3 Playback & Metadata**: Parses ID3v1/ID3v2 tags and embedded `APIC` album art offline via `mutagen` and plays local `.mp3` files via GStreamer (`playbin`) with scrubbing, previous/next controls, and volume persistence.

## Quick Flatpak Build & Install

```bash
chmod +x build-aux/flatpak/build-flatpak.sh
./build-aux/flatpak/build-flatpak.sh
```

Once installed, run from your GNOME Application Overview or terminal:

```bash
flatpak run io.github.moobius.Player
```

See [`docs/BUILDING.md`](docs/BUILDING.md) for manual `flatpak-builder` instructions, sandbox permissions, and native Meson build details.
