# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""VSTarget's page under Options, reached from the gear on its Plugins tile (VST-AN-120)."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QVBoxLayout, QWidget

from vstarget.analysis.platesolve import ASTAP, select_solver, selected_solver


class VstOptionsPage(QWidget):
    """Choice of plate solver. A change is saved at once."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(10)

        heading = QLabel("VSTarget")
        heading.setObjectName("PageTitle")
        root.addWidget(heading)

        form = QFormLayout()
        self.solver_combo = QComboBox()
        self.solver_combo.setToolTip("The solver VS Analysis uses for Plate Solve")
        form.addRow("Plate solver:", self.solver_combo)
        root.addLayout(form)

        self.status = QLabel()
        self.status.setObjectName("StatusHint")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        root.addStretch()

        self.solver_combo.activated.connect(self._chosen)
        self.refresh()

    def refresh(self) -> None:
        """List ASTAP and the solvers enabled plugins offer now, with the saved one selected."""
        from galileo.platesolve import all_backends

        saved = selected_solver()
        choices = all_backends()
        choices.setdefault(saved, f"{saved} (plugin not loaded)")
        self.solver_combo.clear()
        for key, label in choices.items():
            self.solver_combo.addItem(label, key)
        self.solver_combo.setCurrentIndex(self.solver_combo.findData(saved))
        self._show_status()

    def showEvent(self, event) -> None:
        # Plugins can be installed or disabled after this page was built.
        self.refresh()
        super().showEvent(event)

    def _chosen(self, _index: int) -> None:
        select_solver(self.solver_combo.currentData())
        self._show_status()

    def _show_status(self) -> None:
        from galileo.platesolve import PlateSolver

        key = self.solver_combo.currentData()
        solver = PlateSolver(backend=key)
        if not solver.is_available():
            self.status.setText(solver.missing_message())
        elif key == ASTAP:
            self.status.setText("Ready.")
        else:
            self.status.setText("Ready. This solver's own settings are on its plugin's page.")
