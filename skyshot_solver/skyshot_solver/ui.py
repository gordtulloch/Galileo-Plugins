# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The plugin's page under Options > Skyshot: the program and star index (downloaded to fixed places
under Galileo's data folder, so no path is ever asked for), the solve mode and the time limit
(SKY-030 … SKY-070, SKY-120). Every control has an entry in the plugin's help file."""

from __future__ import annotations

import asyncio
import logging
import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from skyshot_solver import backend, credits, data, engine
from skyshot_solver.settings import DEADLINE_RANGE_S, MODES, SkyshotSettings

logger = logging.getLogger(__name__)


class _Events(QObject):
    """Signals the worker thread emits; Qt delivers them on the UI thread."""
    planned = Signal(object, str)           # (Release, preset)
    progress = Signal(object, object, str)  # byte counts; `int` would be a C int and overflow past 2 GiB
    finished = Signal(str, bool)            # (message, ok)


def _gb(n: float) -> str:
    return f"{n / 1e9:.2f} GB" if n >= 1e8 else f"{n / 1e6:.0f} MB"


class SettingsPage(QWidget):
    """Options > Skyshot."""

    def __init__(self, settings: SkyshotSettings) -> None:
        super().__init__()
        self._settings = settings
        self._events = _Events(self)
        self._events.planned.connect(self._confirm_download)
        self._events.progress.connect(self._on_progress)
        self._events.finished.connect(self._on_finished)
        self._cancel = threading.Event()
        self._busy = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        heading = QLabel("Skyshot")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)
        intro = QLabel("Skyshot is a fast blind plate solver: it needs no position hint. It needs its program "
                       "and a star index, which the buttons below download for you. Choose it as the solver "
                       "under Options > Solve.")
        intro.setWordWrap(True)
        intro.setObjectName("StatusHint")
        layout.addWidget(intro)
        self.status = QLabel("")
        self.status.setObjectName("StatusHint")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        form = QFormLayout()
        layout.addLayout(form)
        self.mode_combo = QComboBox()
        for mode in MODES:
            self.mode_combo.addItem(mode.capitalize(), mode)
        self.mode_combo.setCurrentIndex(MODES.index(settings.mode))
        form.addRow("Solve mode", self.mode_combo)
        self.deadline_spin = QSpinBox()
        self.deadline_spin.setRange(*DEADLINE_RANGE_S)
        self.deadline_spin.setSuffix(" s")
        self.deadline_spin.setValue(settings.deadline_s)
        form.addRow("Solve time limit", self.deadline_spin)

        self.where = QLabel("")
        self.where.setObjectName("StatusHint")
        self.where.setWordWrap(True)
        self.where.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.where)

        self.mode_combo.currentIndexChanged.connect(lambda _index: self.save())
        self.deadline_spin.setKeyboardTracking(False)
        self.deadline_spin.valueChanged.connect(lambda _value: self.save())

        row = QHBoxLayout()
        self.engine_btn = QPushButton("Download Skyshot program")
        self.engine_btn.clicked.connect(self._start_engine)
        build = engine.build_for(engine.current_target())
        if build is None:
            self.engine_btn.setEnabled(False)
            self.engine_btn.setToolTip("No prebuilt Skyshot program is published for this computer yet. "
                                       "Build it from the Skyshot repository and put it in the program folder (Open folder).")
        self.full_btn = QPushButton("Download Full index")
        self.full_btn.clicked.connect(lambda: self._start_plan(data.PRESET_FULL))
        self.deep_btn = QPushButton("Download Deep index")
        self.deep_btn.clicked.connect(lambda: self._start_plan(data.PRESET_DEEP))
        self.cancel_btn = QPushButton("Cancel download")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel.set)
        self.check_btn = QPushButton("Check index")
        self.check_btn.clicked.connect(self.check_index)
        self.open_btn = QPushButton("Open folder")
        self.open_btn.clicked.connect(self.open_folder)
        for btn in (self.engine_btn, self.full_btn, self.deep_btn, self.cancel_btn, self.check_btn, self.open_btn):
            row.addWidget(btn)
        row.addStretch(1)
        layout.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setVisible(False)
        layout.addWidget(self.bar)
        self.detail = QLabel("")
        self.detail.setObjectName("StatusHint")
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        layout.addStretch(1)
        self.credit = QLabel(credits.PAGE_CREDIT_HTML)
        self.credit.setObjectName("StatusHint")
        self.credit.setWordWrap(True)
        self.credit.setOpenExternalLinks(True)
        layout.addWidget(self.credit)
        self.refresh_status()

    # -- helpers -----------------------------------------------------------------------------

    def open_folder(self) -> None:
        """Show Skyshot's folder in the file manager, creating it first if need be."""
        root = self._settings.data_root
        try:
            self._settings.program_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.detail.setText(f"Could not create {root}: {exc}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(root)))

    def refresh_status(self) -> None:
        root = self._settings.data_root
        exe = backend.find_executable(root)
        index = self._settings.resolved_index()
        slots = data.installed_slots(root)
        parts = [f"Program: {exe or 'not installed'}",
                 f"Index: {index if index is not None else 'not installed'}"]
        if slots:
            parts.append("Downloaded: " + ", ".join(slots))
        ready = bool(exe) and index is not None
        self.status.setText(("Ready. " if ready else "Not ready. ") + "   ".join(parts))
        self.where.setText(
            f"Everything is kept in {root}. To use a Skyshot program you built yourself, put it in "
            f"{self._settings.program_dir}.")

    def save(self) -> None:
        self._settings.mode = self.mode_combo.currentData()
        self._settings.deadline_s = self.deadline_spin.value()
        self.refresh_status()
        if not self._busy:                      # a running download owns the detail line
            self.detail.setText("Saved.")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        for btn in (self.full_btn, self.deep_btn, self.check_btn, self.open_btn):
            btn.setEnabled(not busy)
        self.engine_btn.setEnabled(not busy and engine.build_for(engine.current_target()) is not None)
        self.cancel_btn.setEnabled(busy)
        self.bar.setVisible(busy)

    # -- downloading -------------------------------------------------------------------------

    def _start_engine(self) -> None:
        """Download the prebuilt Skyshot program for this computer, after asking."""
        if self._busy:
            return
        target = engine.current_target()
        build = engine.build_for(target)
        if build is None:
            return
        self.save()
        root = self._settings.data_root
        existing = engine.installed_executable(root)
        if existing is not None:
            self.detail.setText(f"Already downloaded: {existing}")
            self.refresh_status()
            return
        ask = QMessageBox.question(
            self, "Download Skyshot program",
            f"Download the Skyshot program for {target} ({_gb(build['bytes'])}) from Galileo's plugin releases?\n\n"
            f"{credits.DOWNLOAD_PROGRAM_NOTICE} It is checked against a checksum built into this plugin, and it "
            "runs on this computer like any program you install. It is not code-signed.\n\n"
            "Continue?")
        if ask != QMessageBox.StandardButton.Yes:
            return
        self._cancel.clear()
        self._set_busy(True)
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)

        def work() -> None:
            try:
                exe = engine.download_engine(
                    root, progress=lambda d, t, text: self._events.progress.emit(d, t, text), cancel=self._cancel)
            except data.Cancelled:
                self._events.finished.emit("Download cancelled. Press the button again to resume.", True)
            except data.DataError as exc:
                self._events.finished.emit(str(exc), False)
            except Exception as exc:
                logger.exception("Skyshot program install failed")
                self._events.finished.emit(f"Install failed: {exc}", False)
            else:
                self._events.finished.emit(f"Skyshot program installed: {exe}", True)

        threading.Thread(target=work, name="skyshot-engine", daemon=True).start()

    def _start_plan(self, preset: str) -> None:
        """Fetch the release manifest (off the UI thread), then ask the user to confirm the sizes."""
        if self._busy:
            return
        self.save()
        self._cancel.clear()
        self._set_busy(True)
        self.bar.setRange(0, 0)
        self.detail.setText("Fetching the release list…")

        def work() -> None:
            try:
                release = data.fetch_release()
                release.plan(preset)
            except data.DataError as exc:
                self._events.finished.emit(str(exc), False)
                return
            self._events.planned.emit(release, preset)

        threading.Thread(target=work, name="skyshot-plan", daemon=True).start()

    def _confirm_download(self, release: data.Release, preset: str) -> None:
        root = self._settings.data_root
        todo = [(s, a) for s, a in release.plan(preset)
                if not (data.install_dir(root, release.release_id) / s).exists()]
        if not todo:
            self._on_finished("That index is already installed.", True)
            return
        total = sum(a.size for _, a in todo)
        need = data.disk_needed(release, preset, root, root / "download-cache" / release.release_id)
        ask = QMessageBox.question(
            self, "Download Skyshot index",
            f"Download {_gb(total)} into\n{data.install_dir(root, release.release_id)}\n\n"
            f"About {_gb(need)} of disk space is needed while it unpacks. The download can be cancelled "
            "and resumed, and each file is checked against its published checksum.\n\n"
            f"{credits.DOWNLOAD_INDEX_NOTICE}\n\nContinue?")
        if ask != QMessageBox.StandardButton.Yes:
            self._on_finished("Download cancelled.", True)
            return
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)

        def work() -> None:
            try:
                done = data.install_preset(
                    release, preset, root,
                    progress=lambda d, t, text: self._events.progress.emit(d, t, text), cancel=self._cancel)
            except data.Cancelled:
                self._events.finished.emit("Download cancelled. Press the button again to resume.", True)
            except data.DataError as exc:
                self._events.finished.emit(str(exc), False)
            except Exception as exc:
                logger.exception("Skyshot index install failed")
                self._events.finished.emit(f"Install failed: {exc}", False)
            else:
                self._events.finished.emit(f"Installed: {', '.join(done) or 'nothing new'}.", True)

        threading.Thread(target=work, name="skyshot-install", daemon=True).start()

    def _on_progress(self, done: int, total: int, text: str) -> None:
        self.bar.setRange(0, 1000)
        self.bar.setValue(int(1000 * done / total) if total else 0)
        self.detail.setText(f"{text} ({_gb(done)} of {_gb(total)})" if total else text)

    def _on_finished(self, message: str, ok: bool) -> None:
        self._set_busy(False)
        self.detail.setText(message if ok else f"Failed: {message}")
        self.refresh_status()

    # -- checking ----------------------------------------------------------------------------

    def check_index(self) -> None:
        """Run ``skyshot inspect`` on the index and show what it says."""
        exe = backend.find_executable(self._settings.data_root)
        index = self._settings.resolved_index()
        if not exe or index is None:
            self.detail.setText(
                ("The Skyshot program is not installed: press Download Skyshot program. " if not exe else "")
                + ("The star index is not installed: press Download Full index." if index is None else ""))
            return
        self._set_busy(True)
        self.bar.setRange(0, 0)
        self.cancel_btn.setEnabled(False)

        def work() -> None:
            ok, text = asyncio.run(backend.inspect_index(exe, index))
            self._events.finished.emit(("Index OK. " if ok else "Index check failed. ") + text, ok)

        threading.Thread(target=work, name="skyshot-inspect", daemon=True).start()
