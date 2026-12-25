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

from indi_server import packages, starcatalogue
from indi_server.catalogue import Driver, load, valid_driver_name
from indi_server.settings import Settings
from indi_server.supervisor import ADOPTED, RUNNING, STARTING, STOPPED, Supervisor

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
    pier: str = ""                       # the Pier's key
    pier_name: str = ""
    shared: tuple[tuple[str, str], ...] = ()     # (driver, other Pier's name) selected on both


@dataclass(frozen=True)
class CatalogueStatus:
    busy: bool = False
    text: str = ""          # the outcome of the last action
    done: int = 0
    total: int = 0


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
    """One supervisor per Pier (ISRV-PIER), all owned by one thread. Every action takes a Pier key and defaults
    to the Pier selected in the top bar."""

    def __init__(self, settings: Settings, make_supervisor: Callable[[str], Supervisor], store: packages.PackageStore,
                 host: packages.Host | None = None) -> None:
        self.settings = settings
        self.store = store
        self._make = make_supervisor
        self._host = host
        self._queue: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self.supervisors: dict[str, Supervisor] = {}       # changed only on the service thread
        self.current = ""
        self._names: dict[str, str] = {}
        self._snapshots: dict[str, Snapshot] = {}
        self._catalogue: tuple[str, list[Driver]] = ("", [])
        self._package_status = PackageStatus()
        self._cancel = threading.Event()
        self._checked: dict[str, tuple[float, tuple[str, ...], str]] = {}   # running drivers, problem
        self.catalogue_dir: Path | None = None                 # the star catalog's folder, set by the plugin
        self.catalogue_work: Path | None = None
        self._catalogue_status = CatalogueStatus()
        self._catalogue_cancel = threading.Event()
        self.current_pier: Callable[[], Any] | None = None      # set by the plugin
        self.all_piers: Callable[[], Any] | None = None

    # -- Piers ----------------------------------------------------------------------------

    def follow(self) -> str:
        """Note which Piers there are and which is selected (ISRV-PIER-010). Called from the UI thread.
        Returns the selected Pier's key."""
        piers = tuple(self.all_piers() if self.all_piers else ())
        selected = self.current_pier() if self.current_pier else None
        names = {self._key(p): p.name for p in piers}
        if selected is not None:
            names.setdefault(self._key(selected), selected.name)
        if not names:
            names = {"": ""}
        current = self._key(selected) if selected is not None else next(iter(names))
        if names != self._names or current != self.current or not self.supervisors:
            self.set_piers(names, current)
        return self.current

    @staticmethod
    def _key(pier: Any) -> str:
        return getattr(pier, "key", "") or pier.name        # an older Galileo gives no key

    def set_piers(self, names: dict[str, str], current: str) -> None:
        self._names = dict(names)
        self.current = current
        self.submit(lambda: self._sync(self._names))

    def _sync(self, names: dict[str, str]) -> None:
        for old, new in self.settings.assign([k for k in names if k]).items():
            if old in self.supervisors:
                supervisor = self.supervisors[new] = self.supervisors.pop(old)
                supervisor.settings.key = new
        keys = [k for k in names if k] or [""]
        for gone in [k for k in self.supervisors if k not in keys]:     # its Pier was deleted
            supervisor = self.supervisors.pop(gone)
            if supervisor.can_stop:
                supervisor.stop()
            self._snapshots.pop(gone, None)
            self._checked.pop(gone, None)
        for key in keys:
            if key not in self.supervisors:
                self.supervisors[key] = self._make(key)
                self.supervisors[key].check()

    def pier_name(self, key: str) -> str:
        return self._names.get(key, "")

    def supervisor(self, key: str | None = None) -> Supervisor:
        return self.supervisors[self.current if key is None else key]

    def server_for(self, key: str) -> tuple[str, int] | None:
        """The server running for the Pier *key*, for Galileo's Equipment pages (ISRV-PIER-050)."""
        snap = self._snapshots.get(key)
        if snap is None or snap.state not in (STARTING, RUNNING, ADOPTED):
            return None
        return "localhost", snap.port

    def set_port(self, port: int, key: str | None = None) -> str:
        """Give the Pier's server *port*. Returns a problem, or ``""`` (ISRV-PIER-020)."""
        key = self.current if key is None else key
        other = self.settings.port_owner(port, but=key)
        if other is not None:
            return f"Port {port} is already used by the server of Pier “{self.pier_name(other)}”."
        self.settings.set_pier(key, "port", port)
        self.submit(self._check_again)
        return ""

    def any_running(self) -> bool:
        return any(s.can_stop for s in list(self.supervisors.values()))

    # -- the supervisor thread ------------------------------------------------------------

    def begin(self) -> None:
        """Look for running servers, start them if asked to, and watch them (ISRV-PROC-010/020)."""
        if self._thread is not None:
            return
        self._stopping.clear()
        self._thread = threading.Thread(target=self._run, name="indi-server", daemon=True)
        self._thread.start()
        self.follow()
        self.submit(self._first_look)

    def _first_look(self) -> None:
        auto = self.settings.get("auto_start")
        for supervisor in list(self.supervisors.values()):
            settings = supervisor.settings
            # A Pier with no drivers chosen gets no server of its own, except the first.
            wanted = bool(settings.get("drivers")) or not settings.own_home
            if not supervisor.check() and auto and wanted:
                supervisor.start()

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
                    for supervisor in self.supervisors.values():
                        supervisor.tick()
                    self._take_snapshots()
                except Exception:           # a fault here must not stop Galileo or the thread
                    logger.exception("INDI server supervision failed")

    def _do(self, work: Callable[[], Any], future: Future) -> None:
        try:
            result = work()
            self._take_snapshots(force=True)        # visible before the caller hears it is done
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

    def start_server(self, key: str | None = None) -> Future:
        key = self.current if key is None else key
        return self.submit(lambda: self.supervisors[key].start())

    def stop_server(self, key: str | None = None) -> Future:
        key = self.current if key is None else key
        return self.submit(lambda: self.supervisors[key].stop())

    def stop_all(self) -> Future:
        return self.submit(lambda: [s.stop() for s in self.supervisors.values() if s.can_stop])

    def check_again(self) -> Future:
        return self.submit(self._check_again)

    def _check_again(self) -> None:
        self._catalogue = ("", [])
        for supervisor in self.supervisors.values():
            supervisor.check()

    def set_driver(self, name: str, wanted: bool, key: str | None = None) -> Future:
        key = self.current if key is None else key
        return self.submit(lambda: self.supervisors[key].set_driver(name, wanted))

    def set_drivers(self, names: list[str], wanted: bool, key: str | None = None) -> Future:
        """Select or deselect several at once; the result is the problems, one per line."""
        key = self.current if key is None else key

        def work() -> str:
            supervisor = self.supervisors[key]
            problems = [supervisor.set_driver(n, wanted) for n in names if valid_driver_name(n)]
            problems += [f"Not a driver name: {n!r}" for n in names if not valid_driver_name(n)]
            return "\n".join(dict.fromkeys(p for p in problems if p))

        return self.submit(work)

    def busy_devices(self, key: str | None = None) -> Future:
        """Connected, busy devices on the Pier's running server (ISRV-PROC-070)."""
        key = self.current if key is None else key

        def work() -> list[str]:
            supervisor = self.supervisors[key]
            return supervisor.system.busy_devices(supervisor.port) if supervisor.is_up else []

        return self.submit(work)

    def shutdown(self) -> None:
        """Galileo is closing, or the plugin is disabled or removed (ISRV-NFR-010)."""
        self._cancel.set()
        self._catalogue_cancel.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            self._stopping.set()
            self._queue.put((None, None))
            thread.join(timeout=20)
        for supervisor in list(self.supervisors.values()):
            try:
                supervisor.release()
            except Exception:
                logger.exception("Could not stop an INDI server")
        self._take_snapshots(force=True)

    # -- snapshots ------------------------------------------------------------------------

    def _take_snapshots(self, force: bool = False) -> None:
        chosen = {key: s.settings.get("drivers") for key, s in self.supervisors.items()}
        for key, sup in self.supervisors.items():
            checked, running, problem = self._checked.get(key, (0.0, (), ""))
            if force or time.monotonic() - checked >= 3:
                running, problem = tuple(sup.running_drivers()), sup.driver_problem()
                self._checked[key] = (time.monotonic(), running, problem)
            install = sup.install
            self._snapshots[key] = Snapshot(
                state=sup.state, message=sup.message, port=sup.port if sup.is_up else sup.settings.get("port"),
                source=install.describe() if install else "The Galileo INDI package is not installed",
                has_install=install is not None, data_dir=str(install.data_dir) if install else "",
                can_start=sup.can_start, can_stop=sup.can_stop, owned=sup.owned,
                driver_problem=problem, running=running, selected=tuple(chosen[key]), missing=tuple(sup.missing),
                log=tuple(sup.log.lines), log_revision=sup.log.revision,
                pier=key, pier_name=self.pier_name(key),
                shared=tuple((d, self.pier_name(other)) for d in chosen[key]
                             for other, theirs in chosen.items() if other != key and d in theirs),
            )

    def snapshot(self, key: str | None = None) -> Snapshot:
        return self._snapshots.get(self.current if key is None else key, Snapshot())

    def drivers(self) -> list[Driver]:
        """The catalogue of the installed package, read once per source."""
        data_dir = self.snapshot().data_dir
        if not data_dir:
            return []
        if self._catalogue[0] != data_dir:
            self._catalogue = (data_dir, load(Path(data_dir)))
        return self._catalogue[1]

    # -- the simulators' star catalog (ISRV-GSC) ------------------------------------------

    def catalogue_status(self) -> CatalogueStatus:
        return self._catalogue_status

    def catalogue_installed(self) -> bool:
        return self.catalogue_dir is not None and starcatalogue.installed(self.catalogue_dir)

    def has_gsc(self) -> bool:
        """Whether the installed package has the program that reads the catalog."""
        supervisor = self.supervisors.get(self.current)
        install = supervisor.install if supervisor else None
        return install is not None and (install.bin_dir / "gsc").is_file()

    def cancel_catalogue(self) -> None:
        self._catalogue_cancel.set()

    def download_catalogue(self) -> Future:
        return self._catalogue_task(remove=False)

    def remove_catalogue(self) -> Future:
        return self._catalogue_task(remove=True)

    def _catalogue_task(self, *, remove: bool) -> Future:
        future: Future = Future()
        folder, work_dir = self.catalogue_dir, self.catalogue_work
        if self._catalogue_status.busy or folder is None or work_dir is None:
            future.set_result(None)
            return future
        self._catalogue_cancel.clear()
        self._catalogue_status = CatalogueStatus(busy=True)

        def progress(done: int, total: int) -> None:
            self._catalogue_status = CatalogueStatus(busy=True, done=done, total=total)

        def work() -> None:
            text = ""
            try:
                if remove:
                    starcatalogue.remove(folder)
                else:
                    starcatalogue.download(folder, work_dir, progress, self._catalogue_cancel.is_set)
            except starcatalogue.CatalogueError as exc:
                text = str(exc)
            except Exception as exc:
                logger.exception("Star catalog work failed")
                text = f"Something went wrong: {exc}"
            self._catalogue_status = CatalogueStatus(text=text)
            future.set_result(None)

        threading.Thread(target=work, name="indi-star-catalogue", daemon=True).start()
        return future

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

        if self.any_running():                                  # ISRV-BIN-100: their programs are about to be replaced
            return PackageStatus(text="An INDI server is running. Stop it, then download again to install "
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
        if self.any_running():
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
