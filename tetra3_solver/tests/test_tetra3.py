# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""tetra3_solver tests: TC-T3S-010 … TC-T3S-050 (docs/plugins/tetra3_solver/SRS.md).

tetra3 itself and the star catalogues are replaced by stand-ins; nothing is downloaded."""

from __future__ import annotations

import sys
import types

import numpy as np
import pytest
from astropy.io import fits

from galileo.platesolve import SolverParams
from tetra3_solver import backend, database
from tetra3_solver.settings import Tetra3Settings


class _Store:
    def __init__(self, **values):
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value
        return True


@pytest.fixture
def fake_tetra3(monkeypatch):
    """A stand-in ``tetra3`` module: it records what it is asked and answers with a fixed solution."""
    calls: dict = {"loaded": [], "solve": []}

    class _Tetra3:
        def __init__(self, load_database=None):
            calls["loaded"].append(load_database)

        def solve_from_centroids(self, centroids, size, **kwargs):
            calls["solve"].append((size, kwargs))
            if calls.get("fail"):
                return {"RA": None, "Dec": None, "Roll": None, "FOV": None}
            return {"RA": 150.0, "Dec": 30.0, "Roll": 12.5, "FOV": 2.0}

    module = types.ModuleType("tetra3")
    module.Tetra3 = _Tetra3
    module.get_centroids_from_image = lambda image: [(1.0, 2.0)] * calls.get("stars", 10)
    monkeypatch.setitem(sys.modules, "tetra3", module)
    monkeypatch.setattr(backend, "_instances", {})
    return calls


def _frame(path, width=200, height=100):
    fits.PrimaryHDU(np.zeros((height, width), dtype=np.float32)).writeto(path, overwrite=True)


def _backend(**values):
    return backend.Tetra3Backend(Tetra3Settings(_Store(**values)))


@pytest.mark.requirement("TC-T3S-010")
@pytest.mark.priority("P2")
async def test_tc_t3s_010_solves_in_process(tmp_path, fake_tetra3):
    """T3S-010: the frame is centroided and solved with the FOV hint (height -> width) and the
    configured database, reporting centre, roll and scale; the database is loaded once."""
    frame = tmp_path / "frame.fits"
    _frame(frame)
    t3 = _backend(database="mine.npz")
    result = await t3.solve(frame, (10.0, 10.0), SolverParams(fov_hint_deg=2.0))
    assert result.success is True
    assert result.ra_deg == pytest.approx(150.0) and result.dec_deg == pytest.approx(30.0)
    assert result.rotation_deg == pytest.approx(12.5)
    assert result.scale_arcsec_px == pytest.approx(2.0 * 3600.0 / 200)
    size, kwargs = fake_tetra3["solve"][0]
    assert size == (100, 200) and kwargs["fov_estimate"] == 4.0 and kwargs["fov_max_error"] == pytest.approx(1.2)
    await t3.solve(frame, None, SolverParams(fov_hint_deg=2.0))
    assert fake_tetra3["loaded"] == ["mine.npz"]
    await _backend().solve(frame, None, SolverParams())
    assert fake_tetra3["loaded"][-1] == "default_database"


@pytest.mark.requirement("TC-T3S-020")
@pytest.mark.priority("P2")
async def test_tc_t3s_020_failures_are_reported(tmp_path, fake_tetra3, monkeypatch):
    """T3S-020: no match, too few stars, or tetra3 not installed reports a failure reason."""
    frame = tmp_path / "frame.fits"
    _frame(frame)
    t3 = _backend()
    fake_tetra3["fail"] = True
    assert (await t3.solve(frame, None, SolverParams())).failure_reason == "No solution found"
    fake_tetra3["fail"], fake_tetra3["stars"] = False, 2
    assert (await t3.solve(frame, None, SolverParams())).failure_reason == "Not enough stars detected"
    monkeypatch.setattr(backend, "tetra3_installed", lambda: False)
    assert not t3.is_available() and "github.com/esa/tetra3" in t3.missing_message()
    assert "not installed" in (await t3.solve(frame, None, SolverParams())).failure_reason


@pytest.mark.requirement("TC-T3S-020")
@pytest.mark.priority("P2")
def test_tc_t3s_020_key_and_offline():
    """T3S-020: keeps the key Options > Solve saved before it was a plugin, and works offline."""
    t3 = _backend()
    assert t3.key == "tetra3" and t3.offline is True


@pytest.mark.requirement("TC-T3S-030")
@pytest.mark.priority("P2")
def test_tc_t3s_030_database_choice(tmp_path):
    """T3S-030: a database set by hand wins; otherwise the built one whose range holds (or is nearest)
    the frame's field; files that are gone are skipped; none means tetra3's own."""
    narrow, wide = tmp_path / "n.npz", tmp_path / "w.npz"
    narrow.write_bytes(b"x")
    wide.write_bytes(b"x")
    settings = Tetra3Settings(_Store())
    assert settings.choose_database(2.0) == ""
    settings.add_database(str(narrow), 0.5, 1.5)
    settings.add_database(str(wide), 3.0, 6.0)
    settings.add_database(str(tmp_path / "gone.npz"), 1.5, 3.0)
    assert settings.choose_database(1.0) == str(narrow)
    assert settings.choose_database(5.0) == str(wide)
    assert settings.choose_database(2.0) == str(narrow)       # nearest, the missing file is ignored
    settings.add_database(str(wide), 3.0, 6.0)                 # re-adding replaces, not duplicates
    assert len(settings.databases) == 3
    settings.database = "/mine.npz"
    assert settings.choose_database(5.0) == "/mine.npz"


@pytest.mark.requirement("TC-T3S-040")
@pytest.mark.priority("P2")
def test_tc_t3s_040_bad_stored_databases_are_ignored():
    """T3S-040: malformed stored values fall back to defaults instead of raising."""
    assert Tetra3Settings(_Store(databases="junk")).databases == []
    assert Tetra3Settings(_Store(databases=[{"path": "a"}, {"path": "b", "min_fov": 1, "max_fov": 2}])).databases == [
        {"path": "b", "min_fov": 1.0, "max_fov": 2.0}]


@pytest.mark.requirement("TC-T3S-050")
@pytest.mark.priority("P2")
def test_tc_t3s_050_plan_download_and_build(tmp_path, monkeypatch):
    """T3S-050: databases are planned per distinct field range with the right catalogue, catalogue
    downloads are counted once, and a build writes through the partial name and reports what it built."""
    monkeypatch.setattr(database, "tetra3_dir", lambda: tmp_path)
    assert database.catalog_for(5.0) == "hip_main" and database.catalog_for(1.0) == "tyc_main"
    plan = database.DatabasePlan(5.0, 5.0, "hip_main", tmp_path / "x.npz", (1,), ("P",))
    assert database.download_size_mb([plan, plan]) == 51
    (tmp_path / "hip_main.dat").write_bytes(b"x")
    assert database.download_size_mb([plan]) == 0

    class _Tetra3:
        def __init__(self, load_database=None):
            pass

        def generate_database(self, save_as, **kwargs):
            open(save_as, "wb").write(b"db")

    module = types.ModuleType("tetra3")
    module.Tetra3 = _Tetra3
    monkeypatch.setitem(sys.modules, "tetra3", module)
    events: list = []
    database.build_databases([plan], lambda *a: events.append(a), folder=tmp_path)
    assert ("built", 0, str(plan.path)) in events
    assert plan.path.read_bytes() == b"db" and not database.partial_path(plan).exists()


def test_tc_t3s_010_orientation_comes_from_the_matched_stars():
    """T3S-010: the CD matrix is fitted to the matched stars, so a mirrored image is told apart."""
    from astropy.wcs import WCS

    from tetra3_solver.backend import cd_from_matches

    for cd in ((-5e-4, 1e-4, 1e-4, 5e-4), (5e-4, -1e-4, 1e-4, 5e-4)):     # normal and mirrored
        wcs = WCS(naxis=2)
        wcs.wcs.ctype, wcs.wcs.crval, wcs.wcs.crpix = ["RA---TAN", "DEC--TAN"], [150.0, 40.0], [500.5, 400.5]
        wcs.wcs.cd = [[cd[0], cd[1]], [cd[2], cd[3]]]
        xy = [(10.0, 20.0), (900.0, 50.0), (300.0, 700.0), (640.0, 410.0)]       # from the image corner
        sky = wcs.wcs_pix2world([(x + 0.5, y + 0.5) for x, y in xy], 1)
        solution = {"RA": 150.0, "Dec": 40.0, "matched_stars": [(r, d, 8.0) for r, d in sky],
                    "matched_centroids": [(y, x) for x, y in xy]}
        assert cd_from_matches(solution, 1000, 800) == pytest.approx(cd, rel=1e-6)
    assert cd_from_matches({"RA": 0.0, "Dec": 0.0}, 10, 10) is None
