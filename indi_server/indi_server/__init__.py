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

from galileo.platform import get_cache_dir, get_data_dir, get_log_dir
from galileo.plugins import PluginBase

logger = logging.getLogger(__name__)


class IndiServerPlugin(PluginBase):
    name = "IndiServerPlugin"
    version = "0.4.1"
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
        offer = getattr(ctx, "register_indi_server_provider", None)
        if offer is not None:                 # ISRV-PIER-050
            offer(service.server_for)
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

            catalogue_dir = get_data_dir() / "indi_server" / "gsc"

            def make_supervisor(key: str) -> Supervisor:
                pier = settings.pier(key)
                # The first Pier keeps the file names and the ~/.indi used before there was a server per Pier.
                extra = pier.own_home
                suffix = f"-{key}" if extra else ""
                return Supervisor(pier, star_catalogue=catalogue_dir, fifo=folder / f"indiserver{suffix}.fifo",
                                  log=get_log_dir() / f"indi_server{suffix}.log",
                                  home=get_data_dir() / "indi_server" / f"pier-{key}" if extra else None)

            store = PackageStore(folder / "packages",
                                 get_serial=lambda: settings.get("last_index_serial"),
                                 set_serial=lambda value: settings.set("last_index_serial", value),
                                 index_url=lambda: settings.get("index_url"))
            service = Service(settings, make_supervisor, store)
            service.catalogue_dir, service.catalogue_work = catalogue_dir, folder
            service.current_pier = getattr(self._ctx, "current_pier", None)
            service.all_piers = getattr(self._ctx, "piers", None)
            self._service = service
        return self._service

    # -- views ----------------------------------------------------------------------------

    def build_page(self):
        from indi_server.ui import ServerPanel
        return ServerPanel(self._ensure_service() if self.supported else None, self.supported)

    def build_options_page(self):
        from indi_server.ui import OptionsPage
        return OptionsPage(self._ensure_service() if self.supported else None, self.supported)


__all__ = ["IndiServerPlugin"]
