# INDI Server

Runs an INDI server (`indiserver`) on this computer, for cameras, mounts and other equipment plugged into it. The server panel is on **Equipment > Control Panel**, on its **INDI Server** tab; the settings are here under **Options > Plugins > INDI Server**. Once the server is running, add your devices on the Equipment pages with driver **INDI**, server `localhost` and port 7624. Linux and macOS only.

## Server

The state at the top of the panel is one of: **Stopped**; **Starting**; **Running** (Galileo started it); **Adopted** (a server was already answering on the port, so Galileo uses it); **Restarting** (it exited unexpectedly); **Failed** (it could not be started, or kept exiting).

## Start

Starts `indiserver` with the ticked drivers. If a server already answers on the port it is adopted instead of starting a second one.

## Stop

Stops a server Galileo started, including one left running by an earlier Galileo. Galileo never stops a server someone else started. If a connected device is busy, for example exposing or slewing, you are asked first.

## Check again

Looks again for the server program, the driver list and a server already running on the port.

## Search

Shows only drivers whose name, maker, group or program contains what you type.

## Driver

The drivers installed with the server program, grouped as INDI groups them. Tick one to load it and untick it to unload it. The change happens at once on a running server, and the ticked drivers are loaded the next time the server starts. **running** marks drivers the server has loaded now. On an adopted server this needs its control FIFO; if there is none the list is greyed out and the reason is shown.

## Driver program

The program name of a driver that is not in the list, such as `indi_asi_ccd`. Type it and press **Add driver**.

## Add driver

Adds a driver by program name, such as `indi_asi_ccd`, for one that is not in the list. A remote driver can be named as `Device@host:port`.

## Add simulators

Ticks the telescope, camera, focuser and filter wheel simulators, so you can check that everything works before plugging in hardware.

## Server log

What the server and its drivers have printed, newest at the bottom. Messages starting with [Galileo] come from this plugin.

## Port

The port the server listens on. INDI's usual port is 7624; if you change it, use the same number on the Equipment pages. The server accepts connections from other computers on your network.

## Start the server when Galileo starts

Starts the server automatically, unless one is already running on the port.

## When Galileo closes

**Stop the server** ends a server Galileo started. **Leave it running** keeps it going, so a mount keeps tracking if Galileo closes or crashes; the next Galileo adopts it.

## Server program

Which `indiserver` to run. **Automatic** uses your own INDI install if one is found, and otherwise the Galileo INDI package.

## Location

The `indiserver` program, or the folder holding it, used when **Server program** is **The location below**.

## Browse

Chooses the `indiserver` program with a file dialog.

## Release channel

**Stable** is the latest INDI release. **Nightly** is built from the newest INDI source, which is not reviewed before it is built. Only one channel is installed at a time; installing the other replaces it.

## Package web address

Where the list of Galileo INDI packages is read from. Leave it as it is unless you are testing your own package server. It must use https. Whatever the address, a package is only used if its list is signed with the Galileo key.

## Save

Saves the settings on this page. A server that is already running keeps its old port and program until it is stopped and started.

## Check for updates

Reads the package list and says what is installed and what is offered for your Linux release and processor.

## Download package

Downloads the package for your release channel, checks its signature, size and checksum, unpacks it and shows the command to install it. A package already downloaded is checked again, not downloaded again. Galileo never runs the command itself.

## Cancel

Stops a download. The partial file is deleted.

## Stop server first

Stops the server before you install or remove the package.

## Install command

Copy this into a terminal and run it. It asks for your password because the installer adds system libraries and device rules. Afterwards press **Check again** on the Control Panel, and reconnect your USB devices.

## Copy install command

Puts the install command on the clipboard. If `ssh-keygen`, needed to check packages, is missing, the command shown installs it.

## Without sudo

For computers without `sudo`, or where you are not allowed to use it: run this form instead and give the root password.

## Copy root command

Puts the `su` form of the command on the clipboard.

## Uninstall command

Removes the installed Galileo INDI package. Your own INDI, if you have one, is not touched.

## Copy uninstall command

Puts the uninstall command on the clipboard.

## When no package is offered

Packages are built for particular Linux releases and processors. Elsewhere, including macOS, the plugin can still run an INDI you installed yourself.
