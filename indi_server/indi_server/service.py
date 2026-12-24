# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""One background thread that owns the supervisor, and one for package work (ISRV-NFR-030).

The UI never calls the supervisor directly: it submits work, gets a ``Future``, and reads plain
snapshots. No Qt here."""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from indi_server import packages
from indi_server.catalogue import Driver, load
from indi_server.settings import Settings
from indi_server.supervisor import STOPPED, Supervisor

logger = logging.getLogger(__name__)

TICK_S = 1.0


@dataclass(frozen=True)
class Snapshot:
    state: str = STOPPED
    message: str = ""
    source: str = ""
    port: int = 7624
    can_start: bool = False
    can_stop: bool = False
    owned: bool = False
    driver_problem: str = ""
    has_install: bool = False
    data_dir: str = ""
    selected: tuple[str, ...] = ()
    running: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    log: tuple[str, ...] = ()
    log_revision: int = -1


@dataclass(frozen=True)
class PackageStatus:
    busy: bool = False
    text: str = ""
    done: int = 0
    total: int = 0
    folder: str = ""                     # set only for a package verified and unpacked just now
    commands: packages.Commands = field(default_factory=lambda: packages.Commands("", ""))
    keygen_commands: packages.Commands | None = None


class Service:
    def __init__(self, supervisor: Supervisor, store: packages.PackageStore,
                 host: packages.Host | None = None) -> None:
        self.supervisor = supervisor
        self.settings: Settings = supervisor.settings
        self.store = store
        self._host = host
        self._queue: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self._snapshot = Snapshot()
        self._catalogue: tuple[str, list[Driver]] = ("", [])
        self._package_status = PackageStatus()
        self._cancel = threading.Event()
        self._running_checked = 0.0
        self._running: tuple[str, ...] = ()
        self._driver_problem = ""

    # -- the supervisor thread ------------------------------------------------------------

    def begin(self) -> None:
        """Look for a running server, start one if asked to, and watch it (ISRV-PROC-010/020)."""
        if self._thread is not None:
            return
        self._stopping.clear()
        self._thread = threading.Thread(target=self._run, name="indi-server", daemon=True)
        self._thread.start()
        self.submit(self._first_look)

    def _first_look(self) -> None:
        if not self.supervisor.check() and self.settings.get("auto_start"):
            self.supervisor.start()

    def _run(self) -> None:
        next_tick = 0.0
        while not self._stopping.is_set():
            try:
                work, future = self._queue.get(timeout=max(0.0, next_tick - time.monotonic()))
            except queue.Empty:
                work = future = None
            if work is not None:
                self._do(work, future)
            if time.monotonic() >= next_tick or work is not None:
                next_tick = time.monotonic() + TICK_S
                try:
                    self.supervisor.tick()
                    self._take_snapshot()
                except Exception:           # a fault here must not stop Galileo or the thread
                    logger.exception("INDI server supervision failed")

    def _do(self, work: Callable[[], Any], future: Future) -> None:
        try:
            result = work()
            self._take_snapshot(force=True)         # visible before the caller hears it is done
        except Exception as exc:
            logger.exception("INDI server action failed")
            future.set_exception(exc)
        else:
            future.set_result(result)

    def submit(self, work: Callable[[], Any]) -> Future:
        future: Future = Future()
        if self._thread is None:                    # not running (tests, or disabled): do it here
            self._do(work, future)
        else:
            self._queue.put((work, future))
        return future

    def start_server(self) -> Future:
        return self.submit(self.supervisor.start)

    def stop_server(self) -> Future:
        return self.submit(self.supervisor.stop)

    def check_again(self) -> Future:
        return self.submit(self._check_again)

    def _check_again(self) -> None:
        self._catalogue = ("", [])
        self.supervisor.check()

    def set_driver(self, name: str, wanted: bool) -> Future:
        return self.submit(lambda: self.supervisor.set_driver(name, wanted))

    def busy_devices(self) -> Future:
        """Connected, busy devices on the running server (ISRV-PROC-070)."""
        sup = self.supervisor
        return self.submit(lambda: sup.system.busy_devices(sup.port) if sup.is_up else [])

    def shutdown(self) -> None:
        """Galileo is closing, or the plugin is disabled or removed (ISRV-NFR-010)."""
        self._cancel.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            self._stopping.set()
            self._queue.put((None, None))
            thread.join(timeout=20)
        try:
            self.supervisor.release()
            self._take_snapshot(force=True)
        except Exception:
            logger.exception("Could not stop the INDI server")

    # -- snapshots ------------------------------------------------------------------------

    def _take_snapshot(self, force: bool = False) -> None:
        sup = self.supervisor
        if force or time.monotonic() - self._running_checked >= 3:
            self._running_checked = time.monotonic()
            self._running = tuple(sup.running_drivers())
            self._driver_problem = sup.driver_problem()
        install = sup.install
        self._snapshot = Snapshot(
            state=sup.state, message=sup.message, port=sup.port,
            source=install.describe() if install else "The Galileo INDI package is not installed",
            has_install=install is not None, data_dir=str(install.data_dir) if install else "",
            can_start=sup.can_start, can_stop=sup.can_stop, owned=sup.owned,
            driver_problem=self._driver_problem, running=self._running,
            selected=tuple(self.settings.get("drivers")), missing=tuple(sup.missing),
            log=tuple(sup.log.lines), log_revision=sup.log.revision,
        )

    def snapshot(self) -> Snapshot:
        return self._snapshot

    def drivers(self) -> list[Driver]:
        """The catalogue of the current source, read once per source."""
        data_dir = self._snapshot.data_dir
        if not data_dir:
            return []
        if self._catalogue[0] != data_dir:
            self._catalogue = (data_dir, load(Path(data_dir)))
        return self._catalogue[1]

    # -- packages -------------------------------------------------------------------------

    @property
    def host(self) -> packages.Host:
        if self._host is None:
            self._host = packages.Host.detect()
        return self._host

    def package_status(self) -> PackageStatus:
        return self._package_status

    def cancel_download(self) -> None:
        self._cancel.set()

    def check_package(self) -> Future:
        return self._package_task(download=False)

    def download_package(self) -> Future:
        return self._package_task(download=True)

    def _package_task(self, *, download: bool) -> Future:
        if self._package_status.busy:
            done: Future = Future()
            done.set_result(None)
            return done
        self._cancel.clear()
        self._package_status = PackageStatus(busy=True, text="Checking the package server…")
        # A daemon thread, not an executor: Python waits for executor threads at exit, which would hold
        # Galileo open until a large download finished.
        future: Future = Future()

        def work() -> None:
            self._package_work(download)
            future.set_result(None)

        threading.Thread(target=work, name="indi-packages", daemon=True).start()
        return future

    def _package_work(self, download: bool) -> None:
        try:
            self._package_status = self._prepare(download)
        except packages.PackageError as exc:
            self._package_status = PackageStatus(text=str(exc))
        except Exception as exc:
            logger.exception("INDI package work failed")
            self._package_status = PackageStatus(text=f"Something went wrong: {exc}")

    def _prepare(self, download: bool) -> PackageStatus:
        host = self.host
        installed = packages.installed_package()
        reason = host.unsupported_reason()
        if reason:
            return PackageStatus(text=f"{reason}")
        if packages.find_ssh_keygen() is None:                  # ISRV-BIN-130
            commands = packages.ssh_keygen_commands()
            return PackageStatus(
                text="ssh-keygen is needed to check that a package is genuine, and is not installed. "
                     f"Install it with:\n{commands.sudo or commands.root}",
                keygen_commands=commands)
        channel = self.settings.get("channel")
        index = self.store.load_index()
        entry = index.select(channel, host)
        offline = " (The package server did not answer; this is the last list received.)" if self.store.offline else ""
        if entry is None:                                       # ISRV-BIN-090
            other = "nightly" if channel == "stable" else "stable"
            hint = f" A {other} package is available: change the release channel." if index.select(other, host) else ""
            return PackageStatus(text=f"No {channel} package is published for {host.target.replace('_', ' ')} "
                                      f"({host.arch}).{hint}{offline}")
        problem = entry.incompatibility(host)
        if problem:                                             # ISRV-BIN-090: one build per slot, so say why not
            return PackageStatus(text=f"The {channel} package ({entry.version}) is {problem}, so it was not used.{offline}")
        message = packages.update_message(installed, channel, entry)
        offered = f"{channel.title()} {entry.version}, {entry.size / 1e6:.0f} MB, is available."
        if not download:
            return PackageStatus(text=f"{message}\n{offered}{offline}")

        def progress(done: int, total: int) -> None:
            self._package_status = PackageStatus(busy=True, text=f"Downloading {entry.version}…",
                                                 done=done, total=total)

        if self.supervisor.can_stop:                            # ISRV-BIN-100: its programs are about to be replaced
            return PackageStatus(text="The INDI server is running. Stop it, then download again to install "
                                      "the new package.")
        package = self.store.download(entry, progress, self._cancel.is_set)
        self._package_status = PackageStatus(busy=True, text="Verifying and unpacking…")
        folder = self.store.unpack(package, entry)
        self.store.prune(entry)
        self._package_status = PackageStatus(busy=True, text="Installing…")
        packages.install_user(folder)                           # as the user, from the verified package
        self.submit(self._check_again)                          # look for the program that is now there
        now = packages.installed_package()
        text = f"{channel.title()} {entry.version} is installed.{offline}"
        commands = packages.Commands("", "")
        if packages.system_setup_needed(now):                   # ISRV-BIN-050: the only step that needs root
            commands = packages.system_commands(folder)
            text += (" Cameras and other USB devices need one more step, which needs administrator rights: "
                     "run the command below in a terminal.")
        return PackageStatus(text=text, folder=str(folder), commands=commands)

    def remove_package(self) -> Future:
        """Remove the user's copy of the package (the root step has its own command)."""
        if self.supervisor.can_stop:
            done: Future = Future()
            self._package_status = PackageStatus(text="Stop the INDI server first, then remove the package.")
            done.set_result(None)
            return done
        future: Future = Future()

        def work() -> None:
            try:
                packages.remove_user()
                self._package_status = PackageStatus(text="The Galileo INDI package is removed.")
                self.submit(self._check_again)
            except packages.PackageError as exc:
                self._package_status = PackageStatus(text=str(exc))
            future.set_result(None)

        self._package_status = PackageStatus(busy=True, text="Removing the package…")
        threading.Thread(target=work, name="indi-packages", daemon=True).start()
        return future
