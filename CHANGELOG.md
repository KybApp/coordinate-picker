# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
