# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Plate solving for variable-star analysis (VST-AN-020, VST-AN-120).

The solver is ASTAP or one an enabled Galileo plugin has added, chosen on VSTarget's page under
Options. ASTAP writes its solution into the file itself; a plugin solver only returns it, so the
WCS is written here.
"""

from __future__ import annotations

import dataclasses
import logging
from pathlib import Path
from typing import TYPE_CHECKING

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from galileo.platesolve import SolveResult

ASTAP = "astap"
_SETTINGS_NAMESPACE = "plugin.VSTPlugin"
_SETTINGS_KEY = "solver"

# Cards of an earlier solution that would override or distort the one being written.
_STALE_WCS = (
    "CDELT1", "CDELT2", "CROTA1", "CROTA2", "PC1_1", "PC1_2", "PC2_1", "PC2_2",
    "A_ORDER", "B_ORDER", "AP_ORDER", "BP_ORDER", "LONPOLE", "LATPOLE",
)


def selected_solver() -> str:
    """The key of the solver VSTarget uses; ASTAP until another is chosen."""
    from galileo.settings_store import get_setting

    return get_setting(_SETTINGS_NAMESPACE, _SETTINGS_KEY) or ASTAP


def select_solver(key: str) -> bool:
    """Remember *key* as the solver VSTarget uses."""
    from galileo.settings_store import set_setting

    return set_setting(_SETTINGS_NAMESPACE, _SETTINGS_KEY, key)


async def solve_fits(
    fits_path: Path | str,
    astap_executable: str = "",
) -> SolveResult:
    """Plate-solve *fits_path* with the chosen solver and write the WCS back to the file."""
    from galileo.platesolve import PlateSolver

    key = selected_solver()
    logger.info("Plate solving %s with %s", fits_path, key)

    def logged(result):
        if result.success:
            logger.info("Solved %s: RA %s Dec %s, %s arcsec/px, rotation %s, CD %s", fits_path, result.ra_deg,
                        result.dec_deg, result.scale_arcsec_px, result.rotation_deg, result.cd)
        else:
            logger.warning("Plate solve of %s failed: %s", fits_path, result.failure_reason)
        return result

    if key == ASTAP:
        return logged(await PlateSolver(backend=ASTAP, executable=astap_executable).solve(fits_path))

    solver = PlateSolver(backend=key)
    if not solver.is_available():
        return logged(_failed(solver.missing_message()))
    hint, fov = _search_hint(Path(fits_path))
    solver.params.fov_hint_deg = fov
    logger.info("Search hint %s, field %s degrees", hint, fov)
    result = await solver.solve(fits_path, hint=hint)
    if not result.success:
        return logged(result)
    if result.cd is None or result.ra_deg is None or result.dec_deg is None:
        return logged(dataclasses.replace(
            result, success=False,
            failure_reason="the solver gave a position but not the image's orientation, which "
                           "photometry needs; update the solver plugin, or choose another solver "
                           "on VSTarget's page under Options",
        ))
    try:
        write_wcs(Path(fits_path), result)
    except OSError as exc:
        return logged(_failed(f"the solution could not be written to the file: {exc}"))
    return logged(result)


def _failed(reason: str) -> SolveResult:
    from galileo.platesolve import SolveResult

    return SolveResult(success=False, failure_reason=reason)


def _image_hdu(hdul):
    """The HDU holding the picture, found from the headers so no pixels are read or rescaled."""
    return next((h for h in hdul if h.is_image and len(h.shape) >= 2), None)


def _search_hint(path: Path) -> tuple[tuple[float, float] | None, float]:
    """``((ra_deg, dec_deg) or None, field height in degrees or 0)`` from the frame's header."""
    import astropy.units as u
    from astropy.coordinates import SkyCoord
    from astropy.io import fits

    hint, fov = None, 0.0
    try:
        with fits.open(path, memmap=False, do_not_scale_image_data=True) as hdul:
            hdu = _image_hdu(hdul)
            if hdu is None:
                return None, 0.0
            header = hdu.header
            if header.get("OBJCTRA") and header.get("OBJCTDEC"):
                at = SkyCoord(header["OBJCTRA"], header["OBJCTDEC"], unit=(u.hourangle, u.deg))
                hint = (float(at.ra.deg), float(at.dec.deg))
            elif "RA" in header and "DEC" in header:
                hint = (float(header["RA"]), float(header["DEC"]))
            pixel_um = float(header.get("YPIXSZ") or header.get("XPIXSZ") or 0)
            focal_mm = float(header.get("FOCALLEN") or 0)
            if pixel_um > 0 and focal_mm > 0:
                fov = hdu.shape[-2] * 206.265 * pixel_um / focal_mm / 3600.0
    except (OSError, ValueError, TypeError):
        logger.info("No search hint from %s", path, exc_info=True)
    return hint, fov


def write_wcs(path: Path, result: SolveResult) -> None:
    """Write *result* (position of the image centre and CD matrix) into *path* as a TAN WCS."""
    from astropy.io import fits

    with fits.open(path, mode="update", memmap=False, do_not_scale_image_data=True) as hdul:
        hdu = _image_hdu(hdul)
        if hdu is None:
            raise OSError("the file holds no image")
        header, shape = hdu.header, hdu.shape
        for key in _STALE_WCS:
            header.remove(key, ignore_missing=True, remove_all=True)
        cards = {
            "CTYPE1": "RA---TAN", "CTYPE2": "DEC--TAN", "CUNIT1": "deg", "CUNIT2": "deg",
            "CRVAL1": result.ra_deg, "CRVAL2": result.dec_deg,
            "CRPIX1": (shape[-1] + 1) / 2.0, "CRPIX2": (shape[-2] + 1) / 2.0,
            "CD1_1": result.cd[0], "CD1_2": result.cd[1],
            "CD2_1": result.cd[2], "CD2_2": result.cd[3],
            "EQUINOX": 2000.0, "PLTSOLVD": True,
        }
        for key, value in cards.items():
            header[key] = value
