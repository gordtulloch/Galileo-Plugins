# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Simbad coordinate/magnitude lookup client (EXT-110)."""

from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)


_VIZIER_URLS = ("https://vizier.cds.unistra.fr/viz-bin/asu-tsv", "https://vizier.cfa.harvard.edu/viz-bin/asu-tsv")


# SIMBAD's Harvard mirror, for when the CDS server is down. Exact names use its per-object page: its query
# (TAP) service turns most requests away as "too busy".
_SIMBAD_MIRROR = "simbad.cfa.harvard.edu"


def _fetch_mirror_page(name: str) -> str:
    import requests

    response = requests.get(f"https://{_SIMBAD_MIRROR}/simbad/sim-id", timeout=30, params={
        "Ident": name, "output.format": "votable", "output.params": "main_id,ra(d),dec(d),otype,flux(V)"})
    response.raise_for_status()
    return response.text


def _query_mirror_by_name(name: str):
    """The mirror's answer for *name* as a table of ``main_id``, ``ra``, ``dec`` (degrees), ``otype`` and ``V``;
    ``None`` when SIMBAD does not know the name. Raises if the answer is not a VOTable."""
    from xml.etree import ElementTree

    from astropy.table import Table

    root = ElementTree.fromstring(_fetch_mirror_page(name).strip().encode("utf-8"))    # noqa: S314 - SIMBAD, no DTD
    if not root.tag.endswith("VOTABLE"):
        raise ValueError("SIMBAD mirror did not return a VOTable")
    rows = [[(cell.text or "").strip() for cell in row] for row in root.iter() if row.tag.endswith("TR")]
    if not rows:
        return None
    return Table(rows=[(main_id, float(ra), float(dec), otype, float(v) if v else float("nan"))
                       for main_id, ra, dec, otype, v in rows],
                 names=("main_id", "ra", "dec", "otype", "V"))


def _query_simbad(name: str):
    """The position of *name* from the CDS server, falling back to the Harvard mirror; raises if neither answers.
    No extra votable field on CDS: only the position is needed, and asking for a magnitude drops stars that have
    none."""
    from astroquery.simbad import Simbad  # type: ignore[import]

    try:
        simbad = Simbad()
        simbad.TIMEOUT = 15
        return simbad.query_object(name)
    except Exception as exc:
        logger.warning("Position of %r: SIMBAD did not answer at CDS, trying %s: %s", name, _SIMBAD_MIRROR,
                       " ".join(str(exc).split())[:300])
        return _query_mirror_by_name(name)


def _request_vsx_by_name(url: str, name: str) -> str:
    import requests

    response = requests.get(url, timeout=20, params={
        "-source": "B/vsx/vsx", "Name": f"=~{name}",                # =~ ignores capitals
        "-out": ["Name", "RAJ2000", "DEJ2000", "max"]})
    response.raise_for_status()
    return response.text


def vsx_position(name: str) -> dict:
    """The variable star called *name* from VizieR's copy of VSX, as :meth:`SimbadClient.lookup` gives it; ``{}``
    when it is not there or no VizieR server answers."""
    from vstarget.live.labels import parse_vizier

    wanted = " ".join(name.split())
    for url in _VIZIER_URLS:
        try:
            stars = parse_vizier(_request_vsx_by_name(url, wanted))
        except Exception as exc:
            logger.warning("Position of %r: VizieR did not answer at %s: %s", wanted, url, exc)
            continue
        if stars:
            logger.info("Position of %r: VSX (from %s) gives RA %.5f Dec %.5f", wanted, url,
                        stars[0]["ra"], stars[0]["dec"])
            return {"ra_deg": stars[0]["ra"], "dec_deg": stars[0]["dec"], "magnitude_v": None}
        logger.info("Position of %r: not a name in VSX (%s)", wanted, url)
        return {}
    return {}


class SimbadClient:
    """Target coordinates by name (EXT-110): the variable star index first, then SIMBAD."""

    async def lookup(self, target_name: str) -> dict:
        """Return ``{"ra_deg": …, "dec_deg": …, "magnitude_v": …}`` for *target_name*, or ``{}``."""
        found = await asyncio.to_thread(vsx_position, target_name)
        if found:
            return found
        try:
            result_table = await asyncio.to_thread(_query_simbad, target_name)
            if result_table is None or len(result_table) == 0:
                logger.warning("Position of %r: SIMBAD does not know the name", target_name)
                return {}

            row = result_table[0]
            columns = {c.lower(): c for c in result_table.colnames}     # astroquery changed their spelling
            from astropy.coordinates import SkyCoord
            sexagesimal = str(row[columns["ra"]]).strip().count(" ") > 0
            coord = SkyCoord(ra=row[columns["ra"]], dec=row[columns["dec"]],
                             unit=("hourangle" if sexagesimal else "deg", "deg"), frame="icrs")
            logger.info("Position of %r: SIMBAD gives RA %.5f Dec %.5f", target_name, coord.ra.deg, coord.dec.deg)
            return {
                "ra_deg": float(coord.ra.deg),
                "dec_deg": float(coord.dec.deg),
                "magnitude_v": None,
            }
        except Exception as exc:
            logger.warning("Position of %r: SIMBAD failed: %s", target_name, " ".join(str(exc).split())[:300])
            return {}
