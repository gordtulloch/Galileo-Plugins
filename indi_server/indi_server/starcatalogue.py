# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The Guide Star Catalog the CCD and guide simulators draw their stars from (ISRV-GSC).

The INDI package holds the ``gsc`` program; the catalog is downloaded only if the user asks. Only the
catalog's data files are taken from the archive: nothing in it is run. The archive is pinned by size and
SHA-256, the same hash the package build pins (``scripts/indi_package/gsc.sh``)."""

from __future__ import annotations

import hashlib
import re
import shutil
import tarfile
import urllib.request
from collections.abc import Callable
from pathlib import Path

URL = "https://github.com/ValNyz/gsc/releases/download/v1.2/gsc-1.2.tar.gz"
SIZE = 235_749_914
SHA256 = "080b8309581a64c12a62bab50255e826019084dab4e169b883650aaa738ab080"
UNPACKED_MB = 300

#: The only members unpacked: the region files and the two index tables ``gsc`` reads. In the archive the
#: tables under ``bin`` are hard links to the real files under ``bin-dos``, so either is accepted.
_WANTED = re.compile(r"^(?:\./)?((?:[NS]\d{4}/\d{4}\.GSC)|(?:bin(?:-dos)?/regions\.(?:bin|ind)))$")
_TABLES = ("bin/regions.bin", "bin/regions.ind")
_MARKER = ".complete"


class CatalogueError(Exception):
    """A download or unpack that could not be completed; the message is for the user."""


def installed(folder: Path) -> bool:
    folder = Path(folder)
    return all((folder / name).is_file() for name in (_MARKER, *_TABLES))


def download(folder: Path, work: Path, progress: Callable[[int, int], None], cancelled: Callable[[], bool]) -> None:
    """Fetch the archive into *work*, check it, and put the catalog in *folder*, replacing what was there."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    archive = work / "gsc-1.2.tar.gz.part"
    digest, done = hashlib.sha256(), 0
    try:
        if not URL.startswith("https://"):
            raise CatalogueError("The catalog address must use https.")
        with urllib.request.urlopen(URL, timeout=30) as reply, archive.open("wb") as out:  # noqa: S310 -- https
            while block := reply.read(1024 * 1024):
                if cancelled():
                    raise CatalogueError("Download cancelled.")
                done += len(block)
                if done > SIZE:
                    break
                digest.update(block)
                out.write(block)
                progress(done, SIZE)
        if done != SIZE or digest.hexdigest() != SHA256:
            raise CatalogueError("The downloaded catalog is not the expected file, so it was not used.")
        unpack(archive, folder, cancelled)
    except (OSError, tarfile.TarError) as exc:
        raise CatalogueError(f"The catalog could not be downloaded: {exc}") from exc
    finally:
        archive.unlink(missing_ok=True)


def unpack(archive: Path, folder: Path, cancelled: Callable[[], bool] = lambda: False) -> None:
    folder = Path(folder)
    staging = folder.with_name(folder.name + ".new")
    shutil.rmtree(staging, ignore_errors=True)
    try:
        found = 0
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar:
                match = _WANTED.match(member.name)
                if match is None or not member.isfile():
                    continue
                if cancelled():
                    raise CatalogueError("Download cancelled.")
                # a path the pattern allows, never the member's own
                target = staging / match.group(1).replace("bin-dos/", "bin/")
                target.parent.mkdir(parents=True, exist_ok=True)
                source = tar.extractfile(member)
                assert source is not None
                with source, target.open("wb") as out:
                    shutil.copyfileobj(source, out)
                found += 1
        if not found or not all((staging / name).is_file() for name in _TABLES):
            raise CatalogueError("The archive does not hold the whole catalog.")
        (staging / _MARKER).write_text("GSC 1.2\n", encoding="utf-8")
        shutil.rmtree(folder, ignore_errors=True)
        staging.rename(folder)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def remove(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)
