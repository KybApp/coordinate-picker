# Coordinate Picker (QGIS Plugin)

Click anywhere on the map to capture a point's coordinates in any CRS, then
copy the results straight into Excel — X and Y paste into two separate
cells automatically.

Compatible with **QGIS 3.28 through 4.99**.

## Installation

1. Use the release ZIP or zip the `Coordinate_Picker` folder (the one containing `metadata.txt` and `i18n`).
2. In QGIS: **Plugins → Manage and Install Plugins → Install from ZIP**.
3. Select the zip file and click **Install Plugin**.
4. Enable "Coordinate Picker" in the plugin list if it isn't already.

Or, for development: copy the `Coordinate_Picker` folder directly into your
QGIS profile's `python/plugins` directory, then enable it from
**Plugins → Manage and Install Plugins → Installed**.

## Usage

1. Click the **Coordinate Picker** toolbar icon (or menu item) to open the
   panel.
2. Choose a coordinate system at the top — or click **Use project CRS** to
   match the current project. You can change this at any time, even mid-session;
   it does not need to be set before you start.
3. Optionally adjust **Snapping**: enabled by default, it snaps clicks to
   the nearest vertex or line/polygon edge of any visible vector layer,
   within the pixel tolerance you set. Turn it off if you want raw,
   unsnapped click coordinates.
4. Click **Start picking points**, then click anywhere on the map canvas.
   As you move the mouse, a live X/Y preview shows above the table,
   including a "snapped" note and the standard QGIS magenta snap marker
   when the cursor is near a feature.
5. Each click adds a row to the table below: an auto-numbered **ID**
   (double-click any ID cell to rename it, e.g. to a station or well
   name), Easting/X and Northing/Y (or Longitude/Latitude if you picked
   a geographic CRS). Optionally, check
   **"Also capture Lat/Lon"** to add two extra WGS84 columns regardless of
   your chosen CRS — toggling this on/off never disturbs already-captured
   rows, the table rebuilds itself cleanly every time.
   Every point in the table stays visible on the map as a red cross with its ID,
   even after picking stops. Editing its ID updates the label; clearing the table
   removes the markers.
6. Select rows (or use **Copy all**) and press **Copy selected** — or just
   `Ctrl+C` with the table focused. Paste into Excel: the header row and
   each coordinate land in their own cells/columns automatically, since the
   clipboard content is tab-separated.
7. Use **Export CSV…** to save the full table to a file, or **Clear** to
   start over.

## Notes

- Coordinates always reflect whatever CRS is currently selected in the
  panel at the moment you click — switch CRS mid-session freely.
- Snapping applies to vertices and segments of all visible vector layers,
  regardless of the project's own Snapping Options configuration (which is
  restored automatically once you stop picking points).
- Decimal precision is adjustable (0–12 places) and applies to both the
  live preview and the table/exports.
- Interface languages: `en`, `ru`, `de`, `fr`, `es`, `it`, `zh`, `kk`, `pt`,
  `ja`, `ko`, `pl`, `tr`, `nl`, `ro`, and `hu`. The plugin uses QGIS's language
  when it loads and falls back to English. Clipboard and CSV headings stay English.
- Translations are loaded directly from the Qt TS catalogs shipped with the
  plugin. No QM files or translation compiler are required.
