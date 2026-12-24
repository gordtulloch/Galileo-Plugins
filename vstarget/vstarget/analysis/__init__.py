# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Full variable-star analysis service (VST-AN-020 … VST-AN-100)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path

# Re-exported so callers can do ``from vstarget.analysis import Foo``
from vstarget.analysis.exposure import ExposureTimeCalculator  # noqa: F401
from vstarget.analysis.finder_chart import FinderChartRenderer  # noqa: F401
from vstarget.analysis.photometry import (  # noqa: F401
    AperturePhotometryEngine,
    PhotometryResult,
    StandardFieldObservation,
)
from vstarget.planning.models import TransformationCoefficients  # noqa: F401

logger = logging.getLogger(__name__)


class VariableStarAnalysis:
    """Coordinates plate-solve, stack, photometry, transform, and report generation."""

    def __init__(
        self,
        aperture_radius: float | None = None,
        annulus_inner: float | None = None,
        annulus_outer: float | None = None,
    ) -> None:
        # The analysis panel's aperture field lands here. A sky annulus that
        # stayed at the 12-20 px default would sit inside an aperture the user
        # widened past 12 px, measuring the star as its own background, so an
        # unspecified annulus scales with the aperture in the same 1.5x/2.5x
        # proportion the engine's own defaults use.
        engine: dict[str, float] = {}
        if aperture_radius is not None:
            radius = float(aperture_radius)
            engine.update(
                aperture_radius=radius,
                annulus_inner=radius * 1.5,
                annulus_outer=radius * 2.5,
            )
        if annulus_inner is not None:
            engine["annulus_inner"] = float(annulus_inner)
        if annulus_outer is not None:
            engine["annulus_outer"] = float(annulus_outer)
        self._photometry = AperturePhotometryEngine(**engine)
        self._solver = None
        self._comparison_stars: list[dict] = []
        self._comparison_chart_id: str = "na"
        self._comparison_problem: str = ""
        self._transformation_coefficients = None

    # --- Comparison stars (VST-EXT-010) ----------------------------------

    async def load_comparison_stars(self, target, filter_band: str = "V",
                                    field_of_view: float = 18.5) -> list[dict]:
        """Fetch *target*'s AAVSO VSP sequence and use it for ensemble photometry.

        Without this the engine has no comparison stars and
        :meth:`run_photometry` can only return the target's instrumental
        magnitude. The chart ID is kept alongside them because an AAVSO report
        has to cite the chart its comparison magnitudes came from; the report
        writer still emits a literal ``na`` there, so nothing reads it yet.
        """
        from vstarget.planning.vsp_client import AavsoVspClient

        chart = await AavsoVspClient().fetch_comparison_stars(
            target, filter_band=filter_band, field_of_view=field_of_view
        )
        self._comparison_stars = chart.stars
        self._comparison_chart_id = chart.chart_id
        return chart.stars

    # --- Plate solving (VST-AN-020) --------------------------------------

    async def solve_image(self, fits_path: Path | str):
        from vstarget.analysis.platesolve import solve_fits
        if self._solver is not None:
            return await self._solver.solve(fits_path)
        return await solve_fits(fits_path)

    # --- Stacking (VST-AN-030) -------------------------------------------

    async def stack(self, frames: list[Path], output_path: Path | str) -> Path:
        from vstarget.analysis.stack import stack_frames
        return await stack_frames(frames, output_path)

    # --- Photometry (VST-AN-040) -----------------------------------------

    async def run_photometry(
        self,
        image_path: Path | str,
        target: dict,
        filter_band: str = "V",
    ):
        from astropy.io import fits
        from astropy.wcs import WCS

        name = target.get("name", "")

        def failed(reason: str):
            logger.warning("Analysis of %s (%s, %s) failed: %s", name, filter_band, image_path, reason)
            return PhotometryResult(target=name, jd=0, magnitude=99, uncertainty=99, filter_band=filter_band,
                                    reason=reason)

        logger.info("Analysis of %s (%s): image %s", name, filter_band, image_path)
        try:
            import numpy as np
            with fits.open(str(image_path)) as hdul:
                data = hdul[0].data.astype(np.float64)
                hdr = hdul[0].header
                wcs = WCS(hdr)
            logger.info("Image %s: shape %s, filter %r, exposure %r, DATE-OBS %r, EGAIN %r, sky median %.1f, max %.1f",
                        Path(image_path).name, data.shape, hdr.get("FILTER"), hdr.get("EXPTIME", hdr.get("EXPOSURE")),
                        hdr.get("DATE-OBS"), hdr.get("EGAIN"), float(np.median(data)), float(np.max(data)))
            if not wcs.has_celestial:
                return failed("the image is not plate solved; use Plate Solve first")
            if data.ndim != 2:
                return failed(f"the image is not a single plane (shape {data.shape})")

            # Convert target RA/Dec to pixel
            target_ra = target.get("ra", target.get("ra_deg"))
            target_dec = target.get("dec", target.get("dec_deg"))
            if target_ra is None or target_dec is None:
                return failed(f"the position of {name!r} is not known: neither the variable star index nor SIMBAD "
                              "gave one (see the log for why)")
            height, width = data.shape
            try:
                px, py = (float(v) for v in wcs.all_world2pix(target_ra, target_dec, 0))
            except Exception as exc:
                return failed(f"the target's position cannot be placed with the image's plate solution: {exc}")
            logger.info("Target %s: RA %.5f Dec %.5f is at pixel x=%.1f y=%.1f of %d x %d", name, target_ra,
                        target_dec, px, py, width, height)
            margin = self._photometry.aperture_radius
            if not (np.isfinite(px) and np.isfinite(py) and margin <= px < width - margin
                    and margin <= py < height - margin):
                centre_ra, centre_dec = (float(v) for v in wcs.all_pix2world(width / 2, height / 2, 0))
                return failed(f"the target is not in the image (pixel {px:.0f}, {py:.0f} of {width} x {height}; the "
                              f"image is centred on RA {centre_ra:.4f} Dec {centre_dec:.4f}, the target is at RA "
                              f"{target_ra:.4f} Dec {target_dec:.4f})")

            self._photometry.gain = float(hdr.get("EGAIN") or 1.0)
            target_flux, target_err = self._photometry.measure_star(data, px, py)
            logger.info("Target flux %.0f +/- %.0f ADU (aperture radius %.1f px)", target_flux, target_err,
                        self._photometry.aperture_radius)
            if target_flux <= 0:
                return failed(f"no light measured at the target's position ({px:.0f}, {py:.0f}): too faint, or the "
                              "plate solution is wrong")

            comp_fluxes, comp_mags, comps = [], [], {}
            for comp in self._comparison_stars:
                label = comp.get("label") or comp.get("auid") or "?"
                magnitude = comp.get(f"mag_{filter_band.lower()}")
                if magnitude is None:
                    logger.info("  comparison %s left out: no %s magnitude", label, filter_band)
                    continue
                try:
                    cx, cy = (float(v) for v in wcs.all_world2pix(comp["ra"], comp["dec"], 0))
                except Exception as exc:
                    logger.info("  comparison %s left out: cannot be placed on the image (%s)", label, exc)
                    continue
                if not (np.isfinite(cx) and np.isfinite(cy) and 0 <= cx < width and 0 <= cy < height):
                    logger.info("  comparison %s left out: outside the image", label)
                    continue
                f, _ = self._photometry.measure_star(data, cx, cy)
                if f <= 0:  # lost in the sky
                    logger.info("  comparison %s left out: no light at x=%.1f y=%.1f", label, cx, cy)
                    continue
                logger.info("  comparison %s: magnitude %.3f, flux %.0f at x=%.1f y=%.1f", label, float(magnitude),
                            f, cx, cy)
                comp_fluxes.append(f)
                comp_mags.append(float(magnitude))
                if comp.get("auid"):
                    comps[comp["auid"]] = (float(-2.5 * np.log10(target_flux / f)), comp_mags[-1])

            if len(comp_fluxes) < 2:
                if self._comparison_stars:
                    return failed(f"only {len(comp_fluxes)} of {len(self._comparison_stars)} comparison stars could "
                                  "be measured on the image; at least 2 are needed")
                return failed(self._comparison_problem or f"AAVSO has no {filter_band} comparison stars for {name!r}")

            mag, uncertainty = self._photometry.differential_magnitude(
                target_flux, comp_fluxes, comp_mags, target_err
            )
            if mag >= 99:
                return failed("the comparison stars gave no solution")

            import datetime

            from astropy.time import Time
            jd = float(Time(hdr.get("DATE-AVG") or hdr.get("DATE-OBS", "2026-01-01"), format="isot").jd)
            logger.info("Result for %s: %.3f +/- %.3f %s from %d comparison stars, JD %.5f", name, mag, uncertainty,
                        filter_band, len(comp_fluxes), jd)

            return PhotometryResult(
                target=name,
                jd=jd,
                magnitude=mag,
                uncertainty=uncertainty,
                filter_band=filter_band,
                # The magnitude comes from the whole ensemble, not one star, so
                # the report names ENSEMBLE rather than the first comp star.
                comp_star="ENSEMBLE" if self._comparison_stars else "",
                chart_id=self._comparison_chart_id,
                comps=comps,
            )
        except Exception as exc:
            logger.exception("Photometry failed: %s", exc)
            return failed(f"an unexpected error: {exc}")

    # --- AAVSO report (VST-AN-050) ---------------------------------------

    def export_aavso_report(self, measurements: list, output_path: Path | str,
                            observer_code: str = "") -> None:
        from vstarget.analysis.report import save_aavso_report
        save_aavso_report(measurements, output_path, observer_code)

    # --- Transformation coefficients (VST-AN-060, VST-AN-070) ----------

    async def compute_transformation_coefficients(self, observations: list):
        """Fit every transform from stars carrying catalog and instrumental magnitudes."""
        from vstarget.analysis.transform_generator import compute_transforms
        return compute_transforms(observations)

    def apply_transformation(self, results):
        """Apply the stored coefficients to *results* — the same-night, same-target measurements
        across filters (one ``PhotometryResult`` per filter), not one filter in isolation."""
        from vstarget.analysis.transform_apply import apply_transformation
        return apply_transformation(results, self._transformation_coefficients or {})
