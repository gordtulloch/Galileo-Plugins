# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Gord Tulloch

"""VST-AN-130 to VST-AN-150: live photometry, on synthetic star fields of known brightness.

The plate solver, SIMBAD and AAVSO are stand-ins; detection, tracking, calibration arithmetic and photometry are real.
"""

import asyncio
from types import SimpleNamespace

import numpy as np
import pytest
from astropy.io import fits
from astropy.wcs import WCS

from vstarget.analysis.photometry import AperturePhotometryEngine
from vstarget.live.pipeline import LivePhotometry, band_for, export_csv

SIZE = 300
ZERO = 20.0          # magnitude = ZERO - 2.5 log10(total ADU)
# x, y, magnitude: the target first, then the comparison stars
STARS = [(150.3, 148.7, 10.5), (60.0, 70.0, 10.0), (230.5, 80.2, 10.8), (90.4, 230.0, 11.3), (240.0, 225.5, 9.8),
         (180.0, 40.0, 11.0), (45.0, 160.0, 11.6), (200.0, 180.0, 12.0)]


def _sky():
    header = fits.Header()
    header["CTYPE1"], header["CTYPE2"] = "RA---TAN", "DEC--TAN"
    header["CRVAL1"], header["CRVAL2"], header["CRPIX1"], header["CRPIX2"] = 154.0, 11.4, 150.5, 150.5
    header["CD1_1"], header["CD1_2"], header["CD2_1"], header["CD2_2"] = -0.0005, 0.0, 0.0, 0.0005
    return header


def _radec(x, y):
    ra, dec = WCS(_sky()).all_pix2world(x, y, 0)
    return float(ra), float(dec)


def _frame(dx=0.0, dy=0.0, *, target=None, seed=1, sky=500.0, flip=False):
    y, x = np.mgrid[0:SIZE, 0:SIZE]
    image = np.full((SIZE, SIZE), sky)
    for n, (sx, sy, mag) in enumerate(STARS):
        mag = target if n == 0 and target is not None else mag
        total = 10 ** ((ZERO - mag) / 2.5)
        image += total / (2 * np.pi * 2.0 ** 2) * np.exp(-((x - sx - dx) ** 2 + (y - sy - dy) ** 2) / (2 * 2.0 ** 2))
    if flip:
        image = image[::-1, ::-1]
    image += np.random.default_rng(seed).normal(0.0, 4.0, image.shape)
    return np.clip(image.round(), 0, 65535).astype(np.uint16)


class _World:
    """The services live photometry asks: how often each was asked."""

    def __init__(self, comps=STARS[1:]):
        self.comps, self.solves, self.fetches, self.shift, self.fail = comps, 0, 0, (0.0, 0.0), ""

    async def solve(self, path):
        self.solves += 1
        if self.fail:
            return SimpleNamespace(success=False, failure_reason=self.fail)
        header = _sky()
        header["CRPIX1"] += self.shift[0]
        header["CRPIX2"] += self.shift[1]
        with fits.open(path, mode="update") as hdul:
            hdul[0].header.update(header)
        return SimpleNamespace(success=True, failure_reason="")

    async def lookup(self, name):
        return _radec(*STARS[0][:2])

    async def fetch(self, target, band):
        self.fetches += 1
        return [{"ra": _radec(x, y)[0], "dec": _radec(x, y)[1], f"mag_{band.lower()}": m}
                for x, y, m in self.comps], "X1"

    def photometry(self):
        return LivePhotometry(solver=self.solve, lookup=self.lookup, fetch=self.fetch,
                              calibrate=lambda frame, meta: (np.asarray(frame, float), []))


META = {"object": "R Leo", "filter": "V", "exposure_s": 60.0, "frame_type": "Light",
        "date_obs_utc": "2026-12-01T03:00:00"}


def _measure(photometry, frame, meta=META, **kwargs):
    return asyncio.run(photometry.measure(frame, dict(meta), 65535, **kwargs))


@pytest.mark.requirement("TC-VST-AN-130")
@pytest.mark.priority("P2")
def test_tc_vst_an_130_magnitudes_are_right_as_the_field_drifts_and_the_star_varies():
    """VST-AN-130: solved once, then followed; the magnitude tracks the star."""
    world = _World()
    photometry = world.photometry()
    for n, (dx, dy, truth) in enumerate([(0, 0, 10.5), (3.4, -2.6, 10.7), (-8.2, 6.1, 10.2), (15.0, 11.5, 11.4)]):
        reading = _measure(photometry, _frame(dx, dy, target=truth, seed=n))
        assert reading.ok, reading.reason
        assert reading.magnitude == pytest.approx(truth, abs=0.03), (n, reading)
        assert abs(reading.magnitude - truth) < 4 * reading.uncertainty + 0.01
        assert reading.check_error == pytest.approx(0.0, abs=0.05)
    assert world.solves == 1 and world.fetches == 1
    assert reading.band == "V" and reading.time_utc == "2026-12-01T03:00:30" and reading.jd > 2461000


@pytest.mark.requirement("TC-VST-AN-130")
@pytest.mark.priority("P2")
def test_tc_vst_an_130_a_meridian_flip_is_solved_again_and_other_frames_are_ignored():
    """VST-AN-130: when the stars cannot be followed the frame is solved afresh; calibration frames are not measured."""
    world = _World()
    photometry = world.photometry()
    assert _measure(photometry, _frame()).ok
    world.fail = "clouds"
    flipped = _measure(photometry, _frame(flip=True, seed=2))
    assert not flipped.ok and "clouds" in flipped.reason and world.solves == 2
    assert _measure(photometry, _frame(), {**META, "frame_type": "Dark"}) is None


@pytest.mark.requirement("TC-VST-AN-130")
@pytest.mark.priority("P2")
def test_tc_vst_an_130_a_colour_cameras_green_pixels_are_reported_as_tg():
    """VST-AN-130: a mosaic is measured on its green pixels, against V."""
    y, x = np.mgrid[0:SIZE * 2, 0:SIZE * 2]
    image = np.full((SIZE * 2, SIZE * 2), 500.0)
    for sx, sy, mag in STARS:
        total = 10 ** ((ZERO - mag) / 2.5)
        image += total / (2 * np.pi * 16) * np.exp(-((x - 2 * sx) ** 2 + (y - 2 * sy) ** 2) / 32)
    image[0::2, 0::2] *= 0.4          # red and blue see less: they must not be used
    image[1::2, 1::2] *= 0.3
    image += np.random.default_rng(9).normal(0, 4, image.shape)
    reading = _measure(_World().photometry(), image.round().astype(np.uint16),
                       {**META, "filter": "OSC", "bayer_pattern": "RGGB"})
    assert reading.band == "TG" and reading.magnitude == pytest.approx(10.5, abs=0.05), reading
    assert band_for("", None) == ("CV", "V") and band_for("Rc", None) == ("R", "R")


@pytest.mark.requirement("TC-VST-AN-140")
@pytest.mark.priority("P2")
def test_tc_vst_an_140_untrustworthy_readings_are_withheld_with_the_reason():
    """VST-AN-140: saturated, faint, too few comparisons, unknown filter, no target, cloud."""
    saturated = _measure(_World().photometry(), _frame(target=4.0))
    assert not saturated.ok and "saturated" in saturated.reason
    faint = _measure(_World().photometry(), _frame(target=19.0))
    assert not faint.ok and ("faint" in faint.reason or "lost" in faint.reason), faint.reason
    one = _measure(_World(comps=STARS[1:2]).photometry(), _frame())
    assert not one.ok and "comparison" in one.reason
    assert "filter" in _measure(_World().photometry(), _frame(), {**META, "filter": "Ha"}).reason
    assert "target" in _measure(_World().photometry(), _frame(), {**META, "object": ""}).reason
    cloud = _measure(_World().photometry(), np.full((SIZE, SIZE), 500, np.uint16))
    assert not cloud.ok and "stars" in cloud.reason


@pytest.mark.requirement("TC-VST-AN-140")
@pytest.mark.priority("P2")
def test_tc_vst_an_140_uncertainty_includes_the_noise_on_the_target_and_a_neighbour_does_not_skew_the_sky():
    """VST-AN-140: a fainter target is less certain; a star in the sky ring does not change the sky level."""
    bright = _measure(_World().photometry(), _frame(target=10.5))
    faint = _measure(_World().photometry(), _frame(target=13.5))
    assert faint.uncertainty > 2 * bright.uncertainty
    flat = np.full((60, 60), 100.0)
    flat[30, 30] += 1000.0
    crowded = flat.copy()
    crowded[28:33, 45:50] += 5000.0                     # a neighbour inside the 12-20 px ring
    engine = AperturePhotometryEngine()
    assert engine.measure_star(crowded, 30, 30)[0] == pytest.approx(engine.measure_star(flat, 30, 30)[0])
    assert engine.differential_magnitude(100.0, [50.0], [10.0]) == (99.0, 99.0)


@pytest.mark.requirement("TC-VST-AN-150")
@pytest.mark.priority("P2")
def test_tc_vst_an_150_export_is_marked_as_quick_look(tmp_path):
    """VST-AN-150: CSV of the readings that have a magnitude, saying what they are."""
    good = _measure(_World().photometry(), _frame())
    bad = _measure(_World().photometry(), _frame(target=4.0))
    export_csv([good, bad], tmp_path / "live.csv")
    lines = (tmp_path / "live.csv").read_text(encoding="utf-8").splitlines()
    assert "not for AAVSO" in lines[0] and len(lines) == 3 and lines[2].startswith("R Leo,V,")


@pytest.mark.requirement("TC-VST-AN-130")
@pytest.mark.priority("P2")
def test_tc_vst_an_130_the_pane_measures_announced_frames_without_keeping_the_capture_waiting(monkeypatch):
    """VST-AN-130: ticked, an announced frame reaches the readout from another thread; a slow solve holds nothing up
    and only the newest waiting frame is kept."""
    import threading
    import time

    from galileo.bus import FrameTakenEvent, get_bus
    from PySide6.QtWidgets import QApplication

    from vstarget.live.pane import LivePane

    app = QApplication.instance() or QApplication([])
    world = _World()
    release, solve = threading.Event(), world.solve

    async def slow(path):
        release.wait(20)
        return await solve(path)

    photometry = world.photometry()
    photometry._solver = slow
    pane = LivePane(photometry)
    pane.set_measuring(True)
    try:
        started = time.monotonic()
        for n in range(4):
            get_bus().publish(FrameTakenEvent("imaging", frame=_frame(seed=n), metadata=dict(META), max_adu=65535))
        assert time.monotonic() - started < 1.0
        release.set()
        assert pane.worker.idle()
        app.processEvents()
        assert 1 <= len(pane.readings) <= 2 and pane.readings[-1].ok
        assert "±" in pane.value_label.text() and pane.curve.points
    finally:
        release.set()
        pane.set_measuring(False)
    assert not get_bus().has_subscribers(FrameTakenEvent)


def _solved(cd=(-0.0005, 0.0, 0.0, 0.0005)):
    from galileo.platesolve import SolveResult

    return SolveResult(True, ra_deg=154.0, dec_deg=11.4, scale_arcsec_px=1.8, rotation_deg=0.0, cd=cd)


@pytest.mark.requirement("TC-VST-AN-160")
@pytest.mark.priority("P2")
def test_tc_vst_an_160_variable_and_comparison_stars_are_placed_where_the_solution_says(monkeypatch):
    """VST-AN-160: labels from VSX and VSP, placed by the CD matrix, mirrored images included."""
    from vstarget.live import labels

    ra, dec = _radec(60.0, 70.0)

    async def variables(*_):
        return [{"name": "R Leo", "ra": 154.0, "dec": 11.4, "type": "M", "mag": 6.0},
                {"name": "Far", "ra": 170.0, "dec": 11.4, "type": "", "mag": 9.0}], ""

    async def comparisons(*_):
        return [{"ra": ra, "dec": dec, "mag_v": 11.53}]

    monkeypatch.setattr(labels, "_variables", variables)
    monkeypatch.setattr(labels, "_comparisons", comparisons)
    found, note = asyncio.run(labels.photometry_labels(_solved(), SIZE, SIZE))
    assert [a.name for a in found] == ["R Leo (M)", "11.53"] and "1 variable and 1 comparison" in note
    assert (found[0].x, found[0].y) == pytest.approx((149.5, 149.5), abs=0.1)
    assert (found[1].x, found[1].y) == pytest.approx((60.0, 70.0), abs=0.1)
    assert found[0].color != found[1].color
    mirrored, _ = asyncio.run(labels.photometry_labels(_solved((0.0005, 0.0, 0.0, 0.0005)), SIZE, SIZE))
    assert mirrored[1].x == pytest.approx(299 - 60.0, abs=0.1)


@pytest.mark.requirement("TC-VST-AN-160")
@pytest.mark.priority("P2")
def test_tc_vst_an_160_a_failed_or_unfamiliar_lookup_is_said(monkeypatch):
    """VST-AN-160: an unreadable reply is not an empty field."""
    from vstarget.live import labels

    one = {"Name": "R Leo", "RA2000": "146.88", "Declination2000": "11.43", "VariabilityType": "M", "MaxMag": "4.4 V"}
    assert labels.parse_vsx({"VSXObjects": {"VSXObject": one}})[0]["mag"] == 4.4
    assert labels.parse_vsx({"VSXObjects": []}) == []
    for bad in ({"error": "x"}, {"VSXObjects": {"VSXObject": [{"Other": 1}]}}):
        with pytest.raises(ValueError, match="not understood"):
            labels.parse_vsx(bad)

    async def down(*_):
        raise OSError("offline")

    monkeypatch.setattr(labels, "_variables", down)
    monkeypatch.setattr(labels, "_comparisons", down)
    found, note = asyncio.run(labels.photometry_labels(_solved(), SIZE, SIZE))
    assert found == [] and note.count("could not be looked up") == 2


VIZIER = """#
#RESOURCE=yCat
#INFO x

Name\tV\tRAJ2000\tDEJ2000\tType\tmax
 \t \tdeg\tdeg\t \tmag
------\t-\t---------\t---------\t----\t-------
R Leo \t0\t146.88954\t 11.42881\tM   \t  4.400
Steady\t2\t146.90000\t 11.40000\t    \t  9.000
No mag\t1\t146.95000\t 11.45000\tL   \t

"""


@pytest.mark.requirement("TC-VST-AN-160")
@pytest.mark.priority("P2")
def test_tc_vst_an_160_vizier_stands_in_when_vsx_does_not_answer(monkeypatch):
    """VST-AN-160: AAVSO's server failing (504) falls back to VizieR's copy, and says so."""
    from vstarget.live import labels

    stars = labels.parse_vizier(VIZIER)
    assert [(s["name"], s["type"], s["mag"]) for s in stars] == [("R Leo", "M", 4.4), ("No mag", "L", 99.0)]
    with pytest.raises(ValueError, match="not understood"):
        labels.parse_vizier("<!doctype html><title>Page unavailable</title>")

    asked: list = []

    def vsx(*_):
        asked.append("vsx")
        raise OSError("504 Server Error")

    def vizier(url, *_):
        asked.append(url)
        if "unistra" in url:
            raise OSError("unavailable")
        return VIZIER

    monkeypatch.setattr(labels, "_vsx_failed_at", -1e9)
    monkeypatch.setattr(labels, "_request_vsx", vsx)
    monkeypatch.setattr(labels, "_request_vizier", vizier)
    found, note = asyncio.run(labels._variables(146.889, 11.429, 0.3))
    assert len(found) == 2 and "VizieR" in note and len(asked) == 3
    asked.clear()
    asyncio.run(labels._variables(146.889, 11.429, 0.3))
    assert "vsx" not in asked                              # not waited for again straight away


@pytest.mark.requirement("TC-VST-AN-160")
@pytest.mark.priority("P2")
def test_tc_vst_an_160_long_gaia_names_are_shortened():
    """VST-AN-160: a Gaia identifier is cut to its last four digits; other names are left alone."""
    from vstarget.live.labels import short_name

    assert short_name("Gaia DR3 613140808098832000") == "Gaia …2000"
    assert short_name("R Leo") == "R Leo" and short_name("CSS_J094716.5+113530") == "CSS_J094716.5+113530"


@pytest.mark.requirement("TC-VST-AN-160")
def test_tc_vst_an_160_only_the_target_gets_a_magnitude(monkeypatch):
    """VST-AN-160: the frame's object gets its magnitude under its name; other variables do not."""
    from vstarget.live import labels, pipeline

    async def variables(*_):
        return [{"name": "R Leo", "ra": 154.0, "dec": 11.4, "type": "M", "mag": 6.0},
                {"name": "S Leo", "ra": 154.01, "dec": 11.41, "type": "M", "mag": 9.0}], ""

    async def comparisons(*_):
        return []

    async def measure(self, frame, meta, max_adu=None, target=""):
        return pipeline.Reading(meta["object"], band="V", magnitude=7.256)

    monkeypatch.setattr(labels, "_variables", variables)
    monkeypatch.setattr(labels, "_comparisons", comparisons)
    monkeypatch.setattr(pipeline.LivePhotometry, "measure", measure)
    frame = np.zeros((SIZE, SIZE), np.uint16)
    found, note = asyncio.run(labels.photometry_labels(_solved(), SIZE, SIZE, frame=frame,
                                                       metadata={"object": "r  leo"}))
    assert sorted(a.name for a in found) == ["R Leo (M)\n7.26 V", "S Leo (M)"] and "quick-look" in note


@pytest.mark.requirement("TC-VST-AN-160")
@pytest.mark.priority("P2")
def test_tc_vst_an_160_the_target_is_measured_with_the_solution_already_found(monkeypatch):
    """VST-AN-160: the real measurement, using the labels' own plate solution (no second solve)."""
    from vstarget.live import labels, pipeline

    world = _World()

    async def variables(*_):
        ra, dec = _radec(*STARS[0][:2])
        return [{"name": "R Leo", "ra": ra, "dec": dec, "type": "M", "mag": 10.0}], ""

    async def comparisons(*_):
        return []

    monkeypatch.setattr(labels, "_variables", variables)
    monkeypatch.setattr(labels, "_comparisons", comparisons)
    monkeypatch.setattr(pipeline, "LivePhotometry", lambda **kwargs: LivePhotometry(
        lookup=world.lookup, fetch=world.fetch, calibrate=lambda frame, meta: (np.asarray(frame, float), []), **kwargs))
    found, note = asyncio.run(labels.photometry_labels(_solved(), SIZE, SIZE, frame=_frame(target=10.7),
                                                       metadata=dict(META), max_adu=65535))
    name, estimate = found[0].name.split("\n")
    magnitude, band = estimate.split()
    assert (name, band) == ("R Leo (M)", "V") and float(magnitude) == pytest.approx(10.7, abs=0.03), note
    assert world.solves == 0
