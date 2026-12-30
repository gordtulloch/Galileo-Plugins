# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""scunet_denoise — Galileo first-party plugin that denoises the Library's thumbnails (SDN-010 … SDN-060).

Its page under Options > SCUNet Denoise downloads what it needs: ONNX Runtime and the SCUNet model.
"""

from __future__ import annotations

import logging

from galileo.plugins import PluginBase

logger = logging.getLogger(__name__)


class ScunetDenoisePlugin(PluginBase):
    """Registers the thumbnail denoiser and its Options page."""

    name = "ScunetDenoisePlugin"
    version = "0.1.0"
    api_version = "1"
    options_label = "SCUNet Denoise"

    def __init__(self) -> None:
        self._ctx = None
        self._denoiser = None

    def activate(self, ctx) -> None:
        from scunet_denoise.denoiser import Denoiser
        self._ctx = ctx
        self._denoiser = Denoiser(ctx.settings())
        register = getattr(ctx, "register_thumbnail_processor", None)
        if register is None:
            logger.error("SCUNet Denoise needs a newer Galileo: this one cannot process thumbnails")
            return
        register(self._denoiser)

    def deactivate(self) -> None:
        if self._denoiser is not None:
            self._denoiser.release()

    def build_options_page(self):
        if self._denoiser is None:
            return None
        from scunet_denoise.ui import SettingsPage
        supported = hasattr(self._ctx, "register_thumbnail_processor")
        return SettingsPage(self._denoiser, supported)


__all__ = ["ScunetDenoisePlugin"]
