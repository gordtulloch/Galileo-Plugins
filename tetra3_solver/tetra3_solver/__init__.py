# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""tetra3_solver — Galileo first-party plugin adding ESA's tetra3 offline plate solver (T3S-010 … T3S-050).

tetra3 used to be built into Galileo; it is now this optional plugin. It appears beside ASTAP under
Options > Solve and on the Solve screen once installed. Its page under Options > Tetra3 chooses a
star-pattern database and builds ones matched to each Pier's field of view.
"""

from __future__ import annotations

from galileo.plugins import PluginBase


class Tetra3SolverPlugin(PluginBase):
    """Registers the tetra3 solver backend and its Options page."""

    name = "Tetra3SolverPlugin"
    version = "0.1.0"
    api_version = "1"
    options_label = "Tetra3"

    def __init__(self) -> None:
        self._ctx = None

    def activate(self, ctx) -> None:
        from tetra3_solver.backend import Tetra3Backend
        from tetra3_solver.settings import Tetra3Settings
        self._ctx = ctx
        ctx.register_solver_backend(Tetra3Backend(Tetra3Settings(ctx.settings())))

    def deactivate(self) -> None:
        pass

    def build_options_page(self):
        if self._ctx is None:
            return None
        from tetra3_solver.settings import Tetra3Settings
        from tetra3_solver.ui import SettingsPage
        return SettingsPage(Tetra3Settings(self._ctx.settings()))


__all__ = ["Tetra3SolverPlugin"]
