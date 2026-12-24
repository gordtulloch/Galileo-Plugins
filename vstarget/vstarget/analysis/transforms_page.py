# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The Transforms screen: compute transformation coefficients and keep them for the Pier."""

from __future__ import annotations

# Filter keywords that mean each band.
_FILTER_NAMES = {"U": ("U",), "B": ("B",), "V": ("V",), "R": ("R", "RC"), "I": ("I", "IC")}


def build_transforms_page() -> object:
    """Return the Transforms panel widget."""
    from vstarget.see_through import see_through
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
    from matplotlib.figure import Figure
    from PySide6.QtCore import QEvent, QObject, Qt, QTimer
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QApplication,
        QComboBox,
        QDoubleSpinBox,
        QFormLayout,
        QHBoxLayout,
        QHeaderView,
        QLabel,
        QMessageBox,
        QPushButton,
        QSplitter,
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
        list_light_sessions,
        session_frames,
    )
    from vstarget.analysis.transform_generator import (
        BANDS,
        STANDARD_FIELD_NAMES,
        run_transform_generation,
    )
    from vstarget.planning.table_models import TRANSPARENT_VIEW

    page = QWidget()
    page.setObjectName("VSTTransformsPage")
    outer = QVBoxLayout(page)
    outer.setContentsMargins(16, 12, 16, 12)
    outer.setSpacing(8)

    title = QLabel("Transforms")
    title.setObjectName("PageTitle")
    outer.addWidget(title)

    pier_label = QLabel("")
    pier_label.setObjectName("SectionLabel")
    outer.addWidget(pier_label)
    saved_label = QLabel("")
    saved_label.setWordWrap(True)
    outer.addWidget(saved_label)

    inputs = QHBoxLayout()
    left, right = QFormLayout(), QFormLayout()
    inputs.addLayout(left, 2)
    inputs.addLayout(right, 1)
    outer.addLayout(inputs)

    field_combo = QComboBox()
    field_combo.addItems(STANDARD_FIELD_NAMES)
    left.addRow("Standard field:", field_combo)
    session_combos: dict[str, QComboBox] = {}
    for band in BANDS:
        combo = QComboBox()
        session_combos[band] = combo
        left.addRow(f"{band} session:", combo)

    def _spin(label: str, low: float, high: float, value: float, suffix: str = "") -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setRange(low, high)
        box.setValue(value)
        box.setSuffix(suffix)
        right.addRow(label, box)
        return box

    snr_box = _spin("Source SNR threshold:", 1.0, 50.0, 5.0)
    aperture_box = _spin("Aperture radius:", 2.0, 50.0, 6.0, " px")
    radius_box = _spin("Matching field radius:", 1.0, 180.0, 30.0, " arcmin")
    tolerance_box = _spin("Match tolerance:", 1.0, 100.0, 5.0, " px")

    buttons = QHBoxLayout()
    refresh_btn = QPushButton("Refresh")
    calculate_btn = QPushButton("Calculate Transforms")
    save_btn = QPushButton("Save for This Pier")
    clear_btn = QPushButton("Clear Saved")
    stop_btn = QPushButton("Stop")
    for button in (refresh_btn, calculate_btn, save_btn, clear_btn, stop_btn):
        buttons.addWidget(button)
    buttons.addStretch(1)
    outer.addLayout(buttons)

    status_label = QLabel("")
    status_label.setWordWrap(True)
    outer.addWidget(status_label)

    def _explain(text: str, widget) -> QWidget:
        """*widget* with a short note above it saying what it is for."""
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        note = QLabel(text)
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(widget, 1)
        return holder

    splitter = QSplitter(Qt.Orientation.Horizontal)
    table = QTableWidget(0, 5)
    table.setStyleSheet(TRANSPARENT_VIEW)
    table.setHorizontalHeaderLabels(["Transform", "Value", "Error", "R²", "Stars"])
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.verticalHeader().setVisible(False)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    splitter.addWidget(_explain(
        "<b>Calculated transforms.</b> One row for each coefficient that your filters allow: "
        "its value, its error, how well the stars fit (R\u00b2, 1 is perfect) and how many of "
        "the stars are used. Select a row to graph it.", table
    ))

    figure = Figure(layout="tight")
    canvas = FigureCanvasQTAgg(figure)
    axes = figure.add_subplot(111)
    canvas.setMinimumSize(320, 220)
    # See-through, like the table: the page's background shows behind the plot.
    canvas.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
    canvas.setStyleSheet("background: transparent;")
    figure.patch.set_alpha(0.0)
    splitter.addWidget(_explain(
        "<b>Fit of the selected transform.</b> Each point is one reference star and the line is "
        "the fit. Click a point that sits well off the line to leave it out (it turns red); "
        "click it again to put it back.", canvas
    ))
    outer.addWidget(splitter, 1)

    _run: dict = {"result": None, "worker": None, "artists": {}}

    def _info(text: str) -> None:
        QMessageBox.information(page, "VSTarget", text)

    def _refresh_pier() -> None:
        pier = host.current_pier()
        pier_label.setText(host.describe())
        saved = operations.load_coefficients(pier) if pier else {}
        saved_label.setText(
            "Saved transforms: " + ",  ".join(f"{k} = {v:.4f}" for k, v in sorted(saved.items()))
            if saved else "No transforms are saved for this Pier."
        )
        running = _run["worker"] is not None
        clear_btn.setEnabled(bool(saved) and not running)
        save_btn.setEnabled(_run["result"] is not None and pier is not None and not running)

    def _refresh_sessions() -> None:
        try:
            sessions = list_light_sessions()
        except LibraryUnavailable as exc:
            status_label.setText(str(exc))
            return
        for band, combo in session_combos.items():
            chosen = combo.currentData()
            combo.clear()
            combo.addItem("(not used)", "")
            for s in sessions:
                if s.filter_band.upper() in _FILTER_NAMES[band]:
                    combo.addItem(
                        f"{s.target}  ·  {s.date}  ·  {s.telescope}  ·  {s.frame_count} frame(s)",
                        s.session_id,
                    )
            combo.setCurrentIndex(max(combo.findData(chosen), 0))

    def _colour_axes() -> None:
        """Axis text in the theme's text colour, on no background."""
        saved_label.ensurePolished()
        ink = saved_label.palette().color(saved_label.foregroundRole()).name()
        axes.set_facecolor("none")
        axes.tick_params(colors=ink)
        for spine in axes.spines.values():
            spine.set_color(ink)
        for text in (axes.xaxis.label, axes.yaxis.label, axes.title, *axes.texts):
            text.set_color(ink)

    def _draw() -> None:
        axes.clear()
        _run["artists"] = {}
        row = table.currentRow()
        if _run["result"] is None or row < 0:
            axes.set_xticks([])
            axes.set_yticks([])
            axes.text(0.5, 0.5, "No fit yet: press Calculate Transforms",
                      ha="center", va="center", transform=axes.transAxes)
            _colour_axes()
            canvas.draw_idle()
            return
        transform = _run["result"].transforms[table.item(row, 0).text()]
        for point in transform.points:
            (artist,) = axes.plot(point.x, point.y, "o", color="green" if point.used else "red", picker=5)
            _run["artists"][artist] = point
        line = transform.fit()
        if line:
            used = [p.x for p in transform.points if p.used]
            ends = (min(used), max(used))
            axes.plot(ends, [line[0] * x + line[1] for x in ends], "r-")
        axes.set_xlabel(transform.x_label)
        axes.set_ylabel(transform.y_label)
        axes.set_title(f"{transform.name} = {transform.value:.4f}  ")
        _colour_axes()
        canvas.draw_idle()

    def _fill_row(row: int, transform) -> None:
        values = (
            transform.name, f"{transform.value:.4f}", f"{transform.error:.4f}",
            f"{transform.r_squared:.3f}", f"{transform.used_count}/{len(transform.points)}",
        )
        for column, text in enumerate(values):
            table.setItem(row, column, QTableWidgetItem(text))

    def _pick(event) -> None:
        point = _run["artists"].get(event.artist)
        row = table.currentRow()
        if point is None or _run["result"] is None or row < 0:
            return
        transform = _run["result"].transforms[table.item(row, 0).text()]
        point.used = not point.used
        transform.recompute()
        _fill_row(row, transform)
        table.selectRow(row)
        _draw()

    def _set_running(running: bool) -> None:
        for widget in (refresh_btn, calculate_btn, field_combo, *session_combos.values()):
            widget.setEnabled(not running)
        stop_btn.setEnabled(running)
        _refresh_pier()

    def _calculate() -> None:
        from vstarget.analysis.runner import TaskThread

        chosen = {b: c.currentData() for b, c in session_combos.items() if c.currentData()}
        if len(chosen) < 2:
            _info("Choose sessions for at least two filters.")
            return
        frames = {band: session_frames(sid) for band, sid in chosen.items()}
        if not all(frames.values()):
            _info("A chosen session has no frames on disk.")
            return
        for band, paths in frames.items():
            # A solved stack (or only frame) stands for the session; otherwise measure the
            # frames, which may carry coordinates of their own.
            image = operations.session_image(paths)
            if operations.is_solved(image):
                frames[band] = [image]
        settings = dict(
            field_name=field_combo.currentText(), filter_frames=frames, snr=snr_box.value(),
            aperture_radius=aperture_box.value(), field_radius_arcmin=radius_box.value(),
            tolerance_px=tolerance_box.value(),
        )
        worker = TaskThread(
            lambda report, stop: run_transform_generation(report=report, is_cancelled=stop, **settings),
            parent=page,
        )
        _run["result"], _run["worker"] = None, worker
        table.setRowCount(0)
        _draw()

        def _finish() -> None:
            _run["worker"] = None
            worker.deleteLater()

        def _done(result) -> None:
            _finish()
            _run["result"] = result
            names = sorted(result.transforms)
            table.setRowCount(len(names))
            for row, name in enumerate(names):
                _fill_row(row, result.transforms[name])
            table.selectRow(0)
            status_label.setText(
                f"{len(names)} transform(s) from {result.reference_stars} reference stars. "
                "Review the points, then Save for This Pier."
            )
            _set_running(False)

        def _failed(message: str) -> None:
            _finish()
            _set_running(False)
            status_label.setText(message)
            QMessageBox.warning(page, "Calculate Transforms", message)

        worker.progress.connect(status_label.setText)
        worker.finished_ok.connect(_done)
        worker.error.connect(_failed)
        _set_running(True)
        worker.start()

    def _save() -> None:
        pier = host.current_pier()
        if pier is None or _run["result"] is None:
            _info("Select a Pier in Galileo's top bar first.")
            return
        new = {n: t.value for n, t in _run["result"].transforms.items() if t.fit() is not None}
        if operations.save_coefficients(pier, {**operations.load_coefficients(pier), **new}):
            status_label.setText(f"Saved {len(new)} transform(s) for Pier {pier.name}.")
        else:
            QMessageBox.warning(page, "VSTarget", "The transforms could not be saved.")
        _refresh_pier()

    def _clear() -> None:
        pier = host.current_pier()
        if pier is None:
            return
        answer = QMessageBox.question(
            page, "Clear Saved", f"Remove the saved transforms of Pier {pier.name}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            operations.save_coefficients(pier, {})
            _refresh_pier()

    def _stop() -> None:
        if _run["worker"] is not None:
            _run["worker"].cancel()
            status_label.setText("Stopping...")

    def _abort_run() -> None:
        worker = _run["worker"]
        # Qt deletes the thread with its page, which can happen before the app quits.
        if worker is not None and isValid(worker):
            worker.cancel()
            worker.wait(10_000)

    refresh_btn.clicked.connect(_refresh_sessions)
    calculate_btn.clicked.connect(_calculate)
    save_btn.clicked.connect(_save)
    clear_btn.clicked.connect(_clear)
    stop_btn.clicked.connect(_stop)
    stop_btn.setEnabled(False)
    table.itemSelectionChanged.connect(_draw)
    canvas.mpl_connect("pick_event", _pick)

    # The top bar raises no event plugins can hear, so the Pier is re-read while shown.
    timer = QTimer(page)
    timer.setInterval(2000)
    timer.timeout.connect(_refresh_pier)

    class _PanelEvents(QObject):
        def eventFilter(self, watched: object, event: object) -> bool:
            if event.type() == QEvent.Type.Show:
                if _run["worker"] is None:
                    _refresh_sessions()
                _refresh_pier()
                _draw()  # in the theme's colours, which may have changed
                timer.start()
            elif event.type() == QEvent.Type.Hide:
                timer.stop()
            elif event.type() == QEvent.Type.Close:
                _abort_run()
            return False

    events = _PanelEvents(page)
    page.installEventFilter(events)
    app = QApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(_abort_run)

    page.session_combos = session_combos  # type: ignore[attr-defined]
    page.save_button = save_btn  # type: ignore[attr-defined]
    page.abort_run = _abort_run  # type: ignore[attr-defined]
    page._panel_events = events  # type: ignore[attr-defined]

    _refresh_sessions()
    _refresh_pier()
    _draw()
    see_through(page)
    return page
