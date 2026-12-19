# Coordinate Picker (QGIS Plugin)

Click anywhere on the map to capture a point's coordinates in any CRS, then
copy or export the results with each coordinate in its own column.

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
2. The primary pair follows the current project CRS by default. Choose a
   different coordinate system at the top at any time, or click **Use project
   CRS** to follow the project again.
3. Optionally adjust **Snapping**: enabled by default, it snaps clicks to
   the nearest vertex or line/polygon edge of any visible vector layer,
   within the pixel tolerance you set. Turn it off if you want raw,
   unsnapped click coordinates.
4. Click **Start picking points**, then click anywhere on the map canvas.
   The live preview shows coordinates above the table, with a "snapped"
   note and the QGIS snap marker when a match is found. Off the map it
   shows a hint instead; when picking stops, the preview is hidden.
5. Each click adds a row to the table below: an auto-numbered **ID**
   (double-click any ID cell to rename it, e.g. to a station or well
   name), and Easting/Northing or Longitude/Latitude. Use **Configure…**
   to set the order, precision and, for geographic systems, decimal degrees
   or degrees, minutes and seconds. **Add a second coordinate pair** shows
   two more columns with their own settings (EPSG:4326, decimal degrees and
   six decimal places by default). Changes also apply to existing rows.
   Every point in the table stays visible on the map as a red cross with its ID,
   even after picking stops. Editing its ID updates the label; clearing the table
   removes the markers.
6. Select rows (or use **Copy all**) and press **Copy selected** — or just
   `Ctrl+C` with the table focused. Paste into Excel: the header row and
   each coordinate land in their own cells/columns automatically, since the
   clipboard content is tab-separated.
7. Use **Export CSV…** to save the full table as UTF-8 with BOM, with the same column names and
   order shown on screen. The settings dialog can optionally add one line
   per displayed coordinate system before the CSV header. Use **Clear** to
   start over.

## Notes

- The table always reflects the currently selected coordinate systems. The
  plugin remembers coordinate and snapping settings between sessions, but
  does not save captured points between sessions.
- Snapping applies to vertices and segments of all visible vector layers,
  regardless of the project's own Snapping Options configuration (which is
  restored automatically once you stop picking points).
- Precision is adjustable (0–12 places) and applies to the live preview,
  table and exports. In degrees, minutes and seconds it controls the
  fractional seconds.
- Coordinate decimals follow the system's regional settings, not the interface
  language. CSV uses the Windows list separator when available; otherwise it
  uses a semicolon with decimal commas and a comma with other decimal marks.
- Interface languages: `en`, `ru`, `de`, `fr`, `es`, `it`, `zh`, `kk`, `pt`,
  `ja`, `ko`, `pl`, `tr`, `nl`, `ro`, and `hu`. The plugin uses QGIS's language
  when it loads and falls back to English. Clipboard headings are in English.
- Translations are loaded directly from the Qt TS catalogs shipped with the
  plugin. No QM files or translation compiler are required.
