<!-- order: 10 -->
# VS Targets

Plans variable-star observations from the AAVSO Target Tool. The left side lists the targets you can choose from, the right side is your observation plan for the night. Download targets, narrow the list, add the ones you want to the plan, then turn the plan into a session on **Planning > Sessions**.

## Settings

Your AAVSO API key and observer code, the observing limits (minimum target altitude and the Sun altitude for dusk/dawn) and capture defaults. The telescope is the selected Pier's and the location is its Observatory's, both chosen in Galileo's top bar and shown in the status bar.

## Sections

Shows or hides the AAVSO observing sections. It starts hidden; the ticks still apply while it is.

## Submit Query

Fetches targets from the AAVSO Target Tool for the ticked sections and replaces the list below. It needs the API key from **Settings**.

## All

Ticks every section.

## None

Clears every section tick.

## Alerts / Campaigns

Include the AAVSO alert notices and campaign targets in the download and in the list.

## Cataclysmic Variables

Include cataclysmic variables (novae, dwarf novae and similar).

## Eclipsing Variables

Include eclipsing binaries.

## Short-Period Pulsators

Include short-period pulsating stars.

## Long-Period Variables

Include long-period variables such as Miras.

## Young Stellar Objects

Include young stellar objects.

## High Energy Targets

Include X-ray and other high-energy sources.

## Exoplanets

Include exoplanet transit targets.

## Miscellaneous

Include targets that fit none of the other sections.

## Observable only (next night)

When ticked, a download returns only targets visible from your telescope location during the next night.

## Priority only

Hides every target that is not marked as a priority. This only filters the list already downloaded.

## Hide solar conj.

Hides targets that are close to the Sun, in solar conjunction, and so cannot be observed. This only filters the list already downloaded.

## Search

Filters the list as you type, by name, type or constellation.

## Add All Visible

Adds every target currently shown in the list, after search and the filters above, to the observation plan.

## Add Selected

Adds the selected rows to the plan. Double-clicking a row does the same.

## Move target up

Moves the selected target one place earlier in the plan, so it is observed sooner.

## Move target down

Moves the selected target one place later in the plan.

## Remove

Removes the selected targets from the plan.

## Clear All

Removes every target from the plan.

## Plate solve

A tick box on each target in the plan. Ticked, the session plate-solves after slewing to that target, so the pointing is corrected before imaging. Click the column heading to tick or clear it for every target and for targets added afterwards.

## Autofocus

A tick box on each target. Ticked, the session runs an autofocus on that target before imaging it. The column heading sets all targets.

## Guiding

A tick box on each target. Ticked, the session starts guiding on that target and stops it when its exposures finish. The column heading sets all targets.

## Filter

The filter used for newly added targets. Several filters can be given, separated by commas.

## Count

How many exposures to take per filter for newly added targets.

## Interval (s)

The exposure length, in seconds, for newly added targets.

## Binning

The binning for newly added targets.

## Apply to All Targets in Plan

Overwrites the capture settings of every target already in the plan with the four defaults above.

## Suggest Exposures from Calibration

Sets each target's interval from its faint magnitude using your stored exposure calibration, limited so the comparison stars do not saturate.

## Preview Session

Shows the blocks the plan would create, without creating them.

## Create Session

Creates a session for the plan on **Planning > Sessions**, ready to run.
