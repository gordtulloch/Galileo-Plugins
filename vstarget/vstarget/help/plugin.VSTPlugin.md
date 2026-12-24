# VSTarget settings

Opened with the gear (⚙) on the VSTarget tile under Options > Plugins. Every change is saved at once.

The telescope and location are not set here: they are the Pier and Observatory selected in Galileo's top bar.

## API Key

Your general AAVSO API key, for AAVSO services other than the Target Tool, which has a key of its own below. The comparison star and variable star lookups need no key, so nothing sends this one at present.

## Target Tool API Key

The key from your profile at targettool.aavso.org, needed to download targets on VS Targets and for the Star Atlas's **AAVSO targets** catalog.

## Show

Shows or hides the key beside it.

## AAVSO Observer Code

Your AAVSO ID, written on the reports you submit. WebObs refuses a report without it.

## Plate solver

The solver **Plate Solve** on Science > VS Analysis uses: ASTAP, or any solver added by an
installed and enabled plugin. A change is saved at once; the line underneath says whether the
chosen solver is ready, or what it still needs. A plugin solver's own settings (program paths,
databases, API key) are on that plugin's page. Its solution is written into each FITS file, as
ASTAP's is.

## VSX faintest magnitude

The Star Atlas's **VSX variables** catalog holds every variable star in AAVSO's index at least this bright: 8 (about 10,000 stars) by default, 9 is about 25,000 and 10 over 50,000. A new value is used the next time the catalog is added to the map.

## Min target altitude

The lowest altitude at which a target counts as observable.

## Sun altitude (dusk/dawn)

The Sun altitude at which the night starts and ends, typically -5° to -12°.

## Filter(s)

The filters a newly added target is planned with, separated by commas. Filters, counts, intervals and binning need the same number of values.

## Count(s)

The number of frames for each filter.

## Interval(s) [s]

The exposure time in seconds for each filter.

## Binning

The binning for each filter.
