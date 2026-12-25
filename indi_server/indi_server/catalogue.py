# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The driver list, from INDI's driver description XML (ISRV-DRV-010, -040)."""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

SIMULATORS = ("indi_simulator_telescope", "indi_simulator_ccd", "indi_simulator_focus", "indi_simulator_wheel")

# What may be written to the server's FIFO as a driver: a program name, or a remote "device@host:port".
# Anything with a space or newline could smuggle in another command, so it is refused.
_NAME_RE = re.compile(r"^[A-Za-z0-9_.+-]+(@[A-Za-z0-9_.-]+(:\d{1,5})?)?$")


def valid_driver_name(name: str) -> bool:
    return bool(_NAME_RE.match(name)) and not name.startswith("-")


@dataclass
class Driver:
    executable: str
    group: str
    labels: list[str] = field(default_factory=list)     # every device this program serves
    name: str = ""                                       # INDI's own name for the driver
    groups: dict[str, str] = field(default_factory=dict)  # device label -> category

    @property
    def title(self) -> str:
        if self.name in self.labels:
            return self.name
        if not self.labels:
            return self.executable
        more = f" (+{len(self.labels) - 1} more)" if len(self.labels) > 1 else ""
        return f"{self.labels[0]}{more}"

    def matches(self, text: str) -> bool:
        wanted = text.strip().lower()
        return not wanted or any(wanted in value.lower() for value in (self.executable, self.group, *self.labels))


def load(data_dir: Path) -> list[Driver]:
    """Every driver described under *data_dir*, one entry per program. A missing folder or a bad file
    is skipped: the user can still type a driver's name."""
    drivers: dict[str, Driver] = {}
    try:
        files = sorted(Path(data_dir).glob("*.xml"))
    except OSError:
        return []
    for path in files:
        if path.name.endswith("_sk.xml"):           # skeleton property files, not driver lists
            continue
        try:
            root = ET.parse(path).getroot()  # noqa: S314 -- installed with the drivers it describes
        except (ET.ParseError, OSError) as exc:
            logger.warning("Skipping driver description %s: %s", path, exc)
            continue
        for group in root.iter("devGroup"):
            for device in group.iter("device"):
                node = device.find("driver")
                executable = (node.text or "").strip() if node is not None else ""
                if not valid_driver_name(executable) or "@" in executable:
                    continue
                entry = drivers.setdefault(executable, Driver(executable, group.get("group") or "Other"))
                label = (device.get("label") or "").strip()
                entry.name = entry.name or (node.get("name") or "").strip()
                if label and label not in entry.labels:
                    entry.labels.append(label)
                    entry.groups[label] = group.get("group") or "Other"
    return sorted(drivers.values(), key=lambda d: (d.group.lower(), d.title.lower()))


def grouped(drivers: Iterable[Driver], search: str = "") -> dict[str, list[Driver]]:
    groups: dict[str, list[Driver]] = {}
    for driver in drivers:
        if driver.matches(search):
            groups.setdefault(driver.group, []).append(driver)
    return groups


def devices(drivers: Iterable[Driver], search: str = "") -> dict[str, list[tuple[str, Driver]]]:
    """``category -> [(device name, its driver)]``, every device by name as Ekos lists them: one program
    often serves several (the telescope simulator's also runs real mounts)."""
    wanted = search.strip().lower()
    found: dict[str, list[tuple[str, Driver]]] = {}
    for driver in drivers:
        for label in driver.labels or [driver.executable]:
            group = driver.groups.get(label, driver.group)
            if not wanted or any(wanted in value.lower() for value in (label, group, driver.executable)):
                found.setdefault(group, []).append((label, driver))
    return {group: sorted(rows, key=lambda row: row[0].lower())
            for group, rows in sorted(found.items(), key=lambda item: item[0].lower())}
