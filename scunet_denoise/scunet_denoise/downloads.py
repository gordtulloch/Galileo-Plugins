# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""What the plugin downloads, where it keeps it, and how (SDN-020, SDN-030).

pip is not used: the installed app has none. A wheel is a zip, so ONNX Runtime is downloaded and unpacked
directly. Everything is pinned by SHA-256 and kept in Galileo's data folder, not the plugin's, so updating
the plugin keeps it.
"""

from __future__ import annotations

import hashlib
import importlib.util
import logging
import platform
import shutil
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from galileo.platform import get_data_dir

logger = logging.getLogger(__name__)

RUNTIME_VERSION = "1.32.0"
_PYPI = "https://files.pythonhosted.org/packages/"


@dataclass(frozen=True)
class Item:
    url: str
    sha256: str
    size: int


MODEL = Item(
    "https://github.com/gordtulloch/Galileo-Plugins/releases/download/scunet_denoise-model-1/"
    "scunet_color_real_psnr_256.onnx",
    "377f3fb7d1ac0e336aca22f2ad30da2428a024dd6bebd828bf01130e6e0e78c1",
    74440798,
)

#: (python minor, sys.platform, machine) -> the ONNX Runtime wheel.
WHEELS: dict[tuple[int, str, str], Item] = {}


def _wheel(minor: int, system: str, machine: str, path: str, sha256: str, size: int) -> None:
    WHEELS[(minor, system, machine)] = Item(_PYPI + path, sha256, size)


_wheel(11, "darwin", "arm64",
       "b7/5d/50be370b540a6cb9ea173503f5418e8315dfe5757400ad7720542d348b94/onnxruntime-1.32.0-cp311-cp311-macosx_14_0_arm64.whl",
       "366b9e53d07812cc5c92822cecf7563b76a8a0f32ba3bb8dd232a206ac3bcb6c", 22506162)
_wheel(11, "linux", "aarch64",
       "b7/30/103820b32e9dc1d1fcfc5b519fd2de5bd699d25a25895caf5d726350d1b5/onnxruntime-1.32.0-cp311-cp311-manylinux_2_28_aarch64.whl",
       "2303372a85299b6757b0e11e1cbf13e410ddf7e10c37f4b37e99d1c90e7daf7c", 23195070)
_wheel(11, "linux", "x86_64",
       "1d/46/e6f356c9539d2eed44126de3421a81e217da2ad91b22dc11b379cb1e384f/onnxruntime-1.32.0-cp311-cp311-manylinux_2_28_x86_64.whl",
       "5a34fc4dfeb5a7b4a74c95dcba1e773d722abda720b474edf1b0c419dc6d163d", 27773237)
_wheel(11, "win32", "amd64",
       "07/ff/c797464da311c580ec477077a5c65d7841599a46c35392b5978c0a5ae9a4/onnxruntime-1.32.0-cp311-cp311-win_amd64.whl",
       "d7e0c45cc5f456ad7805e6dd256a7662736cda9c2fd17becae194eb3c2f6df72", 16695880)
_wheel(11, "win32", "arm64",
       "bd/ff/e14181a5315745007f06612d963c6f739b371452b089b5b8109c2379bd32/onnxruntime-1.32.0-cp311-cp311-win_arm64.whl",
       "23361cdf98afac352d10aa7d9e0a10ceaeb02d38430fb693c6eff370196db62d", 16027290)
_wheel(12, "darwin", "arm64",
       "6f/a4/480cd367bc135dd9951c89d461cc6af6be9302cd2ce91e231f6cb0e7ee1b/onnxruntime-1.32.0-cp312-cp312-macosx_14_0_arm64.whl",
       "d52510bbbcc880c13b826f7d75cdf33ac5cf0bb864d960000fc29ce73f0cb83e", 22519308)
_wheel(12, "linux", "aarch64",
       "4a/8f/1e43fb994513c7c7a9c6965272ef89d963c1bd4080993a6267bf913701d1/onnxruntime-1.32.0-cp312-cp312-manylinux_2_28_aarch64.whl",
       "e36c187006e7a7c8b8d6d57f1a209dd63f52430dca6c282b177718ad6b841054", 23196724)
_wheel(12, "linux", "x86_64",
       "a3/81/55845186c20cba59f614991f4065dea148e48eeb9749893768c85ce64327/onnxruntime-1.32.0-cp312-cp312-manylinux_2_28_x86_64.whl",
       "99e1074c4b2197accd5073052a465361be17b89c093b8ffb6e6bd8f986c52df8", 27780211)
_wheel(12, "win32", "amd64",
       "a9/3e/27039badc39a1b01628b6b40b1ff1bf4a886e6dfb2f311c483606b7c86f7/onnxruntime-1.32.0-cp312-cp312-win_amd64.whl",
       "efe7456952c243a05a53d5b8732953625144642c2f3989094277f6217f0c0c40", 16698767)
_wheel(12, "win32", "arm64",
       "5d/e1/2ee4e15cebe7c2868e1d9ef391450db0951e6bbb2f01b2eb926722e19397/onnxruntime-1.32.0-cp312-cp312-win_arm64.whl",
       "64d394c69d561af3efd4d4f49dcac8f11d0ce135a20701c16d53b74056cd4cf8", 16030610)
_wheel(13, "darwin", "arm64",
       "f1/0c/97eb4ac42266545d7630e8231f8cc969f5c3f144d2ee6cb568ef45f81360/onnxruntime-1.32.0-cp313-cp313-macosx_14_0_arm64.whl",
       "27bf5dad46355a8a435c9c4e1556464d99ca834ea44e0f452909712068b8821b", 22518865)
_wheel(13, "linux", "aarch64",
       "96/c7/26be6be3ebe42597a521645a7bb18701ce0716af87af0cd2c9281d2e84a5/onnxruntime-1.32.0-cp313-cp313-manylinux_2_28_aarch64.whl",
       "54d02baff2df38777b4c3cc7af326406fe8b8a48f54720f4c446d2d327920a79", 23195811)
_wheel(13, "linux", "x86_64",
       "92/74/1f7c51522822e93aa91f633ebcd75688e2deebeca5901b2e6da8a8c5ad7c/onnxruntime-1.32.0-cp313-cp313-manylinux_2_28_x86_64.whl",
       "02ea12a28c069ea8510093d95a7f6ff8126bfd9fc5c0d3381c03b80fb2b424ba", 27780404)
_wheel(13, "win32", "amd64",
       "6f/ee/a776ccc71ba54de3739c20c7c815d9695c55db1d08e2b3c621452676c23f/onnxruntime-1.32.0-cp313-cp313-win_amd64.whl",
       "c7f9aa98036ba2a47aa041a4a8c6d0a1f7bfe1bde44c131dcd15ce334f2f148d", 16697937)
_wheel(13, "win32", "arm64",
       "9b/08/9474c3f1a098da173cfd91047e1c6badaf0cfb4f5bd5598c54581a24c6d2/onnxruntime-1.32.0-cp313-cp313-win_arm64.whl",
       "29e4b0fdd3bea834ace358bd8c48641266ec327f730363ab0ab5d0ca574d38fe", 16030922)


class DownloadError(Exception):
    pass


class Cancelled(Exception):
    pass


def data_dir() -> Path:
    return get_data_dir() / "plugin_data" / "scunet_denoise"


def model_path() -> Path:
    return data_dir() / "scunet_color_real_psnr_256.onnx"


def runtime_dir() -> Path:
    return data_dir() / f"onnxruntime-{RUNTIME_VERSION}-cp3{sys.version_info[1]}"


def wheel_for_this_machine() -> Item | None:
    return WHEELS.get((sys.version_info[1], sys.platform, platform.machine().lower()))


def has_model() -> bool:
    """Whether the model file is there. Its hash was checked when it arrived."""
    try:
        return model_path().stat().st_size == MODEL.size
    except OSError:
        return False


def has_runtime() -> bool:
    return (runtime_dir() / "onnxruntime").is_dir() or importlib.util.find_spec("onnxruntime") is not None


def pending_bytes() -> int:
    """The size of what a download would fetch now."""
    wheel = wheel_for_this_machine()
    return (0 if has_model() else MODEL.size) + (0 if has_runtime() or wheel is None else wheel.size)


def fetch(item: Item, destination: Path, progress: Callable[[int], None], cancel: threading.Event) -> None:
    """Download *item* to *destination*, which appears only if it is complete and its hash is right."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    part = destination.with_name(destination.name + ".part")
    digest = hashlib.sha256()
    try:
        with urllib.request.urlopen(item.url, timeout=60) as response, open(part, "wb") as out:
            while block := response.read(1 << 18):
                if cancel.is_set():
                    raise Cancelled
                out.write(block)
                digest.update(block)
                progress(len(block))
        if digest.hexdigest() != item.sha256:
            raise DownloadError(f"{destination.name} did not arrive intact (its SHA-256 is wrong).")
        part.replace(destination)
    except urllib.error.HTTPError as e:
        raise DownloadError(f"{destination.name}: the server answered {e.code} {e.reason}.") from e
    except OSError as e:
        raise DownloadError(f"{destination.name}: {e}") from e
    finally:
        part.unlink(missing_ok=True)


def install_runtime(progress: Callable[[int], None], cancel: threading.Event) -> None:
    wheel = wheel_for_this_machine()
    if wheel is None:
        raise DownloadError(f"There is no ONNX Runtime for this computer ({sys.platform}, {platform.machine()}, "
                            f"Python 3.{sys.version_info[1]}).")
    archive = data_dir() / "onnxruntime.whl"
    staging = data_dir() / "onnxruntime.unpacking"
    try:
        fetch(wheel, archive, progress, cancel)
        shutil.rmtree(staging, ignore_errors=True)
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(staging)
        shutil.rmtree(runtime_dir(), ignore_errors=True)
        staging.replace(runtime_dir())
    except (OSError, zipfile.BadZipFile) as e:
        raise DownloadError(f"Could not unpack ONNX Runtime: {e}") from e
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)


def import_model(source: Path) -> None:
    """Take the model from a file the user has, if it is exactly the pinned one."""
    digest = hashlib.sha256()
    try:
        with open(source, "rb") as f:
            while block := f.read(1 << 20):
                digest.update(block)
        if digest.hexdigest() != MODEL.sha256:
            raise DownloadError("That is not the model this version of the plugin uses (its SHA-256 differs).")
        model_path().parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, model_path())
    except OSError as e:
        raise DownloadError(f"Could not copy the model: {e}") from e


def remove() -> bool:
    """Delete what was downloaded. ``False`` if something is in use and will need another try."""
    shutil.rmtree(data_dir(), ignore_errors=True)
    return not data_dir().exists()


class Downloader(threading.Thread):
    """Fetches whatever is missing. The page polls ``done_bytes``, ``finished`` and ``error``."""

    def __init__(self) -> None:
        super().__init__(name="scunet-download", daemon=True)
        self.total_bytes = pending_bytes()
        self.done_bytes = 0
        self.error = ""
        self.cancelled = False
        self.finished = threading.Event()
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def _progress(self, count: int) -> None:
        self.done_bytes += count

    def run(self) -> None:
        try:
            if not has_runtime():
                install_runtime(self._progress, self._cancel)
            if not has_model():
                fetch(MODEL, model_path(), self._progress, self._cancel)
        except Cancelled:
            self.cancelled = True
        except DownloadError as e:
            self.error = str(e)
        except Exception as e:  # the page must always hear how it ended
            logger.exception("SCUNet download failed")
            self.error = str(e)
        finally:
            self.finished.set()
