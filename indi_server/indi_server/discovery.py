# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Find the ``indiserver`` to run: the user's own install, or the Galileo package (ISRV-DISC)."""

from __future__ import annotations

import logging
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from indi_server.packages import PREFIX

logger = logging.getLogger(__name__)

SERVER_NAME = "indiserver"


@dataclass(frozen=True)
class Install:
    """The Galileo INDI package as installed on this computer."""
    server: Path
    version: str = ""
    local_socket: bool = False      # the server opens a local socket, whose path -u changes

    @property
    def bin_dir(self) -> Path:
        return self.server.parent

    @property
    def data_dir(self) -> Path:
        """Where the driver description XML lives."""
        return self.server.parent.parent / "share" / "indi"

    def describe(self) -> str:
        return f"Galileo INDI package {self.version}".strip()


def parse_version(usage: str) -> str:
    match = (re.search(r"INDI Library:?\s*v?(\d+\.\d+\.\d+)", usage)
             or re.search(r"Code\s+v?(\d+\.\d+\.\d+)", usage))
    return match.group(1) if match else ""


def takes_socket_path(usage: str) -> bool:
    """Whether the usage text lists ``-u`` (only builds with INDI's shared memory have it, as on Linux)."""
    return re.search(r"^\s*-u\s", usage, re.MULTILINE) is not None


def read_usage(server: Path) -> str:
    """``indiserver`` prints its version and options with its usage text."""
    try:
        result = subprocess.run([str(server), "-h"], capture_output=True, text=True,  # noqa: S603
                                timeout=5, check=False, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout + result.stderr


def find_install(*, prefix: Path = PREFIX, usage=read_usage) -> Install | None:
    """The Galileo INDI package, if it is installed (ISRV-DISC-010)."""
    server = prefix / "bin" / SERVER_NAME
    if server.is_file() and os.access(server, os.X_OK):
        text = usage(server)
        return Install(server, parse_version(text), takes_socket_path(text))
    return None
