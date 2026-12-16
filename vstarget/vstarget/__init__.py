# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""vstarget — Galileo first-party plugin for variable star planning and analysis (VST, VST-AN).

Installed via Options > Plugins; discovered by Galileo's plugin loader at startup.
"""

from __future__ import annotations

from galileo.plugins import PluginBase

from vstarget.analysis import VariableStarAnalysis
from vstarget.analysis.exposure import ExposureTimeCalculator
from vstarget.analysis.finder_chart import FinderChartRenderer
from vstarget.analysis.photometry import PhotometryResult, StandardFieldObservation
from vstarget.planning import VariableStarPlanner
from vstarget.planning.models import (
    AavsoTarget,
    ObservationPlan,
    TransformationCoefficients,
)


def _remember(ctx) -> None:
    """Keep the context any of the panels was given, to read the Pier and site from."""
    from vstarget import host
    host.context = ctx


class VSTPlugin(PluginBase):
    """Variable star planning plugin (VST)."""
    name = "VSTPlugin"
    version = "1.0.1"
    api_version = "1"
    panel_level = "science"
    panel_label = "VS Targets"
    options_label = "VSTarget"

    def build_options_page(self):
        from vstarget.options_page import VstOptionsPage
        return VstOptionsPage()

    def activate(self, ctx) -> None:
        _remember(ctx)

    def deactivate(self) -> None:
        pass

    def build_page(self):
        from vstarget.ui import build_vst_page
        return build_vst_page()


class VSTAnalysisPlugin(PluginBase):
    """Variable star analysis plugin (VST-AN)."""
    name = "VSTAnalysisPlugin"
    version = "1.0.1"
    api_version = "1"
    panel_level = "science"
    panel_label = "VS Analysis"

    def activate(self, ctx) -> None:
        _remember(ctx)

    def deactivate(self) -> None:
        pass

    def build_page(self):
        from vstarget.ui import build_vst_analysis_page
        return build_vst_analysis_page()


class VSTTransformsPlugin(PluginBase):
    """Transformation coefficients for the selected Pier (VST-AN-060)."""
    name = "VSTTransformsPlugin"
    version = "1.0.1"
    api_version = "1"
    panel_level = "science"
    panel_label = "Transforms"

    def activate(self, ctx) -> None:
        _remember(ctx)

    def deactivate(self) -> None:
        pass

    def build_page(self):
        from vstarget.analysis.transforms_page import build_transforms_page
        return build_transforms_page()


__all__ = [
    "AavsoTarget",
    "ExposureTimeCalculator",
    "FinderChartRenderer",
    "ObservationPlan",
    "PhotometryResult",
    "StandardFieldObservation",
    "TransformationCoefficients",
    "VSTAnalysisPlugin",
    "VSTPlugin",
    "VSTTransformsPlugin",
    "VariableStarAnalysis",
    "VariableStarPlanner",
]
