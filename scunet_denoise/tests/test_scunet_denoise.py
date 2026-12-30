# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""scunet_denoise tests: TC-SDN-010 … TC-SDN-060 (docs/plugins/scunet_denoise/SRS.md in Galileo).

The model and ONNX Runtime are replaced by stand-ins; nothing is downloaded."""

from __future__ import annotations

import hashlib
import io
import threading
import zipfile

import numpy as np
import pytest

from scunet_denoise import denoiser, downloads


class _Store(dict):
    def set(self, key, value):
        self[key] = value


@pytest.fixture(autouse=True)
def _data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(downloads, "data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(downloads.importlib.util, "find_spec", lambda name: None)


def _serve(monkeypatch, payloads):
    monkeypatch.setattr(downloads.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(payloads[url]))


def _item(url, payload):
    return downloads.Item(url, hashlib.sha256(payload).hexdigest(), len(payload))


@pytest.mark.requirement("TC-SDN-010")
@pytest.mark.priority("P2")
@pytest.mark.parametrize("shape", [(100, 150, 3), (900, 1000, 3), (267, 150)])
def test_tc_sdn_010_tiles_cover_the_picture_and_keep_its_shape(shape):
    """SDN-010: a model that changes nothing gives the picture back, whatever its size, mono or colour."""
    image = np.random.default_rng(1).integers(0, 256, shape, dtype=np.uint8)
    reported = []

    def run(tile):
        assert tile.shape == (1, 3, 256, 256)
        return tile

    assert np.array_equal(denoiser.denoise(image, run, reported.append), image)
    assert reported == sorted(reported) and reported[-1] == 1.0


@pytest.mark.requirement("TC-SDN-020")
@pytest.mark.priority("P2")
def test_tc_sdn_020_download_is_verified_and_unpacked(monkeypatch):
    """SDN-020: the runtime wheel is unpacked without pip and a file with the wrong hash is not kept."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("onnxruntime/__init__.py", "")
    wheel, model = buffer.getvalue(), b"model"
    monkeypatch.setattr(downloads, "wheel_for_this_machine", lambda: _item("https://w", wheel))
    monkeypatch.setattr(downloads, "MODEL", _item("https://m", model))
    _serve(monkeypatch, {"https://w": wheel, "https://m": b"other"})

    job = downloads.Downloader()
    job.run()
    assert "SHA-256" in job.error
    assert downloads.has_runtime() and not downloads.has_model()
    assert not list(downloads.data_dir().glob("*.part"))

    _serve(monkeypatch, {"https://w": wheel, "https://m": model})
    job = downloads.Downloader()
    job.run()
    assert not job.error and downloads.has_model() and job.done_bytes == len(model)


@pytest.mark.requirement("TC-SDN-030")
@pytest.mark.priority("P2")
def test_tc_sdn_030_nothing_is_ready_until_asked_and_cancel_leaves_nothing(monkeypatch):
    """SDN-030: a new install is not ready and has fetched nothing; a cancelled download keeps no part file."""
    assert not denoiser.Denoiser(_Store()).ready()
    assert not downloads.data_dir().exists()
    item = _item("https://m", b"x" * 100)
    _serve(monkeypatch, {"https://m": b"x" * 100})
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(downloads.Cancelled):
        downloads.fetch(item, downloads.model_path(), lambda n: None, cancel)
    assert not list(downloads.data_dir().iterdir())


@pytest.mark.requirement("TC-SDN-040")
@pytest.mark.priority("P2")
def test_tc_sdn_040_switched_off_is_not_ready(monkeypatch):
    """SDN-040: the Denoise thumbnails switch is kept in the plugin's settings and turns processing off."""
    monkeypatch.setattr(downloads, "has_model", lambda: True)
    monkeypatch.setattr(downloads, "has_runtime", lambda: True)
    store = _Store()
    worker = denoiser.Denoiser(store)
    assert worker.ready()
    worker.enabled = False
    assert not worker.ready() and store["enabled"] is False


@pytest.mark.requirement("TC-SDN-050")
@pytest.mark.priority("P2")
def test_tc_sdn_050_model_from_a_file_and_removal(tmp_path, monkeypatch):
    """SDN-050: only the pinned model is accepted from a file, and Remove deletes what was fetched."""
    monkeypatch.setattr(downloads, "MODEL", _item("https://m", b"model"))
    good, bad = tmp_path / "good.onnx", tmp_path / "bad.onnx"
    good.write_bytes(b"model")
    bad.write_bytes(b"nope!")
    with pytest.raises(downloads.DownloadError):
        downloads.import_model(bad)
    downloads.import_model(good)
    assert downloads.has_model()
    assert downloads.remove() and not downloads.has_model()


@pytest.mark.requirement("TC-SDN-060")
@pytest.mark.priority("P2")
def test_tc_sdn_060_registers_a_processor_and_needs_no_pip(tmp_path):
    """SDN-060: activating registers a thumbnail processor; the manifest has no pip requirements."""
    import tomllib
    from pathlib import Path

    from scunet_denoise import ScunetDenoisePlugin

    registered = []

    class Context:
        def settings(self):
            return _Store()

        def register_thumbnail_processor(self, processor):
            registered.append(processor)

    ScunetDenoisePlugin().activate(Context())
    assert registered[0].oversample == 2
    manifest = tomllib.loads((Path(__file__).parents[1] / "plugin.toml").read_text(encoding="utf-8"))
    assert "requires" not in manifest
