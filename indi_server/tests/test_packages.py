# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""ISRV -- the signed index, download, verification and commands (TC-ISRV-BIN)."""

from __future__ import annotations

import hashlib
import io
import json
import shlex
import shutil
import subprocess
import tarfile
import types
from pathlib import Path

import pytest
from conftest import Response

from indi_server import packages
from indi_server.packages import Entry, Host, Index, PackageError, PackageStore
from indi_server.service import Service
from indi_server.settings import Settings

pytestmark = pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="ssh-keygen needed")

HOST = Host("linux", "ubuntu", "26.04", "amd64")
URL = "https://example.test/indi/index.json"
NAME = "galileo-indi-linux_x64-stable"


def tc(number):
    return pytest.mark.requirement(f"TC-ISRV-{number}")


def _key(folder: Path, name: str) -> tuple[Path, Path]:
    key = folder / name
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    signers = folder / f"{name}.signers"
    kind, blob = key.with_suffix(".pub").read_text().split()[:2]
    signers.write_text(f'galileo-indi namespaces="galileo-indi-index" {kind} {blob}\n')
    return key, signers


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    return _key(tmp_path_factory.mktemp("key"), "signing")


def make_package(*members: tuple[str, bytes], symlink: str = "") -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, data in members or ((f"{NAME}/install.sh", b"#!/bin/sh\n"), (f"{NAME}/payload.tar", b"p"),
                                      (f"{NAME}/system.tar", b"s")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        if symlink:
            info = tarfile.TarInfo(symlink)
            info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
            archive.addfile(info)
    return buffer.getvalue()


def bundle(data: bytes, **changes) -> dict:
    """An index entry for the linux_x64 slot of its channel, unless *changes* say otherwise."""
    channel = changes.get("channel", "stable")
    slot = changes.get("slot", f"linux_x64-{'stable' if channel == 'stable' else 'latest'}")
    name = f"galileo-indi-{slot}"
    entry = {"channel": "stable", "version": "2.2.5", "build": "202611290000", "platform": "linux",
             "os": "ubuntu-26.04", "arch": "amd64", "slot": slot, "file": f"{name}.tar.gz", "size": len(data),
             "sha256": hashlib.sha256(data).hexdigest(), "path": f"{slot}/{name}.tar.gz"}
    return entry | changes


class Web:
    """The package server: URL -> bytes, signed with the test key."""

    def __init__(self, tmp_path: Path, key: Path):
        self.tmp, self.key = tmp_path, key
        self.files: dict[str, bytes] = {}
        self.fetched: list[str] = []
        self.down = False

    def publish(self, bundles: list[dict], serial: int = 10, package: bytes | None = None):
        index = json.dumps({"schema": 1, "serial": serial, "bundles": bundles}).encode()
        path = self.tmp / "to_sign"
        path.write_bytes(index)
        Path(f"{path}.sig").unlink(missing_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", str(self.key), "-n", "galileo-indi-index", str(path)],
                       check=True)
        self.files[URL], self.files[URL + ".sig"] = index, Path(f"{path}.sig").read_bytes()
        if package is not None:
            self.files[f"https://example.test/indi/{bundles[0]['path']}"] = package

    def __call__(self, url):
        self.fetched.append(url)
        if self.down:
            raise OSError("unreachable")
        return Response(self.files[url])


@pytest.fixture
def web(tmp_path, keys):
    return Web(tmp_path, keys[0])


@pytest.fixture
def store(tmp_path, keys, web):
    serial = [0]
    store = PackageStore(tmp_path / "cache", get_serial=lambda: serial[0],
                         set_serial=lambda v: serial.__setitem__(0, v), index_url=lambda: URL,
                         signers=keys[1], opener=web)
    store.serial = serial
    return store


@tc("BIN-110")
def test_tc_isrv_bin_110_signed_index_is_accepted(store, web):
    """ISRV-BIN-110"""
    web.publish([bundle(make_package())])
    index = store.load_index()
    assert index.select("stable", HOST).version == "2.2.5"
    assert store.serial == [10]


@tc("BIN-110")
def test_tc_isrv_bin_110_altered_index_is_refused(store, web):
    web.publish([bundle(make_package())])
    web.files[URL] = web.files[URL].replace(b'"2.2.5"', b'"9.9.9"')
    with pytest.raises(PackageError, match="not signed"):
        store.load_index()
    assert web.fetched.count(URL) == 2          # publishing is not atomic: one second look
    assert store.serial == [0]


@tc("BIN-110")
def test_tc_isrv_bin_110_other_keys_and_older_serials_are_refused(store, web, tmp_path):
    web.publish([], serial=20)
    store.load_index()
    web.publish([], serial=19)
    with pytest.raises(PackageError, match="older"):
        store.load_index()
    web.key = _key(tmp_path, "intruder")[0]
    web.publish([], serial=30)
    with pytest.raises(PackageError, match="not signed"):
        store.load_index()


@tc("BIN-110")
def test_tc_isrv_bin_110_no_key_means_no_package(store, web, tmp_path):
    web.publish([])
    store._signers = tmp_path / "absent"
    with pytest.raises(PackageError, match="no package signing key"):
        store.load_index()


@tc("BIN-050")
def test_tc_isrv_bin_050_cached_index_is_verified_when_offline(store, web):
    """ISRV-BIN-050: a package downloaded earlier can still be used, after the same checks."""
    web.publish([bundle(make_package())])
    store.load_index()
    web.down = True
    assert store.load_index().entries and store.offline
    (store.folder / "index.json").write_bytes(b'{"schema":1,"serial":99,"bundles":[]}')
    with pytest.raises(PackageError, match="not signed"):
        store.load_index()


MAC = Host("darwin", "macos", "15", "arm64")
PI = Host("linux", "debian", "13", "arm64")


def mac_bundle(data: bytes, **changes) -> dict:
    return bundle(data, slot="mac-stable", platform="darwin", os="macos-14", arch="arm64", min_macos="14",
                  **changes)


@tc("BIN-040")
def test_tc_isrv_bin_040_selection_is_by_slot_and_newest_build_wins():
    """ISRV-BIN-040: one slot per platform and channel (mac, linux_x64 or linux_rpi; stable or latest)."""
    data = make_package()
    index = Index.parse(json.dumps({"schema": 1, "serial": 1, "bundles": [
        bundle(data), bundle(data, build="202612010000"), bundle(data, slot="linux_rpi-stable", arch="arm64"),
        mac_bundle(data), bundle(data, channel="nightly"),
        bundle(data, path="../../etc/x.tar.gz"), bundle(data, path=f"https://evil/{NAME}.tar.gz"),
        bundle(data, file="../x.tar.gz"), bundle(data, size=-1), bundle(data, slot="bogus-stable"),
        bundle(data, slot="linux_x64-../x"), bundle(data, min_macos="x"), {k: v for k, v in bundle(data).items() if k != "slot"},
        {"junk": 1},
    ]}).encode())
    assert len(index.entries) == 5
    assert index.select("stable", HOST).build == "202612010000"
    assert index.select("nightly", HOST).slot == "linux_x64-latest"
    assert index.select("stable", PI).slot == "linux_rpi-stable"
    assert index.select("stable", MAC).slot == "mac-stable"
    assert index.select("nightly", MAC) is None
    assert HOST.slot("nightly") == "linux_x64-latest" and MAC.slot("stable") == "mac-stable"
    assert Host("linux", "ubuntu", "26.04", "riscv64").slot("stable") == ""


@tc("BIN-090")
def test_tc_isrv_bin_090_a_slot_holds_one_build_so_a_mismatch_is_reported():
    """ISRV-BIN-090: the build in the slot may be for another release, processor or macOS version."""
    data = make_package()
    linux, mac = Index.parse(json.dumps({"schema": 1, "serial": 1, "bundles": [bundle(data), mac_bundle(data)]}).encode()).entries
    assert linux.incompatibility(HOST) == ""
    assert "ubuntu-26.04" in linux.incompatibility(Host("linux", "ubuntu", "24.04", "amd64"))
    assert "processors" in linux.incompatibility(Host("linux", "ubuntu", "26.04", "arm64"))
    assert mac.incompatibility(MAC) == ""
    assert "macOS 14 or newer" in mac.incompatibility(Host("darwin", "macos", "13", "arm64"))
    assert "Apple silicon" in mac.incompatibility(Host("darwin", "macos", "15", "amd64"))
    assert "Intel" in mac.incompatibility(Host("darwin", "macos", "15", "amd64"))


@tc("BIN-040")
def test_tc_isrv_bin_040_download_is_checked_and_kept(store, web):
    data = make_package()
    web.publish([bundle(data)], package=data)
    entry = store.load_index().select("stable", HOST)
    seen = []
    package = store.download(entry, lambda done, total: seen.append((done, total)))
    assert package.read_bytes() == data and seen[-1] == (len(data), len(data))
    before = len(web.fetched)
    assert store.download(entry) == package and len(web.fetched) == before


@tc("BIN-040")
@pytest.mark.parametrize("served", [b"short", b"x" * 100_000], ids=["too-short", "too-long"])
def test_tc_isrv_bin_040_wrong_download_is_discarded(store, web, served):
    data = make_package()
    web.publish([bundle(data)], package=served)
    with pytest.raises(PackageError, match="discarded"):
        store.download(store.load_index().select("stable", HOST))
    assert list(store.folder.glob("galileo-indi-*")) == []


@tc("BIN-040")
def test_tc_isrv_bin_040_same_size_other_content_is_discarded(store, web):
    data = make_package()
    web.publish([bundle(data)], package=bytes(len(data)))
    with pytest.raises(PackageError, match="does not match"):
        store.download(store.load_index().select("stable", HOST))


@tc("BIN-040")
def test_tc_isrv_bin_040_download_can_be_cancelled(store, web):
    data = make_package()
    web.publish([bundle(data)], package=data)
    with pytest.raises(packages.Cancelled):
        store.download(store.load_index().select("stable", HOST), cancelled=lambda: True)
    assert list(store.folder.glob("galileo-indi-*")) == []


@tc("BIN-040")
@pytest.mark.parametrize("members,symlink", [
    (((f"{NAME}/../../evil", b"x"),), ""), ((("/etc/evil", b"x"),), ""), ((("other/install.sh", b"x"),), ""),
    (((f"{NAME}/install.sh", b"x"),), f"{NAME}/link"),
])
def test_tc_isrv_bin_040_unsafe_archive_is_not_unpacked(store, members, symlink):
    data = make_package(*members, symlink=symlink)
    store.folder.mkdir(parents=True)
    package = store.folder / f"{NAME}.tar.gz"
    package.write_bytes(data)
    entry = Entry(**{k: v for k, v in bundle(data).items() if k in Entry.__dataclass_fields__})
    with pytest.raises(PackageError, match="unsafe"):
        store.unpack(package, entry)
    assert not (store.folder / NAME).exists()


@tc("BIN-050")
def test_tc_isrv_bin_050_unpacked_files_are_replaced_and_package_rechecked(store, web):
    """ISRV-BIN-050: what the user runs is what was verified."""
    data = make_package()
    web.publish([bundle(data)], package=data)
    entry = store.load_index().select("stable", HOST)
    folder = store.unpack(store.download(entry), entry)
    (folder / "install.sh").write_text("rm -rf /")
    assert store.unpack(store.folder / entry.file, entry) == folder
    assert (folder / "install.sh").read_text().startswith("#!/bin/sh")
    (store.folder / entry.file).write_bytes(b"tampered")
    with pytest.raises(PackageError, match="no longer matches"):
        store.unpack(store.folder / entry.file, entry)


@tc("BIN-050")
def test_tc_isrv_bin_050_system_command_quotes_the_path_and_names_the_user():
    folder = Path("/home/a user/it's/pkg")
    commands = packages.system_commands(folder, "bob", has_sudo=True, in_group=True)
    assert shlex.split(commands.sudo) == ["sudo", str(folder / "install.sh"), "--system", "--user", "bob"]
    assert commands.root == ""


@tc("BIN-060")
def test_tc_isrv_bin_060_the_package_installs_in_the_users_folder_without_root():
    """ISRV-BIN-060: the install is the package's own installer, as the user; a failure says why."""
    assert packages.PREFIX == Path.home() / ".indiserver"
    seen = []

    def runner(command, **kwargs):
        seen.append(command)
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")

    packages.install_user(Path("/cache/pkg"), runner)
    assert seen == [[str(Path("/cache/pkg/install.sh")), "--user"]]

    def failing(command, **kwargs):
        return types.SimpleNamespace(returncode=1, stdout="", stderr="a" + chr(10) + "b" + chr(10) + "ERROR: disk full")

    with pytest.raises(PackageError, match="disk full"):
        packages.install_user(Path("/cache/pkg"), failing)


@tc("BIN-060")
def test_tc_isrv_bin_060_system_step_is_needed_until_it_has_run_for_this_build(tmp_path):
    installed = packages.Installed("stable", "2.2.5", "202601010000")
    assert packages.system_setup_needed(installed, tmp_path)
    (tmp_path / "system.env").write_text("BUILD=202512010000" + chr(10))
    assert packages.system_setup_needed(installed, tmp_path)
    (tmp_path / "system.env").write_text("BUILD=202601010000" + chr(10))
    assert not packages.system_setup_needed(installed, tmp_path)
    assert not packages.system_setup_needed(None, tmp_path)


@tc("BIN-060")
def test_tc_isrv_bin_060_macos_has_no_system_step(tmp_path):
    """ISRV-BIN-060: a macOS package has no root step, so none is ever shown."""
    (tmp_path / "package.env").write_text("CHANNEL=stable\nVERSION=2.2.5\nBUILD=202611281807\nOS_ID=macos\n")
    installed = packages.installed_package(tmp_path)
    assert installed.os_id == "macos"
    assert not packages.system_setup_needed(installed, tmp_path / "none")
    assert packages.system_setup_needed(packages.Installed("stable", "2.2.5", "1"), tmp_path / "none")


@tc("BIN-140")
def test_tc_isrv_bin_140_without_sudo_or_membership():
    """ISRV-BIN-140"""
    folder = Path("/home/a b/pkg")
    wanted = [str(folder / "install.sh"), "--system", "--user", "bob"]
    none = packages.system_commands(folder, "bob", has_sudo=False, in_group=False)
    assert none.sudo == "" and shlex.split(shlex.split(none.root)[2]) == wanted
    unsure = packages.system_commands(folder, "bob", has_sudo=True, in_group=False)
    assert unsure.sudo.startswith("sudo ") and unsure.root.startswith("su -c ")


@tc("BIN-040")
@pytest.mark.parametrize("url", ["http://example.test/index.json", "file:///etc/passwd", "ftp://x/y"])
def test_tc_isrv_bin_040_https_only(url):
    with pytest.raises(PackageError, match="https"):
        packages.check_url(url)


@tc("BIN-080")
def test_tc_isrv_bin_080_installed_package_and_updates(tmp_path):
    """ISRV-BIN-080"""
    assert packages.installed_package(tmp_path) is None
    (tmp_path / "package.env").write_text("CHANNEL=stable\nVERSION=2.2.5\nBUILD=202611281807\n")
    installed = packages.installed_package(tmp_path)
    assert installed.build_date == "2026-11-28 18:07 UTC"
    newer = Entry("stable", "2.2.6", "202612010000", "ubuntu-26.04", "amd64", "f", 1, "0", "f", "linux_x64-stable")
    assert "newer build" in packages.update_message(installed, "stable", newer)
    assert "not the channel" in packages.update_message(installed, "nightly", newer)


@tc("BIN-110")
def test_tc_isrv_bin_110_shipped_key_is_the_galileo_key():
    """ISRV-BIN-110: the public key ships with the plugin."""
    lines = packages.SIGNERS_FILE.read_text(encoding="utf-8").split()
    assert lines[:3] == ["galileo-indi", 'namespaces="galileo-indi-index"', "ssh-ed25519"]


# -- through the service ----------------------------------------------------------------

class _Supervisor:
    can_stop = False

    def check(self):
        return None


def _service(store, store_values, host):
    service = Service(Settings(store_values), lambda key: _Supervisor(), store, host=host)
    service.supervisors[""] = _Supervisor()
    return service


def _prepare(store, store_values, download=True, host=HOST, monkeypatch=None):
    service = _service(store, store_values, host)
    service._package_task(download=download).result(20)
    return service.package_status()


@tc("BIN-050")
def test_tc_isrv_bin_050_install_and_command_only_after_verification(store, web, store_values, monkeypatch):
    data = make_package()
    web.publish([bundle(data)], package=data)
    installed = []
    monkeypatch.setattr(packages, "install_user", installed.append)
    monkeypatch.setattr(packages, "installed_package", lambda *a: packages.Installed("stable", "2.2.5", "1"))
    monkeypatch.setattr(packages, "system_setup_build", lambda *a: "")
    checked = _prepare(store, store_values, download=False)
    assert "available" in checked.text and checked.commands.sudo + checked.commands.root == ""
    assert installed == []
    ready = _prepare(store, store_values)
    assert "installed" in ready.text and len(installed) == 1
    assert "--system" in ready.commands.sudo + ready.commands.root
    monkeypatch.setattr(packages, "system_setup_build", lambda *a: "1")
    assert _prepare(store, store_values).commands.sudo == ""


@tc("BIN-100")
def test_tc_isrv_bin_100_a_running_server_is_not_replaced(store, web, store_values, monkeypatch):
    """ISRV-BIN-100: nothing is downloaded or installed while the server it would replace is running."""
    data = make_package()
    web.publish([bundle(data)], package=data)
    monkeypatch.setattr(packages, "install_user", lambda folder: pytest.fail("installed over a running server"))
    service = _service(store, store_values, HOST)
    service.supervisors[""].can_stop = True
    service._package_task(download=True).result(20)
    assert "running" in service.package_status().text


@tc("BIN-090")
def test_tc_isrv_bin_090_discovery_only_mode_says_why(store, web, store_values):
    """ISRV-BIN-090"""
    web.publish([bundle(make_package(), channel="nightly")])
    status = _prepare(store, store_values)
    assert "No stable package" in status.text and "nightly package is available" in status.text
    assert "Linux and macOS only" in _prepare(store, store_values, host=Host("win32", arch="amd64")).text
    assert "no Galileo INDI package for riscv64" in _prepare(store, store_values,
                                                              host=Host("linux", "debian", "13", "riscv64")).text


@tc("BIN-090")
def test_tc_isrv_bin_090_a_package_for_another_release_is_not_used(store, web, store_values, monkeypatch):
    """ISRV-BIN-090: say why the one published build does not fit, and download nothing."""
    data = make_package()
    web.publish([bundle(data, os="debian-12")], package=data)
    monkeypatch.setattr(packages, "install_user", lambda folder: pytest.fail("installed a package that does not fit"))
    status = _prepare(store, store_values)
    assert "debian-12" in status.text and "ubuntu-26.04" in status.text and "not used" in status.text
    assert not [url for url in web.fetched if url.endswith(".tar.gz")]


@tc("BIN-050")
def test_tc_isrv_bin_050_a_mac_package_installs_without_a_system_step(store, web, store_values, monkeypatch):
    """ISRV-BIN-050/060: macOS offers the mac-stable package, has one archive and shows no root command."""
    name = "galileo-indi-mac-stable"
    data = make_package((f"{name}/install.sh", b"#!/bin/sh\n"), (f"{name}/payload.tar", b"p"),
                        (f"{name}/package.env", b"CHANNEL=stable\nOS_ID=macos\n"))
    web.publish([mac_bundle(data)], package=data)
    installed = []
    monkeypatch.setattr(packages, "install_user", installed.append)
    monkeypatch.setattr(packages, "installed_package",
                        lambda *a: packages.Installed("stable", "2.2.5", "1", "macos"))
    ready = _prepare(store, store_values, host=MAC)
    assert "installed" in ready.text and len(installed) == 1
    assert ready.commands.sudo + ready.commands.root == "" and "administrator" not in ready.text


@tc("BIN-130")
def test_tc_isrv_bin_130_without_ssh_keygen_nothing_is_used(store, web, store_values, monkeypatch):
    """ISRV-BIN-130"""
    monkeypatch.setattr(packages, "find_ssh_keygen", lambda: None)
    status = _prepare(store, store_values)
    assert "openssh-client" in status.text and web.fetched == [] and status.folder == ""
    assert status.keygen_commands is not None
