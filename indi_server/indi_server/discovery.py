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


def read_version(server: Path) -> str:
    """``indiserver`` prints its version with its usage text."""
    try:
        result = subprocess.run([str(server), "-h"], capture_output=True, text=True,  # noqa: S603
                                timeout=5, check=False, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return ""
    return parse_version(result.stdout + result.stderr)


def find_install(*, prefix: Path = PREFIX, versions=read_version) -> Install | None:
    """The Galileo INDI package, if it is installed (ISRV-DISC-010)."""
    server = prefix / "bin" / SERVER_NAME
    if server.is_file() and os.access(server, os.X_OK):
        return Install(server, versions(server))
    return None
