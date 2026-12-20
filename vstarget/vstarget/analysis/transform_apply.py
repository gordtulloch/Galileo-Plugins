# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Apply transformation coefficients to multi-filter measurements (``VST-AN-070``).

The standalone VSTarget's two-star differential method (Henden, "Astronomical Photometry"):
for filters p and q, the target's instrumental colour against each comparison star measured in
both gives a standard colour, and each band's magnitude coefficient then gives its transformed
magnitude. Pairs are tried in AAVSO's order: B-V, V-R, V-I, R-I, U-B.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence

from vstarget.analysis.transform_generator import TRANSFORM_DEFS

_PRIORITY = ("Tbv", "Tvr", "Tvi", "Tri", "Tub")
_PAIRS = {
    name: tuple(x.split("-")) for name, x, _y, _r in TRANSFORM_DEFS if name in _PRIORITY
}


def _magnitude_coefficient(pair: str, band: str) -> str:
    """The coefficient that calibrates *band* from *pair*'s colour, e.g. ``Tv_bv``."""
    return f"T{band.lower()}_{''.join(_PAIRS[pair]).lower()}"


def usable_pairs(coefficients: dict) -> list[tuple[str, str]]:
    """The filter pairs *coefficients* can transform, best first."""
    return [
        _PAIRS[name]
        for name in _PRIORITY
        if name in coefficients
        and any(_magnitude_coefficient(name, band) in coefficients for band in _PAIRS[name])
    ]


def can_transform(coefficients: dict, bands=None) -> bool:
    """Whether *coefficients* transform anything, or anything among *bands*."""
    have = None if bands is None else {b.upper() for b in bands}
    return any(have is None or set(pair) <= have for pair in usable_pairs(coefficients))


def apply_transformation(results: Sequence, coefficients: dict) -> list:
    """Return *results* (one per filter, same target and night) with transforms applied.

    Each result carries ``comps``: ``{auid: (target minus comparison instrumental magnitude,
    comparison catalog magnitude)}``. A filter that can't be transformed is returned unchanged
    with ``is_transformed`` left ``False``.
    """
    by_band = {r.filter_band.upper(): r for r in results}
    magnitudes: dict[str, float] = {}
    for name in _PRIORITY:
        p_band, q_band = _PAIRS[name]
        p, q = by_band.get(p_band), by_band.get(q_band)
        if name not in coefficients or p is None or q is None:
            continue
        common = sorted(set(p.comps) & set(q.comps))
        if not common:
            continue
        colour = sum(
            (p.comps[a][1] - q.comps[a][1]) + coefficients[name] * (p.comps[a][0] - q.comps[a][0])
            for a in common
        ) / len(common)
        for band, result in ((p_band, p), (q_band, q)):
            coefficient = coefficients.get(_magnitude_coefficient(name, band))
            if coefficient is None or band in magnitudes:
                continue
            magnitudes[band] = sum(
                result.comps[a][1] + result.comps[a][0]
                + coefficient * (colour - (p.comps[a][1] - q.comps[a][1]))
                for a in common
            ) / len(common)
    return [
        dataclasses.replace(r, magnitude=magnitudes[r.filter_band.upper()], is_transformed=True)
        if r.filter_band.upper() in magnitudes else r
        for r in results
    ]
