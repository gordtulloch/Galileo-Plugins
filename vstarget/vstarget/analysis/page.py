# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The VS Analysis screen: one row per library session, with the image-display operations.

Laid out like the standalone VSTarget application's image display, but a row is a whole
session (``VST-AN-110``), so there is nothing to tick image by image.
"""

from __future__ import annotations

from pathlib import Path

COLUMNS = (
    "", "Object", "WCS", "Stacked", "Processed", "Type", "Filter", "Frames", "Exp (s)", "Binning",
    "UT", "Telescope", "Instrument", "Calibrated", "CCD Temp",
)
_C_CHECK, _C_OBJECT, _C_WCS, _C_STACKED, _C_PROCESSED, _C_UT = 0, 1, 2, 3, 4, 10


def build_analysis_page() -> object:
    """Return the Variable Star Analysis panel widget."""
    from vstarget.see_through import see_through
    from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer, Signal
    from PySide6.QtGui import QColor, QDoubleValidator, QFontDatabase
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QApplication,
        QCheckBox,
        QComboBox,
        QDialog,
        QFileDialog,
        QHBoxLayout,
        QHeaderView,
        QLabel,
        QLineEdit,
        QMessageBox,
        QPlainTextEdit,
        QPushButton,
        QStyle,
        QStyleOptionButton,
        QTableWidget,
        QTableWidgetItem,
        QVBoxLayout,
        QWidget,
    )
    from shiboken6 import isValid

    from vstarget import host
    from vstarget.analysis import operations
    from vstarget.analysis.library_sessions import (
        LibraryUnavailable,
        delete_session_frames,
        list_variable_star_sessions,
        session_frames,
    )
    from vstarget.analysis.transform_apply import can_transform, usable_pairs
    from vstarget.planning.table_models import TRANSPARENT_VIEW

    _STACK_ROLE = Qt.ItemDataRole.UserRole + 1
    page = QWidget()
    page.setObjectName("VSTAnalysisPage")
    outer = QVBoxLayout(page)
    outer.setContentsMargins(16, 12, 16, 12)
    outer.setSpacing(8)

    title = QLabel("Variable Star Analysis")
    title.setObjectName("PageTitle")
    outer.addWidget(title)

    def _button(text: str, tip: str, layout) -> QPushButton:
        button = QPushButton(text)
        button.setToolTip(tip)
        layout.addWidget(button)
        return button

    class _CheckHeader(QHeaderView):
        """A header with a tick box above the selection column."""

        toggled = Signal(bool)

        def __init__(self) -> None:
            super().__init__(Qt.Orientation.Horizontal)
            self.state = Qt.CheckState.Unchecked
            self.setSectionsClickable(True)

        def set_state(self, state) -> None:
            self.state = state
            self.viewport().update()

        def paintSection(self, painter, rect, index) -> None:
            painter.save()
            super().paintSection(painter, rect, index)
            painter.restore()
            if index != _C_CHECK:
                return
            option = QStyleOptionButton()
            size = self.style().pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth)
            option.rect = QRect(rect.x() + (rect.width() - size) // 2,
                                rect.y() + (rect.height() - size) // 2, size, size)
            option.state = QStyle.StateFlag.State_Enabled | {
                Qt.CheckState.Checked: QStyle.StateFlag.State_On,
                Qt.CheckState.PartiallyChecked: QStyle.StateFlag.State_NoChange,
                Qt.CheckState.Unchecked: QStyle.StateFlag.State_Off,
            }[self.state]
            self.style().drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorCheckBox, option, painter, self)

        def mousePressEvent(self, event) -> None:
            # A click on the box ticks or unticks everything; it never sorts the column.
            if self.logicalIndexAt(event.position().toPoint()) == _C_CHECK:
                self.toggled.emit(self.state != Qt.CheckState.Checked)
                return
            super().mousePressEvent(event)

    # --- Session table ----------------------------------------------------
    top_row = QHBoxLayout()
    top_row.addWidget(QLabel("Variable-star sessions in the image library"), 1)
    processed_box = QCheckBox("Show Processed?")
    processed_box.setToolTip("List the sessions that have already been analyzed")
    processed_box.setChecked(operations.show_processed())
    top_row.addWidget(processed_box)
    live_btn = _button("Live Photometry", "Open the pane that measures frames as they are taken", top_row)

    def _show_live() -> None:
        from vstarget import host
        if host.show_live_photometry is not None:
            host.show_live_photometry()

    live_btn.clicked.connect(_show_live)
    refresh_btn = _button("Refresh", "Re-read the image library", top_row)
    select_all_btn = _button("Select All", "Tick every session", top_row)
    clear_btn = _button("Clear", "Untick every session", top_row)
    outer.addLayout(top_row)

    table = QTableWidget(0, len(COLUMNS))
    table.setObjectName("VSTAnalysisSessionTable")
    table.setStyleSheet(TRANSPARENT_VIEW)
    header = _CheckHeader()
    table.setHorizontalHeader(header)
    table.setHorizontalHeaderLabels(list(COLUMNS))
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    # A stable sort on Object keeps the library's newest-first order within each star.
    table.horizontalHeader().setSortIndicator(_C_OBJECT, Qt.SortOrder.AscendingOrder)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    table.horizontalHeader().setStretchLastSection(True)
    table.setMinimumHeight(220)
    outer.addWidget(table, 2)

    status_label = QLabel("")
    status_label.setObjectName("VSTAnalysisStatusLabel")
    status_label.setWordWrap(True)
    outer.addWidget(status_label)

    # --- Parameters -------------------------------------------------------
    params = QHBoxLayout()
    target_edit = QLineEdit()
    target_edit.setPlaceholderText("Override the AAVSO name (one session ticked)")
    filter_combo = QComboBox()
    filter_combo.addItems(["V", "B", "R", "I", "U"])
    filter_combo.setToolTip("Used only for a session whose catalogued filter is blank")
    aperture_edit = QLineEdit("8")
    aperture_edit.setValidator(QDoubleValidator(0.5, 200.0, 2, page))
    aperture_edit.setMaximumWidth(60)
    aperture_edit.setToolTip(
        "Measuring aperture, in pixels. The sky annulus scales with it (1.5x to 2.5x the radius)."
    )
    for text, widget in (("Target star:", target_edit), ("Filter band:", filter_combo),
                         ("Aperture radius (px):", aperture_edit)):
        params.addWidget(QLabel(text))
        params.addWidget(widget, 1 if widget is target_edit else 0)
    outer.addLayout(params)

    # --- Operations -------------------------------------------------------
    actions = QHBoxLayout()
    stack_btn = _button("Stack", "Mean-stack the frames of each ticked session", actions)
    delete_btn = _button("Delete", "Delete the frames of the ticked sessions from the library", actions)
    header_btn = _button("Header", "Show the FITS headers of one ticked session", actions)
    solve_btn = _button("Plate Solve", "Plate-solve the stack of each ticked session, or its only frame", actions)
    run_btn = _button("Analyze", "Aperture photometry on every frame of the ticked sessions", actions)
    transform_btn = _button(
        "Transform", "Photometry across two or more filters, then apply the Pier's saved transforms", actions
    )
    calibrate_btn = _button(
        "Calibrate Exposure", "Measure telescope and filter throughput from one ticked session", actions
    )
    actions.addStretch(1)
    stop_btn = _button("Stop", "Stop after the frame or session being worked on", actions)
    stop_btn.setEnabled(False)
    export_btn = _button("Export AAVSO Report...", "Save the results as a WebObs report", actions)
    outer.addLayout(actions)

    results_label = QLabel("Results")
    results_label.setObjectName("SectionLabel")
    outer.addWidget(results_label)

    results_table = QTableWidget(0, 6)
    results_table.setStyleSheet(TRANSPARENT_VIEW)
    results_table.setHorizontalHeaderLabels(
        ["Target", "JD", "Magnitude", "Uncertainty", "Filter", "Transformed"]
    )
    results_table.horizontalHeader().setStretchLastSection(True)
    results_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    results_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    outer.addWidget(results_table, 1)

    _measurements: list = []
    # Dicts and not plain names, because nested handlers rebind them.
    _job: dict = {"worker": None}
    _summaries: dict = {"worker": None}
    _processed: dict = {}      # session id -> transformed
    _busy_widgets = (
        processed_box, refresh_btn, select_all_btn, clear_btn, table, stack_btn, delete_btn, header_btn,
        solve_btn, run_btn, transform_btn, calibrate_btn, export_btn,
    )

    def _info(text: str) -> None:
        QMessageBox.information(page, "VSTarget", text)

    # --- Session list -----------------------------------------------------

    def _rows() -> list:
        """``(row number, session)`` for every row, in the order shown."""
        return [
            (r, table.item(r, _C_CHECK).data(Qt.ItemDataRole.UserRole))
            for r in range(table.rowCount())
        ]

    def _stack_of(session_id: str) -> str:
        """The path of the session's stack as shown in its row, or ""."""
        for r, session in _rows():
            if session.session_id == session_id:
                return table.item(r, _C_STACKED).data(_STACK_ROLE) or ""
        return ""

    def _ticked(row: int) -> bool:
        return table.item(row, _C_CHECK).checkState() == Qt.CheckState.Checked

    def _checked_sessions() -> list:
        # A hidden session is never acted on, ticked or not.
        return [s for r, s in _rows() if not table.isRowHidden(r) and _ticked(r)]

    def _set_checked(state) -> None:
        for r in range(table.rowCount()):
            if not table.isRowHidden(r):
                table.item(r, _C_CHECK).setCheckState(state)

    def _apply_filter(*_args) -> None:
        """Hide analyzed sessions unless Show Processed? is ticked."""
        for r, session in _rows():
            if table.item(r, _C_CHECK) is not None:
                table.setRowHidden(
                    r, not processed_box.isChecked() and session.session_id in _processed
                )

    def _show_processed_changed(shown: bool) -> None:
        operations.set_show_processed(shown)
        _apply_filter()
        _update_selection()

    def _update_header() -> None:
        ticks = [_ticked(r) for r in range(table.rowCount()) if not table.isRowHidden(r)]
        header.set_state(
            Qt.CheckState.Checked if ticks and all(ticks)
            else Qt.CheckState.PartiallyChecked if any(ticks)
            else Qt.CheckState.Unchecked
        )

    def _item(value) -> QTableWidgetItem:
        item = QTableWidgetItem()
        # A number is stored as one, so its column sorts numerically.
        item.setData(Qt.ItemDataRole.DisplayRole, value)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        return item

    class _LightItem(QTableWidgetItem):
        """A red, yellow or green light; sorts by *share*, which its text doesn't show."""

        def __lt__(self, other) -> bool:
            key = Qt.ItemDataRole.UserRole
            return (self.data(key) or 0.0) < (other.data(key) or 0.0)

    def _new_light() -> QTableWidgetItem:
        item = _LightItem("...")
        item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        return item

    def _show_light(item, share: float, tip: str) -> None:
        """Green when *share* is complete, red when nothing, yellow in between."""
        item.setText("\u25cf")
        item.setForeground(QColor("#2e9e4f" if share >= 1 else "#d93a3a" if share <= 0 else "#e0b000"))
        item.setData(Qt.ItemDataRole.UserRole, share)
        font = table.font()
        font.setPointSizeF(font.pointSizeF() * 1.8)
        item.setFont(font)
        item.setToolTip(tip)

    def _update_selection() -> None:
        _update_header()
        selected = _checked_sessions()
        target_edit.setEnabled(len(selected) == 1)
        if not selected:
            target_edit.clear()
            shown = sum(not table.isRowHidden(r) for r in range(table.rowCount()))
            hidden = table.rowCount() - shown
            note = f" {hidden} processed session(s) hidden." if hidden else ""
            status_label.setText(f"{shown} session(s). Tick the sessions to work on.{note}")
            return
        frames = sum(s.frame_count for s in selected)
        targets = ", ".join(sorted({s.target for s in selected}))
        status_label.setText(f"{len(selected)} session(s), {frames} frame(s) ticked - {targets}")
        if len(selected) == 1:
            target_edit.setText(selected[0].target)
            index = filter_combo.findText(selected[0].filter_band, Qt.MatchFlag.MatchFixedString)
            if index >= 0:
                filter_combo.setCurrentIndex(index)
        else:
            target_edit.clear()

    def _fill_summaries(found: dict) -> None:
        table.setSortingEnabled(False)
        for r, session in _rows():
            summary = found.get(session.session_id)
            if summary is None:
                continue
            if summary.total:
                image = "stack" if summary.total > 1 else "frame"
                _show_light(
                    table.item(r, _C_WCS), 1.0 if summary.solved else 0.0,
                    f"The {image} is plate-solved" if summary.solved else f"The {image} is not plate-solved",
                )
            else:
                table.item(r, _C_WCS).setText("")
            stacked = table.item(r, _C_STACKED)
            _show_light(
                stacked, 1.0 if summary.stack else 0.0,
                f"{summary.stack}\nDouble-click to open the stack" if summary.stack else "Not stacked",
            )
            stacked.setData(_STACK_ROLE, str(summary.stack) if summary.stack else "")
            table.item(r, _C_UT).setText(summary.ut_start or table.item(r, _C_UT).text())
        table.resizeColumnToContents(_C_UT)
        table.setSortingEnabled(True)

    def _load_summaries(sessions: list) -> None:
        """Read WCS and UT from the frame headers off the UI thread."""
        from vstarget.analysis.runner import TaskThread

        _stop_summaries()
        frames = {s.session_id: session_frames(s.session_id) for s in sessions}

        def _work(_report, is_cancelled) -> dict:
            found = {}
            for key, paths in frames.items():
                if is_cancelled():
                    break
                found[key] = operations.summarise_frames(paths)
            return found

        worker = TaskThread(_work, parent=page)
        worker.finished_ok.connect(_fill_summaries)
        _summaries["worker"] = worker
        worker.start()

    def _stop_summaries() -> None:
        worker = _summaries["worker"]
        _summaries["worker"] = None
        # Qt deletes the thread with its page, which can happen before the app quits.
        if worker is not None and isValid(worker):
            worker.cancel()
            worker.wait(10_000)
            worker.deleteLater()

    def _refresh_sessions() -> None:
        """Rebuild the table from the library, keeping the ticks."""
        ticked = {s.session_id for r, s in _rows() if _ticked(r)}
        _processed.clear()
        _processed.update(operations.processed_sessions())
        table.blockSignals(True)
        table.setSortingEnabled(False)
        table.setRowCount(0)
        try:
            sessions = list_variable_star_sessions()
        except LibraryUnavailable as exc:
            table.blockSignals(False)
            status_label.setText(str(exc))
            return

        for session in sessions:
            r = table.rowCount()
            table.insertRow(r)
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(
                Qt.CheckState.Checked if session.session_id in ticked else Qt.CheckState.Unchecked
            )
            check.setData(Qt.ItemDataRole.UserRole, session)
            table.setItem(r, _C_CHECK, check)
            values = (
                session.target, "...", "...", "...", session.frame_type, session.filter_band, session.frame_count,
                session.exposure, session.binning, session.date, session.telescope,
                session.instrument, f"{session.calibrated_count}/{session.frame_count}",
                session.ccd_temp,
            )
            for column, value in enumerate(values, 1):
                table.setItem(r, column, _item(value))
            table.setItem(r, _C_WCS, _new_light())
            table.setItem(r, _C_STACKED, _new_light())
            table.setItem(r, _C_PROCESSED, _new_light())
            transformed = _processed.get(session.session_id)
            if transformed is None:
                share, tip = 0.0, "Not analyzed yet"
            elif transformed:
                share, tip = 1.0, "Analyzed and transformed"
            else:
                share, tip = 0.5, "Analyzed, not transformed"
            _show_light(table.item(r, _C_PROCESSED), share, tip)
            table.item(r, _C_OBJECT).setToolTip(f"Session {session.session_id}")

        table.resizeColumnsToContents()
        table.setColumnWidth(_C_CHECK, max(table.columnWidth(_C_CHECK), 32))
        table.setSortingEnabled(True)
        table.blockSignals(False)
        _apply_filter()
        _update_selection()
        if not sessions:
            status_label.setText(
                "No variable-star sessions found. Designate a target in Library > Images - "
                "right-click the target and choose Add Variable Star - then press Refresh."
            )
            return
        _load_summaries(sessions)

    # --- Running an operation ---------------------------------------------

    def _require(action: str, *, exactly_one: bool = False) -> list:
        selected = _checked_sessions()
        if not selected:
            _info(f"Tick at least one session before using {action}.")
            return []
        if exactly_one and len(selected) != 1:
            _info(f"Tick exactly one session before using {action}.")
            return []
        return selected

    def _set_running(running: bool) -> None:
        for widget in _busy_widgets:
            widget.setEnabled(not running)
        stop_btn.setEnabled(running)

    def _start(worker, done) -> None:
        """Run *worker*, restoring the screen and calling *done* with its result."""
        _job["worker"] = worker

        def _finish() -> None:
            _set_running(False)
            _job["worker"] = None
            worker.deleteLater()

        def _done(result) -> None:
            _finish()
            done(result)

        def _failed(message: str) -> None:
            _finish()
            status_label.setText("")
            QMessageBox.warning(page, "VSTarget", message)

        worker.finished_ok.connect(_done)
        worker.error.connect(_failed)
        _set_running(True)
        worker.start()

    def _task(work, done) -> None:
        from vstarget.analysis.runner import TaskThread

        worker = TaskThread(work, parent=page)
        worker.progress.connect(status_label.setText)
        _start(worker, done)

    def _stop() -> None:
        worker = _job["worker"]
        if worker is not None:
            worker.cancel()
            status_label.setText("Stopping...")

    # --- Photometry -------------------------------------------------------

    def _fill_results() -> None:
        results_table.setRowCount(0)
        for m in _measurements:
            r = results_table.rowCount()
            results_table.insertRow(r)
            for column, text in enumerate((
                m.target, f"{m.jd:.5f}", f"{m.magnitude:.3f}", f"{m.uncertainty:.3f}",
                m.filter_band, "Yes" if m.is_transformed else "No",
            )):
                results_table.setItem(r, column, QTableWidgetItem(text))

    def _measure(selected: list, finish) -> None:
        """Photometry over *selected*; *finish* turns the raw measurements into results."""
        from vstarget.analysis.runner import PhotometryThread, build_jobs, is_measured

        try:
            radius = float(aperture_edit.text().strip())
        except ValueError:
            radius = 0.0
        if radius <= 0:
            _info("Aperture radius must be a positive number of pixels.")
            aperture_edit.setFocus()
            return

        # Resolving the frames reads the library, so it stays on the UI thread where its
        # connection lives; the measuring goes to a worker (core NFR-PERF-020).
        plan = build_jobs(
            selected, target_override=target_edit.text(), fallback_band=filter_combo.currentText()
        )
        unusable = []
        if plan.sessions_without_frames:
            unusable.append("No frames found on disk for:\n" + "\n".join(plan.sessions_without_frames))
        if plan.sessions_not_stacked:
            unusable.append("Not stacked yet - use Plate Solve first:\n" + "\n".join(plan.sessions_not_stacked))
        if not plan.jobs:
            _info("\n\n".join(unusable))
            return

        worker = PhotometryThread(plan.jobs, aperture_radius=radius, parent=page)
        worker.progress.connect(
            lambda done, total, label: status_label.setText(
                f"Measuring {done + 1} of {total} - {label}" if done < total else ""
            )
        )

        def _done(measurements: list) -> None:
            good = [m for m in measurements if is_measured(m)]
            _measurements[:] = finish(good)
            # One image, so one measurement, per job and in job order. A transform averages a
            # night's sessions of one filter, so they share its outcome.
            done = {(r.target, int(r.jd), r.filter_band) for r in _measurements if r.is_transformed}
            analyzed = {
                job.session_id: (m.target, int(m.jd), m.filter_band) in done
                for job, m in zip(plan.jobs, measurements) if is_measured(m)
            }
            operations.mark_processed(analyzed)
            if analyzed:
                _refresh_sessions()
            _fill_results()
            stopped = "Stopped. " if worker.cancelled else ""
            status_label.setText(
                f"{stopped}Measured {len(good)} of {plan.frame_count} session(s)."
            )
            notes = []
            if len(good) < len(measurements):
                notes.append(
                    f"{len(measurements) - len(good)} session(s) could not be measured. Check that "
                    "each is plate-solved and AAVSO has comparison stars for its filter."
                )
            notes.extend(unusable)
            if notes:
                _info("\n\n".join(notes))

        status_label.setText(f"Measuring {plan.frame_count} session(s)...")
        _start(worker, _done)

    def _analyze() -> None:
        selected = _require("Analyze")
        if selected:
            _measure(selected, list)

    def _pier_transforms() -> dict:
        pier = host.current_pier()
        return operations.load_coefficients(pier) if pier else {}

    def _refresh_transform_button() -> None:
        transform_btn.setVisible(can_transform(_pier_transforms()))

    def _transform() -> None:
        from vstarget.analysis.runner import transform_results

        selected = _require("Transform")
        if not selected:
            return
        coefficients = _pier_transforms()
        if not can_transform(coefficients, [s.filter_band for s in selected]):
            pairs = ", ".join(f"{p} with {q}" for p, q in usable_pairs(coefficients))
            _info(f"Tick sessions of two filters this Pier has transforms for: {pairs}.")
            return
        if len({s.telescope or s.instrument for s in selected}) > 1:
            _info("Tick sessions from one telescope only.")
            return
        _measure(selected, lambda results: transform_results(results, coefficients))

    def _export_report() -> None:
        if not _measurements:
            _info("Run Analyze or Transform first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            page, "Save AAVSO Report", "", "Text files (*.txt);;All files (*)"
        )
        if not path:
            return
        try:
            from vstarget.analysis import VariableStarAnalysis
            from vstarget.settings import VstSettings

            # WebObs rejects a submission with no observer code.
            VariableStarAnalysis().export_aavso_report(
                _measurements, path, observer_code=VstSettings().observer_code
            )
        except Exception as exc:
            QMessageBox.warning(page, "Export failed", str(exc))

    # --- Stack, Delete, Header, Plate Solve, Calibrate ---------------------

    def _work_list(selected: list) -> list:
        """``(label, filter, frames)`` for each session; the library is read on this thread."""
        return [
            (f"{s.target} {s.label}", s.filter_band or filter_combo.currentText(),
             session_frames(s.session_id))
            for s in selected
        ]

    def _stack() -> None:
        selected = _require("Stack")
        if not selected:
            return
        work_list = _work_list(selected)

        def _done(result) -> None:
            written, problems = result
            _refresh_sessions()
            status_label.setText(f"Stacked {len(written)} of {len(work_list)} session(s).")
            # Success shows as the green Stacked lights; only what failed is worth a window.
            if problems:
                _info("Not stacked:\n" + "\n".join(problems))

        _task(lambda report, stop: operations.stack_sessions(work_list, report, stop), _done)

    def _delete() -> None:
        selected = _require("Delete")
        if not selected:
            return
        frames = sum(s.frame_count for s in selected)
        names = "\n".join(f"{s.target} - {s.label}" for s in selected[:10])
        if len(selected) > 10:
            names += f"\n... and {len(selected) - 10} more"
        answer = QMessageBox.question(
            page,
            "Delete sessions",
            f"Delete {frames} frame(s) in {len(selected)} session(s) from the library?\n\n{names}\n\n"
            "The files stay on disk; Library > Images shows them under Show Deleted.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        deleted = sum(delete_session_frames(s.session_id) for s in selected)
        _refresh_sessions()
        status_label.setText(f"Deleted {deleted} frame(s) from the library.")

    def _header() -> None:
        selected = _require("Header", exactly_one=True)
        if not selected:
            return
        frames = session_frames(selected[0].session_id)
        if not frames:
            _info("No frames of this session were found on disk.")
            return
        stack = _stack_of(selected[0].session_id)
        if stack:
            frames = [Path(stack), *frames]
        dialog = QDialog(page)
        dialog.setWindowTitle("FITS Header")
        dialog.resize(720, 560)
        layout = QVBoxLayout(dialog)
        frame_combo = QComboBox()
        frame_combo.addItems([p.name for p in frames])
        layout.addWidget(frame_combo)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        layout.addWidget(text)

        def _show(index: int) -> None:
            try:
                text.setPlainText(operations.header_text(frames[index]))
            except Exception as exc:
                text.setPlainText(f"Could not read {frames[index]}: {exc}")

        frame_combo.currentIndexChanged.connect(_show)
        _show(0)
        dialog.exec()

    def _plate_solve() -> None:
        selected = _require("Plate Solve")
        if not selected:
            return
        work_list = _work_list(selected)

        def _done(result) -> None:
            solved, problems = result
            _refresh_sessions()
            status_label.setText(f"Solved {solved} of {len(work_list)} session(s).")
            if problems:
                _info("Not solved:\n" + "\n".join(problems[:15]))

        _task(lambda report, stop: operations.solve_sessions(work_list, report, stop), _done)

    def _calibrate() -> None:
        selected = _require("Calibrate Exposure", exactly_one=True)
        if not selected:
            return
        frames = session_frames(selected[0].session_id)

        def _work(report, _stop_check):
            from vstarget.analysis.exposure import calibrate_from_image

            image = operations.session_image(frames) if frames else None
            if not operations.is_solved(image):
                raise ValueError("This session is not plate-solved; use Plate Solve first.")
            report(f"Calibrating from {image.name}...")
            return calibrate_from_image(image)

        def _done(calib) -> None:
            from vstarget.analysis.exposure import suggest_exposure
            from vstarget.settings import VstSettings

            settings = VstSettings()
            settings.save_exposure_calibration(calib.to_dict())
            settings.sync()
            lines = [
                f"  mag {mag} -> {suggest_exposure(calib, faint_mag=mag).seconds}s"
                for mag in (10, 12, 14, 16)
            ]
            status_label.setText(f"Calibrated {calib.telescope}/{calib.filter_band}.")
            _info(
                f"Telescope: {calib.telescope}\nFilter: {calib.filter_band}\n"
                f"Zeropoint: {calib.zeropoint:.2f} +/- {calib.zp_rms:.2f} mag "
                f"({calib.n_stars} comparison stars)\n\nSuggested exposures (S/N 50):\n"
                + "\n".join(lines)
                + "\n\nSaved for Suggest Exposures on VS Targets."
            )

        _task(_work, _done)

    def _open_row(row: int, column: int) -> None:
        """Double-click opens the session's first frame, or its stack from the Stacked column."""
        stack = table.item(row, _C_STACKED).data(_STACK_ROLE) if column == _C_STACKED else ""
        session = table.item(row, _C_CHECK).data(Qt.ItemDataRole.UserRole)
        frames = [Path(stack)] if stack else session_frames(session.session_id)
        if not frames:
            _info("No frames of this session were found on disk.")
            return
        try:
            from galileo.library.config import load_library_config
            from galileo.ui.library.viewer import open_fits_file

            configured = load_library_config().get("DEFAULT", "fits_viewer_path", fallback="")
            open_fits_file(str(frames[0]), configured)
        except Exception as exc:
            QMessageBox.warning(page, "Cannot open file", str(exc))

    processed_box.toggled.connect(_show_processed_changed)
    header.toggled.connect(
        lambda on: _set_checked(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
    )
    # Hidden rows belong to row numbers, so they are set again after a sort moves the sessions.
    table.model().layoutChanged.connect(_apply_filter)
    refresh_btn.clicked.connect(_refresh_sessions)
    select_all_btn.clicked.connect(lambda: _set_checked(Qt.CheckState.Checked))
    clear_btn.clicked.connect(lambda: _set_checked(Qt.CheckState.Unchecked))
    table.itemChanged.connect(
        lambda item: _update_selection() if item.column() == _C_CHECK else None
    )
    table.cellDoubleClicked.connect(_open_row)
    stack_btn.clicked.connect(_stack)
    delete_btn.clicked.connect(_delete)
    header_btn.clicked.connect(_header)
    solve_btn.clicked.connect(_plate_solve)
    run_btn.clicked.connect(_analyze)
    transform_btn.clicked.connect(_transform)
    calibrate_btn.clicked.connect(_calibrate)
    stop_btn.clicked.connect(_stop)
    export_btn.clicked.connect(_export_report)

    def _abort_run() -> None:
        """Stop the workers when the panel or the app goes away.

        A ``QThread`` deleted while running takes the process with it, so each is cancelled
        and waited for, with a bounded timeout in case a frame wedges in a library call.
        """
        _stop_summaries()
        worker = _job["worker"]
        if worker is not None and isValid(worker):
            worker.cancel()
            worker.wait(10_000)

    # The top bar raises no event plugins can hear, so the Pier is re-read while shown.
    pier_timer = QTimer(page)
    pier_timer.setInterval(2000)
    pier_timer.timeout.connect(_refresh_transform_button)

    class _PanelEvents(QObject):
        """Re-reads the library when the panel is shown; stops a run when it closes."""

        def eventFilter(self, watched: object, event: object) -> bool:
            if event.type() == QEvent.Type.Show:
                if _job["worker"] is None:
                    _refresh_sessions()
                _refresh_transform_button()
                pier_timer.start()
            elif event.type() == QEvent.Type.Hide:
                pier_timer.stop()
            elif event.type() == QEvent.Type.Close:
                _abort_run()
            return False

    panel_events = _PanelEvents(page)
    page.installEventFilter(panel_events)
    app = QApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(_abort_run)

    # Exposed so the host (and a test) can drive the list without reaching into
    # the widget tree, and to keep the filter alive with the page.
    page.refresh_sessions = _refresh_sessions  # type: ignore[attr-defined]
    page.selected_sessions = _checked_sessions  # type: ignore[attr-defined]
    page.session_table = table  # type: ignore[attr-defined]
    page.abort_run = _abort_run  # type: ignore[attr-defined]
    page.transform_button = transform_btn  # type: ignore[attr-defined]
    page._panel_events = panel_events  # type: ignore[attr-defined]

    _refresh_sessions()
    _refresh_transform_button()

    see_through(page)
    return page
