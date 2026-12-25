# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""ISRV-GSC -- the simulators' star catalog (TC-ISRV-GSC)."""

from __future__ import annotations

import hashlib
import io
import tarfile

import pytest

from indi_server import discovery, starcatalogue, supervisor as sv
from indi_server.settings import Settings


def tc(number):
    return pytest.mark.requirement(f"TC-ISRV-{number}")


def archive_bytes() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in ("./N0000/0001.GSC", "./bin-dos/regions.bin", "./bin-dos/regions.ind", "./bin/gsc.exe",
                     "./src/gsc.c", "../../escape.GSC"):
            info = tarfile.TarInfo(name)
            info.size = 4
            tar.addfile(info, io.BytesIO(b"data"))
        for table in ("regions.bin", "regions.ind"):        # as in the real archive
            link = tarfile.TarInfo(f"./bin/{table}")
            link.type, link.linkname = tarfile.LNKTYPE, f"./bin-dos/{table}"
            tar.addfile(link)
    return buf.getvalue()


@pytest.fixture
def served(monkeypatch):
    data = archive_bytes()
    monkeypatch.setattr(starcatalogue, "SIZE", len(data))
    monkeypatch.setattr(starcatalogue, "SHA256", hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(starcatalogue.urllib.request, "urlopen", lambda url, timeout=0: io.BytesIO(data))
    return data


@tc("GSC-010")
def test_tc_isrv_gsc_010_only_the_data_files_are_unpacked(tmp_path, served):
    """ISRV-GSC-010 / -020"""
    folder = tmp_path / "gsc"
    seen = []
    starcatalogue.download(folder, tmp_path / "work", lambda d, t: seen.append((d, t)), lambda: False)
    assert starcatalogue.installed(folder) and seen[-1] == (len(served), len(served))
    assert sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()) == [
        ".complete", "N0000/0001.GSC", "bin/regions.bin", "bin/regions.ind"]
    assert not (tmp_path.parent / "escape.GSC").exists() and not list((tmp_path / "work").iterdir())
    (folder / "bin" / "regions.bin").unlink()           # what 0.4.0 left: not usable, so offered again
    assert not starcatalogue.installed(folder)
    starcatalogue.remove(folder)
    assert not starcatalogue.installed(folder)


@tc("GSC-020")
@pytest.mark.parametrize("fault", ["hash", "cancel"])
def test_tc_isrv_gsc_020_a_wrong_or_cancelled_download_is_not_used(tmp_path, served, monkeypatch, fault):
    if fault == "hash":
        monkeypatch.setattr(starcatalogue, "SHA256", "0" * 64)
    with pytest.raises(starcatalogue.CatalogueError):
        starcatalogue.download(tmp_path / "gsc", tmp_path / "work", lambda d, t: None, lambda: fault == "cancel")
    assert not (tmp_path / "gsc").exists() and not list((tmp_path / "work").iterdir())


@tc("GSC-030")
def test_tc_isrv_gsc_030_the_server_is_told_where_the_catalog_is(tmp_path, bin_dir, system, clock, store_values,
                                                                  monkeypatch):
    monkeypatch.delenv("GSCDAT", raising=False)
    sup = sv.Supervisor(Settings(store_values), fifo=tmp_path / "f", log=tmp_path / "l", system=system, clock=clock,
                        find_install=lambda: discovery.Install(bin_dir / "indiserver"), star_catalogue=tmp_path / "gsc")
    sup.start()
    assert system.env["GSCDAT"] == str(tmp_path / "gsc")
