# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Shared fixtures for the indi_server plugin test suite. ``galileo`` must be importable (run with the
Galileo repository's environment). Nothing here needs INDI, Linux or the network."""

from __future__ import annotations

import io
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def pytest_configure(config):
    config.addinivalue_line("markers", "requirement(id): RTM test-case ID this test implements")
    config.addinivalue_line("markers", "priority(level): MVP, P2, or P3")


class FakeStore(dict):
    """Stands in for galileo.plugins.PluginSettings."""

    def set(self, key, value):
        self[key] = list(value) if isinstance(value, list) else value
        return True


class FakeProcess:
    def __init__(self, pid):
        self.pid = pid
        self.code = None

    def poll(self):
        return self.code


class FakeSystem:
    """The operating system as the supervisor sees it."""

    def __init__(self):
        self.answer = "free"
        self.opens = True           # whether a spawned server opens its port
        self.server_list = []
        self.spawned: list[list[str]] = []
        self.processes: list[FakeProcess] = []
        self.written: list[tuple[str, str]] = []
        self.stopped: list[int] = []
        self.live_pids: set[int] = set()
        self.problem = ""
        self.busy: list[str] = []

    def probe(self, port):
        return self.answer

    def servers(self, port):
        return list(self.server_list)

    def process_fifo(self, process):
        argv = list(process.argv)
        return argv[argv.index("-f") + 1] if "-f" in argv else ""

    def drivers_of(self, pid):
        return []

    def alive(self, pid):
        return pid in self.live_pids

    def port_open(self, port):
        return self.opens

    def busy_devices(self, port):
        return list(self.busy)

    def make_fifo(self, path):
        pass

    def fifo_problem(self, path):
        return self.problem if path else "The server was started without a control FIFO."

    def write_fifo(self, path, line):
        self.written.append((path, line))

    def spawn(self, argv, env, log):
        self.spawned.append(list(argv))
        self.env = env
        process = FakeProcess(1000 + len(self.spawned))
        self.processes.append(process)
        self.live_pids.add(process.pid)
        return process

    def stop(self, process, timeout=5.0):
        self.stopped.append(process.pid)
        process.code = 0
        self.live_pids.discard(process.pid)

    def stop_pid(self, pid, timeout=5.0):
        self.stopped.append(pid)
        self.live_pids.discard(pid)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


@pytest.fixture
def system():
    return FakeSystem()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store_values():
    return FakeStore()


@pytest.fixture
def bin_dir(tmp_path) -> Path:
    """A pretend INDI install: a server, two drivers and their description file."""
    folder = tmp_path / "indi" / "bin"
    folder.mkdir(parents=True)
    suffix = ".exe" if os.name == "nt" else ""
    for name in ("indiserver", "indi_simulator_ccd", "indi_simulator_telescope"):
        path = folder / (name + suffix)
        path.write_text("#!/bin/sh\n")
        path.chmod(0o755)
    share = tmp_path / "indi" / "share" / "indi"
    share.mkdir(parents=True)
    (share / "drivers.xml").write_text(
        '<driversList>'
        '<devGroup group="Telescopes"><device label="Telescope Simulator">'
        '<driver name="Telescope Simulator">indi_simulator_telescope</driver></device></devGroup>'
        '<devGroup group="CCDs"><device label="CCD Simulator">'
        '<driver name="CCD Simulator">indi_simulator_ccd</driver></device>'
        '<device label="Guide Simulator"><driver>indi_simulator_ccd</driver></device>'
        '<device label="Bad"><driver>rm -rf /</driver></device></devGroup>'
        '</driversList>')
    (share / "broken.xml").write_text("<driversList>")
    return folder
