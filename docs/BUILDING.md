# Building & Packaging Moobius as a GNOME 50 Flatpak

## 1. Prerequisites

Install `flatpak` and `flatpak-builder` on your Linux distribution, then add Flathub and install the **GNOME 50** runtime and SDK:

```bash
flatpak remote-add --if-not-exists --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user -y flathub org.gnome.Platform//50 org.gnome.Sdk//50
```

## 2. Directory Structure

```text
moobius-native/
├── meson.build                                     # Top-level Meson build definition
├── meson_options.txt                               # Build profile options (default/development)
├── README.md                                       # Overview & quick-start guide
├── build-aux/
│   └── flatpak/
│       ├── io.github.moobius.Player.yml            # Flatpak manifest targeting GNOME 50
│       └── build-flatpak.sh                        # Automated build, bundle & install script
├── data/
│   ├── meson.build                                 # Desktop, AppStream, GSettings & GResource rules
│   ├── io.github.moobius.Player.desktop.in         # XDG Desktop entry
│   ├── io.github.moobius.Player.metainfo.xml.in    # AppStream metadata for GNOME Software
│   ├── io.github.moobius.Player.gschema.xml        # GSettings schema (window size, view mode, sort, volume)
│   ├── moobius.gresource.xml                       # Embedded CSS resource bundle manifest
│   ├── style.css                                   # Libadwaita 1.9 / Nautilus CSS styling
│   └── icons/
│       ├── meson.build
│       └── hicolor/
│           ├── scalable/apps/io.github.moobius.Player.svg
│           └── symbolic/apps/io.github.moobius.Player-symbolic.svg
├── src/
│   ├── meson.build                                 # Python module & executable installation
│   ├── moobius.in                                  # Executable entry-point script
│   ├── __init__.py
│   ├── main.py                                     # Adw.Application lifecycle & GResource loader
│   ├── window.py                                   # Nautilus UI, 3 view modes, sidebar Now Playing card
│   ├── library.py                                  # Offline MP3 scanner & ID3/APIC artwork parser
│   └── player.py                                   # GStreamer playbin audio engine & scrubbing
├── po/
│   ├── meson.build
│   ├── LINGUAS
│   └── POTFILES.in
└── docs/
    └── BUILDING.md                                 # Detailed Flatpak & Meson build documentation
```

## 3. Manual Flatpak Build & Offline Bundle Creation

1. **Compile and export to a local OSTree repository:**
   ```bash
   flatpak-builder --force-clean --user --install-deps-from=flathub \
     --repo=.flatpak-repo .flatpak-build \
     build-aux/flatpak/io.github.moobius.Player.yml
   ```

2. **Create a distributable `.flatpak` single-file bundle:**
   ```bash
   flatpak build-bundle .flatpak-repo moobius-1.0.0-x86_64.flatpak io.github.moobius.Player
   ```

3. **Install and launch the bundle:**
   ```bash
   flatpak install --user -y moobius-1.0.0-x86_64.flatpak
   flatpak run io.github.moobius.Player
   ```

## 4. Sandbox Permissions Explained

The manifest (`build-aux/flatpak/io.github.moobius.Player.yml`) follows strict offline least-privilege sandboxing:
- **No `--share=network`**: Moobius is 100% offline and requests zero network access at runtime.
- **`--filesystem=xdg-music:ro`**: Read-only access to the user's XDG Music directory (`~/Music`), while additional folders/files can be selected on demand via the XDG Desktop Portal (`Gtk.FileDialog`).
- **`--socket=pulseaudio`**: Low-latency audio output via PipeWire / PulseAudio.
- **`--socket=wayland` & `--socket=fallback-x11`**: Native Wayland rendering with X11 fallback.

## 5. Native Meson Build (Without Flatpak)

If you have GTK 4 (`>= 4.18`), Libadwaita (`>= 1.9`), GStreamer (`>= 1.24`), and `python3-mutagen` installed natively on your host system:

```bash
meson setup _build --prefix=/usr/local
meson compile -C _build
sudo meson install -C _build
moobius
```
