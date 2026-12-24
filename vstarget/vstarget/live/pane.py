# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Gord Tulloch

"""The Live Photometry pane (VST-AN-130): readout, light curve and export."""

from __future__ import annotations

import asyncio
import logging
import threading

from galileo.bus import FrameTakenEvent, get_bus
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from vstarget.live.pipeline import NOT_FOR_REPORTS, LivePhotometry, Reading, export_csv

logger = logging.getLogger(__name__)

_NAMESPACE = "plugin.VSTPlugin"


class Worker:
    """Measures on its own thread. Only the newest waiting frame is kept, so it never falls behind (VST-AN-130)."""

    def __init__(self, photometry: LivePhotometry, done) -> None:
        self.photometry, self._done = photometry, done
        self._waiting: tuple | None = None
        self._busy = False
        self._condition = threading.Condition()
        self._thread: threading.Thread | None = None

    def submit(self, *job) -> None:
        with self._condition:
            self._waiting = job
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True, name="live-photometry")
                self._thread.start()
            self._condition.notify_all()

    def cancel(self) -> None:
        with self._condition:
            self._waiting = None

    def idle(self, timeout: float = 30.0) -> bool:
        """Wait until nothing is waiting or being measured (tests)."""
        with self._condition:
            return self._condition.wait_for(lambda: self._waiting is None and not self._busy, timeout)

    def _run(self) -> None:
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._waiting is not None)
                job, self._waiting, self._busy = self._waiting, None, True
            try:
                reading = asyncio.run(self.photometry.measure(*job))
                if reading is not None:
                    self._done(reading)
            except Exception:
                logger.exception("Live photometry failed")
            finally:
                with self._condition:
                    self._busy = False
                    self._condition.notify_all()


class LightCurve(QWidget):
    """Magnitude against time, brighter upwards, with error bars."""

    def __init__(self) -> None:
        super().__init__()
        self.points: list[tuple[float, float, float]] = []      # jd, magnitude, uncertainty
        self.setMinimumHeight(160)
        self.setToolTip("The magnitudes measured so far, brighter at the top.")

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        colour = self.palette().text().color()
        painter.setPen(QPen(colour, 1))
        box = self.rect().adjusted(52, 8, -8, -20)
        painter.drawRect(box)
        if not self.points:
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "No readings yet")
            return
        first, last = self.points[0][0], self.points[-1][0]
        low = min(m - e for _, m, e in self.points)
        high = max(m + e for _, m, e in self.points)
        span_t, span_m = max(last - first, 1e-4), max(high - low, 0.05)

        def at(jd: float, magnitude: float) -> QPointF:
            return QPointF(box.left() + 6 + (box.width() - 12) * (jd - first) / span_t,
                           box.top() + box.height() * (magnitude - low) / span_m)

        painter.drawText(2, box.top() + 10, f"{low:.2f}")
        painter.drawText(2, box.bottom(), f"{low + span_m:.2f}")
        painter.drawText(box.left(), self.height() - 5, f"{(last - first) * 24 * 60:.0f} min")
        painter.setBrush(colour)
        for jd, magnitude, error in self.points:
            painter.drawLine(at(jd, magnitude - error), at(jd, magnitude + error))
            painter.drawEllipse(at(jd, magnitude), 2.5, 2.5)


class LivePane(QWidget):
    measured = Signal(object)

    def __init__(self, photometry: LivePhotometry | None = None) -> None:
        super().__init__()
        from galileo.settings_store import get_setting

        self.readings: list[Reading] = []
        self.worker = Worker(photometry or LivePhotometry(), self.measured.emit)
        self._subscribed = False
        layout = QVBoxLayout(self)

        self.enable_check = QCheckBox("Measure new frames")
        self.enable_check.setToolTip("Measure the variable star in each light frame as it is taken.")
        layout.addWidget(self.enable_check)
        form = QFormLayout()
        self.target_edit = QLineEdit()
        self.target_edit.setPlaceholderText("The Imaging screen's object")
        self.target_edit.setToolTip("The star to measure. Leave empty to use the frame's object name.")
        form.addRow("Target", self.target_edit)
        self.gain_spin = QDoubleSpinBox()
        self.gain_spin.setRange(0.01, 100.0)
        self.gain_spin.setValue(float(get_setting(_NAMESPACE, "live_gain") or 1.0))
        self.gain_spin.setToolTip("The camera's electrons per ADU at the gain in use, for the uncertainty.")
        form.addRow("Electrons per ADU", self.gain_spin)
        layout.addLayout(form)

        self.value_label = QLabel("—")
        font = self.value_label.font()
        font.setPointSize(font.pointSize() + 10)
        self.value_label.setFont(font)
        layout.addWidget(self.value_label)
        self.detail_label = QLabel("")
        self.detail_label.setWordWrap(True)
        layout.addWidget(self.detail_label)
        self.curve = LightCurve()
        layout.addWidget(self.curve, 1)
        row = QHBoxLayout()
        self.export_button = QPushButton("Export CSV")
        self.export_button.setToolTip("Save the readings to a spreadsheet file.")
        self.clear_button = QPushButton("Clear")
        self.clear_button.setToolTip("Forget the readings and solve the field again.")
        row.addWidget(self.export_button)
        row.addWidget(self.clear_button)
        row.addStretch(1)
        layout.addLayout(row)
        note = QLabel(NOT_FOR_REPORTS)
        note.setWordWrap(True)
        note.setObjectName("StatusHint")
        layout.addWidget(note)

        self.measured.connect(self.show_reading)          # from the worker's thread: delivered on the UI's
        self.enable_check.toggled.connect(self.set_measuring)
        self.gain_spin.valueChanged.connect(self._set_gain)
        self.export_button.clicked.connect(self._export)
        self.clear_button.clicked.connect(self.clear)
        self._set_gain(self.gain_spin.value())
        self.destroyed.connect(lambda _=None, handler=self._frame: get_bus().unsubscribe(FrameTakenEvent, handler))

    def set_measuring(self, on: bool) -> None:
        if on != self._subscribed:
            self._subscribed = on
            (get_bus().subscribe if on else get_bus().unsubscribe)(FrameTakenEvent, self._frame)
        if not on:
            self.worker.cancel()
        if self.enable_check.isChecked() != on:
            self.enable_check.setChecked(on)

    def _frame(self, event) -> None:
        """On the capture thread: copy what is needed and return."""
        self.worker.submit(event.frame, dict(event.metadata), event.max_adu, self._target)

    _target = ""          # read by the capture thread, so kept apart from the widget

    def _set_gain(self, value: float) -> None:
        from galileo.settings_store import set_setting

        self.worker.photometry.gain = value
        set_setting(_NAMESPACE, "live_gain", value)

    def show_reading(self, reading: Reading) -> None:
        if self.readings and self.readings[-1].target != reading.target:
            self.readings.clear()
            self.curve.points.clear()
        self.readings.append(reading)
        if reading.ok:
            self.value_label.setText(f"{reading.magnitude:.3f} ± {reading.uncertainty:.3f} {reading.band}")
            check = "" if reading.check_error is None else f", check star off by {reading.check_error:+.3f}"
            lines = [f"{reading.target} at {reading.time_utc[11:]} UT, {reading.comparisons} comparisons{check}"]
            if not self.curve.points or self.curve.points[-1][0] != reading.jd:
                self.curve.points.append((reading.jd, reading.magnitude, reading.uncertainty))
        else:
            self.value_label.setText("—")
            lines = [f"{reading.target or 'No target'} at {reading.time_utc[11:]} UT: {reading.reason}"]
        self.detail_label.setText("\n".join(lines + reading.warnings))
        self.curve.update()

    def clear(self) -> None:
        self.readings.clear()
        self.curve.points.clear()
        self.worker.photometry.forget()
        self.value_label.setText("—")
        self.detail_label.setText("")
        self.curve.update()

    def _export(self) -> None:
        if not any(r.ok for r in self.readings):
            QMessageBox.information(self, "Export CSV", "There are no readings to export yet.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "live_photometry.csv", "CSV (*.csv)")
        if path:
            export_csv(self.readings, path)


def build_live_pane() -> LivePane:
    from galileo.ui.help import tag_help_screen

    pane = LivePane()
    pane.target_edit.textChanged.connect(lambda text: setattr(pane, "_target", text.strip()))
    return tag_help_screen(pane, "vstarget.live")
