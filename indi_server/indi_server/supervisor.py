# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Start, adopt, watch, restart and stop the server (ISRV-PROC, ISRV-DRV, ISRV-SUP).

::

    stopped -> starting -> running -> stopped
                  |           |
                  +-> restarting <-+   (limit reached -> failed)
    port already answers -> adopted -> stopped

All methods are called from one thread (the service's). A server this plugin did not start is never
stopped or restarted; only the drivers the user asks for are added or removed (ISRV-PROC-050)."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

from galileo.bus import Event, get_bus

from indi_server import discovery
from indi_server.catalogue import valid_driver_name
from indi_server.server import DEFAULT_PORT, System
from indi_server.settings import Settings

logger = logging.getLogger(__name__)

STOPPED, STARTING, RUNNING, ADOPTED, RESTARTING, FAILED = (
    "stopped", "starting", "running", "adopted", "restarting", "failed")

BACKOFF_S = (1, 2, 5, 15, 30)       # at most this many restarts ...
RESTART_WINDOW_S = 300              # ... in this long
START_TIMEOUT_S = 15
LOG_LINES = 500
LOG_MAX_BYTES = 2 * 1024 * 1024


class IndiServerUp(Event):
    """``indi_server.up``: payload ``port``, ``version`` and ``pier`` (its key)."""


class IndiServerDown(Event):
    """``indi_server.down``."""


class IndiServerAdopted(Event):
    """``indi_server.adopted``."""


class IndiServerFailed(Event):
    """``indi_server.failed``: payload also ``reason``."""


class LogTail:
    """The last lines of the server's log file, with the file kept to a bounded size (ISRV-SUP-040)."""

    def __init__(self, path: Path, lines: int = LOG_LINES, max_bytes: int = LOG_MAX_BYTES) -> None:
        self.path = Path(path)
        self.lines: deque[str] = deque(maxlen=lines)
        self.revision = 0
        self._max_bytes = max_bytes
        self._position = 0
        self._partial = ""

    def add(self, line: str) -> None:
        self.lines.append(line[:1000])
        self.revision += 1

    def start_at_end(self) -> None:
        try:
            self._position = self.path.stat().st_size
        except OSError:
            self._position = 0

    def read(self) -> None:
        try:
            size = self.path.stat().st_size
        except OSError:
            return
        if size < self._position:
            self._position = 0
        if size > self._position:
            with self.path.open("rb") as handle:
                handle.seek(max(self._position, size - 64 * 1024))
                text = self._partial + handle.read(64 * 1024).decode(errors="replace")
                self._position = handle.tell()
            *whole, self._partial = text.split("\n")
            self._partial = self._partial[-1000:]
            for line in whole:
                self.add(line)
        if size > self._max_bytes:
            # The server writes in append mode, so it carries on at the new end.
            with self.path.open("r+b") as handle:
                handle.truncate(0)
            self._position = 0


class Supervisor:
    def __init__(self, settings: Settings, *, fifo: Path, log: Path, system: System | None = None,
                 find_install: Callable[[], discovery.Install | None] | None = None,
                 clock: Callable[[], float] = time.monotonic, bus=None, home: Path | None = None,
                 star_catalogue: Path | None = None) -> None:
        """*settings* is one Pier's view (``PierSettings``). *home*, when given, is where this server's drivers
        keep their saved settings instead of the user's own ``~/.indi``."""
        self.home = Path(home) if home else None
        self.star_catalogue = Path(star_catalogue) if star_catalogue else None
        self.settings = settings
        self.system = system or System()
        self.fifo_path = Path(fifo)
        self.log = LogTail(log)
        self.log.start_at_end()
        self._find_install = find_install or discovery.find_install
        self._clock = clock
        self._bus = bus or get_bus()

        self.state = STOPPED
        self.message = ""
        self.install: discovery.Install | None = None
        self.port = settings.get("port")
        self.pid = 0
        self.fifo = ""                  # the running server's FIFO
        self.owned = False              # started by this plugin, now or earlier: may be stopped
        self.missing: list[str] = []    # selected drivers that are not installed
        self._process: subprocess.Popen | None = None      # the server when it is our child
        self._up = False
        self._started_at = 0.0
        self._next_restart = 0.0
        self._restarts: deque[float] = deque()
        self._next_adopted_check = 0.0

    # -- information --------------------------------------------------------------------

    def refresh_install(self) -> discovery.Install | None:
        self.install = self._find_install()
        return self.install

    @property
    def is_up(self) -> bool:
        return self.state in (RUNNING, ADOPTED)

    @property
    def can_start(self) -> bool:
        return self.state in (STOPPED, FAILED)

    @property
    def can_stop(self) -> bool:
        return self.state in (STARTING, RUNNING, RESTARTING) or (self.state == ADOPTED and self.owned)

    def driver_problem(self) -> str:
        """Why drivers cannot be added or removed on the running server, or ``""`` (ISRV-DRV-020)."""
        if not self.is_up:
            return ""
        return self.system.fifo_problem(self.fifo)

    def running_drivers(self) -> list[str]:
        return self.system.drivers_of(self.pid) if self.is_up and self.pid else []

    # -- events -------------------------------------------------------------------------

    def _publish(self, event: type[Event], **payload) -> None:
        version = self.install.version if self.install else ""
        self._bus.publish(event(source="indi_server", port=self.port, version=version,
                                pier=getattr(self.settings, "key", ""), **payload))

    def _set_down(self, state: str, message: str) -> None:
        was_up = self._up
        self.state, self.message = state, message
        self._up, self.pid, self.fifo, self.owned, self._process = False, 0, "", False, None
        if was_up:
            self._publish(IndiServerDown)

    def _fail(self, message: str) -> None:
        self._set_down(FAILED, message)
        self.log.add(f"[Galileo] {message}")
        logger.error("INDI server: %s", message)
        self._publish(IndiServerFailed, reason=message)

    # -- detect and start ---------------------------------------------------------------

    def check(self) -> bool:
        """Adopt a server that already answers on the port; ``True`` if there is one (ISRV-PROC-010)."""
        if self.state in (STARTING, RUNNING, RESTARTING):
            return True
        self.port = self.settings.get("port")
        self.refresh_install()
        answer = self.system.probe(self.port)
        servers = self.system.servers(self.port) if answer != "free" else []
        if answer == "indi" or (answer == "silent" and servers):
            self._adopt(servers[0] if servers else None)
            return True
        if answer != "free":
            message = f"Port {self.port} is in use by something that does not answer as an INDI server."
            self._set_down(STOPPED, message)
            return False
        if self.state == ADOPTED:
            self._set_down(STOPPED, "The adopted server has stopped.")
        elif self.state == STOPPED:
            self.message = ""
        return False

    def _adopt(self, process) -> None:
        self.state = ADOPTED
        self.pid = process.pid if process else 0
        self.fifo = self.system.process_fifo(process) if process else ""
        # Only a process that is both the one recorded and using our own FIFO is trusted (ISRV-PROC-060).
        self.owned = bool(process and process.pid == self.settings.get("last_pid")
                          and self.fifo == str(self.fifo_path))
        self.message = ("Reconnected to the server Galileo started earlier." if self.owned
                        else "Using a server that was already running. Galileo will not stop or restart it.")
        self._process = None
        if not self._up:
            self._up = True
            self._publish(IndiServerAdopted)

    def start(self) -> None:
        if self.state in (STARTING, RUNNING, ADOPTED):
            return
        self._restarts.clear()
        if self.check():
            return
        if self.system.probe(self.port) != "free":
            self._fail(f"Port {self.port} is in use by another program, so the server was not started.")
            return
        self._spawn()

    def _driver_path(self, install: discovery.Install) -> str:
        """The server finds drivers on its ``PATH``: its own folder goes first."""
        return os.pathsep.join([str(install.bin_dir), os.environ.get("PATH", "")])

    def _installed(self, driver: str, install: discovery.Install) -> bool:
        return "@" in driver or shutil.which(driver, path=self._driver_path(install)) is not None

    def _spawn(self) -> None:
        install = self.refresh_install()
        if install is None:
            self._fail("The Galileo INDI package is not installed. Download and install it under "
                       "Options > Plugins > INDI Server.")
            return
        selected = [d for d in self.settings.get("drivers") if valid_driver_name(d)]
        self.missing = [d for d in selected if not self._installed(d, install)]
        for name in self.missing:
            self.log.add(f"[Galileo] Selected driver is not installed: {name}")
        # Every server opens the same local socket unless told otherwise, and on Linux the second one exits.
        local = ["-u", f"/tmp/indiserver-{self.port}"] if install.local_socket and self.port != DEFAULT_PORT else []
        argv = [str(install.server), "-v", "-p", str(self.port), *local, "-f", str(self.fifo_path),
                *(d for d in selected if d not in self.missing)]
        env = dict(os.environ, PATH=self._driver_path(install))
        if sys.platform == "darwin":
            # The QHY driver loads camera firmware from $INDIPREFIX/Contents/Resources/... on macOS;
            # the package keeps it there, under its own folder.
            env["INDIPREFIX"] = str(install.bin_dir.parent)
        # Where the simulators' gsc looks for its stars. Set even before it is downloaded, so a running server
        # finds it afterwards; a catalog the user set up themselves is left alone.
        if self.star_catalogue is not None and "GSCDAT" not in env:
            env["GSCDAT"] = str(self.star_catalogue)
        try:
            if self.home is not None:       # drivers save their settings (serial port, ...) under HOME
                self.home.mkdir(parents=True, exist_ok=True)
                env["HOME"] = str(self.home)
            self.system.make_fifo(self.fifo_path)
            self.log.add(f"[Galileo] Starting: {' '.join(argv)}")
            self._process = self.system.spawn(argv, env, self.log.path)
        except OSError as exc:
            self._fail(f"The server could not be started: {exc}")
            return
        self.pid, self.fifo, self.owned = self._process.pid, str(self.fifo_path), True
        self.settings.set("last_pid", self.pid)
        self.state, self.message = STARTING, "Starting…"
        self._started_at = self._clock()

    # -- watching -----------------------------------------------------------------------

    def tick(self) -> None:
        """Called about once a second."""
        self.log.read()
        now = self._clock()
        if self.state == STARTING and self._process is not None:
            if self._process.poll() is not None:
                self._unexpected_exit()
            elif self.system.port_open(self.port):
                self.state, self.message, self._up = RUNNING, "", True
                self._publish(IndiServerUp)
            elif now - self._started_at > START_TIMEOUT_S:
                self._unexpected_exit("The server did not open its port in time.")
        elif self.state == RUNNING and self._process is not None:
            if self._process.poll() is not None:
                self._unexpected_exit()
        elif self.state == RESTARTING:
            if now >= self._next_restart:
                self._spawn()
        elif self.state == ADOPTED and now >= self._next_adopted_check:
            self._next_adopted_check = now + 5
            gone = not self.system.alive(self.pid) if self.pid else not self.system.port_open(self.port)
            if gone:
                self._set_down(STOPPED, "The adopted server has stopped.")

    def _unexpected_exit(self, reason: str = "") -> None:
        """Restart with growing delays, then give up (ISRV-SUP-020)."""
        self.log.read()
        code = self._process.poll() if self._process is not None else None
        reason = reason or f"The server exited unexpectedly (status {code})."
        if self._process is not None:
            self.system.stop(self._process)         # clears up drivers it left behind
        now = self._clock()
        while self._restarts and now - self._restarts[0] > RESTART_WINDOW_S:
            self._restarts.popleft()
        if len(self._restarts) >= len(BACKOFF_S):
            self._fail(f"{reason} It has been restarted {len(self._restarts)} times in five minutes, "
                       "so Galileo has stopped trying. See the log, then press Start.")
            return
        delay = BACKOFF_S[len(self._restarts)]
        self._restarts.append(now)
        self._set_down(RESTARTING, f"{reason} Restarting in {delay} s. Reconnect your devices afterwards.")
        self.log.add(f"[Galileo] {self.message}")
        self._next_restart = now + delay

    # -- stopping -----------------------------------------------------------------------

    def stop(self) -> None:
        if self.state == ADOPTED:
            if not self.owned:
                self.message = "This server was not started by Galileo, so Galileo will not stop it."
                return
            if self.system.alive(self.pid):
                self.system.stop_pid(self.pid)
        elif self._process is not None:
            self.system.stop(self._process)
        self.log.read()
        self._set_down(STOPPED, "")
        self._restarts.clear()
        self.settings.set("last_pid", 0)

    def release(self) -> None:
        """Galileo is closing, or the plugin is disabled or removed (ISRV-NFR-010, ISRV-PROC-040)."""
        if self.settings.get("lifetime") == "leave_running" and self.is_up:
            return
        if self.can_stop:
            self.stop()

    # -- drivers ------------------------------------------------------------------------

    def set_driver(self, name: str, wanted: bool) -> str:
        """Select or deselect *name*, and tell a running server. Returns a problem, or ``""``."""
        name = name.strip()
        if not valid_driver_name(name):
            return f"Not a driver name: {name!r}"
        selected = self.settings.get("drivers")
        problem = self.driver_problem()
        if self.state == STARTING:
            problem = "The server is still starting; this change applies the next time it starts."
        if self.is_up and not problem:
            if wanted and self.install and self.state == RUNNING and not self._installed(name, self.install):
                problem = f"{name} is not installed."
            else:
                try:
                    self.system.write_fifo(self.fifo, f"{'start' if wanted else 'stop'} {name}")
                    self.log.add(f"[Galileo] {'Added' if wanted else 'Removed'} {name}")
                except OSError as exc:
                    problem = f"The server could not be told: {exc}"
        if wanted and name not in selected:
            selected.append(name)
        elif not wanted and name in selected:
            selected.remove(name)
        self.settings.set("drivers", selected)
        if not wanted and name in self.missing:
            self.missing.remove(name)
        return problem
