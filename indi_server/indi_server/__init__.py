# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""INDI Server -- Galileo first-party plugin that installs, runs and watches a local ``indiserver``
on Linux and macOS (``ISRV``; design in the Galileo repository, ``docs/plugins/indi_server/``).

Its panel is on Equipment > Control Panel and its settings under Options > Plugins. On Windows it
does nothing."""

from __future__ import annotations

import atexit
import logging
import sys
from typing import Any

from galileo.platform import get_cache_dir, get_log_dir
from galileo.plugins import PluginBase

logger = logging.getLogger(__name__)


class IndiServerPlugin(PluginBase):
    name = "IndiServerPlugin"
    version = "0.1.1"
    api_version = "1"
    panel_level = "equipment:aux"
    panel_label = "INDI Server"
    options_label = "INDI Server"

    def __init__(self) -> None:
        self._service: Any = None
        self._ctx: Any = None
        self.supported = sys.platform != "win32"

    # -- lifecycle ------------------------------------------------------------------------

    def activate(self, ctx) -> None:
        self._ctx = ctx
        if not self.supported:
            return
        service = self._ensure_service()
        service.begin()                       # returns at once; all the work is on its own thread
        atexit.register(self._at_exit)

    def deactivate(self) -> None:
        atexit.unregister(self._at_exit)
        if self._service is not None:
            self._service.shutdown()

    def on_enabled_changed(self, enabled: bool) -> None:
        """Disabled means inert (ISRV-NFR-010): the server stops unless it is to be left running."""
        if self._service is None:
            return
        if enabled:
            self._service.begin()
        else:
            self._service.shutdown()

    def _at_exit(self) -> None:
        if self._service is not None:
            self._service.shutdown()

    def _ensure_service(self):
        if self._service is None:
            from indi_server.packages import PackageStore
            from indi_server.service import Service
            from indi_server.settings import Settings
            from indi_server.supervisor import Supervisor
            settings = Settings(self._ctx.settings())
            folder = get_cache_dir() / "indi_server"
            supervisor = Supervisor(settings, fifo=folder / "indiserver.fifo",
                                    log=get_log_dir() / "indi_server.log")
            store = PackageStore(folder / "packages",
                                 get_serial=lambda: settings.get("last_index_serial"),
                                 set_serial=lambda value: settings.set("last_index_serial", value),
                                 index_url=lambda: settings.get("index_url"))
            self._service = Service(supervisor, store)
        return self._service

    # -- views ----------------------------------------------------------------------------

    def build_page(self):
        from indi_server.ui import ServerPanel
        return ServerPanel(self._ensure_service() if self.supported else None, self.supported)

    def build_options_page(self):
        from indi_server.ui import OptionsPage
        return OptionsPage(self._ensure_service() if self.supported else None, self.supported)


__all__ = ["IndiServerPlugin"]
