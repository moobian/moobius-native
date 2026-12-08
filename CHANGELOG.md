# Changelog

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
