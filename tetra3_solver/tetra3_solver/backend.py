# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The tetra3 plate-solver backend (T3S-010 … T3S-030).

tetra3 (github.com/esa/tetra3) is a Python library, not a program: it is imported in-process and loads a
star-pattern database once, which is then reused by every later solve. It is a "lost in space" solver,
so the position hint is not used; the field-of-view hint is what narrows the search.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import math
import sys
from pathlib import Path

from galileo.platesolve import SolveResult, SolverBackend, SolverParams, _image_hdu

from tetra3_solver.settings import Tetra3Settings

logger = logging.getLogger(__name__)

KEY = "tetra3"          # the name saved in Options > Solve; unchanged from when tetra3 was built in
LABEL = "tetra3 (ESA, local)"

_TIMEOUT_S = 120.0

_instances: dict[str, object] = {}


def patch_numpy_for_tetra3() -> None:
    """tetra3 still calls ``np.math.factorial``, which NumPy 2 removed; put it back."""
    import numpy as np
    if not hasattr(np, "math"):
        np.math = math


def tetra3_installed() -> bool:
    """True when the ``tetra3`` package can be imported (it is optional and not on PyPI)."""
    if "tetra3" in sys.modules:
        return True
    try:
        return importlib.util.find_spec("tetra3") is not None
    except (ImportError, ValueError):
        return False


def cd_from_matches(solution: dict, width: int, height: int) -> tuple[float, float, float, float] | None:
    """The CD matrix (degrees per FITS pixel, about the image centre) that puts tetra3's matched
    catalogue stars on their centroids. tetra3 reports only a roll angle, which says nothing about
    whether the image is mirrored; the stars do. ``None`` with fewer than three matches."""
    import numpy as np

    stars, centroids = solution.get("matched_stars"), solution.get("matched_centroids")
    if stars is None or centroids is None or len(stars) < 3:
        return None
    ra, dec = np.radians(np.asarray(stars, dtype=float)[:, :2]).T
    ra0, dec0 = math.radians(solution["RA"]), math.radians(solution["Dec"])
    # Gnomonic (TAN) projection of the stars about the image centre.
    cosc = np.sin(dec0) * np.sin(dec) + np.cos(dec0) * np.cos(dec) * np.cos(ra - ra0)
    xi = np.degrees(np.cos(dec) * np.sin(ra - ra0) / cosc)
    eta = np.degrees((np.cos(dec0) * np.sin(dec) - np.sin(dec0) * np.cos(dec) * np.cos(ra - ra0)) / cosc)
    # Centroids are (y, x) from the image's corner, so the centre is half the size.
    y, x = np.asarray(centroids, dtype=float).T
    design = np.column_stack([x - width / 2.0, y - height / 2.0, np.ones(len(x))])
    fit, _residuals, rank, _singular = np.linalg.lstsq(design, np.column_stack([xi, eta]), rcond=None)
    if rank < 3:
        return None
    return float(fit[0, 0]), float(fit[1, 0]), float(fit[0, 1]), float(fit[1, 1])


class Tetra3Backend(SolverBackend):
    """Solves a frame in-process with tetra3."""

    key = KEY
    label = LABEL
    offline = True

    def __init__(self, settings: Tetra3Settings) -> None:
        self._settings = settings

    def is_available(self) -> bool:
        return tetra3_installed()

    def missing_message(self) -> str:
        return ("Solving with tetra3 needs the tetra3 Python package, installed from "
                "github.com/esa/tetra3 (pip install git+https://github.com/esa/tetra3.git).")

    async def solve(self, fits_path: Path, hint: tuple[float, float] | None, params: SolverParams) -> SolveResult:
        """The library cannot be interrupted, so a stopped solve is abandoned rather than killed."""
        if not tetra3_installed():
            return SolveResult(success=False, failure_reason="The tetra3 package is not installed")
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._solve, fits_path, params), timeout=_TIMEOUT_S + 30)
        except TimeoutError:
            return SolveResult(success=False, failure_reason="Solver timed out")
        except Exception as exc:  # noqa: BLE001 -- reported to the user as the failure reason
            logger.info("tetra3 failed: %s", exc, exc_info=True)
            return SolveResult(success=False, failure_reason=f"tetra3: {exc}")

    def _solve(self, fits_path: Path, params: SolverParams) -> SolveResult:
        import numpy as np
        import tetra3
        from astropy.io import fits

        patch_numpy_for_tetra3()
        with fits.open(fits_path, memmap=False) as hdul:
            hdu = _image_hdu(hdul)
            if hdu is None:
                return SolveResult(success=False, failure_reason="The file holds no image")
            image = np.asarray(hdu.data, dtype=np.float32)
        if image.ndim > 2:
            image = image.mean(axis=int(np.argmin(image.shape)))
        height, width = image.shape
        # The field-of-view hint is the image's height (ASTAP's convention); tetra3 wants its width.
        fov = params.fov_hint_deg * width / height

        database = self._settings.choose_database(fov)
        solver = _instances.get(database)
        if solver is None:
            solver = tetra3.Tetra3(load_database=database or "default_database")
            _instances[database] = solver
        centroids = tetra3.get_centroids_from_image(image)
        if len(centroids) < 4:
            return SolveResult(success=False, failure_reason="Not enough stars detected")
        solution = solver.solve_from_centroids(
            centroids, size=(height, width),
            fov_estimate=fov if fov > 0 else None, fov_max_error=fov * 0.3 if fov > 0 else None,
            solve_timeout=_TIMEOUT_S * 1000.0, return_matches=True)
        if not solution or solution.get("RA") is None:
            return SolveResult(success=False, failure_reason="No solution found")
        return SolveResult(
            success=True, ra_deg=float(solution["RA"]), dec_deg=float(solution["Dec"]),
            rotation_deg=float(solution["Roll"]) if solution.get("Roll") is not None else None,
            scale_arcsec_px=float(solution["FOV"]) * 3600.0 / width,
            cd=cd_from_matches(solution, width, height))
