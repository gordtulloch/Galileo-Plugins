# Changelog — tetra3_solver Galileo plugin

All notable changes to this plugin are documented here ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format).

## [Unreleased]

### Changed

- **The options page saves as you edit it; the Save button is gone.**

### Fixed

- **Solutions now include the image's orientation** (a CD matrix fitted to the matched stars), so VSTarget can use tetra3 and Polar Alignment can place positions on the frame.

## [0.1.0] - 2026-12-07

### Added

- **Initial release: tetra3 as an optional solver plugin.** It was built into Galileo until now. Once installed and enabled the solver(s) appear under Options > Solve > Solver and in the Solve screen's Solver Mode, with the keys earlier versions of Galileo saved, so a solver you had chosen is selected again. Settings are in the plugin's page under Options and are system-wide, not per Pier; values set in Options > Solve before the extraction are not carried over. Requirements and tests: `docs/plugins/tetra3_solver/` in the Galileo repository.
- **The star-database builder moved here from core (`T3S-050`)**, with a Pier picker (one Pier or all). Each finished database is remembered with the range of fields of view it covers, and a solve now picks the one that suits the frame, instead of one database being saved per Pier. tetra3 is installed by the plugin (a pinned git requirement), not by Galileo.
