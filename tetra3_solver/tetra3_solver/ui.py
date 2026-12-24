# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The plugin's page under Options > Tetra3: choose a star-pattern database, or build ones matched to
each Pier's field of view (T3S-030, T3S-050). Every control has an entry in the plugin's help file."""

from __future__ import annotations

import logging

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from tetra3_solver import database
from tetra3_solver.backend import tetra3_installed
from tetra3_solver.settings import Tetra3Settings

logger = logging.getLogger(__name__)


class SettingsPage(QWidget):
    """Options > Tetra3."""

    def __init__(self, settings: Tetra3Settings) -> None:
        super().__init__()
        self._settings = settings
        self._builder: database.DatabaseBuilder | None = None
        self._built = 0
        self._failures: list[str] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        heading = QLabel("Tetra3")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)
        intro = QLabel("tetra3 is ESA's offline plate solver. It needs the tetra3 Python package and a star-pattern "
                       "database for your field of view. Choose it as the solver under Options > Solve.")
        intro.setWordWrap(True)
        intro.setObjectName("StatusHint")
        layout.addWidget(intro)
        self.status = QLabel("")
        self.status.setObjectName("StatusHint")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        form = QFormLayout()
        layout.addLayout(form)
        row = QHBoxLayout()
        self.database_edit = QLineEdit(settings.database)
        self.database_edit.setPlaceholderText("Chosen automatically if left blank")
        self.database_edit.setToolTip("Path to a tetra3 star-pattern database (.npz). Leave blank to use the "
                                      "database built for the frame's field of view, or tetra3's own.")
        self.browse_btn = QPushButton("Browse…")
        self.browse_btn.clicked.connect(self._browse)
        row.addWidget(self.database_edit, 1)
        row.addWidget(self.browse_btn)
        form.addRow("tetra3 database", row)

        self.scope_combo = QComboBox()
        self.scope_combo.setToolTip("Which Piers to build databases for. Each Pier's database is sized to the "
                                    "field of view its optical tubes and cameras give.")
        form.addRow("Generate for", self.scope_combo)
        self._fill_scopes()

        self.database_edit.editingFinished.connect(self.save)

        layout.addSpacing(12)
        build_row = QHBoxLayout()
        self.generate_btn = QPushButton("Generate tetra3 databases")
        self.generate_btn.setToolTip("Build databases matched to the chosen Piers' fields of view. Downloads a "
                                     "star catalogue the first time; a narrow field can take hours.")
        self.generate_btn.clicked.connect(self.generate)
        self.cancel_btn = QPushButton("Cancel build")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setToolTip("Stop building databases. Ones already finished are kept.")
        self.cancel_btn.clicked.connect(self.cancel)
        build_row.addWidget(self.generate_btn)
        build_row.addWidget(self.cancel_btn)
        build_row.addStretch(1)
        layout.addLayout(build_row)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setTextVisible(False)
        self.busy.setMaximumHeight(8)
        self.busy.setVisible(False)
        layout.addWidget(self.busy)
        self.build_status = QLabel("")
        self.build_status.setObjectName("StatusHint")
        self.build_status.setWordWrap(True)
        layout.addWidget(self.build_status)
        layout.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._poll)
        self.refresh_status()

    # -- helpers -----------------------------------------------------------------------------

    def _fill_scopes(self) -> None:
        self.scope_combo.clear()
        self.scope_combo.addItem("All Piers in all Observatories", None)
        try:
            for pier in database.all_piers():
                self.scope_combo.addItem(database.pier_label(pier), pier.id)
        except Exception:  # noqa: BLE001 -- the equipment database may not be ready; "all" still works
            logger.debug("Could not list the Piers", exc_info=True)

    def _piers(self) -> list:
        pier_id = self.scope_combo.currentData()
        everyone = database.all_piers()
        return everyone if pier_id is None else [p for p in everyone if p.id == pier_id]

    def refresh_status(self) -> None:
        built = [d for d in self._settings.databases]
        parts = ["The tetra3 package is installed." if tetra3_installed()
                 else "The tetra3 package is not installed (pip install git+https://github.com/esa/tetra3.git)."]
        parts.append(f"{len(built)} built database(s) known." if built else "No database has been built yet.")
        self.status.setText(" ".join(parts))

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "tetra3 database", "", "tetra3 database (*.npz)")
        if path:
            self.database_edit.setText(path)
            self.save()

    def save(self) -> None:
        if self.database_edit.text().strip() == self._settings.database:
            return
        self._settings.database = self.database_edit.text()
        self.refresh_status()
        if self._builder is None:               # a running build owns the status line
            self.build_status.setText("Saved.")

    # -- building ----------------------------------------------------------------------------

    def generate(self) -> None:
        plans, skipped = database.plan_databases(self._piers())
        skipped_text = ("\n\nSkipped:\n" + "\n".join(skipped)) if skipped else ""
        if not plans:
            QMessageBox.information(self, "tetra3 databases", "Nothing to build." + skipped_text)
            return
        lines = "\n".join(f"• {p.fov_text} field from {p.catalog} for {', '.join(p.pier_labels)}" for p in plans)
        download_mb = database.download_size_mb(plans)
        answer = QMessageBox.question(
            self, "Generate tetra3 databases",
            f"Build {len(plans)} database(s):\n{lines}{skipped_text}\n\n"
            + (f"This downloads about {download_mb} MB of star catalogue. " if download_mb else "")
            + "A narrow field can take hours to build; you can keep using Galileo meanwhile, or cancel.\n\nContinue?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._builder = database.DatabaseBuilder(plans)
        self._built, self._failures = 0, []
        self.generate_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.busy.setVisible(True)
        self.build_status.setText("Starting…")
        self._builder.start()
        self._timer.start()

    def cancel(self) -> None:
        if self._builder is not None:
            self._builder.cancel()
            self.build_status.setText("Cancelling…")

    def _poll(self) -> None:
        builder = self._builder
        if builder is None:
            return
        for message in builder.poll():
            kind = message[0]
            if kind == "log":
                self.build_status.setText(message[1])
            elif kind == "built":
                plan = builder.plans[message[1]]
                self._settings.add_database(message[2], plan.min_fov, plan.max_fov)
                self._built += 1
            elif kind == "failed":
                label = builder.plans[message[1]].fov_text + " database" if message[1] >= 0 else "Build"
                self._failures.append(f"{label}: {message[2]}")
            elif kind == "finished":
                self._finish()
                return

    def _finish(self) -> None:
        self._timer.stop()
        self._builder = None
        self.generate_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.busy.setVisible(False)
        summary = (f"Built {self._built} database(s); solves use the one that suits the frame."
                   if self._built else "No database was built.")
        self.build_status.setText(summary + ("\n" + "\n".join(self._failures) if self._failures else ""))
        self.refresh_status()
        if self._failures:
            QMessageBox.warning(self, "tetra3 databases",
                                "Some databases could not be built:\n\n" + "\n".join(self._failures))
