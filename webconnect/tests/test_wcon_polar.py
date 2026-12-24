# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""What the Polar tab says (WCON-450). Runs the real ``polar.js`` under Node against a small fake DOM and page context
(``polar_harness.mjs``); skipped where Node is not installed."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
STATIC = HERE.parent / "webconnect" / "web" / "static"
ADVICE = " Without a Verify button: stop, then start polar alignment again."


def _op(name, available=True):
    return {"name": name, "class": "operate", "available": available, "reason": "" if available else "not adjusting"}


OLD_OPS = [_op("polar.start"), _op("polar.stop"), _op("polar.status")]
NEW_OPS = [*OLD_OPS, _op("polar.verify")]


def _guide(name, direction, arcsec, **extra):
    return {"name": name, "direction": direction, "arcsec": arcsec, "done": False, **extra}


def _picture(guides, total, *, aligned=False, **extra):
    error = {"total_arcsec": total, "quality": "good", "aligned": aligned, "guides": guides, "trend": [total]}
    return {"running": True, "phase": "adjusting", "step": 4, "steps": 4, "message": "Adjust.", "error": error,
            "stale": False, "log": [], "warnings": [], "reading": 1, **extra}


def _run(cases):
    done = subprocess.run(["node", str(HERE / "polar_harness.mjs"), str(STATIC), json.dumps(cases)],
                          capture_output=True, text=True, encoding="utf-8", timeout=60, check=True)
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
@pytest.mark.requirement("TC-WCON-450")
@pytest.mark.priority("MVP")
def test_tc_wcon_450_small_errors_an_older_master_verify_and_complete():
    """WCON-450: a small error never reads zero; a Master without the new fields still works; Verify shows only when
    offered; a stale reading is never called complete; verifying shows no arrow to follow."""
    old = _picture([_guide("Left / right", "left", 45), _guide("Up / down", "up", 5400)], 45)
    ticks = [_guide("Left / right", "left", 15, done=True, amount="15″"),
             _guide("Up / down", "up", 20, within_error=True, amount="20″")]
    recommended = _picture(ticks, 25, message="Both are close." + ADVICE,
                           verify={"recommended": True, "reason": "Measure it afresh.", "total_arcsec": 880,
                                   "measured_at": None})
    recommended["error"]["uncertainty_arcsec"] = 45
    verifying = {**recommended, "phase": "measuring", "measuring_for": "verify", "step": 2}
    aligned = _picture(ticks, 52, aligned=True)
    r = _run({
        "old": {"operations": OLD_OPS, "pictures": [old, aligned, {**aligned, "stale": True, "problem": "No stars."}]},
        "new": {"operations": NEW_OPS, "pictures": [recommended, verifying, aligned, {**aligned, "stale": True,
                                                                                    "problem": "No stars."}]},
    })

    assert r["distances"] == ["45″", "0″", "1.0′", "1.5′", "1.0°", "2.0°"]
    assert r["ages"] == ["5 s ago", "2 min ago", "2 h ago"]

    first, done, stale = r["old"]["views"]
    assert first["amounts"] == ["45″", "1.5°"] and first["arrows"] == ["←", "↑"] and "0.0°" not in first["text"]
    assert first["verify"]["hidden"] is True and "Last measured" not in first["text"]
    assert done["complete"].endswith("then press Stop.") and stale["complete"] == ""

    close, during, finished, out_of_date = r["new"]["views"]
    assert close["arrows"] == ["✓", "–"] and "Within measurement error" in close["text"]
    assert close["verify"] == {"hidden": False, "disabled": False, "className": "primary"}
    assert close["advice"] == "Verify recommended. Measure it afresh." and close["complete"] == ""
    assert "Without a Verify button" not in close["text"] and close["total"] == "25″ ± 45″ Good"
    assert "Last measured: 14′40″" in close["text"] and close["arrowsFirst"] is True
    assert during["arrows"] == ["–", "–"] and "Verifying: position 2 of 4" in during["text"]
    assert "Wait: verifying" in during["text"]
    assert "press Verify to check it held" in finished["complete"] and out_of_date["complete"] == ""
    assert r["new"]["sent"] == ["polar.verify"]
    assert r["new"]["refreshed"] == 3                       # adjusting, verifying, adjusting: once each time it moves on
