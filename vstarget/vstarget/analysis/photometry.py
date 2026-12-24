# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Aperture photometry engine (adapted from VSTarget analysis/photometry.py)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class PhotometryResult:
    """Result from one aperture photometry run."""
    target: str
    jd: float
    magnitude: float
    uncertainty: float
    filter_band: str
    comp_star: str = ""
    check_star: str = ""
    is_transformed: bool = False
    # Reported to AAVSO alongside the measurement (VST-AN-050): the VSP chart
    # the comparison magnitudes came from, the check star's catalog magnitude,
    # and the airmass. Absent values are written as 'na' rather than guessed.
    chart_id: str = ""
    check_mag: float | None = None
    airmass: float | None = None
    notes: str = ""
    # ``{auid: (target minus comparison instrumental magnitude, catalog magnitude)}``, which
    # the colour transformation needs (VST-AN-070).
    comps: dict = field(default_factory=dict)
    reason: str = ""                  # why there is no magnitude


@dataclass
class StandardFieldObservation:
    """One standard-field observation for transformation coefficient calculation."""
    star: str
    b_mag: float
    v_mag: float
    r_mag: float
    b_inst: float
    v_inst: float
    r_inst: float


class AperturePhotometryEngine:
    """Performs aperture photometry against AAVSO VSP comparison stars (VST-AN-040)."""

    def __init__(
        self,
        aperture_radius: float = 8.0,
        annulus_inner: float = 12.0,
        annulus_outer: float = 20.0,
        gain: float = 1.0,
    ) -> None:
        self.aperture_radius = aperture_radius
        self.annulus_inner = annulus_inner
        self.annulus_outer = annulus_outer
        self.gain = gain          # electrons per ADU, for the photon noise

    def measure_star(self, image_data, x: float, y: float) -> tuple[float, float]:
        """Return (flux, flux_error) for a star at pixel (*x*, *y*)."""
        try:
            import numpy as np
            from photutils.aperture import (
                CircularAnnulus,
                CircularAperture,
                aperture_photometry,
            )

            aperture = CircularAperture((x, y), r=self.aperture_radius)
            annulus = CircularAnnulus((x, y), r_in=self.annulus_inner, r_out=self.annulus_outer)
            ring = annulus.to_mask(method="center").get_values(np.asarray(image_data, dtype=np.float64))
            ring = ring[np.isfinite(ring)]
            # The median, and a spread taken about it: a neighbouring star in the ring changes neither much.
            sky_per_px = float(np.median(ring))
            sky_noise = 1.4826 * float(np.median(np.abs(ring - sky_per_px)))
            sky_total = sky_per_px * aperture.area
            phot = aperture_photometry(image_data, aperture)
            flux = float(phot["aperture_sum"][0]) - sky_total
            area = float(aperture.area)
            flux_error = float(np.sqrt(max(flux, 0.0) / max(self.gain, 1e-6)
                                       + area * sky_noise ** 2 * (1.0 + area / max(len(ring), 1))))
            flux_error = max(flux_error, 1e-6)
            return flux, flux_error
        except Exception as exc:
            logger.warning("Aperture photometry at x=%.1f y=%.1f failed: %s", x, y, exc)
            return 0.0, 1.0

    def differential_magnitude(
        self,
        target_flux: float,
        comp_fluxes: list[float],
        comp_mags: list[float],
        target_flux_error: float = 0.0,
    ) -> tuple[float, float]:
        """Ensemble linear-regression differential photometry (VST-AN-040): ``(magnitude, uncertainty)``, or
        ``(99, 99)`` with fewer than two comparison stars or no target flux. The uncertainty combines the scatter of
        the comparison stars about the fit with the noise on the target (VST-AN-140)."""
        try:
            import numpy as np
            if len(comp_fluxes) < 2 or target_flux <= 0:
                return 99.0, 99.0
            comp_inst_mags = [-2.5 * np.log10(f + 1e-9) for f in comp_fluxes]
            target_inst = -2.5 * np.log10(target_flux + 1e-9)
            coeffs = np.polyfit(comp_inst_mags, comp_mags, 1)
            mag = float(np.polyval(coeffs, target_inst))
            scatter = float(np.std(np.array(comp_mags) - np.polyval(coeffs, comp_inst_mags)))
            noise = 1.0857 * target_flux_error / target_flux * abs(float(coeffs[0]))
            uncertainty = float(np.hypot(scatter, noise))
            return mag, max(uncertainty, 0.001)
        except Exception:
            return 99.0, 99.0
