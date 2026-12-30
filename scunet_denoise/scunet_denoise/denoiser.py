# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Runs the SCUNet model over a picture, a tile at a time (SDN-010, SDN-040).

The exported model takes exactly 256x256, so the picture is cut into 192-pixel squares, each given to the
model with 32 pixels of its surroundings; past the picture's edge the edge pixels are repeated.
"""

from __future__ import annotations

import importlib
import logging
import os
import sys
import threading
from collections.abc import Callable

import numpy as np

from scunet_denoise import downloads

logger = logging.getLogger(__name__)

TILE = 256
MARGIN = 32
CORE = TILE - 2 * MARGIN


def tiles(height: int, width: int) -> list[tuple[int, int]]:
    """The top-left corner of each square of the picture that one run of the model fills in."""
    return [(y, x) for y in range(0, height, CORE) for x in range(0, width, CORE)]


def denoise(image: np.ndarray, run: Callable[[np.ndarray], np.ndarray],
            report: Callable[[float], None]) -> np.ndarray:
    """*image* (uint8, ``(h, w)`` or ``(h, w, 3)``) passed through *run*, which maps ``(1, 3, 256, 256)``
    floats of 0..1 to the same."""
    mono = image.ndim == 2
    rgb = np.repeat(image[..., None], 3, axis=2) if mono else image
    height, width = rgb.shape[:2]
    padded = np.pad(rgb, ((MARGIN, TILE), (MARGIN, TILE), (0, 0)), mode="edge")
    out = np.empty(rgb.shape, dtype=np.float32)
    corners = tiles(height, width)
    for number, (y, x) in enumerate(corners):
        report(number / len(corners))
        tile = padded[y:y + TILE, x:x + TILE].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        clean = run(tile)[0].transpose(1, 2, 0)
        h, w = min(CORE, height - y), min(CORE, width - x)
        out[y:y + h, x:x + w] = clean[MARGIN:MARGIN + h, MARGIN:MARGIN + w]
    report(1.0)
    result = (np.clip(out, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    return result.mean(axis=2).round().astype(np.uint8) if mono else result


class Denoiser:
    """The thumbnail processor Galileo calls (``galileo.thumbnail_processing``)."""

    label = "Denoising thumbnails"
    oversample = 2          # shrink to twice the thumbnail, denoise, shrink again: far quicker, looks the same

    def __init__(self, settings) -> None:
        self._settings = settings
        self._session = None
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return bool(self._settings.get("enabled", True))

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._settings.set("enabled", bool(value))

    def ready(self) -> bool:
        return self.enabled and downloads.has_model() and downloads.has_runtime()

    def release(self) -> None:
        with self._lock:
            self._session = None

    def process(self, image: np.ndarray, report: Callable[[float], None]) -> np.ndarray:
        session = self._load()
        return denoise(image, lambda tile: session.run(None, {"x": tile})[0], report)

    def _load(self):
        with self._lock:
            if self._session is None:
                folder = str(downloads.runtime_dir())
                if os.path.isdir(folder) and folder not in sys.path:
                    sys.path.append(folder)          # last, so it cannot shadow anything Galileo has
                    importlib.invalidate_caches()
                ort = importlib.import_module("onnxruntime")
                options = ort.SessionOptions()
                options.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)   # leave the app responsive
                options.enable_cpu_mem_arena = False                                # give the memory back
                options.enable_mem_pattern = False
                self._session = ort.InferenceSession(str(downloads.model_path()), options,
                                                     providers=["CPUExecutionProvider"])
            return self._session
