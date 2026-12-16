# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The astrometry.net plate-solver backends (AST-010 … AST-030): a local ``solve-field`` and the
nova.astrometry.net web service."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import shutil
import tempfile
import time
import urllib.parse
from pathlib import Path

from galileo.net import http_request, urlopen_http
from galileo.platesolve import SolveResult, SolverBackend, SolverParams
from galileo.platesolve_solvers import _start_process

from astrometry_solver.settings import AstrometrySettings

logger = logging.getLogger(__name__)

# The keys are what Options > Solve saved when these solvers were built into Galileo; they are kept
# so an existing choice still works once this plugin is installed.
LOCAL_KEY = "astrometry_local"
WEB_KEY = "astrometry_web"

NOVA_URL = "https://nova.astrometry.net"
_NOVA_TIMEOUT_S = 300.0
_NOVA_POLL_S = 3.0
_LOCAL_TIMEOUT_S = 180.0


def result_from_wcs(path: Path) -> SolveResult:
    """Build a ``SolveResult`` from a WCS FITS file written by astrometry.net (referenced to the image centre)."""
    try:
        from astropy.io import fits
        header = fits.getheader(path)
        ra, dec = float(header["CRVAL1"]), float(header["CRVAL2"])
        if "CD1_1" in header:
            cd11, cd12, cd21, cd22 = (float(header[k]) for k in ("CD1_1", "CD1_2", "CD2_1", "CD2_2"))
        else:
            cd11, cd12, cd21, cd22 = float(header["CDELT1"]), 0.0, 0.0, float(header["CDELT2"])
        return SolveResult(success=True, ra_deg=ra, dec_deg=dec,
                           rotation_deg=math.degrees(math.atan2(cd12, cd22)),
                           scale_arcsec_px=math.hypot(cd11, cd21) * 3600.0,
                           cd=(cd11, cd12, cd21, cd22) if "CD1_1" in header else None)
    except Exception as exc:  # noqa: BLE001 -- reported to the user as the failure reason
        return SolveResult(success=False, failure_reason=f"Could not read astrometry.net's solution: {exc}")


class LocalBackend(SolverBackend):
    """Runs a local astrometry.net ``solve-field``. It writes a WCS file on success; its many other
    outputs go to a scratch folder that is removed afterwards."""

    key = LOCAL_KEY
    label = "astrometry.net (local solve-field)"
    offline = True

    def __init__(self, settings: AstrometrySettings) -> None:
        self._settings = settings

    def executable(self) -> str:
        return self._settings.solve_field or shutil.which("solve-field") or ""

    def is_available(self) -> bool:
        return bool(self.executable())

    def missing_message(self) -> str:
        return ("Solving needs astrometry.net's solve-field and its index files. Install them, "
                "or set the path under Options > Astrometry.net.")

    async def solve(self, fits_path: Path, hint: tuple[float, float] | None, params: SolverParams) -> SolveResult:
        exe = self.executable()
        if not exe or not await asyncio.to_thread(Path(exe).exists):
            return SolveResult(success=False, failure_reason="solve-field not found")
        with tempfile.TemporaryDirectory(prefix="galileo_astrometry_") as outdir:
            cmd = [exe, "--overwrite", "--no-plots", "--new-fits", "none",
                   "--crpix-center", "--cpulimit", "120", "--dir", outdir, "--out", "solved"]
            fov = params.fov_hint_deg
            if fov > 0:
                cmd += ["--scale-units", "degwidth", "--scale-low", f"{fov * 0.8:g}", "--scale-high", f"{fov * 1.25:g}"]
            if params.downsample > 1:
                cmd += ["--downsample", str(params.downsample)]
            if hint is not None:
                cmd += ["--ra", f"{hint[0]:.6f}", "--dec", f"{hint[1]:.6f}", "--radius", f"{params.search_radius_deg:g}"]
            cmd.append(str(fits_path))
            try:
                proc = await _start_process(cmd)
            except Exception as exc:  # noqa: BLE001 -- reported to the user as the failure reason
                return SolveResult(success=False, failure_reason=str(exc))
            try:
                _, stderr = await asyncio.wait_for(proc.communicate(), timeout=_LOCAL_TIMEOUT_S)
            except TimeoutError:
                proc.kill()
                await proc.wait()
                return SolveResult(success=False, failure_reason="Solver timed out")
            except asyncio.CancelledError:
                proc.kill()
                raise
            except Exception as exc:  # noqa: BLE001 -- reported to the user as the failure reason
                return SolveResult(success=False, failure_reason=str(exc))
            wcs = Path(outdir) / "solved.wcs"
            if wcs.exists():
                return await asyncio.to_thread(result_from_wcs, wcs)
            reason = (stderr.decode(errors="replace").strip()[-200:]
                      or ("No solution found" if proc.returncode == 0 else f"solve-field exited with code {proc.returncode}"))
            logger.info("solve-field failed (%s): %s", reason, " ".join(cmd))
            return SolveResult(success=False, failure_reason=reason)


class NovaBackend(SolverBackend):
    """Solves through the nova.astrometry.net web API (upload, then poll the job). The frame is uploaded
    to the service, so it needs an internet connection and an API key."""

    key = WEB_KEY
    label = "nova.astrometry.net (web)"
    offline = False
    web_url = NOVA_URL

    def __init__(self, settings: AstrometrySettings) -> None:
        self._settings = settings

    def is_available(self) -> bool:
        return bool(self._settings.api_key)

    def missing_message(self) -> str:
        return "Solving through nova.astrometry.net needs an API key (Options > Astrometry.net)."

    async def solve(self, fits_path: Path, hint: tuple[float, float] | None, params: SolverParams) -> SolveResult:
        if not self._settings.api_key:
            return SolveResult(success=False, failure_reason="No nova.astrometry.net API key is configured")
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._solve, fits_path, hint, params), timeout=_NOVA_TIMEOUT_S + 30)
        except TimeoutError:
            return SolveResult(success=False, failure_reason="nova.astrometry.net timed out")
        except Exception as exc:  # noqa: BLE001 -- reported to the user as the failure reason
            return SolveResult(success=False, failure_reason=f"nova.astrometry.net: {exc}")

    def _solve(self, fits_path: Path, hint: tuple[float, float] | None, params: SolverParams) -> SolveResult:
        session = self._request("login", {"apikey": self._settings.api_key}).get("session")
        if not session:
            return SolveResult(success=False, failure_reason="nova.astrometry.net rejected the API key")
        options: dict = {"session": session, "publicly_visible": "n", "allow_commercial_use": "n",
                         "allow_modifications": "n", "crpix_center": True}
        fov = params.fov_hint_deg
        if fov > 0:
            options.update(scale_units="degwidth", scale_type="ul", scale_lower=fov * 0.8, scale_upper=fov * 1.25)
        if params.downsample > 1:
            options["downsample_factor"] = params.downsample
        if hint is not None:
            options.update(center_ra=hint[0], center_dec=hint[1], radius=params.search_radius_deg)
        upload = self._request("upload", options, file=fits_path)
        if upload.get("status") != "success":
            return SolveResult(success=False, failure_reason=f"Upload failed: {upload.get('errormessage', upload)}")
        sub_id = upload["subid"]
        deadline = time.monotonic() + _NOVA_TIMEOUT_S
        job_id = None
        while time.monotonic() < deadline:
            if job_id is None:
                jobs = [j for j in self._request(f"submissions/{sub_id}").get("jobs", []) if j]
                job_id = jobs[0] if jobs else None
            if job_id is not None:
                status = self._request(f"jobs/{job_id}").get("status")
                if status == "success":
                    solved = self._job_wcs(job_id)
                    if solved is not None:
                        return solved
                    cal = self._request(f"jobs/{job_id}/calibration")
                    return SolveResult(success=True, ra_deg=float(cal["ra"]), dec_deg=float(cal["dec"]),
                                       rotation_deg=float(cal.get("orientation", 0.0)),
                                       scale_arcsec_px=float(cal["pixscale"]))
                if status == "failure":
                    return SolveResult(success=False, failure_reason="No solution found")
            time.sleep(_NOVA_POLL_S)
        return SolveResult(success=False, failure_reason="nova.astrometry.net timed out")

    def _job_wcs(self, job_id) -> SolveResult | None:
        """The solved job's WCS, which carries the orientation and parity the calibration summary
        leaves ambiguous; ``None`` when it cannot be downloaded or read."""
        try:
            with urlopen_http(f"{self.web_url.rstrip('/')}/wcs_file/{job_id}", timeout=60) as response:
                content = response.read()
            with tempfile.TemporaryDirectory(prefix="galileo_nova_") as outdir:
                path = Path(outdir) / "solved.wcs"
                path.write_bytes(content)
                result = result_from_wcs(path)
        except Exception:
            logger.info("Could not fetch the WCS of nova job %s", job_id, exc_info=True)
            return None
        return result if result.success else None

    def _request(self, path: str, fields: dict | None = None, file: Path | None = None) -> dict:
        """One call to the nova.astrometry.net JSON API (blocking; runs on a worker thread)."""
        url = f"{self.web_url.rstrip('/')}/api/{path}"
        if fields is None and file is None:
            with urlopen_http(url, timeout=30) as response:
                return json.loads(response.read())
        body_json = json.dumps(fields or {})
        if file is None:
            data = urllib.parse.urlencode({"request-json": body_json}).encode()
            request = http_request(url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
        else:
            boundary = "galileo" + str(time.time_ns())
            head = (f'--{boundary}\r\nContent-Disposition: form-data; name="request-json"\r\n'
                    f'Content-Type: text/plain\r\n\r\n{body_json}\r\n'
                    f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{file.name}"\r\n'
                    f'Content-Type: application/octet-stream\r\n\r\n').encode()
            data = head + file.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
            request = http_request(
                url, data=data, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urlopen_http(request, timeout=60) as response:
            return json.loads(response.read())
