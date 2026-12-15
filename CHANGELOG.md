# Changelog

## v2.1.9

- Lowered DEFAULT_TEXTURE_CACHE and GRID_TEXTURE_CACHE, triggering garbage collection on cache eviction/clear to release decoded Gdk.Texture allocations sooner
- Clear Album Grid Textures on View Change to free decoded grid cover art immediately

## v2.1.8

- GTK4 CSS Theme Warning Fix for unsupported max-height and max-width properties
- Clamped MiniPlayerWindow default width between 500px and 1200px at 100px

## v2.1.7

- constrained python and CSS mini-player minimum height and width
- mini-player RollingTrackLabel centred over the track scrubber row
- keyboard shortcut Ctrl + M now works to enter mini-player and to exit out back to Moobius

## v2.1.6

- changed all time toggles in Moobius and mini-player: left scrubber label fixed as elapsed time,  moved click-to-toggle remaining time to the right total duration label
- mini-player CSS styling refinements

## v2.1.5

- mini-player UI redesign and element alignment changes

## v2.1.4

- fixed error with mini-player window scrolling text and python PangoCairo errors

## v2.1.3

- mini-player window UI adjustments

## v2.1.2

- added mini-player mode
- added mini-player menu option & Ctrl + M access
- added uninterrupted playback across mode switches

## v2.1.1

- fixed Center-Aligned Year & Track Columns

## v2.1.0

- added Rewaita theme support
- multiple UI refinements

## v2.0.0

- GNOME 51 update
- FLAC file support
- Artist Chronological sorting 
- history navigation 
- albums grid view
- albums by artist grid view
- album detail view
- artists album drill-down
- active album card highlight & drill-down
- playlists
- elapsed/remaining time toggle
- custom symbolic icons
- multiple UI refinements
- album grid RAM optmisation
- startup time optimisation
