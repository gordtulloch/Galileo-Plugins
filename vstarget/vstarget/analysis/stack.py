# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Photometric stacking of a session's frames, through core's processing service."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from galileo.processing import PHOTOMETRIC, StackRequest, get_processing_service

logger = logging.getLogger(__name__)


async def stack_frames(frames: list[Path], output_path: Path | str, left_out: list | None = None) -> Path:
    """Register and mean-stack *frames* (VST-AN-030), with Siril when core uses it, else core's own functions.

    Colour frames give their green plane. A frame that cannot be aligned is not stacked; ``(path, why)`` for each is
    appended to *left_out*. Raises if no stack could be made."""
    return await asyncio.to_thread(_stack_sync, list(frames), Path(output_path), left_out)


def _stack_sync(frames: list[Path], output_path: Path, left_out: list | None) -> Path:
    if not frames:
        raise ValueError("No frames to stack")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if len(frames) == 1:                                # nothing to register or combine
        from astropy.io import fits

        with fits.open(str(frames[0])) as hdul:
            fits.PrimaryHDU(hdul[0].data.astype("float32"), header=hdul[0].header).writeto(str(output_path),
                                                                                          overwrite=True)
        return output_path

    result = get_processing_service().stack(StackRequest(
        files=[str(f) for f in frames], output_path=str(output_path), mode=PHOTOMETRIC, green_only=True))
    if not result:
        raise RuntimeError("The frames could not be stacked; see the log")
    if left_out is not None:
        left_out.extend(result.left_out)
    return output_path
