# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Typed view of the plugin's slice of Galileo's settings store (ISRV-NFR-020).

Nothing is written to a configuration file. Values read back are checked, so a damaged or old value
falls back to the default instead of stopping the plugin."""

from __future__ import annotations

from typing import Any

from indi_server.packages import CHANNELS, DEFAULT_INDEX_URL

DEFAULT_PORT = 7624
LIFETIMES = ("with_galileo", "leave_running")
SOURCES = ("auto", "system", "galileo", "custom")

DEFAULTS: dict[str, Any] = {
    "channel": "stable",
    "port": DEFAULT_PORT,
    "auto_start": False,
    "lifetime": "with_galileo",
    "source": "auto",
    "override_path": "",
    "drivers": [],
    "index_url": DEFAULT_INDEX_URL,
    "last_index_serial": 0,
    "last_pid": 0,
}

_CHOICES = {"channel": CHANNELS, "lifetime": LIFETIMES, "source": SOURCES}


class Settings:
    def __init__(self, store: Any) -> None:
        """*store* is a ``galileo.plugins.PluginSettings`` (or anything with ``get`` and ``set``)."""
        self._store = store

    def get(self, key: str) -> Any:
        default = DEFAULTS[key]
        value = self._store.get(key, default)
        if key in _CHOICES:
            return value if value in _CHOICES[key] else default
        if key == "port":
            return value if isinstance(value, int) and 0 < value < 65536 else default
        if key == "drivers":
            return [str(v) for v in value] if isinstance(value, list) else []
        if key == "index_url":
            return value.strip() or default if isinstance(value, str) else default
        return value if isinstance(value, type(default)) else default

    def set(self, key: str, value: Any) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        self._store.set(key, value)
