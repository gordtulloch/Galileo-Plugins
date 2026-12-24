# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""VSTarget's page under Options, reached from the gear on its Plugins tile (VST-AN-120, VST-130). Every change is
saved at once."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from vstarget.analysis.platesolve import ASTAP, select_solver, selected_solver
from vstarget.atlas import set_vsx_limit, vsx_limit
from vstarget.see_through import see_through
from vstarget.settings import VstSettings


def _form_tab(tabs: QTabWidget, title: str) -> QFormLayout:
    tab = QWidget()
    form = QFormLayout(tab)
    form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
    tabs.addTab(tab, title)
    return form


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("StatusHint")
    label.setWordWrap(True)
    return label


class VstOptionsPage(QWidget):
    """The plugin's settings: solver, AAVSO account, observing limits, and capture defaults."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.settings = VstSettings()
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(10)

        heading = QLabel("VSTarget")
        heading.setObjectName("PageTitle")
        root.addWidget(heading)

        tabs = QTabWidget()
        root.addWidget(tabs)
        self._build_account(_form_tab(tabs, "AAVSO"))
        self._build_general(_form_tab(tabs, "Solver and Atlas"))
        self._build_limits(_form_tab(tabs, "Limits"))
        self._build_defaults(_form_tab(tabs, "Capture Defaults"))
        root.addStretch()
        self.refresh()
        self._connect()
        see_through(self)

    # -- construction --------------------------------------------------------

    def _build_account(self, form: QFormLayout) -> None:
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.Password)
        self.api_key_edit.setPlaceholderText("Paste your AAVSO API key here")
        show = QPushButton("Show")
        show.setCheckable(True)
        show.toggled.connect(
            lambda on: self.api_key_edit.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        row = QHBoxLayout()
        row.addWidget(self.api_key_edit)
        row.addWidget(show)
        form.addRow("API Key:", row)

        self.target_key_edit = QLineEdit()
        self.target_key_edit.setEchoMode(QLineEdit.Password)
        self.target_key_edit.setPlaceholderText("Paste your Target Tool API key here")
        show_target = QPushButton("Show")
        show_target.setCheckable(True)
        show_target.toggled.connect(
            lambda on: self.target_key_edit.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        target_row = QHBoxLayout()
        target_row.addWidget(self.target_key_edit)
        target_row.addWidget(show_target)
        form.addRow("Target Tool API Key:", target_row)

        self.observer_edit = QLineEdit()
        self.observer_edit.setPlaceholderText("e.g. TGOR")
        form.addRow("AAVSO Observer Code:", self.observer_edit)

        link = QLabel('Don\'t have a key? <a href="https://targettool.aavso.org/TargetTool/default/user/register">'
                      'Register at AAVSO Target Tool</a>')
        link.setOpenExternalLinks(True)
        link.setTextFormat(Qt.RichText)
        form.addRow("", link)

    def _build_general(self, form: QFormLayout) -> None:
        self.solver_combo = QComboBox()
        self.solver_combo.setToolTip("The solver VS Analysis uses for Plate Solve")
        form.addRow("Plate solver:", self.solver_combo)
        self.status = _note("")
        form.addRow("", self.status)

        self.vsx_spin = QDoubleSpinBox()
        self.vsx_spin.setRange(4.0, 11.0)
        self.vsx_spin.setDecimals(1)
        self.vsx_spin.setToolTip("The Star Atlas's VSX variables catalog holds the variables at least this bright")
        form.addRow("VSX faintest magnitude:", self.vsx_spin)

    def _build_limits(self, form: QFormLayout) -> None:
        form.addRow(_note("The telescope and location come from the Pier and Observatory selected in Galileo."))
        self.alt_spin = QDoubleSpinBox()
        self.alt_spin.setRange(0.0, 90.0)
        self.alt_spin.setDecimals(1)
        self.alt_spin.setSuffix("°")
        self.alt_spin.setToolTip("Minimum altitude above the horizon for a target to count as observable")
        form.addRow("Min target altitude:", self.alt_spin)
        self.sun_spin = QDoubleSpinBox()
        self.sun_spin.setRange(-18.0, 0.0)
        self.sun_spin.setDecimals(1)
        self.sun_spin.setSuffix("°")
        self.sun_spin.setToolTip("Sun altitude defining dusk/dawn (typically -5° to -12°)")
        form.addRow("Sun altitude (dusk/dawn):", self.sun_spin)

    def _build_defaults(self, form: QFormLayout) -> None:
        self.filter_edit, self.count_edit = QLineEdit(), QLineEdit()
        self.interval_edit, self.binning_edit = QLineEdit(), QLineEdit()
        form.addRow("Filter(s):", self.filter_edit)
        form.addRow("Count(s):", self.count_edit)
        form.addRow("Interval(s) [s]:", self.interval_edit)
        form.addRow("Binning:", self.binning_edit)
        form.addRow("", _note("Use comma-separated values for multi-filter setups. All four fields must have the "
                              "same number of values, e.g. V,B,I / 4,4,4 / 30,30,30 / 1,1,1."))

    def _text_settings(self) -> tuple[tuple[QLineEdit, str], ...]:
        return ((self.api_key_edit, "api_key"), (self.target_key_edit, "target_tool_key"), (self.observer_edit, "observer_code"),
                (self.filter_edit, "default_filters"), (self.count_edit, "default_counts"),
                (self.interval_edit, "default_intervals"), (self.binning_edit, "default_binning"))

    def _number_settings(self) -> tuple[tuple[QDoubleSpinBox, str], ...]:
        return ((self.alt_spin, "target_altitude"), (self.sun_spin, "sun_altitude"))

    def _connect(self) -> None:
        """Save each change as it is made (loading is done with signals off)."""
        for edit, name in self._text_settings():
            edit.textChanged.connect(lambda text, name=name: self._save(name, text.strip()))
        for spin, name in self._number_settings():
            spin.valueChanged.connect(lambda value, name=name: self._save(name, value))
        self.vsx_spin.valueChanged.connect(set_vsx_limit)
        self.solver_combo.activated.connect(self._chosen)

    # -- behaviour -----------------------------------------------------------

    def _save(self, name: str, value) -> None:
        setattr(self.settings, name, value)
        self.settings.sync()

    def refresh(self) -> None:
        """Show what is saved, and list ASTAP and the solvers enabled plugins offer now."""
        from galileo.platesolve import all_backends

        for widget, name in (*self._text_settings(), *self._number_settings()):
            widget.blockSignals(True)
            if isinstance(widget, QLineEdit):
                widget.setText(getattr(self.settings, name))
            else:
                widget.setValue(getattr(self.settings, name))
            widget.blockSignals(False)
        self.vsx_spin.blockSignals(True)
        self.vsx_spin.setValue(vsx_limit())
        self.vsx_spin.blockSignals(False)

        saved = selected_solver()
        choices = all_backends()
        choices.setdefault(saved, f"{saved} (plugin not loaded)")
        self.solver_combo.clear()
        for key, label in choices.items():
            self.solver_combo.addItem(label, key)
        self.solver_combo.setCurrentIndex(self.solver_combo.findData(saved))
        self._show_status()

    def showEvent(self, event) -> None:
        # VS Targets changes the capture defaults too, and solver plugins come and go.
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
