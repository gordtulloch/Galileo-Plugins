# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The plugin's settings (AST-030).

Settings live in Galileo's database under ``plugin.AstrometrySolverPlugin``: the path of
``solve-field`` (blank: find it on PATH) and the nova.astrometry.net API key. They are the same for
every Pier."""

from __future__ import annotations

from typing import Any


class AstrometrySettings:
    """Thin typed view over a ``PluginSettings`` (``ctx.settings()``); reads fall back to defaults."""

    def __init__(self, store: Any) -> None:
        self._store = store

    @property
    def solve_field(self) -> str:
        return str(self._store.get("solve_field", "") or "")

    @solve_field.setter
    def solve_field(self, value: str) -> None:
        self._store.set("solve_field", value.strip())

    @property
    def api_key(self) -> str:
        return str(self._store.get("api_key", "") or "")

    @api_key.setter
    def api_key(self, value: str) -> None:
        self._store.set("api_key", value.strip())
