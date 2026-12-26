# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Gord Tulloch

"""From one raw frame to one quick-look magnitude (VST-AN-130, VST-AN-140). No Qt.

The first frame of a target is plate solved; later frames are followed by how their stars have moved, and solved
again when that fails (a large jump, a meridian flip, another target or setup).
"""

from __future__ import annotations

import csv
import datetime as dt
import logging
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from vstarget.analysis.photometry import AperturePhotometryEngine

logger = logging.getLogger(__name__)

SATURATION_FRACTION = 0.9
MINIMUM_SNR = 5.0
_STARS = 40                          # the brightest, used to follow the field
_MATCH_PX = 2.5
NOT_FOR_REPORTS = "Quick-look values from live photometry; not for AAVSO submission."


class Withheld(Exception):
    """No reading can be trusted; the message says why."""


@dataclass
class Reading:
    target: str
    band: str = ""
    jd: float = 0.0
    time_utc: str = ""
    magnitude: float | None = None
    uncertainty: float | None = None
    comparisons: int = 0
    check_error: float | None = None          # measured minus catalog magnitude of the check star
    exposure_s: float = 0.0
    reason: str = ""                          # why there is no magnitude
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.magnitude is not None


@dataclass
class _Field:
    """What a solved frame told us: where the stars were, and where the target and comparisons are."""
    stars: np.ndarray                  # (n, 2) x, y of the brightest
    target: tuple[float, float]
    comps: list[tuple[float, float, float]]    # x, y, catalog magnitude
    check: int | None


def band_for(filter_name: str, pattern: str | None) -> tuple[str, str]:
    """``(reported band, comparison-star band)``. A colour camera's green pixels are ``TG``, an unfiltered or
    luminance frame ``CV``; both are compared with V magnitudes."""
    if pattern:
        return "TG", "V"
    name = str(filter_name or "").strip()
    upper = name.upper()
    if upper in {"", "OSC", "NONE", "L", "LUM", "LUMINANCE", "CLEAR"}:
        return "CV", "V"
    for band in ("B", "V", "R", "I"):
        if upper in {band, f"PHOTOMETRIC {band}", f"JOHNSON {band}", f"BESSELL {band}"} or \
                (band in "RI" and upper == f"{band}C"):
            return band, band
    raise Withheld(f"The {name} filter has no AAVSO comparison magnitudes; use B, V, R, I or no filter.")


def green(frame: np.ndarray, pattern: str, combine=np.mean) -> np.ndarray:
    """The green pixels of a colour mosaic as a half-size image, the two in each square combined by *combine*."""
    height, width = (n // 2 * 2 for n in frame.shape)
    planes = [frame[i // 2:height:2, i % 2:width:2] for i, colour in enumerate(pattern.upper()[:4]) if colour == "G"]
    if len(planes) != 2:
        raise Withheld(f"Unknown colour pattern {pattern!r}.")
    return combine(np.stack(planes), axis=0)


def detect(data: np.ndarray) -> tuple[np.ndarray, float]:
    """``((n, 2) positions of the brightest stars, their typical FWHM in pixels)``."""
    import sep

    image = np.ascontiguousarray(data, dtype=np.float32)
    background = sep.Background(image)
    flat = image - background.back()
    found = sep.extract(flat, 5.0, err=max(float(background.globalrms), 1e-6), minarea=5)
    if not len(found):
        return np.empty((0, 2)), 0.0
    found = found[np.argsort(found["flux"])[::-1]][:_STARS]
    radius, _ = sep.flux_radius(flat, found["x"], found["y"], 6.0 * found["a"], 0.5, normflux=found["flux"],
                                subpix=5)
    radius = radius[np.isfinite(radius) & (radius > 0)]
    fwhm = 2.0 * float(np.median(radius)) if len(radius) else 3.0
    return np.column_stack([found["x"], found["y"]]), fwhm


def find_shift(before: np.ndarray, now: np.ndarray) -> np.ndarray | None:
    """How far the stars have moved, ``(dx, dy)``: the offset most pairs agree on, or ``None`` if too few do."""
    a, b = before[:20], now[:30]
    needed = max(3, (min(len(a), len(b)) + 1) // 2)      # half: a flipped field can agree by chance on a few
    if len(a) < 3 or len(b) < 3:
        return None
    offsets = (b[None, :, :] - a[:, None, :]).reshape(-1, 2)
    close = np.all(np.abs(offsets[:, None, :] - offsets[None, :, :]) < _MATCH_PX, axis=2)
    best = int(np.argmax(close.sum(axis=1)))
    if close[best].sum() < needed:
        return None
    return np.median(offsets[close[best]], axis=0)


Solver = Callable[[Path], Awaitable[Any]]                      # writes a WCS into the file; .success
Lookup = Callable[[str], Awaitable["tuple[float, float] | None"]]
Fetch = Callable[[dict, str], Awaitable["tuple[list[dict], str]"]]
Calibrate = Callable[[np.ndarray, dict], "tuple[np.ndarray, list[str]]"]


async def _solve(path: Path):
    from vstarget.analysis.platesolve import solve_fits

    return await solve_fits(path)


async def _lookup(name: str) -> tuple[float, float] | None:
    from vstarget.planning.simbad_client import SimbadClient

    found = await SimbadClient().lookup(name)
    return (found["ra_deg"], found["dec_deg"]) if found else None


async def _fetch(target: dict, band: str) -> tuple[list[dict], str]:
    from vstarget.analysis.runner import fetch_comparison_stars

    return await fetch_comparison_stars(target, band)


def calibrate_with_library(frame: np.ndarray, meta: dict) -> tuple[np.ndarray, list[str]]:
    """The frame less its Library dark and divided by its flat, and warnings for what was missing."""
    from galileo.dark_master import dark_for_frame, flat_for_frame

    rig = (meta.get("telescope"), meta.get("instrument"))
    binning = (meta.get("binning_x", 1), meta.get("binning_y", 1))
    data = np.asarray(frame, dtype=np.float32)
    dark, _ = dark_for_frame(*rig, meta.get("exposure_s"), *binning, data.shape)
    if dark is None:
        return data, ["No matching dark master: measured uncalibrated."]
    data = data - dark
    flat, _ = flat_for_frame(*rig, meta.get("filter"), *binning, data.shape)
    if flat is None:
        return data, ["No matching flat master."]
    return data / flat, []


class LivePhotometry:
    """Measures frames one after another, remembering the field and comparison stars between them."""

    def __init__(self, *, solver: Solver = _solve, lookup: Lookup = _lookup, fetch: Fetch = _fetch,
                 calibrate: Calibrate = calibrate_with_library) -> None:
        self._solver, self._lookup, self._fetch, self._calibrate = solver, lookup, fetch, calibrate
        self.gain = 1.0                       # electrons per ADU
        self._positions: dict[str, tuple[float, float]] = {}
        self._comps: dict[tuple[str, str], list[dict]] = {}
        self._fields: dict[tuple, _Field] = {}

    async def position(self, target: str) -> tuple[float, float] | None:
        """Where *target* is, ``(ra, dec)`` in degrees; ``None`` if SIMBAD does not know it."""
        if target not in self._positions:
            found = await self._lookup(target)
            if found is None:
                return None
            self._positions[target] = found
        return self._positions[target]

    def forget(self) -> None:
        self._positions.clear()
        self._comps.clear()
        self._fields.clear()

    async def measure(self, frame: np.ndarray, meta: dict, max_adu: float | None = None,
                      target: str = "") -> Reading | None:
        """The reading for one frame; ``None`` for a frame that is not a light."""
        if not str(meta.get("frame_type") or "Light").lower().startswith("light"):
            return None
        name = (target or str(meta.get("object") or "")).strip()
        reading = Reading(name, exposure_s=float(meta.get("exposure_s") or 0.0))
        _stamp(reading, meta)
        try:
            await self._measure(reading, np.asarray(frame), meta, max_adu)
        except Withheld as e:
            reading.magnitude, reading.uncertainty, reading.reason = None, None, str(e)
        except Exception as e:
            logger.warning("Live photometry failed", exc_info=True)
            reading.magnitude, reading.uncertainty, reading.reason = None, None, f"Could not measure: {e}"
        if reading.ok:
            logger.info("Live photometry of %s: %.3f +/- %.3f %s from %d comparison stars %s", name,
                        reading.magnitude, reading.uncertainty, reading.band, reading.comparisons,
                        " ".join(reading.warnings))
        else:
            logger.info("Live photometry of %s: no magnitude: %s", name, reading.reason)
        return reading

    async def _measure(self, reading: Reading, raw: np.ndarray, meta: dict, max_adu: float | None) -> None:
        if not reading.target or reading.target.lower() == "unknown":
            raise Withheld("No target: pick an object on the Imaging screen, or type its name here.")
        if raw.ndim != 2:
            raise Withheld("Only raw mono or colour-mosaic frames can be measured.")
        pattern = str(meta.get("bayer_pattern") or "").strip() or None
        reading.band, comp_band = band_for(meta.get("filter", ""), pattern)
        data, reading.warnings = self._calibrate(raw, meta)
        if not max_adu:
            max_adu = np.iinfo(raw.dtype).max if np.issubdtype(raw.dtype, np.integer) else 65535
        if pattern:
            data, raw = green(data, pattern), green(raw, pattern, np.max)
        data = np.ascontiguousarray(data, dtype=np.float64)

        stars, fwhm = detect(data)
        if len(stars) < 3:
            raise Withheld("Too few stars to locate the field (cloud?).")
        key = (reading.target, meta.get("telescope"), meta.get("instrument"), comp_band, data.shape,
               meta.get("binning_x", 1))
        known = self._fields.get(key)
        shift = find_shift(known.stars, stars) if known else None
        if shift is None:
            self._fields.pop(key, None)
            known = self._fields[key] = await self._locate(reading.target, comp_band, data, raw, stars, fwhm, meta,
                                                           pattern is not None, SATURATION_FRACTION * max_adu)
            shift = np.zeros(2)

        radius = max(4.0, 1.5 * fwhm)
        engine = AperturePhotometryEngine(radius, radius * 1.5, radius * 2.5, gain=self.gain)
        limit = SATURATION_FRACTION * max_adu

        def measure(x: float, y: float) -> tuple[float, float, float]:
            x, y = _centre(data, x + shift[0], y + shift[1], fwhm)
            if not (radius <= x < data.shape[1] - radius and radius <= y < data.shape[0] - radius):
                return 0.0, 1.0, 0.0
            flux, error = engine.measure_star(data, x, y)
            r = int(np.ceil(radius))
            peak = float(raw[int(y) - r:int(y) + r + 1, int(x) - r:int(x) + r + 1].max())
            return flux, error, peak

        flux, error, peak = measure(*known.target)
        if flux <= 0:
            raise Withheld("The target is off the frame or lost in the sky.")
        if peak >= limit:
            raise Withheld(f"The target is saturated (peak {peak:.0f}). Shorten the exposure.")
        if flux / error < MINIMUM_SNR:
            raise Withheld(f"The target is too faint (signal to noise {flux / error:.1f}). Expose longer.")

        fluxes, mags, check, saturated = [], [], None, 0
        for index, (x, y, mag) in enumerate(known.comps):
            comp_flux, comp_error, comp_peak = measure(x, y)
            if comp_peak >= limit:
                saturated += 1
            elif comp_flux > 0 and comp_flux / comp_error >= MINIMUM_SNR:
                if index == known.check:
                    check = (comp_flux, mag)
                else:
                    fluxes.append(comp_flux)
                    mags.append(mag)
        if saturated:
            reading.warnings.append(f"{saturated} saturated comparison star(s) left out.")
        if len(fluxes) < 2:
            raise Withheld("Fewer than two usable comparison stars in the frame.")
        magnitude, uncertainty = engine.differential_magnitude(flux, fluxes, mags, error)
        if magnitude >= 99:
            raise Withheld("The comparison stars gave no solution.")
        reading.magnitude, reading.uncertainty, reading.comparisons = magnitude, uncertainty, len(fluxes)
        if check is not None:
            found, _ = engine.differential_magnitude(check[0], fluxes, mags)
            reading.check_error = found - check[1]
        if len(fluxes) < 4:
            reading.warnings.append(f"Only {len(fluxes)} comparison stars: the uncertainty is a poor guide.")
        slope = np.polyfit(-2.5 * np.log10(fluxes), mags, 1)[0]
        if abs(slope - 1.0) > 0.2:
            reading.warnings.append(f"The comparison stars fit badly (slope {slope:.2f}, expected 1).")

    async def _locate(self, target: str, band: str, data: np.ndarray, raw: np.ndarray, stars: np.ndarray,
                      fwhm: float, meta: dict, halved: bool, limit: float) -> _Field:
        """Plate solve the frame and find the target and comparison stars on it."""
        from astropy.io import fits
        from astropy.wcs import WCS

        if target not in self._positions:
            position = await self._lookup(target)
            if position is None:
                raise Withheld(f"SIMBAD does not know {target!r}.")
            self._positions[target] = position
        ra, dec = self._positions[target]
        if (target, band) not in self._comps:
            found, _ = await self._fetch({"name": target, "ra": ra, "dec": dec}, band)
            if not found:
                raise Withheld(f"AAVSO has no {band} comparison stars for {target}.")
            self._comps[(target, band)] = found

        with tempfile.TemporaryDirectory(prefix="vst_live_") as folder:
            path = Path(folder) / "frame.fits"
            header = fits.Header()
            for key, card, factor in (("ra_deg", "RA", 1), ("dec_deg", "DEC", 1), ("focal_length_mm", "FOCALLEN", 1),
                                      ("pixel_size_x_um", "XPIXSZ", 2 if halved else 1),
                                      ("pixel_size_y_um", "YPIXSZ", 2 if halved else 1)):
                if isinstance(meta.get(key), (int, float)):
                    header[card] = meta[key] * factor
            fits.PrimaryHDU(data.astype(np.float32), header).writeto(path)
            result = await self._solver(path)
            if not result.success:
                raise Withheld(f"The field could not be plate solved: {result.failure_reason}")
            wcs = WCS(fits.getheader(path))
        if not wcs.has_celestial:
            raise Withheld("The plate solver gave no orientation for the field.")

        def pixel(a: float, d: float) -> tuple[float, float]:
            x, y = wcs.all_world2pix(a, d, 0)
            return float(x), float(y)

        def inside(x: float, y: float) -> bool:
            return 0 <= x < data.shape[1] and 0 <= y < data.shape[0]

        where = pixel(ra, dec)
        if not inside(*where):
            raise Withheld(f"{target} is not in this frame.")
        comps = []
        for star in self._comps[(target, band)]:
            magnitude = star.get(f"mag_{band.lower()}")
            x, y = pixel(star["ra"], star["dec"])
            if magnitude is not None and inside(x, y) and np.hypot(x - where[0], y - where[1]) > 2 * fwhm:
                comps.append((x, y, float(magnitude)))
        # With three or more, one is held back to check the rest: the middle one in brightness.
        r = int(np.ceil(1.5 * fwhm)) + 1
        usable = sorted((mag, i) for i, (x, y, mag) in enumerate(comps)
                        if raw[max(int(y) - r, 0):int(y) + r, max(int(x) - r, 0):int(x) + r].max(initial=0) < limit)
        check = usable[len(usable) // 2][1] if len(usable) >= 3 else None
        return _Field(stars, where, comps, check)


def _centre(data: np.ndarray, x: float, y: float, fwhm: float) -> tuple[float, float]:
    """The star's centre near ``(x, y)``; the prediction itself if there is nothing sharper close by."""
    import sep

    if not (0 <= x < data.shape[1] and 0 <= y < data.shape[0]):
        return x, y
    r = int(max(3 * fwhm, 6))
    y0, x0 = max(int(y) - r, 0), max(int(x) - r, 0)
    patch = np.ascontiguousarray(data[y0:int(y) + r + 1, x0:int(x) + r + 1])
    patch = patch - np.median(patch)
    cx, cy, flag = sep.winpos(patch, [x - x0], [y - y0], fwhm / 2.355)
    nx, ny = float(cx[0]) + x0, float(cy[0]) + y0
    return (nx, ny) if flag[0] == 0 and np.hypot(nx - x, ny - y) < max(fwhm, 2.0) else (x, y)


def _stamp(reading: Reading, meta: dict) -> None:
    """The mid-exposure time, as UTC text and Julian date."""
    try:
        start = dt.datetime.fromisoformat(str(meta.get("date_obs_utc")))
    except ValueError:
        start = dt.datetime.now(dt.UTC)
    if start.tzinfo is None:
        start = start.replace(tzinfo=dt.UTC)
    middle = start + dt.timedelta(seconds=reading.exposure_s / 2)
    reading.time_utc = middle.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S")
    reading.jd = 2440587.5 + middle.timestamp() / 86400.0


def export_csv(readings: list[Reading], path: Path | str) -> None:
    """VST-AN-150: the readings that have a magnitude, marked as quick-look."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        f.write(f"# {NOT_FOR_REPORTS}\n")
        writer = csv.writer(f)
        writer.writerow(["target", "band", "utc_mid", "jd_mid", "magnitude", "uncertainty", "comparisons",
                         "check_error", "exposure_s", "warnings"])
        for r in readings:
            if r.ok:
                writer.writerow([r.target, r.band, r.time_utc, f"{r.jd:.6f}", f"{r.magnitude:.3f}",
                                 f"{r.uncertainty:.3f}", r.comparisons,
                                 "" if r.check_error is None else f"{r.check_error:.3f}", r.exposure_s,
                                 " ".join(r.warnings)])
