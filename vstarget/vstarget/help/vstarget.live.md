# Live Photometry

Measures a variable star in each light frame while you are imaging, with any of the Imaging screen's capture buttons or a session. Open it from **Science > VS Analysis**. These are quick-look values, to decide whether to carry on, change the exposure or look closer; reports to AAVSO are made on VS Analysis.

The first frame is plate solved with the solver chosen on VSTarget's page under Options, and comparison stars are fetched from AAVSO, so both need to work (the second needs the internet). Later frames follow the stars and are solved again after a big jump or a meridian flip. The matching dark and flat masters in your library are applied. From a colour camera the green pixels are measured and reported as **TG**; unfiltered and luminance frames are **CV**; both use V comparison magnitudes. If measuring is slower than your exposures, some frames are passed over.

No magnitude is shown, and the reason is, when the target is saturated, too faint or off the frame, when fewer than two comparison stars are usable, or when the field cannot be located. A warning under the reading means: look before trusting it.

## Measure new frames

Turns measuring on. It is off until you tick it.

## Target

The star's name. Left empty, the object chosen on the Imaging screen is used.

## Electrons per ADU

Your camera's conversion gain at the gain setting in use. It only affects the size of the uncertainty. Leave it at 1 if you do not know it.

## Export CSV

Saves the readings that have a magnitude, marked as quick-look values.

## Clear

Forgets the readings and the field, so the next frame is solved again.
