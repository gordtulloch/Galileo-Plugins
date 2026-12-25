# INDI Server

Runs an INDI server (`indiserver`) on this computer, for cameras, mounts and other equipment plugged into it. The server panel is on **Equipment > Control Panel**, on its **INDI Server** tab; the settings are here under **Options > Plugins > INDI Server**. Once the server is running, add your devices on the Equipment pages with driver **INDI**, server `localhost` and the port shown for the Pier. Linux and macOS only.

Settings are saved as you make them. A server that is already running keeps its old port and program until it is stopped and started.

## Piers

Each Pier has its own server, with its own port, selected drivers and log. The page always shows the Pier selected in the top bar. The first Pier gets port 7624 and each Pier added after it the next number up. While a Pier's server is running, its Equipment pages that have nothing saved are filled in with that server.

The first Pier's drivers save their settings (serial port and so on) in `~/.indi` as usual. Every other Pier's drivers keep theirs in a folder of their own, so two Piers with the same driver do not overwrite each other.

## Server

The state at the top of the panel is one of: **Stopped**; **Starting**; **Running** (Galileo started it); **Adopted** (a server was already answering on the port, so Galileo uses it); **Restarting** (it exited unexpectedly); **Failed** (it could not be started, or kept exiting).

## Start

Starts this Pier's `indiserver` with its selected drivers. If a server already answers on the port it is adopted instead of starting a second one.

## Stop

Stops a server Galileo started, including one left running by an earlier Galileo. Galileo never stops a server someone else started. If a connected device is busy, for example exposing or slewing, you are asked first.

## Check again

Looks again for the server program, the driver list and a server already running on the port.

## Search

Shows only available drivers whose name, maker, group or program contains what you type.

## Available drivers

The drivers installed with the server program that this Pier has not selected, grouped by category as INDI groups them. Every device is listed by name, and several can share one program (the tooltip says which), so choosing one takes its namesakes off the left list. Open a category, highlight one or more drivers and press **▶**, or double-click one.

## Selected drivers

The drivers this Pier's server loads when it starts. While the server is stopped they are not running: press **Start**. **(running)** marks those it has loaded now, **(not installed)** those the package no longer has. Highlight drivers and press **◀**, or double-click one, to take them off. A change happens at once on a running server. On an adopted server this needs its control FIFO; if there is none both lists are greyed out and the reason is shown.

A note appears when a driver is also selected for another Pier. That is fine for a mount or focuser on its own serial port, but a camera or other USB driver lists every such device on this computer, on both servers: connect only this Pier's own on the Equipment pages.

## Add selected

The **▶** button: adds the highlighted available drivers to the selected drivers.

## Remove selected

The **◀** button: takes the highlighted drivers off the selected list. If a connected device is busy you are asked first.

## Driver program

The program name of a driver that is not in the list, such as `indi_asi_ccd`. Type it and press **Add driver**.

## Add driver

Adds a driver by program name to the selected drivers, such as `indi_asi_ccd`, for one that is not in the list. A remote driver can be named as `Device@host:port`.

## Add simulators

Selects the telescope, camera, focuser and filter wheel simulators, so you can check that everything works before plugging in hardware.

## Server log

What the server and its drivers have printed, newest at the bottom. Messages starting with [Galileo] come from this plugin.

## Port

The port the selected Pier's server listens on. Each Pier needs its own, so one already used by another Pier is refused. The first Pier gets 7624, INDI's usual port. A running server keeps its old port until stopped and started; use the new number on the Equipment pages. The server accepts connections from other computers on your network.

## Start the server when Galileo starts

Starts the server automatically, unless one is already running on the port.

## When Galileo closes

**Stop the server** ends a server Galileo started. **Leave it running** keeps it going, so a mount keeps tracking if Galileo closes or crashes; the next Galileo adopts it.

## Release channel

**Stable** is the latest INDI release. **Nightly** (the website calls it *latest*) is built from the newest INDI source, which is not reviewed before it is built. Only one channel is installed at a time; installing the other replaces it.

## Package web address

Where the list of Galileo INDI packages is read from. Leave it as it is unless you are testing your own package server. It must use https. Whatever the address, a package is only used if its list is signed with the Galileo key.

## Check for updates

Reads the package list and says what is installed and what is offered for your computer: one package for macOS, for Linux on x86-64, or for Linux on ARM (Raspberry Pi). If that package was built for another Linux release, another processor type or a newer macOS than yours, it says so.

## Download package

Downloads the package for your release channel, checks its signature, size and checksum, and installs it for you, in a folder of your own. No password is needed for that. A package already downloaded is checked again, not downloaded again. On Linux, if cameras and other USB devices need the system step, its command is shown (macOS has no such step); Galileo never runs that command itself. Stop the INDI server first: it is not replaced while it is running.

## Cancel

Stops a download. The partial file is deleted.

## Stop server first

Stops the server before you install or remove the package.

## Remove package

Removes the Galileo INDI package from your folder. The system part (device rules and firmware) has its own command, shown when it is installed. Stop the INDI server first.

## System setup command

Copy this into a terminal and run it, once per new package. It asks for your password because it installs system libraries, USB device rules and camera firmware. Afterwards press **Check again** on the Control Panel, and reconnect your USB devices.

## Copy system setup command

Puts the system setup command on the clipboard. If `ssh-keygen`, needed to check packages, is missing, the command shown installs it instead.

## Without sudo

For computers without `sudo`, or where you are not allowed to use it: run this form instead and give the root password.

## Copy root command

Puts the `su` form of the command on the clipboard.

## System uninstall command

Removes the device rules and firmware that the system setup installed, and puts back any file it replaced.

## Copy system uninstall command

Puts the system uninstall command on the clipboard.

## Download star catalog

The CCD and guide simulators draw their stars from the Hubble Guide Star Catalog. This downloads it (about 236 MB, 300 MB on disk) and only needs doing once. It comes from a mirror on GitHub, because the original archive is no longer served, and is checked against a known checksum. It also needs the `gsc` program, which is part of newer Galileo INDI packages; the page says if yours lacks it. Take a new exposure to see the stars. A server that was started by an earlier version of this plugin must be stopped and started once. Real cameras do not need it.

## Remove star catalog

Deletes the downloaded star catalog.

## Cancel catalog download

Stops the download; nothing is kept.

## When no package is offered

There is one package each for macOS, Linux on x86-64 and Linux on ARM (Raspberry Pi), per channel, and each was built on one operating system release and processor type: a Linux package for one Debian or Ubuntu release, a Mac package for Apple silicon or Intel and a macOS version. If yours is different, the panel says what the package was built for, and nothing is downloaded. Other systems have no package.
