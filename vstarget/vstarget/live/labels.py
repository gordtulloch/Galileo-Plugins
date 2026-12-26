# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Gord Tulloch

"""Variable and comparison stars for the Imaging screen's Photometry labels (VST-AN-160)."""

from __future__ import annotations

import asyncio
import logging
import math
import re
import time

from galileo.annotate import Annotation, _gnomonic_pixel

logger = logging.getLogger(__name__)

_VSX_URL = "https://vsx.aavso.org/index.php"
# VizieR keeps a copy of VSX (B/vsx/vsx): used when AAVSO's own server fails. The second is a mirror of the first.
_VIZIER_URLS = ("https://vizier.cds.unistra.fr/viz-bin/asu-tsv", "https://vizier.cfa.harvard.edu/viz-bin/asu-tsv")
_VSX_RETRY_S = 600.0            # after it fails, how long before VSX itself is asked again
_vsx_failed_at = -_VSX_RETRY_S
FAINTEST = 16.0
MOST_VARIABLES = 60
VARIABLE_COLOR = (255, 110, 60, 255)
COMPARISON_COLOR = (90, 210, 255, 255)
_RADIUS_PX = 15.0


def short_name(name: str) -> str:
    """A Gaia identifier cut to its last four digits (``Gaia …2000``), so that it does not cover the picture."""
    return re.sub(r"^(Gaia) (?:E?DR\d )?\d*(\d{4})$", "\\1 …\\2", name)


def _request_vsx(ra: float, dec: float, radius_deg: float) -> dict:
    import requests

    response = requests.get(_VSX_URL, timeout=12, params={
        "view": "api.list", "ra": f"{ra:.5f}", "dec": f"{dec:.5f}", "radius": f"{radius_deg:.4f}",
        "tomag": FAINTEST, "format": "json"})
    response.raise_for_status()
    return response.json()


def parse_vsx(payload) -> list[dict]:
    """``{name, ra, dec, type, mag}`` for each star of a VSX list reply. Raises ``ValueError`` for a reply that is
    not one, so that an unfamiliar answer is never taken for an empty field."""
    if not isinstance(payload, dict) or "VSXObjects" not in payload:
        raise ValueError("VSX sent a reply that was not understood")
    holder = payload["VSXObjects"] or {}            # nothing found is sent as an empty list or object
    entries = holder.get("VSXObject", []) if isinstance(holder, dict) else holder
    if isinstance(entries, dict):                   # a single star is not wrapped in a list
        entries = [entries]
    stars = []
    for entry in entries:
        try:
            ra, dec = float(entry["RA2000"]), float(entry.get("Declination2000", entry.get("Dec2000")))
            name = str(entry["Name"]).strip()
        except (KeyError, TypeError, ValueError):
            continue
        try:
            magnitude = float(str(entry.get("MaxMag", "")).split()[0].strip("<>:()"))
        except (IndexError, ValueError):
            magnitude = 99.0
        stars.append({"name": name, "ra": ra, "dec": dec, "mag": magnitude,
                      "type": str(entry.get("VariabilityType") or entry.get("Type") or "").strip()})
    if entries and not stars:
        raise ValueError("VSX sent a reply that was not understood")
    return stars


def parse_vizier(text: str) -> list[dict]:
    """The stars of VizieR's tab-separated copy of VSX, as :func:`parse_vsx` gives them; suspected constants and
    duplicates are left out. Raises ``ValueError`` for a page that is not such a table."""
    lines = [line for line in text.splitlines() if not line.startswith("#")]
    rule = next((i for i, line in enumerate(lines) if line.startswith("---")), None)
    if rule is None:
        if "#INFO" in text or "#RESOURCE" in text:      # a table with no rows has no column headings
            return []
        raise ValueError("VizieR sent a reply that was not understood")
    names = next(line for line in reversed(lines[:rule]) if line.startswith("Name")).split("\t")
    stars = []
    for line in lines[rule + 1:]:
        if not line.strip():
            break
        row = dict(zip(names, (value.strip() for value in line.split("\t")), strict=False))
        if row.get("V", "0") not in ("", "0", "1"):     # 2: constant after all; 3: a duplicate
            continue
        try:
            ra, dec, name = float(row["RAJ2000"]), float(row["DEJ2000"]), row["Name"]
        except (KeyError, ValueError):
            continue
        try:
            magnitude = float(row.get("max", ""))
        except ValueError:
            magnitude = 99.0
        stars.append({"name": name, "ra": ra, "dec": dec, "mag": magnitude, "type": row.get("Type", "")})
    return stars


def _request_vizier(url: str, ra: float, dec: float, radius_deg: float) -> str:
    import requests

    response = requests.get(url, timeout=20, params={
        "-source": "B/vsx/vsx", "-c": f"{ra:.5f} {dec:+.5f}", "-c.rd": f"{radius_deg:.4f}",
        "max": f"<{FAINTEST:g}", "-sort": "max", "-out.max": 2000,
        "-out": ["Name", "V", "RAJ2000", "DEJ2000", "Type", "max"]})
    response.raise_for_status()
    return response.text


async def _variables(ra: float, dec: float, radius_deg: float) -> tuple[list[dict], str]:
    """``(stars, note)`` from VSX, or from VizieR's copy of it when VSX does not answer."""
    global _vsx_failed_at
    errors = []
    if time.monotonic() - _vsx_failed_at >= _VSX_RETRY_S:
        try:
            return parse_vsx(await asyncio.to_thread(_request_vsx, ra, dec, radius_deg)), ""
        except Exception as e:
            _vsx_failed_at = time.monotonic()
            logger.warning("VSX did not answer: %s", e)
            errors.append(f"AAVSO: {e}")
    for url in _VIZIER_URLS:
        try:
            stars = parse_vizier(await asyncio.to_thread(_request_vizier, url, ra, dec, radius_deg))
            return stars, "Variables are from VizieR's copy of VSX (AAVSO's server did not answer)."
        except Exception as e:
            logger.warning("VizieR did not answer at %s: %s", url, e)
            errors.append(str(e))
    raise OSError("; ".join(errors)[:200])


async def _comparisons(ra: float, dec: float, field_arcmin: float) -> list[dict]:
    from vstarget.planning.vsp_client import AavsoVspClient

    chart = await AavsoVspClient(maglimit=FAINTEST).fetch_comparison_stars(
        {"ra": ra, "dec": dec}, filter_band="V", field_of_view=field_arcmin)
    if not chart.stars and chart.chart_id == "na":
        raise ValueError("no chart came back")
    return chart.stars


def _writes_solution(solve, frame_width: int):
    """A "solver" for the live photometry pipeline that writes the solution the labels already have."""
    from types import SimpleNamespace

    from astropy.io import fits

    async def solver(path):
        with fits.open(path, mode="update") as hdus:
            header = hdus[0].header
            factor = frame_width / header["NAXIS1"]           # 2 when measuring a colour frame's green pixels
            cd = getattr(solve, "cd", None)
            if cd is None:                                    # as _gnomonic_pixel reads rotation and scale
                scale = solve.scale_arcsec_px / 3600.0
                rot = math.radians(solve.rotation_deg or 0.0)
                cd = (-math.cos(rot) * scale, math.sin(rot) * scale, -math.sin(rot) * scale, -math.cos(rot) * scale)
            header["CTYPE1"], header["CTYPE2"] = "RA---TAN", "DEC--TAN"
            header["CRVAL1"], header["CRVAL2"] = solve.ra_deg, solve.dec_deg
            header["CRPIX1"], header["CRPIX2"] = (header["NAXIS1"] + 1) / 2, (header["NAXIS2"] + 1) / 2
            for key, value in zip(("CD1_1", "CD1_2", "CD2_1", "CD2_2"), cd, strict=True):
                header[key] = value * factor
        return SimpleNamespace(success=True, failure_reason="")

    return solver


async def _find_target(pipeline, name: str, stars: list[dict], solve, width: int, height: int) -> dict | None:
    """The variable among *stars* that the frame's object *name* means: by name, or by where SIMBAD puts it."""
    def plain(text: str) -> str:
        return "".join(text.split()).lower()

    for star in stars:
        if plain(star["name"]) == plain(name):
            return star
    position = await pipeline.position(name)
    where = position and _gnomonic_pixel(*position, solve, width, height)
    if not where:
        return None
    near = []
    for star in stars:
        pixel = _gnomonic_pixel(star["ra"], star["dec"], solve, width, height)
        if pixel and math.dist(pixel, where) <= 2 * _RADIUS_PX:
            near.append((math.dist(pixel, where), star))
    return min(near, key=lambda pair: pair[0])[1] if near else None


async def _estimate(solve, stars: list[dict], width: int, height: int, frame, metadata: dict,
                    max_adu) -> tuple[dict | None, str, str]:
    """``(the target's catalog entry, its "12.34 V" line, a note)``; only the frame's object is measured."""
    from vstarget.live.pipeline import LivePhotometry

    name = str(metadata.get("object") or "").strip()
    if not name or name.lower() == "unknown":
        return None, "", "Set Object on the Imaging screen to get a magnitude for your target."
    pipeline = LivePhotometry(solver=_writes_solution(solve, frame.shape[1]))
    target = await _find_target(pipeline, name, stars, solve, width, height)
    if target is None:
        return None, "", f"{name} is not one of the variable stars in this frame, so no magnitude was estimated."
    reading = await pipeline.measure(frame, metadata, max_adu=max_adu)
    if reading is None:
        return target, "", ""
    if not reading.ok:
        return target, "", f"No magnitude for {name}: {reading.reason}"
    return target, f"{reading.magnitude:.2f} {reading.band}", f"{name} is a quick-look estimate, not for AAVSO."


async def photometry_labels(solve, width: int, height: int, *, frame=None, metadata: dict | None = None,
                            max_adu: float | None = None) -> tuple[list[Annotation], str]:
    """``(labels, note)`` for the solved frame of *width* x *height* pixels. Given the *frame* and its
    *metadata*, the target (its object) gets a magnitude estimate under its name."""
    diagonal_deg = math.hypot(width, height) * solve.scale_arcsec_px / 3600.0
    labels: list[Annotation] = []
    notes: list[str] = []

    def place(ra: float, dec: float, name: str, color: tuple) -> bool:
        position = _gnomonic_pixel(ra, dec, solve, width, height)
        if position is None or not (0 <= position[0] < width and 0 <= position[1] < height):
            return False
        labels.append(Annotation(name, position[0], position[1], _RADIUS_PX, color))
        return True

    variables = comparisons = 0
    stars: list[dict] = []
    try:
        stars, source = await _variables(solve.ra_deg, solve.dec_deg, diagonal_deg / 2)
        if source:
            notes.append(source)
        for star in sorted(stars, key=lambda s: s["mag"]):
            if variables >= MOST_VARIABLES:
                notes.append(f"Only the {MOST_VARIABLES} brightest variables are shown.")
                break
            name = short_name(star["name"])
            name = f"{name} ({star['type']})" if star["type"] else name
            variables += place(star["ra"], star["dec"], name, VARIABLE_COLOR)
    except Exception as e:
        logger.warning("VSX lookup failed", exc_info=True)
        notes.append(f"Variable stars could not be looked up: {e}.")
    if frame is not None and stars:
        try:
            target, line, note = await _estimate(solve, stars, width, height, frame, metadata or {}, max_adu)
            if note:
                notes.append(note)
            position = target and _gnomonic_pixel(target["ra"], target["dec"], solve, width, height)
            if line and position:
                own = [label for label in labels
                       if math.dist((label.x, label.y), position) < 1.0 and label.color == VARIABLE_COLOR]
                if own:
                    own[0].name += f"\n{line}"
                elif place(target["ra"], target["dec"], f"{short_name(target['name'])}\n{line}", VARIABLE_COLOR):
                    variables += 1                       # fainter than the brightest shown
        except Exception as e:
            logger.warning("The target could not be measured", exc_info=True)
            notes.append(f"No magnitude for the target: {e}.")
    try:
        for star in await _comparisons(solve.ra_deg, solve.dec_deg, diagonal_deg * 60.0):
            comparisons += place(star["ra"], star["dec"], f"{float(star['mag_v']):.2f}", COMPARISON_COLOR)
    except Exception as e:
        logger.warning("VSP lookup failed", exc_info=True)
        notes.append(f"Comparison stars could not be looked up: {e}.")
    notes.insert(0, f"{variables} variable and {comparisons} comparison stars.")
    logger.info("Photometry labels: %s", " ".join(notes))
    return labels, " ".join(notes)
