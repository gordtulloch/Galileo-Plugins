# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Options > SCUNet Denoise: switch it on or off, and download or remove what it needs (SDN-030, SDN-050).
Every control has an entry in the plugin's help file."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from scunet_denoise import downloads
from scunet_denoise.denoiser import Denoiser


def _megabytes(count: int) -> str:
    return f"{count / 1e6:.0f} MB"


class SettingsPage(QWidget):
    def __init__(self, denoiser: Denoiser, supported: bool = True) -> None:
        super().__init__()
        self._denoiser = denoiser
        self._supported = supported
        self._downloader: downloads.Downloader | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        heading = QLabel("SCUNet Denoise")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)
        intro = QLabel("Removes noise from the Library's thumbnails with the SCUNet network. A thumbnail appears "
                       "as usual and is replaced by the cleaner one when it is ready, which takes from a few "
                       "seconds to a few minutes each. Your images are not changed.")
        intro.setWordWrap(True)
        intro.setObjectName("StatusHint")
        layout.addWidget(intro)

        self.enabled_check = QCheckBox("Denoise thumbnails")
        self.enabled_check.setChecked(denoiser.enabled)
        self.enabled_check.setToolTip("Denoise each thumbnail Galileo makes from now on.")
        self.enabled_check.toggled.connect(self._toggle)
        layout.addWidget(self.enabled_check)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        row = QHBoxLayout()
        self.download_btn = QPushButton("Download")
        self.download_btn.setToolTip("Download ONNX Runtime and the SCUNet model. Nothing is fetched until "
                                     "you press this.")
        self.download_btn.clicked.connect(self.download)
        self.cancel_btn = QPushButton("Cancel download")
        self.cancel_btn.setToolTip("Stop downloading. Anything that already arrived complete is kept.")
        self.cancel_btn.clicked.connect(self.cancel)
        self.model_btn = QPushButton("Choose model file…")
        self.model_btn.setToolTip("Use a model file you already have instead of downloading it.")
        self.model_btn.clicked.connect(self.choose_model)
        self.remove_btn = QPushButton("Remove downloads")
        self.remove_btn.setToolTip("Delete the downloaded files to get the disk space back.")
        self.remove_btn.clicked.connect(self.remove)
        for button in (self.download_btn, self.cancel_btn, self.model_btn, self.remove_btn):
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        layout.addWidget(self.progress)
        layout.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._poll)
        self.refresh()

    def _toggle(self, checked: bool) -> None:
        self._denoiser.enabled = checked
        self.refresh()

    def refresh(self, message: str = "") -> None:
        if not self._supported:  # an older Galileo: nothing here would ever run
            self.status.setText("This version of Galileo cannot process thumbnails. Update Galileo to use this plugin.")
            for widget in (self.enabled_check, self.download_btn, self.cancel_btn, self.model_btn, self.progress):
                widget.setEnabled(False)
            self.progress.setVisible(False)
            self.remove_btn.setEnabled(downloads.data_dir().exists())
            return
        busy = self._downloader is not None
        pending = downloads.pending_bytes()
        have = downloads.has_model() and downloads.has_runtime()
        if message:
            text = message
        elif have:
            text = "Ready." if self._denoiser.enabled else "Downloaded, but switched off."
        else:
            missing = [name for name, there in (("ONNX Runtime", downloads.has_runtime()),
                                                ("the SCUNet model", downloads.has_model())) if not there]
            text = f"Not ready: {' and '.join(missing)} still needed ({_megabytes(pending)} to download)."
        self.status.setText(text)
        self.download_btn.setEnabled(not busy and not have)
        self.cancel_btn.setEnabled(busy)
        self.model_btn.setEnabled(not busy and not downloads.has_model())
        self.remove_btn.setEnabled(not busy and downloads.data_dir().exists())
        self.progress.setVisible(busy)

    def download(self) -> None:
        answer = QMessageBox.question(
            self, "Download",
            f"Download {_megabytes(downloads.pending_bytes())}? This can take several minutes on a slow "
            "connection. You can keep using Galileo while it runs.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._downloader = downloads.Downloader()
        self.progress.setValue(0)
        self._downloader.start()
        self._timer.start()
        self.refresh("Downloading…")

    def cancel(self) -> None:
        if self._downloader is not None:
            self._downloader.cancel()

    def _poll(self) -> None:
        job = self._downloader
        if job is None:
            return
        if not job.finished.is_set():
            self.progress.setValue(int(100 * job.done_bytes / max(1, job.total_bytes)))
            self.status.setText(f"Downloading… {_megabytes(job.done_bytes)} of {_megabytes(job.total_bytes)}")
            return
        self._timer.stop()
        self._downloader = None
        self.refresh("Download cancelled." if job.cancelled else f"Download failed. {job.error}" if job.error else "")

    def choose_model(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "SCUNet model", "", "ONNX model (*.onnx)")
        if not path:
            return
        try:
            downloads.import_model(Path(path))
        except downloads.DownloadError as e:
            self.refresh(str(e))
            return
        self.refresh()

    def remove(self) -> None:
        self._denoiser.release()
        done = downloads.remove()
        self.refresh("" if done else "Some files are in use. Restart Galileo and press Remove downloads again.")
