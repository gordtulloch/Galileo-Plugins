# Astrometry.net

Adds two **astrometry.net** plate solvers beside ASTAP. Both were once built into Galileo and are now this optional plugin; a solver you chose before keeps its name, so once the plugin is installed it is selected again.

**astrometry.net (local solve-field)** runs astrometry.net's `solve-field` program on this computer, with its index files, and needs no internet connection. **nova.astrometry.net (web)** uploads the frame to the nova.astrometry.net service, so it needs an internet connection and an API key, and the image leaves your computer. Choose either under **Options > Solve > Solver**, or on the Solve screen.

If you set a solve-field path or an API key in Options > Solve before this plugin existed, it is not carried over; enter it again here.

## solve-field executable

Path to astrometry.net's `solve-field` program. Leave it blank to find it on your `PATH`. Press **Browse…** to choose it.

## nova.astrometry.net API key

Your key from your profile on nova.astrometry.net. It is stored in Galileo's database and shown as dots. Frames are uploaded as private (not publicly visible, no commercial use, no modifications).

## Save

Stores the settings on this page. Nothing here takes effect until you save.
