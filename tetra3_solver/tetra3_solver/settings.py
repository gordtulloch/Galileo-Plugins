# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The plugin's settings (T3S-030, T3S-050).

Settings live in Galileo's database under ``plugin.Tetra3SolverPlugin``:

* ``database`` — a database file chosen by hand (blank: choose automatically);
* ``databases`` — the databases this plugin built, each with the range of image-width fields of view
  it was built for, so a solve can use the one that suits the frame.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

_MATCH_MARGIN = 1.05      # a database built for 2-4 degrees is still used for a 4.1 degree field


class Tetra3Settings:
    """Thin typed view over a ``PluginSettings`` (``ctx.settings()``); reads fall back to defaults."""

    def __init__(self, store: Any) -> None:
        self._store = store

    @property
    def database(self) -> str:
        return str(self._store.get("database", "") or "")

    @database.setter
    def database(self, value: str) -> None:
        self._store.set("database", value.strip())

    @property
    def databases(self) -> list[dict[str, Any]]:
        raw = self._store.get("databases", []) or []
        out = []
        for item in raw if isinstance(raw, list) else []:
            try:
                out.append({"path": str(item["path"]), "min_fov": float(item["min_fov"]),
                            "max_fov": float(item["max_fov"])})
            except (KeyError, TypeError, ValueError):
                continue
        return out

    def add_database(self, path: str, min_fov: float, max_fov: float) -> None:
        """Remember a built database; one already listed for the same file is replaced."""
        kept = [d for d in self.databases if d["path"] != path]
        kept.append({"path": path, "min_fov": float(min_fov), "max_fov": float(max_fov)})
        self._store.set("databases", kept)

    def choose_database(self, fov_width_deg: float) -> str:
        """The database to solve with: the one chosen by hand, else the built one whose range holds
        *fov_width_deg* (or lies nearest it), else ``""`` for tetra3's own. Files no longer on disk
        are skipped."""
        if self.database:
            return self.database
        present = [d for d in self.databases if Path(d["path"]).is_file()]
        if not present:
            return ""
        if fov_width_deg <= 0:
            return present[-1]["path"]

        def distance(d: dict[str, Any]) -> float:
            low, high = d["min_fov"] / _MATCH_MARGIN, d["max_fov"] * _MATCH_MARGIN
            return 0.0 if low <= fov_width_deg <= high else min(abs(fov_width_deg - low), abs(fov_width_deg - high))

        return min(present, key=distance)["path"]
