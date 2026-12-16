# Changelog

## v44 (Mini-Player Repeat & Shuffle Controls + Compact Left Controls)
- **Repeat Album, Repeat Track & Shuffle in Mini-Player (`src/window.py`, `data/style.css`):** Added `Repeat Album`, `Repeat Track`, and `Shuffle` toggle buttons to the right of the mini-player track scrubber row, synced with `repeat_mode` and `shuffle_enabled` state.
- **Compact Left Transport & Volume Controls:** Reduced mini-player transport button sizes, volume slider width, and left-pane width allocation so the right-hand scrubber and mode controls have ample horizontal space.

## v43 (Lower Texture Cache Limits & Clear Album Grid Textures on View Change)
- **Reduced Cover Texture Cache Limits (`src/library.py`):** Lowered `DEFAULT_TEXTURE_CACHE` from `32` to `12` and `GRID_TEXTURE_CACHE` from `16` to `8`, triggering garbage collection (`gc.collect()`) on cache eviction/clear to release decoded `Gdk.Texture` allocations sooner.
- **Clear Album Grid Textures on View Change (`src/window.py`):** Updated `MoobiusWindow._clear_inactive_view_models()` to call `clear_texture_cache()` and `gc.collect()` whenever switching away from `album_grid` (including exiting Albums or Artist Album grids), freeing decoded grid cover art immediately.

## v42 (Remove Unsupported CSS max-width/max-height & Width Clamping)
- **GTK4 CSS Theme Warning Fix (`data/style.css`):** Removed unsupported `max-height` and `max-width` properties from `.mini-player-window` while retaining `min-height: 100px` and `min-width: 500px`.
- **Width Bounds Guard (`src/window.py`):** Clamped `MiniPlayerWindow` default width between `500px` and `1200px` at `100px` height in `_on_width_changed`.

## v41 (Mini-Player Size Bounds, Centered Rolling Label & Ctrl+M Shortcut)
- **Fixed Height & Max Width (`MiniPlayerWindow`, `data/style.css`):** Locked mini-player window height at `100px` and capped horizontal resizing between `500px` and `1200px` via CSS `min-height`/`max-height`/`min-width`/`max-width` and surface size constraints.
- **Centered Track Label (`RollingTrackLabel`):** Centered non-scrolling track metadata horizontally over the track scrubber row.
- **Keyboard Shortcut (`MiniPlayerWindow`):** Added `<Primary>m` (`Ctrl+M`) shortcut to close the mini-player and restore the main window, matching the close button.

## v40 (Remaining Time Toggle on Total Time & Mini-Player Bottom Padding)
- **Total / Remaining Time Toggle (`MainWindow` & `MiniPlayerWindow`):** Kept the left scrubber label fixed as elapsed time and moved the click-to-toggle remaining time (`-M:SS`) behavior to the right total duration label.
- **Mini-Player Body Padding (`data/style.css`):** Updated `.mini-player-body` padding to `12px 12px 8px 12px`.

## v39 (Mini-Player Footer Alignment & Slider Vertical Sync)
- **Footer-Anchored Mini-Player Layout (`MiniPlayerWindow`):** Aligned both the left controls pane and right track/scrubber pane to the bottom (`Gtk.Align.END`) with reduced bottom padding (`4px`) and added top clearance (`12px`) so controls sit cleanly near the footer and stay clear of the top-right close overlay.
- **Vertical Alignment for Volume Slider & Scrubber:** Paired the top rows (`btn_row` and `rolling_label`) and bottom rows (`vol_row` and `scrub_row`) using vertical `Gtk.SizeGroup`s and normalized slider margins/heights so the volume slider and track scrubber align horizontally on the same baseline.

## v38 (PangoCairo Drawing Fix for Mini-Player Rolling Track Label)
- **Fix `AttributeError` in `RollingTrackLabel._on_draw` (`src/window.py`):** Imported `PangoCairo` (`gi.require_version("PangoCairo", "1.0")`) and replaced `Pango.cairo_show_layout(cr, layout)` with `PangoCairo.show_layout(cr, layout)`.

## v37 (Overlay Close Button & Draggable Mini-Player Window)
- **Compact Overlay Close Control (`MiniPlayerWindow`):** Removed the separate headerbar vertical strip in favor of a hidden titlebar, a `Gtk.WindowHandle` drag wrapper, and a compact `18x18px` top-right `.mini-player-close-btn` overlay button styled with Rewaita theme variables (`var(--window-fg-color, @window_fg_color)`).

## v36 (Mini-Player Mode & Uninterrupted Window Switching)
- **500×100px Mini-Player Window (`MiniPlayerWindow`):** Added a resizable `500x100px` mini-player window with only a close button control, placing play/pause and previous/next buttons above a volume slider on the left third, and rolling artist/track/album text above a track scrubber with elapsed and total duration labels on the right.
- **Hamburger Menu & `Ctrl + M` Access:** Added the `Mini Player` entry to the hamburger menu and bound `<Primary>m` (`Ctrl + M`) in `src/window.py`.
- **Uninterrupted Playback Across Window Switches:** Handed off the active `AudioPlayer` and playback state between the main window and mini-player window without stopping GStreamer playback when switching modes.

## v35 (Center-Aligned Year & Track Columns)
- **Center-Aligned Year & Track Cells:** Updated `Gtk.ColumnView` cell label alignment in `src/window.py` so `year` and `track_num` columns use `xalign=0.5` (center alignment) while keeping `duration` and `bitrate` right-aligned (`xalign=1.0`).

## v34 (Nautilus Sidebar Background Color)
- **Sidebar & Sidebar Headerbar Background:** Updated `.nautilus-sidebar` and `.sidebar-headerbar` in `data/style.css` to use `var(--sidebar-bg-color, @sidebar_bg_color)` (with matching foreground `var(--sidebar-fg-color, @sidebar_fg_color)`) instead of a hardcoded `color-mix(..., 90% / 10%)` blend so the left pane matches GNOME Nautilus's sidebar background under Rewaita.

## v33 (Main Window Rewaita Theme Fix)
- **Transparent Main Pane & Header/Transport Surfaces:** Updated `.main-content-headerbar`, `.list-scrolled-window`, `columnview`, `columnview header`, `columnview header button`, `.player-transport-bar`, `.album-grid-view`, `.album-detail-view`, and `.artist-list-view` in `data/style.css` to remove hardcoded `@headerbar_bg_color`, `@headerbar_fg_color`, and `@borders` overrides that were masking Rewaita styling in the right/main pane.

## v32 (Flatpak Theme Sandbox Access)
- **Expanded Flatpak Theme & Config Permissions:** Added `xdg-data/themes:ro`, `xdg-config/dconf:ro`, and unpinned `GTK_THEME=` in `build-aux/flatpak/io.github.moobius.Player.yml`, and updated `build-aux/flatpak/build-flatpak.sh` to apply the corresponding user Flatpak overrides on install.

## v31 (Rewaita Theme Compatibility)
- **Theme-Friendly CSS:** Replaced `@warning_color` and `shade(@window_bg_color, 0.90)` rules in `data/style.css` so custom palettes and color-mix styling adapt cleanly without relying on fallback-only named colors.
- **Flatpak GTK Theme Access:** Added `xdg-config/gtk-3.0:ro` and `xdg-config/gtk-4.0:ro` filesystem permissions in `build-aux/flatpak/io.github.moobius.Player.yml` so sandboxed builds can read Rewaita-generated GTK CSS overrides.

## v30 (Album Grid RAM Reduction)
- **Tighter Grid Texture Cache & Unbind Cleanup:** Lowered the active texture cache cap to `16` entries (`GRID_TEXTURE_CACHE`) while album grids are displayed, trimmed cached textures when leaving album grid views in `src/library.py`, and released paintables on grid item unbind in `src/window.py`.

## v29 (Locked 2px Edge Spacer Column & Fit Columns to Window)
- **Locked 2px Right-Edge Column:** Added a non-resizable, non-removable `2px` edge column (`__edge_spacer__`) at the right edge of `column_view` in `src/window.py` and excluded it from column reordering, visibility toggles, and saved column state.
- **Fit Columns to Window:** Added the `Fit Columns to Window` action (`win.fit-columns-to-window`) to the Sort menu and implemented proportional column width fitting in `src/window.py`.

## v28 (Closer Header Search Bar & Loose Centering)
- **Header Search Alignment:** Switched `content_header` centering policy from `Adw.CenteringPolicy.STRICT` to `Adw.CenteringPolicy.LOOSE` and adjusted `search_entry` minimum width (`320px`) and margins in `src/window.py` so the search bar sits naturally closer to the Back/Forward navigation arrows without excess empty space.

## v27 (Thinner Slider Line & Borderless Active Album Card Highlight)
- **Thinner Scrub & Volume Slider Track:** Updated `scale.track-scrub-scale` and `scale.volume-control-scale` trough/highlight sizing (`min-height: 3px`) and vertical slider centering in `data/style.css` so the slider line is visibly thinner than the 14px/13px handles while preserving non-negative trough allocation.
- **Borderless Active Album Card Highlight:** Removed the `2px` border outline from `.album-grid-card`, `.active-playing-album-card`, and `.active-paused-album-card` in `data/style.css` so active playing and paused album cards display a clean background highlight without a surrounding line.

## v26 (Now Playing Badge Icon Fix & Larger Slider Handles)
- **Now Playing Badge Icon Mapping:** Fixed `np_status_badge` icon selection via a shared `_playback_state_icon()` helper in `src/window.py` so `media-playback-start-symbolic` (Play) is shown when actively playing and `media-playback-pause-symbolic` (Pause) is shown when paused.
- **Larger Slider Handles:** Increased `.track-scrub-scale slider` (`12px` -> `14px`) and `.volume-control-scale slider` (`11px` -> `13px`) dimensions by 2px in `data/style.css` while keeping non-negative trough sizing intact.

## v25 (Remove Alternating Row Shading)
- **Uniform Row Backgrounds:** Removed `columnview listview > row:nth-child(even)` and `.album-detail-track-list row:nth-child(even)` zebra-striping rules from `data/style.css` so all track rows share a clean, uniform background across All Songs, Playlists, Play Queue, and Album Detail views.

## v24 (GtkScale Trough Minimum Height Fix)
- **Slider Trough Allocation Fix:** Added explicit `min-height: 4px` to `scale.track-scrub-scale trough` and `scale.volume-control-scale trough` and replaced negative vertical slider margins with `margin: 0px -2px` in `data/style.css`, eliminating `GtkGizmo (trough) reported min height -2, but sizes must be >= 0` warnings when adjusting the volume or scrub sliders.

## v23 (GNOME 51 Update)
- **GNOME 51 Platform & Runtime Support:** Updated Flatpak manifest (`io.github.moobius.Player.yml`) and build script (`build-flatpak.sh`) to target `org.gnome.Platform//51` and `org.gnome.Sdk//51` (GNOME 51 "A Coruña" / GTK 4.23 / Libadwaita 1.10).
- **Build & Metadata Updates:** Updated `meson.build` dependency floors (`libadwaita-1 >= 1.10`, `gtk4 >= 4.22`), AppStream metainfo, desktop translation strings, `About` dialog comments, package docstring (`src/__init__.py`), CSS header comments, and documentation (`README.md`, `docs/BUILDING.md`).

## v22 (GTK4 CSS & PyGI Cleanup)
- **GTK4 Theme Parser Fixes:** Removed unsupported CSS properties (`max-height` on `.nautilus-search-entry`, and `halign` / `justify` on `columnview header button`) in `data/style.css` to eliminate startup `Gtk-WARNING` theme parser errors.
- **GObject Subclass Cleanup:** Removed `__slots__` from `ArtistListItem(GObject.Object)` in `src/window.py` to resolve `PyGIWarning`.

## v21 (Now Playing Badge & Compact Sliders)
- **Minimal Now Playing Status Overlay:** Replaced the text pill badge on the sidebar album artwork with a compact symbolic play/pause icon overlay (`media-playback-start-symbolic` / `media-playback-pause-symbolic`) that hides when stopped.
- **Refined Scrub & Volume Sliders:** Added `.track-scrub-scale` and `.volume-control-scale` styling for sleeker, smaller slider handles in the bottom transport bar.

## v20 (All Songs Scroll Position Memory)
- **Scroll Restoration:** Saved and restored the vertical scroll adjustment of the **All Songs** view when navigating to Albums, Artists, or Playlists and returning.

## v19 (Active Album Card Highlight & Double-Click Navigation)
- **Active Album Grid Highlighting:** Highlighted the currently playing or paused album card in the Albums and Artist-Albums grid views and synchronized selection state.
- **Now Playing Card Double-Click:** Added double-click gesture on the sidebar Now Playing artwork card to jump straight to that track's album view.

## v18 (Transport Playback Modes & Elapsed/Remaining Toggle)
- **Repeat & Shuffle Modes:** Added Repeat Album, Repeat Track, and Shuffle toggle buttons in the bottom transport bar.
- **Time Display Toggle:** Made the elapsed time label clickable to toggle between elapsed (`M:SS`) and remaining (`-M:SS`) track duration.

## v17 (Artists Medium List & Chronological Album Drill-Down)
- **Artists Navigation View:** Added a dedicated headerless medium-sized Artists list showing album and song counts, drilling down into a chronological album art grid and then into an album detail tracklist.
- **Sort Lock in Grid/Artist Views:** Disabled and greyed out the header Sort Options menu while in top-level Albums or Artists views.

## v16 (Albums Grid & Album Detail View)
- **128×128 Album Art Grid:** Replaced the flat folder table in **Albums** with a responsive `Gtk.GridView` of album cover cards sorted chronologically by artist and year.
- **Two-Pane Album Detail View:** Added a dedicated album view featuring large cover art and metadata on the left and a numbered tracklist on the right.

## v15 (Live Active Track Row Highlighting & Playlists)
- **Playing & Paused Row Highlights:** Added live accent and warning row highlights in `Gtk.ColumnView` and album detail lists that update immediately on play, pause, or track switch.
- **Playlist Management:** Added sidebar actions to create, rename, delete, and add tracks to persistent local playlists (`playlists.json`).

## v14 (Custom Symbolic Icons, History Navigation & FLAC Support)
- **App & Symbolic Icons:** Added custom scalable and symbolic SVG icons (`io.github.moobius.Player.svg` and `io.github.moobius.Player-symbolic.svg`).
- **Browser-Style History & Header Search:** Added Back/Forward navigation buttons and a centered search bar in the main headerbar, alongside FLAC audio scanning and playback support.
