# Tetra3

Adds **tetra3**, ESA's offline "lost in space" plate solver, as an extra solver. It matches patterns of the brightest stars against a star-pattern database, so it needs no position hint and works with no internet connection. It runs inside Galileo, so it needs the **tetra3 Python package** (not on PyPI: `pip install git+https://github.com/esa/tetra3.git`) and a **database** suited to your field of view. Once both are in place, choose *tetra3* under **Options > Solve > Solver**, or on the Solve screen.

tetra3 used to be built into Galileo. If you used it before, install this plugin and choose it again; a database path you had set in Options > Solve is not carried over, so set it below or build new ones.

The database path is saved when you finish editing it.

## tetra3 database

The star-pattern database (`.npz`) to solve against. Leave it blank to let the plugin pick: the database it built whose field of view best suits the frame, or failing that the one that comes with tetra3, which only covers fields of 10–30 degrees. Press **Browse…** to choose a file.

## Generate for

Which Piers to build databases for: every Pier of every Observatory, or one. Each Pier's database is sized to the field of view its optical tubes and cameras give, so a Pier needs a tube with a focal length and a camera with its pixel size and sensor width. Databases are shared by the whole system: a solve uses whichever built database suits the frame, whichever Pier it was built for.

## Generate tetra3 databases

Plans one database per distinct range of fields of view for the chosen Piers, shows what it will build and how much star catalogue it will download (Hipparcos for fields of 3 degrees and wider, Tycho below that), and asks before starting. The build runs in a separate process, so you can keep using Galileo; a narrow field can take hours. Finished databases are remembered, and a solve uses whichever suits the frame's field of view unless you set a database by hand.

## Cancel build

Stops building. The database being built is discarded; ones already finished are kept.
