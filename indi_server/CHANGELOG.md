All notable changes to this plugin are documented here ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format).

## [Unreleased]

### Added

- **Initial version (0.1.0), `ISRV`.** Runs a local `indiserver` on Linux and macOS, with a panel on Equipment > Control Panel (state, Start/Stop, a searchable driver list built from INDI's description files, live add and remove, server log) and settings under Options > Plugins. A server already on the port is adopted and never stopped; one that exits unexpectedly is restarted a limited number of times. Downloads the Galileo INDI package for the machine's release and processor, checks the signed index, size and SHA-256, unpacks it and shows the `sudo` (or `su`) command; the plugin runs nothing as root. Inert on Windows.
- **Needs** a Galileo that shows plugin tabs on the Control Panel page, the package signing public key is included (`indi_server/allowed_signers`).
- **Not yet tried on a real server or macOS:** process, FIFO and group handling are tested against stand-ins.
