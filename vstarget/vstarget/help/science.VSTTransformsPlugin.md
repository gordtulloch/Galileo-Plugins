<!-- order: 30 -->
# Transforms

Computes your photometric transformation coefficients from frames of a standard field and saves them for the Pier selected in the top bar. Once a Pier has them, VS Analysis shows its **Transform** button.

Image the field in two or more filters, plate-solve the sessions, then choose them here. A session's solved stack is measured where it has one. To solve frames that are already in the library, mark the field as a variable star in Library > Images and use **Plate Solve** on VS Analysis. Click a transform in the table to see its fit; click a point in the graph to reject it or take it back.

## Standard field

The AAVSO standard field you imaged. For a Landolt field the position is read from the first frame.

## U session

The library session of the standard field in U, or "(not used)".

## B session

The library session of the standard field in B.

## V session

The library session of the standard field in V.

## R session

The library session of the standard field in R or Rc.

## I session

The library session of the standard field in I or Ic.

## Source SNR threshold

How far above the sky noise a star must be to be detected.

## Aperture radius

The measuring aperture, in pixels.

## Matching field radius

Only reference stars this close to the field centre are used. Positions are less accurate far from the centre of a wide frame.

## Match tolerance

How close, in pixels, a detected star must be to a reference star's predicted position.

## Refresh

Re-reads the library's sessions.

## Calculate Transforms

Downloads the field's reference stars from AAVSO, measures every frame of the chosen sessions and fits the transforms.

## Save for This Pier

Saves the computed transforms for the selected Pier, replacing any of the same names.

## Clear Saved

Removes the Pier's saved transforms, after asking.

## Stop

Stops after the frame being measured.
