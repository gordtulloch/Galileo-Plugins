# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The Galileo INDI package: signed index, download, verification and install (ISRV-BIN).

The website holds one package per *slot*: ``mac-stable``, ``mac-latest``, ``linux_x64-stable``,
``linux_x64-latest``, ``linux_rpi-stable`` and ``linux_rpi-latest``. A new build replaces the one in its
slot, so the signed index (not the file name) says which version and build a slot holds.

The package installs in the user's own ``~/.indiserver``, by its own installer run as the user. Nothing
here runs a privileged command: the one step that needs root (runtime libraries, USB rules, firmware) is
given to the user as a command. The order is fixed: the index signature is checked before the index is
parsed, and a package is only unpacked, installed, and its command only given out, after its size and
SHA-256 match the signed entry. There is no way to skip these checks.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import logging
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_INDEX_URL = "https://www.galileo-imaging.com/indi/index.json"
PREFIX = Path.home() / ".indiserver"
STATE_DIR = PREFIX / ".galileo-indi"
SYSTEM_DIR = Path("/var/lib/galileo-indi")          # written by the root step of the installer
SIGNERS_FILE = Path(__file__).parent / "allowed_signers"
IDENTITY = "galileo-indi"
NAMESPACE = "galileo-indi-index"

CHANNELS = ("stable", "nightly")
SLOT_SUFFIX = {"stable": "stable", "nightly": "latest"}      # the website calls the nightly channel "latest"
_MAX_INDEX_BYTES = 1024 * 1024
_MAX_PACKAGE_BYTES = 4 * 1024 ** 3
_TIMEOUT_S = 30
_NAME_RE = re.compile(r"^galileo-indi-[A-Za-z0-9._+-]+\.tar\.gz$")
_SLOT_RE = re.compile(r"^(mac|linux_x64|linux_rpi)-(stable|latest)$")
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}


class PackageError(Exception):
    """Something about the package or its index is wrong; the message is for the user."""


class Cancelled(PackageError):
    """The user cancelled a download."""


# --- this machine ------------------------------------------------------------------

def read_os_release(path: Path = Path("/etc/os-release")) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            values[key.strip()] = value.strip().strip("\"'")
    return values


def machine_arch() -> str:
    """The Debian architecture name of the installed system (not only of the kernel)."""
    dpkg = shutil.which("dpkg")
    if dpkg:
        try:
            out = subprocess.run([dpkg, "--print-architecture"], capture_output=True, text=True,  # noqa: S603
                                 timeout=10, check=True).stdout.strip()
            if out:
                return out
        except (OSError, subprocess.SubprocessError):
            logger.debug("dpkg --print-architecture failed", exc_info=True)
    machine = platform.machine().lower()
    return {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(machine, machine)


@dataclass(frozen=True)
class Host:
    """What decides which package fits this computer."""
    system: str = "linux"       # sys.platform: "linux" or "darwin"
    os_id: str = ""
    os_version: str = ""        # Linux: VERSION_ID; macOS: the major version
    arch: str = ""              # amd64, arm64, armhf

    @classmethod
    def detect(cls) -> Host:
        if sys.platform == "darwin":
            return cls(system="darwin", os_id="macos", os_version=platform.mac_ver()[0].split(".")[0],
                       arch=machine_arch())
        if not sys.platform.startswith("linux"):
            return cls(system=sys.platform, arch=machine_arch())
        release = read_os_release()
        return cls(system="linux", os_id=release.get("ID", ""), os_version=release.get("VERSION_ID", ""),
                   arch=machine_arch())

    @property
    def os_name(self) -> str:
        return f"{self.os_id}-{self.os_version}"

    @property
    def target(self) -> str:
        """Which family of packages fits: ``mac``, ``linux_x64`` or ``linux_rpi`` (any ARM Linux), or ``""``."""
        if self.system == "darwin":
            return "mac"
        if self.system == "linux":
            if self.arch in ("amd64", "x86_64"):
                return "linux_x64"
            if self.arch in ("arm64", "armhf", "armel"):
                return "linux_rpi"
        return ""

    def slot(self, channel: str) -> str:
        """The website folder holding the package for this computer and *channel*."""
        return f"{self.target}-{SLOT_SUFFIX.get(channel, channel)}" if self.target else ""

    def unsupported_reason(self) -> str:
        """Why no package can ever apply here, or ``""`` (the index decides the rest)."""
        if self.system not in ("linux", "darwin"):
            return "Galileo INDI packages are built for Linux and macOS only."
        if self.system == "linux" and (not self.os_id or not self.os_version):
            return "The Linux release could not be identified from /etc/os-release."
        if not self.target:
            return f"There is no Galileo INDI package for {self.arch or 'this'} processors."
        return ""


def arch_label(system: str, arch: str) -> str:
    """How a person names a processor type."""
    if system == "darwin":
        return {"arm64": "Apple silicon", "amd64": "Intel"}.get(arch, arch)
    return {"amd64": "x86-64", "arm64": "ARM 64-bit", "armhf": "ARM 32-bit"}.get(arch, arch)


# --- the signed index --------------------------------------------------------------

@dataclass(frozen=True)
class Entry:
    """One package listed in the index."""
    channel: str
    version: str
    build: str
    os: str
    arch: str
    file: str
    size: int
    sha256: str
    path: str
    slot: str = ""              # website folder: mac-stable, linux_x64-latest, ...
    min_macos: str = ""         # macOS packages: the oldest macOS major version they run on

    def incompatibility(self, host: Host) -> str:
        """Why this slot's one published build does not fit *host*, or ``""`` (ISRV-BIN-040/090).

        A slot holds a single build, made on one processor type and one operating system release."""
        if self.arch != host.arch:
            return (f"built for {arch_label(host.system, self.arch)} processors, "
                    f"and this computer has {arch_label(host.system, host.arch)}")
        if host.system == "darwin":
            if self.min_macos.isdigit() and host.os_version.isdigit() and int(host.os_version) < int(self.min_macos):
                return f"built for macOS {self.min_macos} or newer, and this is macOS {host.os_version}"
        elif self.os != host.os_name:
            return f"built for {self.os}, and this is {host.os_name}"
        return ""


def _entry(raw: dict) -> Entry | None:
    """A well-formed entry, or ``None``: even a signed value must not name a path outside the index."""
    try:
        entry = Entry(**{k: raw[k] for k in Entry.__dataclass_fields__ if k != "min_macos"},
                      min_macos=str(raw.get("min_macos", "")))
    except (KeyError, TypeError):
        return None
    parts = entry.path.split("/") if isinstance(entry.path, str) else []
    ok = (
        all(isinstance(getattr(entry, k), str) for k in ("channel", "version", "build", "os", "arch", "file", "sha256", "slot"))
        and bool(_SLOT_RE.match(entry.slot))
        and (not entry.min_macos or entry.min_macos.isdigit())
        and isinstance(entry.size, int) and 0 < entry.size <= _MAX_PACKAGE_BYTES
        and bool(_NAME_RE.match(entry.file))
        and bool(re.fullmatch(r"[0-9a-f]{64}", entry.sha256))
        and parts and parts[-1] == entry.file
        and all(re.fullmatch(r"[A-Za-z0-9._+-]+", p) and p not in (".", "..") for p in parts)
    )
    return entry if ok else None


@dataclass(frozen=True)
class Index:
    serial: int
    signed: str
    entries: tuple[Entry, ...]

    @classmethod
    def parse(cls, data: bytes) -> Index:
        try:
            raw = json.loads(data)
            if raw["schema"] != 1:
                raise PackageError("The package index is in a newer format than this plugin understands.")
            entries = tuple(e for e in (_entry(b) for b in raw["bundles"]) if e is not None)
            return cls(serial=int(raw["serial"]), signed=str(raw.get("signed", "")), entries=entries)
        except (ValueError, KeyError, TypeError) as exc:
            raise PackageError(f"The package index could not be read: {exc}") from exc

    def select(self, channel: str, host: Host) -> Entry | None:
        """The package in this computer's slot for *channel*; ``Entry.incompatibility`` says whether it fits."""
        slot = host.slot(channel)
        matching = [e for e in self.entries if slot and e.slot == slot]
        return max(matching, key=lambda e: e.build, default=None)


def find_ssh_keygen() -> str | None:
    return shutil.which("ssh-keygen")


def verify_signature(data: bytes, signature: Path, signers: Path = SIGNERS_FILE) -> bool:
    """Whether *signature* is a valid signature of exactly *data* by a key in *signers*."""
    keygen = find_ssh_keygen()
    if keygen is None:
        raise PackageError("ssh-keygen is not installed, so packages cannot be verified.")
    if not signers.is_file():
        raise PackageError("This copy of the plugin holds no package signing key, so it cannot verify packages. "
                           "Install a plugin build that includes it.")
    try:
        result = subprocess.run(  # noqa: S603 -- our own argv, no shell
            [keygen, "-Y", "verify", "-f", str(signers), "-I", IDENTITY, "-n", NAMESPACE, "-s", str(signature)],
            input=data, capture_output=True, timeout=_TIMEOUT_S, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PackageError(f"The signature could not be checked: {exc}") from exc
    return result.returncode == 0


# --- network -----------------------------------------------------------------------

def check_url(url: str) -> str:
    """HTTPS only; plain HTTP is accepted from this computer alone (for testing a local web server)."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in _LOOPBACK):
        return url
    raise PackageError(f"Only https:// addresses are used for packages, not {url}")


def open_url(url: str):
    """Open *url*, refusing a redirect to anything but HTTPS."""
    check_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": "Galileo-INDI-Server-plugin",  # noqa: S310
                                                   "Cache-Control": "no-cache"})
    response = urllib.request.urlopen(request, timeout=_TIMEOUT_S)  # noqa: S310 -- scheme checked above
    try:
        check_url(response.geturl())
    except PackageError:
        response.close()
        raise
    return response


def _fetch(url: str, opener: Callable) -> bytes:
    with opener(url) as response:
        data = response.read(_MAX_INDEX_BYTES + 1)
    if len(data) > _MAX_INDEX_BYTES:
        raise PackageError(f"{url} is larger than a package index can be.")
    return data


# --- installed package -------------------------------------------------------------

@dataclass(frozen=True)
class Installed:
    channel: str
    version: str
    build: str
    os_id: str = ""

    @property
    def build_date(self) -> str:
        b = self.build
        return f"{b[:4]}-{b[4:6]}-{b[6:8]} {b[8:10]}:{b[10:12]} UTC" if len(b) >= 12 and b.isdigit() else b


def system_setup_build(system_dir: Path = SYSTEM_DIR) -> str:
    """The build whose root step (USB rules, firmware, libraries) has been run, or ``""``."""
    return read_os_release(system_dir / "system.env").get("BUILD", "")


def system_setup_needed(installed: Installed | None, system_dir: Path = SYSTEM_DIR) -> bool:
    if installed is not None and installed.os_id == "macos":     # macOS has no root step
        return False
    return installed is not None and system_setup_build(system_dir) != installed.build


def installed_package(state_dir: Path = STATE_DIR) -> Installed | None:
    values = read_os_release(state_dir / "package.env")       # same KEY=value format
    if not values.get("VERSION"):
        return None
    return Installed(values.get("CHANNEL", ""), values["VERSION"], values.get("BUILD", ""), values.get("OS_ID", ""))


def update_message(installed: Installed | None, chosen: str, offered: Entry | None) -> str:
    """What to tell the user about the installed package against the chosen channel (ISRV-BIN-080)."""
    if installed is None:
        return "The Galileo INDI package is not installed."
    text = f"Installed: {installed.channel} {installed.version}, built {installed.build_date}."
    if installed.channel != chosen:
        text += f" This is not the channel you chose ({chosen})."
    elif offered is not None and offered.build > installed.build:
        text += f" A newer build is available: {offered.version}."
    elif offered is not None:
        text += " It is up to date."
    return text


# --- commands for the user to run ---------------------------------------------------

@dataclass(frozen=True)
class Commands:
    """What the user types. ``sudo`` or ``root`` is empty when that route is not offered."""
    sudo: str
    root: str


def sudo_group_member() -> bool:
    """A hint only: ``sudoers`` can grant access by other means."""
    try:
        import grp
        names = {grp.getgrgid(g).gr_name for g in os.getgroups()}
    except (ImportError, KeyError, OSError):
        return False
    return bool(names & {"sudo", "wheel", "admin"}) or os.geteuid() == 0


def root_commands(command: list[str], has_sudo: bool | None = None, in_group: bool | None = None) -> Commands:
    """The ``sudo`` and ``su -c`` forms of *command* (ISRV-BIN-050/140)."""
    has_sudo = shutil.which("sudo") is not None if has_sudo is None else has_sudo
    in_group = sudo_group_member() if in_group is None else in_group
    line = " ".join(shlex.quote(part) for part in command)
    return Commands(sudo=f"sudo {line}" if has_sudo else "",
                    root="" if has_sudo and in_group else f"su -c {shlex.quote(line)}")


def current_user() -> str:
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return os.environ.get("USER", "")


def system_commands(folder: Path, user: str | None = None, **kwargs) -> Commands:
    """The root step of the installer, for *user*'s copy (ISRV-BIN-050)."""
    return root_commands([str(folder / "install.sh"), "--system", "--user", user or current_user()], **kwargs)


def system_uninstall_commands(system_dir: Path = SYSTEM_DIR, **kwargs) -> Commands:
    return root_commands([(system_dir / "uninstall.sh").as_posix(), "--system"], **kwargs)


def _run_script(command: list[str], what: str, runner: Callable = subprocess.run) -> None:
    try:
        result = runner(command, capture_output=True, text=True, errors="replace",
                        timeout=900, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise PackageError(f"{what} could not be run: {exc}") from exc
    if result.returncode != 0:
        tail = " ".join((result.stderr or result.stdout or "").strip().splitlines()[-3:])
        raise PackageError(f"{what} failed: {tail or f'exit code {result.returncode}'}")


def install_user(folder: Path, runner: Callable = subprocess.run) -> None:
    """Install the unpacked, verified package in the user's folder with its own installer, as the user."""
    _run_script([str(folder / "install.sh"), "--user"], "Installing the package", runner)


def remove_user(state_dir: Path = STATE_DIR, runner: Callable = subprocess.run) -> None:
    script = state_dir / "uninstall.sh"
    if not script.is_file():
        raise PackageError("The Galileo INDI package is not installed.")
    _run_script([str(script)], "Removing the package", runner)


def ssh_keygen_commands(**kwargs) -> Commands:
    return root_commands(["apt", "install", "openssh-client"], **kwargs)


# --- fetch, verify, unpack ---------------------------------------------------------

class PackageStore:
    """Downloaded packages and the last verified index, in *folder* (under Galileo's cache directory).

    The highest index serial accepted is kept by the caller (the settings store) and passed in through
    *get_serial* / *set_serial*, so a re-served older index is refused (ISRV-BIN-110)."""

    def __init__(self, folder: Path, *, get_serial: Callable[[], int], set_serial: Callable[[int], object],
                 index_url: Callable[[], str] = lambda: DEFAULT_INDEX_URL,
                 signers: Path = SIGNERS_FILE, opener: Callable = open_url) -> None:
        self.folder = Path(folder)
        self._get_serial, self._set_serial = get_serial, set_serial
        self._index_url = index_url
        self._signers = signers
        self._opener = opener
        self.offline = False            # the last index came from the cache because the server did not answer

    # -- index --------------------------------------------------------------------------

    def _accept(self, data: bytes, signature: bytes) -> Index:
        """Verify, then parse, then compare the serial: in that order."""
        self.folder.mkdir(parents=True, exist_ok=True)
        pending_sig = self.folder / "index.json.sig.new"
        pending_sig.write_bytes(signature)
        try:
            if not verify_signature(data, pending_sig, self._signers):
                raise SignatureError("The package index is not signed by the Galileo key. Nothing was used.")
            index = Index.parse(data)
            highest = self._get_serial()
            if index.serial < highest:
                raise PackageError("The server sent an older package index than one already seen. Nothing was used.")
            (self.folder / "index.json").write_bytes(data)
            os.replace(pending_sig, self.folder / "index.json.sig")
            if index.serial > highest:
                self._set_serial(index.serial)
            return index
        finally:
            pending_sig.unlink(missing_ok=True)

    def load_index(self) -> Index:
        """The index from the server, or the last verified copy when the server cannot be reached."""
        url = check_url(self._index_url())
        self.offline = False
        for attempt in (1, 2):
            try:
                data, signature = _fetch(url, self._opener), _fetch(url + ".sig", self._opener)
            except OSError as exc:
                cached = self._cached_index()
                if cached is None:
                    raise PackageError(f"The package server could not be reached: {exc}") from exc
                self.offline = True
                return cached
            try:
                return self._accept(data, signature)
            except SignatureError:
                # Publishing replaces the two files one after the other: look once more.
                if attempt == 2:
                    raise
        raise AssertionError("unreachable")

    def _cached_index(self) -> Index | None:
        try:
            data = (self.folder / "index.json").read_bytes()
            signature = (self.folder / "index.json.sig").read_bytes()
        except OSError:
            return None
        return self._accept(data, signature)

    # -- package ------------------------------------------------------------------------

    def package_url(self, entry: Entry) -> str:
        return urllib.parse.urljoin(self._index_url(), entry.path)

    @staticmethod
    def matches(path: Path, entry: Entry) -> bool:
        try:
            if path.stat().st_size != entry.size:
                return False
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                for block in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(block)
        except OSError:
            return False
        return digest.hexdigest() == entry.sha256

    def download(self, entry: Entry, progress: Callable[[int, int], None] = lambda done, total: None,
                 cancelled: Callable[[], bool] = lambda: False) -> Path:
        """The verified package file, downloading it unless a matching copy is already here."""
        self.folder.mkdir(parents=True, exist_ok=True)
        target = self.folder / entry.file
        if self.matches(target, entry):
            progress(entry.size, entry.size)
            return target
        target.unlink(missing_ok=True)
        partial = self.folder / (entry.file + ".part")
        done = 0
        digest = hashlib.sha256()
        try:
            with self._opener(self.package_url(entry)) as response, partial.open("wb") as handle:
                while block := response.read(1 << 18):
                    if cancelled():
                        raise Cancelled("Download cancelled.")
                    done += len(block)
                    if done > entry.size:
                        raise PackageError("The download is larger than the signed index says. It was discarded.")
                    digest.update(block)
                    handle.write(block)
                    progress(done, entry.size)
            if done != entry.size or digest.hexdigest() != entry.sha256:
                raise PackageError("The download does not match the signed index. It was discarded.")
            os.replace(partial, target)
        except OSError as exc:
            raise PackageError(f"The download failed: {exc}") from exc
        finally:
            partial.unlink(missing_ok=True)
        return target

    def unpack(self, package: Path, entry: Entry) -> Path:
        """Check *package* again and unpack it afresh; returns the folder holding ``install.sh``.

        Called every time before a command is shown, so what the user runs is what was verified."""
        if not self.matches(package, entry):
            package.unlink(missing_ok=True)
            raise PackageError("The downloaded package no longer matches the signed index. It was discarded.")
        name = entry.file.removesuffix(".tar.gz")
        destination = self.folder / name
        if destination.exists():
            shutil.rmtree(destination)
        try:
            with tarfile.open(package, "r:gz") as archive:
                members = archive.getmembers()
                for member in members:
                    _check_member(member, name)
                if hasattr(tarfile, "data_filter"):
                    archive.extractall(self.folder, members=members, filter="data")
                else:                                       # Python before 3.11.4; members checked above
                    archive.extractall(self.folder, members=members)  # noqa: S202
        except (OSError, tarfile.TarError) as exc:
            shutil.rmtree(destination, ignore_errors=True)
            raise PackageError(f"The package could not be unpacked: {exc}") from exc
        except PackageError:
            shutil.rmtree(destination, ignore_errors=True)
            raise
        if not (destination / "install.sh").is_file():
            raise PackageError("The package holds no installer.")
        # A macOS package has no root step, so no system.tar.
        macos = read_os_release(destination / "package.env").get("OS_ID") == "macos"
        if not all((destination / part).is_file() for part in (("payload.tar",) if macos else ("payload.tar", "system.tar"))):
            shutil.rmtree(destination, ignore_errors=True)
            raise PackageError("This is an older kind of package, made for /opt, which this plugin does not install. "
                               "A newer build is needed.")
        os.chmod(destination / "install.sh", 0o755)  # noqa: S103 -- the user runs it
        return destination

    def prune(self, keep: Entry) -> None:
        """Remove earlier downloads, which run to hundreds of megabytes each."""
        keep_names = {keep.file, keep.file.removesuffix(".tar.gz")}
        for item in self.folder.glob("galileo-indi-*"):
            if item.name in keep_names:
                continue
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)


class SignatureError(PackageError):
    pass


def _check_member(member: tarfile.TarInfo, top: str) -> None:
    """Only plain files and folders inside the package's own folder."""
    parts = member.name.rstrip("/").split("/")
    if parts[0] != top or ".." in parts or "" in parts or not (member.isfile() or member.isdir()):
        raise PackageError(f"The package holds an unsafe entry and was not unpacked: {member.name!r}")
