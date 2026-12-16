# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""astrometry_solver tests: TC-AST-010 … TC-AST-030 (docs/plugins/astrometry_solver/SRS.md).

No network and no solve-field: the program is replaced by a fake process and the web API by a fake."""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from astropy.io import fits

from galileo.platesolve import SolverParams
from astrometry_solver import backend
from astrometry_solver.settings import AstrometrySettings


class _Store:
    def __init__(self, **values):
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value
        return True


def _wcs_bytes(ra, dec, scale_deg) -> bytes:
    header = fits.Header()
    header["CRVAL1"], header["CRVAL2"] = ra, dec
    header["CD1_1"], header["CD1_2"], header["CD2_1"], header["CD2_2"] = -scale_deg, 0.0, 0.0, scale_deg
    buffer = io.BytesIO()
    fits.PrimaryHDU(header=header).writeto(buffer)
    return buffer.getvalue()


def _fake_solve_field(monkeypatch, write_wcs=True, returncode=0, stderr=b""):
    commands: list[list[str]] = []

    class _Proc:
        def __init__(self):
            self.returncode = returncode

        async def communicate(self):
            return b"", stderr

    async def fake_start(cmd):
        commands.append(list(cmd))
        if write_wcs:
            out = Path(cmd[cmd.index("--dir") + 1]) / (cmd[cmd.index("--out") + 1] + ".wcs")
            out.write_bytes(_wcs_bytes(150.0, 30.0, 2.0 / 3600.0))
        return _Proc()

    monkeypatch.setattr(backend, "_start_process", fake_start)
    return commands


@pytest.mark.requirement("TC-AST-010")
@pytest.mark.priority("P2")
async def test_tc_ast_010_local_reads_the_wcs_it_writes(tmp_path, monkeypatch):
    """AST-010: solve-field is run with the FOV, downsample and position hints, and the solution is
    read from the WCS file it writes."""
    local = backend.LocalBackend(AstrometrySettings(_Store(solve_field=sys.executable)))
    commands = _fake_solve_field(monkeypatch)
    params = SolverParams(fov_hint_deg=2.0, search_radius_deg=10.0, downsample=3)
    result = await local.solve(tmp_path / "frame.fits", (150.5, 30.5), params)
    assert result.success is True
    assert result.ra_deg == pytest.approx(150.0) and result.dec_deg == pytest.approx(30.0)
    assert result.scale_arcsec_px == pytest.approx(2.0, abs=1e-6)
    cmd = commands[0]
    assert cmd[cmd.index("--downsample") + 1] == "3"
    assert cmd[cmd.index("--radius") + 1] == "10"
    assert cmd[cmd.index("--ra") + 1] == "150.500000"
    assert float(cmd[cmd.index("--scale-low") + 1]) < 2.0 < float(cmd[cmd.index("--scale-high") + 1])


@pytest.mark.requirement("TC-AST-010")
@pytest.mark.priority("P2")
async def test_tc_ast_010_local_failure_and_missing_program(tmp_path, monkeypatch):
    """AST-010: no solution, or a missing program, reports a failure reason instead of raising."""
    local = backend.LocalBackend(AstrometrySettings(_Store(solve_field=sys.executable)))
    _fake_solve_field(monkeypatch, write_wcs=False)
    result = await local.solve(tmp_path / "frame.fits", None, SolverParams())
    assert result.success is False and result.failure_reason == "No solution found"
    missing = backend.LocalBackend(AstrometrySettings(_Store(solve_field=str(tmp_path / "nope"))))
    assert (await missing.solve(tmp_path / "frame.fits", None, SolverParams())).failure_reason == "solve-field not found"


@pytest.mark.requirement("TC-AST-020")
@pytest.mark.priority("P2")
def test_tc_ast_020_keys_labels_and_offline_flags():
    """AST-020: the solvers keep the keys Options > Solve saved before they were plugins; only the
    local one works offline."""
    settings = AstrometrySettings(_Store())
    local, web = backend.LocalBackend(settings), backend.NovaBackend(settings)
    assert (local.key, web.key) == ("astrometry_local", "astrometry_web")
    assert local.offline is True and web.offline is False
    assert not web.is_available() and "API key" in web.missing_message()
    assert backend.NovaBackend(AstrometrySettings(_Store(api_key="K"))).is_available()


@pytest.mark.requirement("TC-AST-010")
@pytest.mark.priority("P2")
async def test_tc_ast_010_nova_uploads_polls_and_reads_the_calibration(tmp_path, monkeypatch):
    """AST-010: the web backend logs in with the API key, uploads the frame with the hints, polls the
    submission and job, and returns the job's calibration."""
    monkeypatch.setattr(backend, "_NOVA_POLL_S", 0.0)
    nova = backend.NovaBackend(AstrometrySettings(_Store(api_key="KEY")))
    calls: list = []
    statuses = iter(["solving", "success"])

    def fake(path, fields=None, file=None):
        calls.append((path, fields, file))
        if path == "login":
            return {"status": "success", "session": "S"}
        if path == "upload":
            return {"status": "success", "subid": 7}
        if path == "submissions/7":
            return {"jobs": [None] if len(calls) < 4 else [9]}
        if path == "jobs/9":
            return {"status": next(statuses)}
        if path == "jobs/9/calibration":
            return {"ra": 10.5, "dec": -20.25, "pixscale": 1.5, "orientation": 12.0}
        raise AssertionError(path)

    nova._request = fake
    nova._job_wcs = lambda job_id: None     # no WCS to download: the calibration is used
    frame = tmp_path / "frame.fits"
    frame.write_bytes(b"x")
    result = await nova.solve(frame, (10.0, -20.0), SolverParams(fov_hint_deg=2.0, downsample=2))
    assert (result.success, result.ra_deg, result.dec_deg, result.scale_arcsec_px, result.rotation_deg) == \
        (True, 10.5, -20.25, 1.5, 12.0)
    assert calls[0][1] == {"apikey": "KEY"}
    upload = next(c for c in calls if c[0] == "upload")
    assert upload[1]["session"] == "S" and upload[1]["center_ra"] == 10.0 and upload[1]["downsample_factor"] == 2
    assert upload[2] == frame


@pytest.mark.requirement("TC-AST-010")
@pytest.mark.priority("P2")
async def test_tc_ast_010_nova_reports_missing_key_job_failure_and_network_error(tmp_path, monkeypatch):
    """AST-010: no API key, a failed job and a network error are each reported as a failed solve."""
    monkeypatch.setattr(backend, "_NOVA_POLL_S", 0.0)
    frame = tmp_path / "frame.fits"
    frame.write_bytes(b"x")
    keyless = backend.NovaBackend(AstrometrySettings(_Store()))
    assert "API key" in (await keyless.solve(frame, None, SolverParams())).failure_reason

    nova = backend.NovaBackend(AstrometrySettings(_Store(api_key="KEY")))
    nova._request = lambda path, fields=None, file=None: {
        "login": {"session": "S"}, "upload": {"status": "success", "subid": 1},
        "submissions/1": {"jobs": [2]}, "jobs/2": {"status": "failure"}}[path]
    assert (await nova.solve(frame, None, SolverParams())).failure_reason == "No solution found"

    def boom(path, fields=None, file=None):
        raise OSError("offline")
    nova._request = boom
    result = await nova.solve(frame, None, SolverParams())
    assert not result.success and "offline" in result.failure_reason


@pytest.mark.requirement("TC-AST-030")
@pytest.mark.priority("P2")
def test_tc_ast_030_settings_round_trip():
    """AST-030: the solve-field path and API key are stored (trimmed) in the plugin's settings."""
    store = _Store()
    settings = AstrometrySettings(store)
    settings.solve_field, settings.api_key = " /usr/bin/solve-field ", " K "
    assert store.values == {"solve_field": "/usr/bin/solve-field", "api_key": "K"}
    assert AstrometrySettings(_Store()).solve_field == ""
