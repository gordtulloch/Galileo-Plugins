# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Session-level operations of the VS Analysis screen (``VST-AN-110``), free of Qt.

Each one takes the frame paths of whole sessions, never a hand-picked image.
"""

from __future__ import annotations

import asyncio
import datetime
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

_SETTINGS_NAMESPACE = "vstarget.transform"
_PROCESSED_NAMESPACE = "vstarget.processed"
_VIEW_NAMESPACE = "vstarget.analysis_view"


@dataclass(frozen=True)
class FrameSummary:
    """What a session's frame headers say that the catalog doesn't."""

    solved: bool = False      # the session image (the stack, or the only frame) has a WCS
    total: int = 0
    ut_start: str = ""
    stack: Path | None = None


def _times_and_bands(frames: Sequence[Path]) -> tuple[set[str], set[str]]:
    """Every ``DATE-OBS`` and ``FILTER`` among *frames*."""
    from astropy.io import fits

    times, bands = set(), set()
    for path in frames:
        try:
            header = fits.getheader(str(path))
        except Exception:
            logger.debug("Could not read the header of %s", path, exc_info=True)
            continue
        times.add(str(header.get("DATE-OBS") or "").strip())
        bands.add(str(header.get("FILTER") or "").strip())
    return times - {""}, bands


def is_solved(path: Path | str | None) -> bool:
    """Whether the image at *path* carries sky coordinates."""
    from astropy.io import fits
    from astropy.wcs import WCS

    if path is None:
        return False
    try:
        return bool(WCS(fits.getheader(str(path))).has_celestial)
    except Exception:
        logger.debug("Could not read the header of %s", path, exc_info=True)
        return False


def session_image(frames: Sequence[Path]) -> Path | None:
    """The image a session is solved and measured on: its only frame, or else its stack.

    ``None`` for a session of several frames with no up-to-date stack: one made from a different
    number of frames, or older than any of them (a calibrated set that arrived later), is ignored.
    """
    if len(frames) == 1:
        return Path(frames[0])
    stack = find_stack(frames, *_times_and_bands(frames))
    if stack is None or f"_{len(frames)}frames_" not in stack.name:
        return None
    newest = max((Path(f).stat().st_mtime for f in frames if Path(f).exists()), default=0.0)
    return stack if stack.stat().st_mtime >= newest else None


def summarise_frames(frames: Sequence[Path]) -> FrameSummary:
    """Whether the session image is plate-solved, and the earliest ``DATE-OBS``."""
    times, bands = _times_and_bands(frames)
    return FrameSummary(
        is_solved(session_image(frames)), len(frames), min(times, default=""),
        find_stack(frames, times, bands),
    )


def find_stack(frames: Sequence[Path], times: set[str], bands: set[str]) -> Path | None:
    """The newest stack made from these frames, or ``None``.

    A stack lies beside its frames and keeps the header of the first one, so its ``DATE-OBS``
    and ``FILTER`` say which session it came from.
    """
    from astropy.io import fits

    matches = []
    for folder in {Path(f).parent for f in frames}:
        for path in folder.glob("stacked_*.fits"):
            try:
                header = fits.getheader(str(path))
            except Exception:
                logger.debug("Could not read the header of %s", path, exc_info=True)
                continue
            if (str(header.get("DATE-OBS") or "").strip() in times
                    and str(header.get("FILTER") or "").strip() in bands):
                matches.append(path)
    return max(matches, key=lambda p: (p.stat().st_mtime, p.name), default=None)


def header_text(path: Path | str) -> str:
    """The primary FITS header of *path*, one card per line."""
    from astropy.io import fits

    return fits.getheader(str(path)).tostring(sep="\n", padding=False)


def stack_output_path(frames: Sequence[Path], band: str) -> Path:
    """Beside the first frame, named for its filter and frame count."""
    safe = "".join(c for c in band if c.isalnum()) or "UNK"
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    return Path(frames[0]).parent / f"stacked_{safe}_{len(frames)}frames_{stamp}.fits"


def stack_sessions(
    sessions: Sequence[tuple[str, str, Sequence[Path]]],
    report: Callable[[str], None] = lambda _m: None,
    is_cancelled: Callable[[], bool] = lambda: False,
) -> tuple[list[Path], list[str]]:
    """Stack each ``(label, filter, frames)`` session into its own file.

    Returns ``(written, problems)``. A session with fewer than two frames is a problem, not a
    stack. The result is not added to the library, so it is never measured twice.
    """
    from vstarget.analysis.stack import stack_frames

    written, problems = [], []
    for label, band, frames in sessions:
        if is_cancelled():
            break
        if len(frames) < 2:
            problems.append(f"{label}: needs at least 2 frames")
            continue
        report(f"Stacking {label} ({len(frames)} frames)...")
        logger.info("Stacking %s (%s): %s", label, band, ", ".join(Path(f).name for f in frames))
        try:
            output = stack_output_path(frames, band)
            left_out: list = []
            written.append(asyncio.run(stack_frames(list(frames), output, left_out)))
            logger.info("Stack written: %s (%d frame(s) left out)", output, len(left_out))
            for path, why in left_out:
                logger.warning("Stacking %s: %s left out, %s", label, Path(path).name, why)
            problems += [f"{label}: {Path(path).name} left out, {why}" for path, why in left_out]
        except Exception as exc:
            logger.exception("Stacking %s failed", label)
            problems.append(f"{label}: {exc}")
    return written, problems


def solve_sessions(
    sessions: Sequence[tuple[str, str, Sequence[Path]]],
    report: Callable[[str], None] = lambda _m: None,
    is_cancelled: Callable[[], bool] = lambda: False,
) -> tuple[int, list[str]]:
    """Plate-solve each ``(label, filter, frames)`` session's image, writing the WCS into it.

    A session of several frames is solved on its stack, made first if need be; a single frame is
    solved as it is. The other frames are left alone. Returns ``(solved, problems)``.
    """
    from vstarget.analysis.platesolve import solve_fits

    solved, problems = 0, []
    for number, (label, band, frames) in enumerate(sessions, 1):
        if is_cancelled():
            break
        if not frames:
            problems.append(f"{label}: no frames found on disk")
            continue
        image = session_image(frames)
        if image is None:
            written, failed = stack_sessions([(label, band, frames)], report, is_cancelled)
            problems.extend(failed)
            if not written:
                continue
            image = written[0]
        report(f"Solving {number} of {len(sessions)} - {label}")
        result = asyncio.run(solve_fits(image))
        if result.success:
            solved += 1
        else:
            problems.append(f"{label}: {result.failure_reason}")
    return solved, problems


def _pier_key(pier) -> str:
    return f"{getattr(pier, 'observatory', '')}/{pier.name}"


def load_coefficients(pier) -> dict[str, float]:
    """The transforms saved for *pier*, as ``{name: value}``; empty when none are."""
    from galileo.settings_store import get_setting

    saved = get_setting(_SETTINGS_NAMESPACE, _pier_key(pier)) or {}
    return {k: float(v) for k, v in saved.items()}


def save_coefficients(pier, coefficients: dict[str, float]) -> bool:
    """Keep *pier*'s transforms in the Galileo database."""
    from galileo.settings_store import set_setting

    return set_setting(_SETTINGS_NAMESPACE, _pier_key(pier), dict(coefficients))


def processed_sessions() -> dict[str, bool]:
    """``{session id: transformed}`` for every session that has been analyzed."""
    from galileo.settings_store import get_namespace

    return {k: bool(v.get("transformed")) for k, v in get_namespace(_PROCESSED_NAMESPACE).items()}


def mark_processed(sessions: dict[str, bool]) -> None:
    """Remember that these sessions have been analyzed, when, and whether transforms were applied."""
    from galileo.settings_store import set_namespace

    now = datetime.datetime.now().isoformat(timespec="seconds")
    if sessions:
        set_namespace(_PROCESSED_NAMESPACE,
                      {str(s): {"at": now, "transformed": bool(t)} for s, t in sessions.items()})


def show_processed() -> bool:
    """Whether VS Analysis lists sessions already analyzed."""
    from galileo.settings_store import get_setting

    return bool(get_setting(_VIEW_NAMESPACE, "show_processed", True))


def set_show_processed(shown: bool) -> None:
    from galileo.settings_store import set_setting

    set_setting(_VIEW_NAMESPACE, "show_processed", bool(shown))
