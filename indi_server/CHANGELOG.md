All notable changes to this plugin are documented here ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format).

## [Unreleased]

## [0.4.2]

### Removed

- **The Package web address field on the settings page.** Packages are always read from the Galileo website, so there was nothing to set. An address saved earlier is now ignored.

## [0.4.1]

### Fixed

- **The downloaded star catalog had no index tables, so the simulators still had no stars.** The two tables `gsc` needs are stored as links in the archive and were skipped. A catalog downloaded by 0.4.0 now shows as not installed: download it again.

## [0.4.0]

### Added

- **Optional guide star catalog download, so the CCD and guide simulators have stars.** On the plugin's settings page: Download, Remove and Cancel. The catalog is about 236 MB and is checked against a pinned checksum. It needs a Galileo INDI package that includes the `gsc` program.

## [0.3.2]

### Fixed

- **The telescope simulator, and many mounts and cameras, are listed by name.** One driver program often serves several devices, and only the first name was shown, so the telescope simulator appeared as "iOptron SkyGuider Pro (+1 more)". Every device is now listed; choosing any of them selects its program.

## [0.3.1]

### Fixed

- **On a Mac, the Search and Driver program boxes fill their width** instead of sitting small in the middle.

## [0.3.0]

### Added

- **A server for each Pier.** The panel and settings page act on the Pier selected in the top bar. Each Pier has its own port (the first 7624, each added after it the next number up), selected drivers and log, and several can run at once. What you had set before becomes the first Pier's. Additional servers get their own local socket on Linux, and their drivers keep saved settings apart from the first Pier's. A running server is offered to Galileo as that Pier's default on the Equipment pages.
- **Start and Stop on the settings page.**

### Changed

- **Drivers are chosen in two columns of equal width**, available drivers by category on the left and selected drivers on the right, with arrow buttons or a double-click, instead of a list of tick boxes.
- Needs a Galileo that lists Piers to plugins (`PLUG-240`, `PLUG-250`).

## [0.2.2]

### Fixed

- **QHY cameras on a Mac can load their firmware.** On macOS the QHY driver looks for it under `$INDIPREFIX/Contents/Resources/DriverSupport/qhy/firmware`, so the plugin now sets `INDIPREFIX` to the package's folder when it starts `indiserver` on a Mac. The macOS package keeps the firmware there.

## [0.2.1]

### Changed

- **The plugin now also trusts the signing key of the build machine** (`indi_server/allowed_signers` lists two keys; a package index signed by either is accepted). It lets the INDI package be built and published unattended from cron without the owner's passphrase-protected key. Nothing else about checking a package changed.

## [0.2.0]

### Added

- **macOS packages (`ISRV-BIN-040`, `-050`, `-060`, `-090`).** On a Mac the plugin now offers the `mac` package, installs it in `~/.indiserver` and shows no administrator command: a macOS package has no USB rules, firmware or system libraries to install. Where the one published build does not fit (another processor type such as Intel instead of Apple silicon, an older macOS, or a different Linux release), the panel says so in plain words and downloads nothing.

### Changed

- **The options page saves as you edit it; the Save button is gone.**
- **The website holds one package per platform and channel, and the plugin picks it by that name.** The folders are `mac`, `linux_x64` and `linux_rpi` (any ARM Linux, for Raspberry Pi OS), each with `-stable` and `-latest` (the Nightly channel). A new build replaces the one there, so a package can no longer be chosen by Linux release and processor from a list: the index entry says which release it was built on, and the plugin tells you if that is not yours. Index entries now carry a `slot` (and, for macOS, `min_macos`); entries without one are ignored.

## [0.1.1]

### Fixed

- **Choosing Nightly and pressing Download no longer fetches Stable.** The release channel was only used after **Save**, so the first download asked for the saved Stable package, found none, and suggested the Nightly one just chosen. The channel now applies as soon as it is picked.

### Changed

- **The package installs in `~/.indiserver`, with no password, and the plugin does it for you.** Only one step needs administrator rights (USB rules, camera firmware and system libraries); its command is shown only when it has not been run for the installed build. The plugin no longer shows where the package is installed. It needs a package built in the new layout (`scripts/build_indi_package.sh` in the Galileo repository); the earlier `/opt` package is refused with a message. **Remove package** takes the installed copy away, and a running server is never replaced.

### Removed

- **The "Server program" and "Location" settings are gone.** The plugin runs only the Galileo INDI package, and no longer shows where it is installed; someone with their own INDI has no need of the plugin.

### Added

- **Initial version (0.1.0), `ISRV`.** Runs a local `indiserver` on Linux and macOS, with a panel on Equipment > Control Panel (state, Start/Stop, a searchable driver list built from INDI's description files, live add and remove, server log) and settings under Options > Plugins. A server already on the port is adopted and never stopped; one that exits unexpectedly is restarted a limited number of times. Downloads the Galileo INDI package for the machine's release and processor, checks the signed index, size and SHA-256, unpacks it and shows the `sudo` (or `su`) command; the plugin runs nothing as root. Inert on Windows.
- **Needs** a Galileo that shows plugin tabs on the Control Panel page, the package signing public key is included (`indi_server/allowed_signers`).
- **Not yet tried on a real server or macOS:** process, FIFO and group handling are tested against stand-ins.
