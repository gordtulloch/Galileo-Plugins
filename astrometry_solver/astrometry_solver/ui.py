# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The plugin's page under Options > Astrometry.net: the ``solve-field`` path and the nova.astrometry.net
API key (AST-030). Every control has an entry in the plugin's help file."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from astrometry_solver.backend import LocalBackend
from astrometry_solver.settings import AstrometrySettings


class SettingsPage(QWidget):
    """Options > Astrometry.net."""

    def __init__(self, settings: AstrometrySettings) -> None:
        super().__init__()
        self._settings = settings
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        heading = QLabel("Astrometry.net")
        heading.setObjectName("PageTitle")
        layout.addWidget(heading)
        intro = QLabel("Two astrometry.net solvers: a local solve-field with its index files, which works with no "
                       "internet connection, and the nova.astrometry.net web service, which needs an API key. "
                       "Choose one as the solver under Options > Solve.")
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
        self.exe_edit = QLineEdit(settings.solve_field)
        self.exe_edit.setPlaceholderText("Auto-detected if left blank")
        self.exe_edit.setToolTip("Path to astrometry.net's solve-field program. Leave blank to auto-detect it on PATH.")
        self.browse_btn = QPushButton("Browse…")
        self.browse_btn.clicked.connect(self._browse)
        row.addWidget(self.exe_edit, 1)
        row.addWidget(self.browse_btn)
        form.addRow("solve-field executable", row)
        self.key_edit = QLineEdit(settings.api_key)
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setToolTip("Your nova.astrometry.net API key (from your profile on nova.astrometry.net).")
        form.addRow("nova.astrometry.net API key", self.key_edit)

        self.save_btn = QPushButton("Save")
        self.save_btn.setObjectName("AccentButton")
        self.save_btn.clicked.connect(self.save)
        layout.addWidget(self.save_btn)
        layout.addStretch(1)
        self.refresh_status()

    def refresh_status(self) -> None:
        local = "found" if LocalBackend(self._settings).is_available() else "not found"
        web = "set" if self._settings.api_key else "not set"
        self.status.setText(f"solve-field: {local}. nova.astrometry.net API key: {web}.")

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "solve-field executable")
        if path:
            self.exe_edit.setText(path)

    def save(self) -> None:
        self._settings.solve_field = self.exe_edit.text()
        self._settings.api_key = self.key_edit.text()
        self.refresh_status()
