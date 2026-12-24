# Changelog — astrometry_solver Galileo plugin

All notable changes to this plugin are documented here ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format).

## [Unreleased]

### Changed

- **The options page saves as you edit it; the Save button is gone.**

### Fixed

- **nova.astrometry.net solutions now include the image's orientation,** read from the job's WCS file, so VSTarget can use it.

## [0.1.0] - 2026-12-07

### Added

- **Initial release: astrometry.net (local solve-field and nova.astrometry.net) as an optional solver plugin.** It was built into Galileo until now. Once installed and enabled the solver(s) appear under Options > Solve > Solver and in the Solve screen's Solver Mode, with the keys earlier versions of Galileo saved, so a solver you had chosen is selected again. Settings are in the plugin's page under Options and are system-wide, not per Pier; values set in Options > Solve before the extraction are not carried over. Requirements and tests: `docs/plugins/astrometry_solver/` in the Galileo repository.
