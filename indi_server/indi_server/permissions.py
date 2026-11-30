# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Linux group membership needed for serial and USB devices (ISRV-PERM-010)."""

from __future__ import annotations

import sys

from indi_server.packages import root_commands

GROUPS = ("dialout", "plugdev")


def _groups() -> tuple[set[str], set[str], str]:
    """``(groups on this system, groups of this process, user name)``."""
    import getpass
    import grp
    import os
    every = {g.gr_name for g in grp.getgrall()}
    mine = set()
    for gid in os.getgroups():
        try:
            mine.add(grp.getgrgid(gid).gr_name)
        except KeyError:
            continue
    return every, mine, getpass.getuser()


def advice(probe=None, platform: str = sys.platform) -> str:
    """The message and command to show, or ``""``. Nothing is run."""
    if not platform.startswith("linux"):
        return ""
    try:
        every, mine, user = (probe or _groups)()
    except (ImportError, OSError, KeyError):
        return ""
    missing = [g for g in GROUPS if g in every and g not in mine]
    if not missing or user == "root":
        return ""
    commands = root_commands(["usermod", "-aG", ",".join(missing), user])
    return (f"Your user is not in: {', '.join(missing)}. Serial or USB devices may not open. "
            f"Run this, then log out and in:\n{commands.sudo or commands.root}")
