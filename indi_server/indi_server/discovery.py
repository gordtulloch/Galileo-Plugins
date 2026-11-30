# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Find the ``indiserver`` to run: the user's own install, or the Galileo package (ISRV-DISC)."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from indi_server.packages import PREFIX

logger = logging.getLogger(__name__)

SYSTEM_DIRS = ("/usr/bin", "/usr/local/bin", "/opt/homebrew/bin")
SERVER_NAME = "indiserver"


@dataclass(frozen=True)
class Install:
    """One INDI install. ``kind`` is ``"system"``, ``"galileo"`` or ``"custom"``."""
    kind: str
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
        label = {"system": "Your own INDI", "galileo": "Galileo INDI package", "custom": "Chosen location"}[self.kind]
        version = f" {self.version}" if self.version else ""
        return f"{label}{version} ({self.server})"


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


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def _executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def find_installs(*, galileo_prefix: Path = PREFIX, system_dirs: Iterable[str] = SYSTEM_DIRS,
                  path_env: str | None = None) -> dict[str, Path]:
    """``{"system": …, "galileo": …}`` for those present. The Galileo package is told apart by where
    its program really is, since its own ``profile.d`` file puts it on ``PATH`` (ISRV-DISC-010)."""
    path_env = os.environ.get("PATH", "") if path_env is None else path_env
    candidates: list[Path] = []
    for folder in [*path_env.split(os.pathsep), *system_dirs]:
        if folder:
            candidates.append(Path(folder) / SERVER_NAME)
    found: dict[str, Path] = {}
    for candidate in candidates:
        if _executable(candidate) and not _is_under(candidate, galileo_prefix):
            found["system"] = candidate
            break
    packaged = galileo_prefix / "bin" / SERVER_NAME
    if _executable(packaged):
        found["galileo"] = packaged
    return found


def custom_server(location: str) -> Path | None:
    """*location* may name the program or the folder holding it."""
    if not location.strip():
        return None
    path = Path(location.strip()).expanduser()
    if path.is_dir():
        path = path / SERVER_NAME
    if _executable(path):
        return path
    found = shutil.which(str(path))
    return Path(found) if found else None


def choose(source: str, override_path: str, *, versions=read_version, **search) -> Install | None:
    """The install to use. ``auto`` prefers the user's own, then the Galileo package (ISRV-DISC-020)."""
    if source == "custom":
        server = custom_server(override_path)
        return Install("custom", server, versions(server)) if server else None
    found = find_installs(**search)
    order = ("system", "galileo") if source == "auto" else (source,)
    for kind in order:
        if kind in found:
            return Install(kind, found[kind], versions(found[kind]))
    return None
