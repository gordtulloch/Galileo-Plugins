# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Typed view of the plugin's slice of Galileo's settings store (ISRV-NFR-020).

Nothing is written to a configuration file. Values read back are checked, so a damaged or old value
falls back to the default instead of stopping the plugin."""

from __future__ import annotations

import copy
import threading
from collections.abc import Sequence
from typing import Any

from indi_server.packages import CHANNELS, DEFAULT_INDEX_URL

DEFAULT_PORT = 7624
LIFETIMES = ("with_galileo", "leave_running")

DEFAULTS: dict[str, Any] = {
    "channel": "stable",
    "port": DEFAULT_PORT,
    "auto_start": False,
    "lifetime": "with_galileo",
    "drivers": [],
    "index_url": DEFAULT_INDEX_URL,
    "last_index_serial": 0,
    "last_pid": 0,
    "piers": {},        # Pier key -> {"port", "drivers", "last_pid", "own_home"} (ISRV-PIER)
}

#: The settings each Pier's server has its own value of; the rest are shared by all of them.
PIER_KEYS = ("port", "drivers", "last_pid")

_CHOICES = {"channel": CHANNELS, "lifetime": LIFETIMES}


class Settings:
    def __init__(self, store: Any) -> None:
        """*store* is a ``galileo.plugins.PluginSettings`` (or anything with ``get`` and ``set``)."""
        self._store = store
        self._lock = threading.RLock()      # the Pier table is changed from the UI thread and the service's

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
        if key == "piers":
            return {str(k): copy.deepcopy(v) for k, v in value.items() if isinstance(v, dict)} \
                if isinstance(value, dict) else {}
        return value if isinstance(value, type(default)) else default

    def set(self, key: str, value: Any) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        self._store.set(key, value)

    # -- Piers (ISRV-PIER) ----------------------------------------------------------------

    def assign(self, keys: Sequence[str]) -> dict[str, str]:
        """Give every Pier in *keys* (oldest first) a server entry, with the next port after the highest in use.
        The first one ever takes over what was set before servers were per Pier. Entries of Piers that are gone
        are removed. With no Piers there is one entry, ``""``, which the first Pier takes over. Returns the
        entries that changed key, old to new."""
        wanted = list(keys) or [""]
        renamed: dict[str, str] = {}
        with self._lock:
            table = self.get("piers")
            before = copy.deepcopy(table)
            if "" in table and "" not in wanted and wanted[0] not in table:
                table[wanted[0]] = table.pop("")
                renamed[""] = wanted[0]
            for gone in [k for k in table if k not in wanted]:
                del table[gone]
            for key in wanted:
                if key in table:
                    continue
                if not before and not table:
                    table[key] = {"port": self.get("port"), "drivers": self.get("drivers"),
                                  "last_pid": self.get("last_pid"), "own_home": False}
                else:
                    used = [self._port(e) for e in table.values()]
                    port = max(used, default=self.get("port") - 1) + 1
                    while port in used or port > 65535:
                        port = port + 1 if port < 65535 else 1024
                    table[key] = {"port": port, "drivers": [], "last_pid": 0, "own_home": True}
            if table != before:
                self._store.set("piers", table)
        return renamed

    def _port(self, entry: dict) -> int:
        value = entry.get("port")
        return value if isinstance(value, int) and 0 < value < 65536 else self.get("port")

    def pier(self, key: str) -> PierSettings:
        return PierSettings(self, key)

    def pier_entry(self, key: str) -> dict:
        return self.get("piers").get(key, {})

    def set_pier(self, key: str, name: str, value: Any) -> None:
        with self._lock:
            table = self.get("piers")
            table.setdefault(key, {})[name] = value
            self._store.set("piers", table)

    def port_owner(self, port: int, but: str) -> str | None:
        """The key of another Pier that already has *port*, or ``None``."""
        return next((k for k, e in self.get("piers").items() if k != but and self._port(e) == port), None)


class PierSettings:
    """One Pier's server settings: its own port, drivers and process id, everything else shared."""

    def __init__(self, settings: Settings, key: str) -> None:
        self.settings = settings
        self.key = key

    @property
    def own_home(self) -> bool:
        """Whether this Pier's drivers keep their saved settings apart from the other Piers' (ISRV-PIER-040)."""
        return bool(self.settings.pier_entry(self.key).get("own_home"))

    def get(self, key: str) -> Any:
        if key not in PIER_KEYS:
            return self.settings.get(key)
        entry = self.settings.pier_entry(self.key)
        if key == "port":
            return self.settings._port(entry)
        value = entry.get(key)
        if key == "drivers":
            return [str(v) for v in value] if isinstance(value, list) else []
        return value if isinstance(value, int) else 0

    def set(self, key: str, value: Any) -> None:
        if key in PIER_KEYS:
            self.settings.set_pier(self.key, key, value)
        else:
            self.settings.set(key, value)
