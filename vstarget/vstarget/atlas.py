# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Gord Tulloch

"""The variable star catalogs VSTarget adds to the Star Atlas (VST-120): the AAVSO Target Tool's targets, and the
brighter part of AAVSO VSX. Each is downloaded when first switched on and kept in the cache folder."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from pathlib import Path

logger = logging.getLogger(__name__)

TARGETS = "AAVSO targets"
VSX = "VSX variables"

_NAMESPACE = "plugin.VSTPlugin"
_TARGETS_MAX_AGE_S = 86400.0             # the list changes with alerts and campaigns
_VSX_MAX_AGE_S = 30 * 86400.0
DEFAULT_VSX_LIMIT = 8.0            # about 10,000 stars; magnitude 9 is 25,000, magnitude 10 over 50,000


def vsx_limit() -> float:
    from galileo.settings_store import get_setting

    return float(get_setting(_NAMESPACE, "atlas_vsx_limit") or DEFAULT_VSX_LIMIT)


def set_vsx_limit(value: float) -> None:
    from galileo.settings_store import set_setting

    set_setting(_NAMESPACE, "atlas_vsx_limit", float(value))


def _cached(key: str, max_age: float, fetch: Callable[[], list[dict]]) -> list[dict]:
    """*fetch*'s stars, kept for *max_age* seconds; an older copy is better than none when it fails."""
    from galileo.platform import get_cache_dir

    path = Path(get_cache_dir()) / f"vstarget_atlas_{key}.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        age = time.time() - path.stat().st_mtime
    except (OSError, ValueError):
        saved, age = None, 0.0
    if saved is not None and age < max_age:
        logger.info("Star Atlas %s: %d star(s) from the cache", key, len(saved))
        return saved
    try:
        stars = fetch()
    except Exception:
        if saved is None:
            raise
        logger.warning("Could not update %s; using the copy from before", key, exc_info=True)
        return saved
    try:
        logger.info("Star Atlas %s: downloaded %d star(s)", key, len(stars))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(stars), encoding="utf-8")
    except OSError:
        logger.warning("Could not keep a copy of %s", key, exc_info=True)
    return stars


def _entry(name: str, ra: float, dec: float, kind: str, magnitude) -> dict:
    from vstarget.live.labels import short_name

    return {"name": short_name(name), "designation": name, "ra_deg": float(ra), "dec_deg": float(dec),
            "type": f"Variable star ({kind})" if kind else "Variable star",
            "mag": 99.0 if magnitude is None else float(magnitude)}


def load_targets() -> list[dict]:
    """The targets of the observing sections ticked on VS Targets."""
    from vstarget.planning.aavso_client import AAVSOClient
    from vstarget.settings import VstSettings

    settings = VstSettings()
    key, sections = settings.target_tool_key, sorted(settings.selected_sections)
    if not key:
        raise ValueError("enter your Target Tool API key under Options > Plugins > VSTarget first")

    def fetch() -> list[dict]:
        import requests

        try:
            targets = AAVSOClient(key).get_targets(sections)
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 401:
                raise ValueError("AAVSO did not accept your Target Tool API key; check it under Options > Plugins > "
                                 "VSTarget (your key is on your profile at targettool.aavso.org)") from e
            raise
        return [_entry(t.star_name, t.ra, t.dec, t.var_type, t.max_mag) for t in targets if t.star_name]

    return _cached("targets_" + "_".join(sections), _TARGETS_MAX_AGE_S, fetch)


def _request_vsx_sky(url: str, limit: float) -> str:
    import requests

    response = requests.get(url, timeout=180, params={
        "-source": "B/vsx/vsx", "max": f"<{limit:g}", "-out.max": "unlimited",
        "-out": ["Name", "V", "RAJ2000", "DEJ2000", "Type", "max"]})
    response.raise_for_status()
    return response.text


def load_vsx() -> list[dict]:
    """Every variable in VSX at least as bright as the chosen limit, from VizieR's copy."""
    from vstarget.live.labels import _VIZIER_URLS, parse_vizier

    limit = vsx_limit()

    def fetch() -> list[dict]:
        errors = []
        for url in _VIZIER_URLS:
            try:
                stars = parse_vizier(_request_vsx_sky(url, limit))
                if not stars:
                    raise ValueError("no stars came back")
                return [_entry(s["name"], s["ra"], s["dec"], s["type"], s["mag"]) for s in stars]
            except Exception as e:  # noqa: BLE001 - try the next mirror
                logger.warning("VizieR did not answer at %s: %s", url, e)
                errors.append(str(e))
        raise OSError("; ".join(errors)[:200])

    return _cached(f"vsx_{limit:g}", _VSX_MAX_AGE_S, fetch)


def register() -> None:
    from galileo.planning.sky_atlas import register_atlas_catalog

    register_atlas_catalog(TARGETS, load_targets)
    register_atlas_catalog(VSX, load_vsx)


def unregister() -> None:
    from galileo.planning.sky_atlas import unregister_atlas_catalog

    unregister_atlas_catalog(TARGETS)
    unregister_atlas_catalog(VSX)
