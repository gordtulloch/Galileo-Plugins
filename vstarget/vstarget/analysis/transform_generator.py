# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Transformation coefficient generator (``VST-AN-060``), ported from the standalone VSTarget.

Given plate-solved frames of an AAVSO standard field, one set per filter, this measures
instrumental magnitudes for every reference star and fits Henden's two-colour coefficients
(Tbv, Tv_bv, Tvr, ...). Free of Qt.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

# Fixed AAVSO/Henden standard fields: name -> (RA, Dec) in decimal degrees.
STANDARD_FIELDS: dict[str, tuple[float, float]] = {
    "M67": (132.825, 11.8),
    "NGC 7790": (359.6, 61.217),
    "M11": (282.775, -6.267),
    "NGC 1252": (47.704, -57.767),
    "NGC 3532": (166.412, -58.752),
    "Melotte 111": (186.275, 26.1),
}
# Its position comes from the first frame's WCS instead of a fixed coordinate.
LANDOLT_FIELD = "Landolt Field"
STANDARD_FIELD_NAMES = [*STANDARD_FIELDS, LANDOLT_FIELD]

BANDS = ("U", "B", "V", "R", "I")
_VSP_BAND_NAMES = {"Rc": "R", "Ic": "I"}
_VSP_STDFIELD_URL = "https://app.aavso.org/vsp/api/chart/"

# (name, x, y, reciprocal). In "A-b" an upper-case letter is the catalog magnitude and a
# lower-case one the instrumental. Reciprocal transforms are reported as 1/slope.
TRANSFORM_DEFS: list[tuple[str, str, str, bool]] = [
    ("Tub", "U-B", "u-b", True),
    ("Tu_ub", "U-B", "U-u", False),
    ("Tb_ub", "U-B", "B-b", False),
    ("Tbv", "B-V", "b-v", True),
    ("Tb_bv", "B-V", "B-b", False),
    ("Tv_bv", "B-V", "V-v", False),
    ("Tbr", "B-R", "b-r", True),
    ("Tb_br", "B-R", "B-b", False),
    ("Tbi", "B-I", "b-i", True),
    ("Tb_bi", "B-I", "B-b", False),
    ("Tvr", "V-R", "v-r", True),
    ("Tv_vr", "V-R", "V-v", False),
    ("Tr_vr", "V-R", "R-r", False),
    ("Tri", "R-I", "r-i", True),
    ("Tr_ri", "R-I", "R-r", False),
    ("Ti_ri", "R-I", "I-i", False),
    ("Tvi", "V-I", "v-i", True),
    ("Tv_vi", "V-I", "V-v", False),
    ("Ti_vi", "V-I", "I-i", False),
    ("Tr_vi", "V-I", "R-r", False),
]
_DEFS = {name: (x, y, reciprocal) for name, x, y, reciprocal in TRANSFORM_DEFS}


@dataclass
class TransformPoint:
    auid: str
    x: float
    y: float
    used: bool = True


@dataclass
class TransformResult:
    name: str
    x_label: str
    y_label: str
    value: float = 0.0
    error: float = 0.0
    r_squared: float = 0.0
    points: list[TransformPoint] = field(default_factory=list)

    @property
    def used_count(self) -> int:
        return sum(p.used for p in self.points)

    def fit(self) -> tuple[float, float] | None:
        """``(slope, intercept)`` over the used points, or ``None`` with fewer than two."""
        import numpy as np

        used = [p for p in self.points if p.used]
        if len({p.x for p in used}) < 2:
            return None
        slope, intercept = np.polyfit([p.x for p in used], [p.y for p in used], 1)
        return float(slope), float(intercept)

    def recompute(self) -> None:
        """Refit the used points and update value, error and R squared."""
        import numpy as np

        line = self.fit()
        if line is None:
            self.value, self.error, self.r_squared = 0.0, 0.0, 0.0
            return
        slope, intercept = line
        x = np.array([p.x for p in self.points if p.used])
        y = np.array([p.y for p in self.points if p.used])
        ss_res = float(np.sum((y - (slope * x + intercept)) ** 2))
        ss_tot = float(np.sum((y - y.mean()) ** 2))
        x_var = float(np.sum((x - x.mean()) ** 2))
        error = math.sqrt(ss_res / (len(x) - 2) / x_var) if len(x) > 2 and x_var > 0 else 0.0
        self.r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
        if _DEFS[self.name][2] and slope != 0:
            self.value, self.error = 1.0 / slope, error / slope ** 2
        else:
            self.value, self.error = slope, error


def compute_transforms(stars: list[dict]) -> dict[str, TransformResult]:
    """Every transform the data allows.

    *stars* merge catalog magnitudes (``U B V R I``) and instrumental ones (``u b v r i``).
    A transform needs at least two stars, of different colour, with all of its magnitudes.
    """
    logger.info("Computing transforms from %d star(s)", len(stars))
    def _diff(token: str, star: dict) -> float | None:
        left, right = token.split("-")
        if left not in star or right not in star:
            return None
        return star[left] - star[right]

    results: dict[str, TransformResult] = {}
    for name, x_token, y_token, _ in TRANSFORM_DEFS:
        points = []
        for star in stars:
            x, y = _diff(x_token, star), _diff(y_token, star)
            if x is not None and y is not None:
                points.append(TransformPoint(star["auid"], x, y))
        result = TransformResult(name, x_token, y_token, points=points)
        if result.fit() is not None:
            result.recompute()
            results[name] = result
    return results


def fetch_standard_field_stars(ra_deg: float, dec_deg: float) -> list[dict]:
    """The field's reference stars from AAVSO VSP, with one key per catalogued band."""
    import requests

    from vstarget.planning.vsp_client import parse_dec, parse_ra

    response = requests.get(
        _VSP_STDFIELD_URL,
        params={"format": "json", "special": "std_field", "fov": 179, "maglimit": 16.5,
                "ra": ra_deg, "dec": dec_deg},
        timeout=60,
    )
    response.raise_for_status()
    stars = []
    for entry in response.json().get("photometry", []):
        try:
            star = {"auid": entry["auid"], "ra": parse_ra(entry["ra"]), "dec": parse_dec(entry["dec"])}
        except (KeyError, TypeError, ValueError):
            continue
        for band in entry.get("bands", []):
            name = _VSP_BAND_NAMES.get(band.get("band"), band.get("band"))
            if name in BANDS:
                try:
                    star[name] = float(band["mag"])
                except (KeyError, TypeError, ValueError):
                    pass
        stars.append(star)
    return stars


def measure_frame(
    path: Path | str, stars: list[dict], snr: float = 5.0,
    aperture_radius: float = 6.0, tolerance_px: float = 5.0,
) -> dict[str, float]:
    """``{auid: instrumental magnitude}`` for the reference stars detected in one frame."""
    import numpy as np
    import sep
    from astropy.io import fits
    from astropy.wcs import WCS
    from photutils.aperture import CircularAperture, aperture_photometry

    with fits.open(str(path)) as hdul:
        data = np.ascontiguousarray(hdul[0].data, dtype=np.float32)
        wcs = WCS(hdul[0].header)
    if not wcs.has_celestial:
        return {}
    background = sep.Background(data)
    data_sub = data - background.back()
    sources = sep.extract(data_sub, snr * background.globalrms)
    if not len(sources):
        return {}

    matched, positions = [], []
    for star in stars:
        px, py = (float(v) for v in wcs.all_world2pix(star["ra"], star["dec"], 0))
        if np.min(np.hypot(sources["x"] - px, sources["y"] - py)) <= tolerance_px:
            matched.append(star["auid"])
            positions.append((px, py))
    if not positions:
        return {}
    table = aperture_photometry(data_sub.astype(np.float64), CircularAperture(positions, r=aperture_radius))
    return {
        auid: -2.5 * math.log10(float(flux))
        for auid, flux in zip(matched, table["aperture_sum"], strict=True)
        if float(flux) > 0
    }


@dataclass
class TransformRun:
    field_name: str
    reference_stars: int
    bands: set[str]
    transforms: dict[str, TransformResult]


def run_transform_generation(
    field_name: str,
    filter_frames: dict[str, Sequence[Path]],
    snr: float = 5.0,
    aperture_radius: float = 6.0,
    field_radius_arcmin: float = 30.0,
    tolerance_px: float = 5.0,
    report: Callable[[str], None] = lambda _m: None,
    is_cancelled: Callable[[], bool] = lambda: False,
    catalog: list[dict] | None = None,
) -> TransformRun:
    """Compute coefficients from standard-field frames.

    *filter_frames* maps a band letter to that filter's plate-solved frames; each star's
    instrumental magnitude is averaged over them. *catalog* replaces the VSP download.
    """
    import astropy.units as u
    from astropy.coordinates import SkyCoord
    from astropy.io import fits
    from astropy.wcs import WCS

    def _centre(path) -> tuple[SkyCoord, float]:
        header = fits.getheader(str(path))
        wcs = WCS(header)
        if not wcs.has_celestial:
            raise ValueError(f"{Path(path).name} is not plate-solved.")
        width, height = header["NAXIS1"], header["NAXIS2"]
        centre = wcs.pixel_to_world(width / 2, height / 2)
        return centre, centre.separation(wcs.pixel_to_world(0, 0)).deg

    if field_name == LANDOLT_FIELD:
        position = _centre(next(iter(filter_frames.values()))[0])[0]
        ra, dec = float(position.ra.deg), float(position.dec.deg)
    elif field_name in STANDARD_FIELDS:
        ra, dec = STANDARD_FIELDS[field_name]
    else:
        raise ValueError(f"Unknown standard field '{field_name}'.")
    field_centre = SkyCoord(ra, dec, unit=u.deg)

    for band, frames in filter_frames.items():
        image_centre, half_diagonal = _centre(frames[0])
        away = field_centre.separation(image_centre).deg
        if away > half_diagonal + field_radius_arcmin / 60.0:
            raise ValueError(
                f"The {band} frames are {away:.1f} degrees from {field_name}. "
                "Check the standard field selected."
            )

    if catalog is None:
        report(f"Downloading the reference stars of {field_name}...")
        catalog = fetch_standard_field_stars(ra, dec)
    catalog = [
        s for s in catalog
        if field_centre.separation(SkyCoord(s["ra"], s["dec"], unit=u.deg)).arcmin <= field_radius_arcmin
    ]
    if len(catalog) < 3:
        raise ValueError(
            f"Fewer than 3 reference stars within {field_radius_arcmin:.0f} arcmin of the field centre."
        )

    merged = {s["auid"]: {"auid": s["auid"], **{b: s[b] for b in BANDS if b in s}} for s in catalog}
    measured: set[str] = set()
    for band, frames in filter_frames.items():
        totals: dict[str, list[float]] = {}
        for number, frame in enumerate(frames, 1):
            if is_cancelled():
                raise ValueError("Stopped.")
            report(f"Measuring {band} frame {number} of {len(frames)}...")
            for auid, mag in measure_frame(frame, catalog, snr, aperture_radius, tolerance_px).items():
                totals.setdefault(auid, []).append(mag)
        if not totals:
            report(f"No reference stars matched in the {band} frames.")
            continue
        measured.add(band)
        for auid, values in totals.items():
            merged[auid][band.lower()] = sum(values) / len(values)

    transforms = compute_transforms(list(merged.values()))
    if not transforms:
        raise ValueError("No transforms can be computed; two filters must match the same stars.")
    return TransformRun(field_name, len(catalog), measured, transforms)
