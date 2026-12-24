<!-- order: 20 -->
# VS Analysis

Works on the variable-star sessions in your image library: one row is one session, and every operation applies to all of its frames. Tick the sessions, then choose an operation.

The table shows the object, whether it is plate-solved (**WCS**: a green light when the session's stack, or its only frame, is solved), **Stacked** (green once the session has been stacked, red until then), **Processed** (red until the session is analyzed, then yellow, or green if its magnitude was transformed), frame type, filter, number of frames, exposure, binning, the UT of the first frame, telescope, instrument, how many frames are calibrated and CCD temperature. The box in the heading of the first column ticks or unticks every listed session. Click a heading to sort; double-click a row to open its first frame in your FITS viewer, or double-click its green **Stacked** light to open the stack.

## Show Processed?

Ticked, sessions already analyzed (yellow or green) are listed with the rest; unticked, they are hidden, and operations never act on a hidden session. The choice is remembered.

## Live Photometry

Opens the **Live Photometry** pane, which measures a variable star in each frame as you take it. It can be moved or floated beside the Imaging screen, and has its own help.

## Refresh

Re-reads the image library for newly designated targets or sessions.

## Select All

Ticks every session.

## Clear

Unticks every session.

## Target star

The star to measure. With one session ticked it is filled in from that session; type an AAVSO name or AUID to override it. With several ticked, each session uses its own object name.

## Filter band

The photometric band used for a session whose catalogued filter is blank. A session with a filter ignores this.

## Aperture radius (px)

The measuring aperture, in pixels. The sky annulus scales with it, from 1.5 to 2.5 times the radius.

## Stack

Aligns and mean-stacks the frames of each ticked session into one image (with Siril when Galileo is using it), saved beside the session's first frame as `stacked_<filter>_<n>frames_<time>.fits`. A session needs at least two frames. Colour frames give their green plane. A frame that cannot be aligned is left out, and you are told which. Its **Stacked** light turns green when done; a message appears only if a session couldn't be stacked. The stack is not added to the library; open it from the session's **Stacked** light, or see its header with **Header**.

## Delete

Removes the frames of the ticked sessions from the library, after asking. The files stay on disk, and Library > Images shows them under **Show Deleted**.

## Header

Shows the FITS header of the ticked session's frames. Tick exactly one session; pick the frame at the top of the window.

## Plate Solve

Solves each ticked session on one image and writes the coordinates (WCS) into it: the stack of a session with several frames (made first if it has none), or the frame itself if there is only one. The other frames are left as they are. Analyze, Transform and Calibrate Exposure measure that same image. The solver is ASTAP unless you pick another with the gear (⚙) on the VSTarget tile under Options > Plugins.

## Analyze

Measures the target once per ticked session, on its stack (or its only frame), against AAVSO comparison stars, and fills the results table. A stack's time is the mean of its frames'. A session with several frames and no stack is skipped with a message; one that is not solved, or has no comparison stars in its filter, is reported as not measured.

## Transform

Shown only when the selected Pier has transforms saved on the **Transforms** screen. For sessions of two filters those transforms cover, from one telescope: measures them, averages each filter for each night, and applies the Pier's transforms. A filter with no partner that night stays untransformed.

## Calibrate Exposure

Measures your telescope and filter throughput from one ticked, plate-solved session. The result is saved for **Suggest Exposures** on VS Targets.

## Stop

Stops after the frame or session being worked on. Photometry keeps the results so far.

## Export AAVSO Report

Saves the results as an AAVSO Extended Format report ready to submit.
