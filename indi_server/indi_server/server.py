# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Dealing with an ``indiserver`` on this computer: its port, process, control FIFO and devices.

:class:`System` gathers everything that touches the operating system, so the supervisor can be tested
with a stand-in."""

from __future__ import annotations

import contextlib
import errno
import logging
import os
import signal
import socket
import stat
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

HOST = "127.0.0.1"
DEFAULT_PORT = 7624
GET_PROPERTIES = b'<getProperties version="1.7"/>\n'


@dataclass(frozen=True)
class Process:
    pid: int
    ppid: int
    argv: tuple[str, ...]

    @property
    def name(self) -> str:
        return os.path.basename(self.argv[0]) if self.argv else ""


def parse_server_args(argv: Sequence[str]) -> tuple[int, str]:
    """``(port, fifo)`` from an ``indiserver`` command line; flags may be clustered (``-vp 7625``)."""
    port, fifo = DEFAULT_PORT, ""
    args = list(argv[1:])
    index = 0
    takes_value = set("pfdmrulPsq")
    while index < len(args):
        arg = args[index]
        index += 1
        if len(arg) < 2 or not arg.startswith("-"):
            continue
        for position, flag in enumerate(arg[1:], start=1):
            if flag not in takes_value:
                continue
            value = arg[position + 1:]
            if not value and index < len(args):
                value, index = args[index], index + 1
            if flag == "p" and value.isdigit():
                port = int(value)
            elif flag == "f":
                fifo = value
            break
    return port, fifo


def _read_indi(conn: socket.socket, quiet: float, limit: float) -> bytes:
    """What the server sends until it goes quiet, up to *limit* seconds."""
    data = b""
    end = time.monotonic() + limit
    conn.settimeout(quiet)
    while time.monotonic() < end and len(data) < 8 * 1024 * 1024:
        try:
            block = conn.recv(65536)
        except TimeoutError:
            break
        if not block:
            break
        data += block
    return data


def busy_devices_from_xml(data: bytes) -> list[str]:
    """Connected devices with any property in the Busy state, from a ``getProperties`` reply."""
    parser: ET.XMLPullParser = ET.XMLPullParser(["end"])
    connected: set[str] = set()
    busy: set[str] = set()
    try:
        parser.feed(b"<indi>")
        parser.feed(data)
        for item in parser.read_events():
            element = item[-1]
            if not isinstance(element, ET.Element) or not element.tag.endswith("Vector"):
                continue
            device = element.get("device") or ""
            if element.get("state") == "Busy":
                busy.add(device)
            if element.get("name") == "CONNECTION":
                for child in element:
                    if child.get("name") == "CONNECT" and (child.text or "").strip() == "On":
                        connected.add(device)
    except ET.ParseError:
        logger.debug("Incomplete reply while looking for busy devices", exc_info=True)
    return sorted(connected & busy)


class System:
    """The real operating system."""

    proc_root = Path("/proc")

    # -- processes ----------------------------------------------------------------------

    def processes(self) -> list[Process]:
        if self.proc_root.is_dir() and sys.platform.startswith("linux"):
            return self._from_proc()
        return self._from_ps()

    def _from_proc(self) -> list[Process]:
        found = []
        for entry in self.proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                argv = tuple(a.decode(errors="replace") for a in (entry / "cmdline").read_bytes().split(b"\0") if a)
                status = (entry / "stat").read_text(errors="replace")
                ppid = int(status.rpartition(")")[2].split()[1])
            except (OSError, ValueError, IndexError):
                continue
            if argv:
                found.append(Process(int(entry.name), ppid, argv))
        return found

    def _from_ps(self) -> list[Process]:
        """macOS: arguments containing spaces cannot be told apart here."""
        try:
            output = subprocess.run(["ps", "-axo", "pid=,ppid=,command="], capture_output=True,  # noqa: S607
                                    text=True, timeout=10, check=True).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        found = []
        for line in output.splitlines():
            fields = line.split()
            if len(fields) >= 3 and fields[0].isdigit() and fields[1].isdigit():
                found.append(Process(int(fields[0]), int(fields[1]), tuple(fields[2:])))
        return found

    def servers(self, port: int) -> list[Process]:
        return [p for p in self.processes() if p.name == "indiserver" and parse_server_args(p.argv)[0] == port]

    def drivers_of(self, pid: int) -> list[str]:
        """The driver programs the server is running (its child processes)."""
        return sorted({p.name for p in self.processes() if p.ppid == pid and p.name != "indiserver"})

    def process_fifo(self, process: Process) -> str:
        """The server's control FIFO as an absolute path, or ``""``."""
        fifo = parse_server_args(process.argv)[1]
        if not fifo or os.path.isabs(fifo):
            return fifo
        try:
            return os.path.join(os.readlink(self.proc_root / str(process.pid) / "cwd"), fifo)
        except OSError:
            return ""

    def alive(self, pid: int) -> bool:
        return any(p.pid == pid and p.name == "indiserver" for p in self.processes())

    # -- port ---------------------------------------------------------------------------

    def port_open(self, port: int) -> bool:
        try:
            with socket.create_connection((HOST, port), timeout=1):
                return True
        except OSError:
            return False

    def probe(self, port: int) -> str:
        """``"free"``, ``"indi"``, ``"silent"`` (connected, nothing said: a server with no drivers
        says nothing) or ``"other"``."""
        try:
            with socket.create_connection((HOST, port), timeout=2) as conn:
                conn.sendall(GET_PROPERTIES)
                data = _read_indi(conn, quiet=1.0, limit=2.0).lstrip()
        except OSError:
            return "free"
        if not data:
            return "silent"
        return "indi" if data.startswith((b"<def", b"<set", b"<message", b"<del", b"<new", b"<get")) else "other"

    def busy_devices(self, port: int) -> list[str]:
        try:
            with socket.create_connection((HOST, port), timeout=2) as conn:
                conn.sendall(GET_PROPERTIES)
                return busy_devices_from_xml(_read_indi(conn, quiet=0.6, limit=4.0))
        except OSError:
            return []

    # -- FIFO ---------------------------------------------------------------------------

    def make_fifo(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        os.mkfifo(path, 0o600)

    def fifo_problem(self, path: str) -> str:
        """Why drivers cannot be managed through *path*, or ``""``."""
        if not path:
            return "The server was started without a control FIFO."
        try:
            mode = os.stat(path).st_mode
        except OSError:
            return f"The control FIFO {path} was not found."
        if not stat.S_ISFIFO(mode):
            return f"{path} is not a FIFO."
        if not os.access(path, os.W_OK):
            return f"You may not write to the control FIFO {path}."
        return ""

    def write_fifo(self, path: str, line: str) -> None:
        """Send one command. Opening without blocking fails at once if no server is reading."""
        try:
            handle = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        except OSError as exc:
            if exc.errno == errno.ENXIO:
                raise OSError(f"no server is reading {path}") from exc
            raise
        try:
            os.write(handle, (line + "\n").encode())
        finally:
            os.close(handle)

    # -- starting and stopping ----------------------------------------------------------

    def spawn(self, argv: Sequence[str], env: dict[str, str], log: Path) -> subprocess.Popen:
        """In a new session, writing to a file rather than a pipe, so a server left running survives
        Galileo (ISRV-PROC-040)."""
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("ab") as handle:
            return subprocess.Popen(  # noqa: S603 -- our own argv, no shell
                list(argv), stdin=subprocess.DEVNULL, stdout=handle, stderr=subprocess.STDOUT,
                env=env, start_new_session=True, cwd=str(Path.home()),
            )

    def stop(self, process: subprocess.Popen, timeout: float = 5.0) -> None:
        """Ask, then insist (ISRV-PROC-030); then end any driver the server left behind."""
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout)
        self._end_group(process.pid)

    @staticmethod
    def _end_group(pgid: int) -> None:
        """A server we start leads its own process group, holding its drivers. One left running would
        keep its USB device busy."""
        if not hasattr(os, "killpg") or pgid <= 1:
            return
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pgid, signal.SIGTERM)

    def stop_pid(self, pid: int, timeout: float = 5.0) -> None:
        """Stop a server started by an earlier Galileo, which is not our child."""
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if not self.alive(pid):
                return
            time.sleep(0.1)
        if self.alive(pid):
            os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        self._end_group(pid)
