# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.4] - 2026-12-27
### Fixed
- Translation tests now read XML catalogs with a safer parser, without adding a dependency to the running plugin.

## [1.2.3] - 2026-12-19
### Fixed
- Use the regional decimal separator in coordinate displays and exports, independently of the interface language. CSV exports use the Windows list separator when available.

## [1.2.2] - 2026-12-19
### Fixed
- Mark CSV files as UTF-8 with a BOM so localized text is detected correctly by compatible readers.
- Use the current project's coordinate system by default, including when the project loads after the plugin.
- Show the smaller easting and larger northing under the correct axes in the projected coordinate example.

## [1.2.1] - 2026-12-19
### Changed
- Separate axis names with a slash in the coordinate order selector and omit the order from the panel summaries.

### Fixed
- Restore missing initial letters in Russian and Kazakh interface labels.

## [1.2.0] - 2026-12-19
### Added
- Configure the coordinate system, axis order, and precision of two coordinate pairs independently. Geographic coordinates can use decimal degrees or degrees, minutes and seconds. Settings are remembered between QGIS sessions.
- Optionally add the displayed coordinate systems before the table headers in CSV exports.

### Changed
- CSV uses the same translated column names and order as the table.
- The live coordinate preview is hidden until capture starts and shows a hint whenever the pointer leaves the map.

### Fixed
- Existing points are recalculated when either output coordinate system changes or a second pair is enabled, without losing point numbers or map markers.

## [1.1.1] - 2026-12-16
### Fixed
- All points in the table stay visible on the map after capture stops. Their labels follow edits to point numbers, and clearing the table removes the markers.
- Updated Russian terminology for point capture and point numbers.

## [1.1.0] - 2026-12-16
### Added
- Added 16 languages for the interface and the installed plugin's details in QGIS. The interface follows the QGIS language and falls back to English.
- Added support for QGIS 3.28 and later releases through 4.99, including Qt 5 and Qt 6.

### Changed
- Table headings are translated on screen; clipboard and CSV output retain their original English headings and coordinate formatting.

## [1.0.2] - 2026-12-10
### Fixed
- Coordinate capture now activates with vertex and segment snapping enabled.
- The plugin icon now appears correctly in the QGIS Plugin Manager.

## [1.0.1]
- Previous release
