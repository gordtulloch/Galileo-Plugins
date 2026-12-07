# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""astrometry_solver — Galileo first-party plugin adding astrometry.net plate solving (AST-010 … AST-030).

Two solvers, both formerly built into Galileo: a local ``solve-field`` installation and the
nova.astrometry.net web service. They appear beside ASTAP under Options > Solve and on the Solve screen
once this plugin is installed; its page under Options > Astrometry.net sets the ``solve-field`` path and
the web service's API key.
"""

from __future__ import annotations

from galileo.plugins import PluginBase


class AstrometrySolverPlugin(PluginBase):
    """Registers the two astrometry.net solver backends and their Options page."""

    name = "AstrometrySolverPlugin"
    version = "0.1.0"
    api_version = "1"
    options_label = "Astrometry.net"

    def __init__(self) -> None:
        self._ctx = None

    def activate(self, ctx) -> None:
        from astrometry_solver.backend import LocalBackend, NovaBackend
        from astrometry_solver.settings import AstrometrySettings
        self._ctx = ctx
        settings = AstrometrySettings(ctx.settings())
        ctx.register_solver_backend(LocalBackend(settings))
        ctx.register_solver_backend(NovaBackend(settings))

    def deactivate(self) -> None:
        pass

    def build_options_page(self):
        if self._ctx is None:
            return None
        from astrometry_solver.settings import AstrometrySettings
        from astrometry_solver.ui import SettingsPage
        return SettingsPage(AstrometrySettings(self._ctx.settings()))


__all__ = ["AstrometrySolverPlugin"]
