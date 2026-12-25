# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The panel on Equipment > Control Panel and the page under Options (ISRV-UI).

Both only submit work to the :class:`~indi_server.service.Service` and poll its snapshots with a timer,
so nothing slow runs on the UI thread."""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import Future

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from galileo.ui.help import KEY_PROPERTY

from indi_server import catalogue, packages, permissions, starcatalogue
from indi_server.service import Service

logger = logging.getLogger(__name__)

_STATE_TEXT = {"stopped": "Stopped", "starting": "Starting", "running": "Running", "adopted": "Adopted",
               "restarting": "Restarting", "failed": "Failed"}
NIGHTLY_NOTE = ("Nightly is built from the newest INDI source, which nobody has reviewed before it is built. "
                "Choose Stable unless you need a fix or a driver that only Nightly has.")


def _label(text: str = "", wrap: bool = True) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(wrap)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def _button(text: str, slot: Callable[[], object]) -> QPushButton:
    button = QPushButton(text)
    button.clicked.connect(lambda _checked=False: slot())
    return button


def _row(*widgets) -> QHBoxLayout:
    row = QHBoxLayout()
    for widget in widgets:
        if widget is None:
            row.addStretch(1)
        else:
            row.addWidget(widget)
    return row


class _Waiter(QWidget):
    """Calls back on the UI thread when futures from the service finish."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.hide()
        self._waiting: list[tuple[Future, Callable]] = []
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self.poll)

    def wait(self, future: Future, then: Callable) -> None:
        self._waiting.append((future, then))
        self._timer.start()
        self.poll()

    def poll(self) -> None:
        ready = [item for item in self._waiting if item[0].done()]
        for item in ready:
            self._waiting.remove(item)
        if not self._waiting:
            self._timer.stop()
        for future, then in ready:
            if future.exception() is None:
                then(future.result())


def _confirm_if_busy(parent: QWidget, waiter: _Waiter, service: Service, key: str, what: str,
                     then: Callable[[], object], otherwise: Callable[[], object] = lambda: None) -> None:
    """Ask before stopping or removing while a connected device is busy (ISRV-PROC-070)."""
    def decide(busy: list[str]) -> None:
        if busy and QMessageBox.warning(
                parent, "Devices are busy",
                f"These devices are busy: {', '.join(busy)}.\n\n{what} anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            otherwise()
            return
        then()

    waiter.wait(service.busy_devices(key), decide)


def _half(column: QVBoxLayout) -> QWidget:
    """One of the picker's two columns. Its contents' preferred widths are ignored, so both get the same."""
    holder = QWidget()
    column.setContentsMargins(0, 0, 0, 0)
    holder.setLayout(column)
    holder.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
    return holder


def _form() -> QFormLayout:
    """A form whose fields fill the width. The Mac's style otherwise leaves them small and centred."""
    form = QFormLayout()
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return form


def _pier_text(snap) -> str:
    name = f"Pier “{snap.pier_name}”" if snap.pier_name else "This computer"
    return f"{name}: port {snap.port}"


class ServerPanel(QWidget):
    """State, Start/Stop, driver selection and log for the selected Pier's server (ISRV-UI-010)."""

    def __init__(self, service: Service, supported: bool = True) -> None:
        super().__init__()
        self._service = service
        self._catalogue: list[catalogue.Driver] = []
        self._tree_key: tuple = ()
        self._pier: str | None = None
        self._log_revision = -1
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        if not supported:
            layout.addWidget(_label("INDI does not run on Windows. Use this plugin on Linux or macOS."))
            layout.addStretch(1)
            return
        self._waiter = _Waiter(self)

        self.pier_label = _label()
        layout.addWidget(self.pier_label)
        self.state_label = _label()
        self.state_label.setObjectName("CriteriaHeading")
        self.source_label = _label()
        self.address_label = _label()
        self.message_label = _label()
        layout.addWidget(self.state_label)
        layout.addWidget(self.source_label)
        layout.addWidget(self.address_label)
        layout.addWidget(self.message_label)
        self.permission_label = _label(permissions.advice())
        self.permission_label.setVisible(bool(self.permission_label.text()))
        layout.addWidget(self.permission_label)

        self.start_button = _button("Start", lambda: service.start_server(self._pier))
        self.stop_button = _button("Stop", self.stop_server)
        self.check_button = _button("Check again", self.check_again)
        layout.addLayout(_row(self.start_button, self.stop_button, self.check_button, None))

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search drivers by name, maker or program")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(lambda _text: self.refresh(rebuild=True))
        self.driver_edit = QLineEdit()
        self.driver_edit.setPlaceholderText("For a driver not in the list, e.g. indi_asi_ccd")
        self.driver_edit.returnPressed.connect(self.add_typed_driver)
        self.add_button = _button("Add driver", self.add_typed_driver)
        self.simulators_button = _button("Add simulators", self.add_simulators)
        self.driver_note = _label()

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Driver", "Program"])
        self.tree.setMinimumHeight(260)
        self.tree.setColumnHidden(1, True)          # the program name is in the tooltip
        self.tree.setHeaderHidden(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.itemDoubleClicked.connect(self._tree_double_clicked)
        self.tree.itemSelectionChanged.connect(self._arrows)
        self.selected_list = QListWidget()
        self.selected_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.selected_list.itemDoubleClicked.connect(lambda item: self.remove_drivers([item]))
        self.selected_list.itemSelectionChanged.connect(self._arrows)

        self.select_button = _button("▶", self.select_drivers)
        self.select_button.setToolTip("Add the highlighted drivers to this Pier's server")
        self.deselect_button = _button("◀", self.remove_drivers)
        self.deselect_button.setToolTip("Take the highlighted drivers off this Pier's server")

        for widget, help_key in ((self.tree, "Available drivers"),
                                 (self.selected_list, "Selected drivers"), (self.select_button, "Add selected"),
                                 (self.deselect_button, "Remove selected")):
            widget.setProperty(KEY_PROPERTY, help_key)     # which help entry documents it
        left = QVBoxLayout()
        left.addWidget(QLabel("Available drivers"))
        search = _form()
        search.addRow("Search", self.search_edit)
        left.addLayout(search)
        left.addWidget(self.tree, 1)
        middle = QVBoxLayout()
        middle.addStretch(1)
        middle.addWidget(self.select_button)
        middle.addWidget(self.deselect_button)
        middle.addStretch(1)
        right = QVBoxLayout()
        right.addWidget(QLabel("Selected drivers"))
        right.addWidget(self.selected_list, 1)
        self.run_hint = _label()
        right.addWidget(self.run_hint)
        picker = QHBoxLayout()
        picker.addWidget(_half(left), 1)
        picker.addLayout(middle)
        picker.addWidget(_half(right), 1)
        layout.addLayout(picker, 3)
        typed = _form()
        typed.addRow("Driver program", self.driver_edit)
        layout.addLayout(typed)
        layout.addLayout(_row(self.add_button, self.simulators_button, None))
        layout.addWidget(self.driver_note)
        self._arrows()

        layout.addWidget(QLabel("Server log"))
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(500)
        self.log_view.setMinimumHeight(120)
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.TypeWriter)
        self.log_view.setFont(font)
        layout.addWidget(self.log_view, 2)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)

    def showEvent(self, event) -> None:  # Qt signature
        super().showEvent(event)
        if hasattr(self, "_timer"):
            self._timer.start()
            self.refresh()

    def hideEvent(self, event) -> None:  # Qt signature
        super().hideEvent(event)
        if hasattr(self, "_timer"):
            self._timer.stop()

    # -- showing --------------------------------------------------------------------------

    def refresh(self, rebuild: bool = False) -> None:
        self._service.follow()
        snap = self._service.snapshot()
        if snap.pier != self._pier:             # another Pier was selected in the top bar
            self._pier, self._log_revision, rebuild = snap.pier, -1, True
        self.pier_label.setText(_pier_text(snap))
        self.state_label.setText(f"Server: {_STATE_TEXT.get(snap.state, snap.state)}")
        self.source_label.setText(f"Program: {snap.source}")
        self.address_label.setText(
            f"Connect devices to localhost, port {snap.port}. The server accepts connections from other computers "
            "on your network, so use it only on a network you trust.")
        message = snap.message
        if not snap.has_install and snap.state in ("stopped", "failed"):        # ISRV-DISC-030
            message = (f"{message}\n" if message else "") + (
                "The Galileo INDI package is not installed. Download it under "
                "Options > Plugins > INDI Server.")
        self.message_label.setText(message)
        self.message_label.setVisible(bool(message))
        self.start_button.setEnabled(snap.can_start and snap.has_install)
        self.stop_button.setEnabled(snap.can_stop)
        notes = []
        if snap.driver_problem:
            notes.append(f"Drivers cannot be added or removed on this server: {snap.driver_problem}")
        if snap.missing:
            notes.append(f"Selected but not installed: {', '.join(snap.missing)}")
        notes += [f"{driver} is also selected for Pier “{other}”. A camera or other USB driver sees every such "
                  "device on this computer, so connect only this Pier's own." for driver, other in snap.shared]
        self.driver_note.setText("\n".join(notes))
        self.driver_note.setVisible(bool(notes))
        for widget in (self.tree, self.selected_list, self.add_button, self.simulators_button, self.driver_edit):
            widget.setEnabled(not snap.driver_problem)
        self._catalogue = self._service.drivers()
        key = (snap.pier, len(self._catalogue), snap.data_dir, snap.selected, snap.running, snap.missing)
        if rebuild or key != self._tree_key:
            self._tree_key = key
            self._fill(snap)
        self._arrows()
        idle = bool(snap.selected) and snap.can_start
        self.run_hint.setText("These drivers are not running. Press Start to run them." if idle else "")
        self.run_hint.setVisible(idle)
        if snap.log_revision != self._log_revision:
            self._log_revision = snap.log_revision
            self.log_view.setPlainText("\n".join(snap.log))
            bar = self.log_view.verticalScrollBar()
            bar.setValue(bar.maximum())

    def _fill(self, snap) -> None:
        """Left: every driver not chosen, by category. Right: the Pier's drivers."""
        chosen = list(dict.fromkeys([*snap.selected, *snap.running]))
        search = self.search_edit.text()
        groups = (self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount()))
        expanded = {g.text(0) for g in groups if g is not None and g.isExpanded()}
        scroll = self.tree.verticalScrollBar().value()
        self.tree.clear()
        available = [d for d in self._catalogue if d.executable not in chosen]
        for group, rows in catalogue.devices(available, search).items():
            parent = QTreeWidgetItem(self.tree, [group])
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            for label, driver in rows:
                item = QTreeWidgetItem(parent, [label, driver.executable])
                item.setData(0, Qt.ItemDataRole.UserRole, driver.executable)
                item.setToolTip(0, driver.executable)
            parent.setExpanded(bool(search) or group in expanded)
        self.tree.verticalScrollBar().setValue(scroll)

        by_name = {d.executable: d for d in self._catalogue}
        highlighted = {i.data(Qt.ItemDataRole.UserRole) for i in self.selected_list.selectedItems()}
        self.selected_list.clear()
        for name in chosen:
            driver = by_name.get(name)
            text = driver.title if driver else name
            if name in snap.running:
                text += "  (running)"
            elif name in snap.missing:
                text += "  (not installed)"
            item = QListWidgetItem(text, self.selected_list)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setToolTip(name)
            item.setSelected(name in highlighted)

    def _arrows(self) -> None:
        self.select_button.setEnabled(self.tree.isEnabled() and bool(self.tree.selectedItems()))
        self.deselect_button.setEnabled(self.selected_list.isEnabled() and bool(self.selected_list.selectedItems()))

    # -- actions --------------------------------------------------------------------------

    def stop_server(self) -> None:
        key = self._pier
        _confirm_if_busy(self, self._waiter, self._service, key, "Stop the server",
                         lambda: self._service.stop_server(key))

    def check_again(self) -> None:
        self._waiter.wait(self._service.check_again(), lambda _result: self.refresh(rebuild=True))

    def set_drivers(self, names: list[str], wanted: bool) -> None:
        if not names:
            return
        key = self._pier

        def done(problem: str) -> None:
            if problem:
                QMessageBox.warning(self, "INDI driver", problem)
            self.refresh(rebuild=True)

        def apply() -> None:
            self._waiter.wait(self._service.set_drivers(names, wanted, key), done)

        if wanted:
            apply()
        else:
            _confirm_if_busy(self, self._waiter, self._service, key, f"Remove {', '.join(names)}", apply)

    def select_drivers(self) -> None:
        self.set_drivers([i.data(0, Qt.ItemDataRole.UserRole) for i in self.tree.selectedItems()
                          if i.data(0, Qt.ItemDataRole.UserRole)], True)

    def remove_drivers(self, items: list | None = None) -> None:
        self.set_drivers([i.data(Qt.ItemDataRole.UserRole)
                          for i in (items or self.selected_list.selectedItems())], False)

    def _tree_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        name = item.data(0, Qt.ItemDataRole.UserRole)
        if name:
            self.set_drivers([name], True)

    def add_typed_driver(self) -> None:
        name = self.driver_edit.text().strip()
        if name:
            self.driver_edit.clear()
            self.set_drivers([name], True)

    def add_simulators(self) -> None:
        self.set_drivers(list(catalogue.SIMULATORS), True)


class OptionsPage(QWidget):
    """Settings and the package (ISRV-UI-020)."""

    def __init__(self, service: Service, supported: bool = True) -> None:
        super().__init__()
        self._service = service
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        title = QLabel("INDI Server")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        if not supported:
            layout.addWidget(_label("INDI does not run on Windows. Use this plugin on Linux or macOS."))
            layout.addStretch(1)
            return
        settings = service.settings
        service.follow()
        self._pier: str | None = None
        self._waiter = _Waiter(self)

        server = QGroupBox("Server")
        form = QFormLayout(server)
        self.pier_label = _label()
        form.addRow(self.pier_label)
        self.state_label = _label()
        form.addRow(self.state_label)
        self.start_button = _button("Start", lambda: service.start_server(self._pier))
        self.stop_button = _button("Stop", self.stop_server)
        form.addRow(_row(self.start_button, self.stop_button, None))
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(service.snapshot().port)
        form.addRow("Port", self.port_spin)
        self.auto_check = QCheckBox("Start the server when Galileo starts")
        self.auto_check.setChecked(settings.get("auto_start"))
        form.addRow(self.auto_check)
        self.lifetime_combo = QComboBox()
        self.lifetime_combo.addItem("Stop the server", "with_galileo")
        self.lifetime_combo.addItem("Leave it running", "leave_running")
        self.lifetime_combo.setCurrentIndex(self.lifetime_combo.findData(settings.get("lifetime")))
        form.addRow("When Galileo closes", self.lifetime_combo)
        layout.addWidget(server)

        package = QGroupBox("Galileo INDI package")
        form = QFormLayout(package)
        self.channel_combo = QComboBox()
        self.channel_combo.addItem("Stable", "stable")
        self.channel_combo.addItem("Nightly", "nightly")
        self.channel_combo.setCurrentIndex(self.channel_combo.findData(settings.get("channel")))
        form.addRow("Release channel", self.channel_combo)
        # Download and Check use the choice at once.
        self.channel_combo.currentIndexChanged.connect(self._channel_changed)
        form.addRow(_label(NIGHTLY_NOTE))
        self.url_edit = QLineEdit(settings.get("index_url"))
        form.addRow("Package web address", self.url_edit)
        layout.addWidget(package)

        self.port_spin.setKeyboardTracking(False)
        self.port_spin.valueChanged.connect(self._port_changed)
        self.auto_check.toggled.connect(lambda _on: self.save())
        self.lifetime_combo.currentIndexChanged.connect(lambda _index: self.save())
        self.url_edit.editingFinished.connect(self.save)

        self.status_label = _label()
        layout.addWidget(self.status_label)
        self.check_button = _button("Check for updates", self.check_updates)
        self.download_button = _button("Download package", self.download)
        self.remove_button = _button("Remove package", self.remove)
        self.cancel_button = _button("Cancel", service.cancel_download)
        layout.addLayout(_row(self.check_button, self.download_button, self.remove_button, self.cancel_button, None))
        self.progress = QProgressBar()
        layout.addWidget(self.progress)
        self.running_note = _label("A server that Galileo started is running. Stop it before installing or removing "
                                   "the package.")
        self.stop_first_button = _button("Stop server first", lambda: service.stop_all())
        layout.addWidget(self.running_note)
        layout.addLayout(_row(self.stop_first_button, None))

        stars = QGroupBox("Guide star catalog (for the CCD and guide simulators)")
        column = QVBoxLayout(stars)
        self.stars_label = _label()
        column.addWidget(self.stars_label)
        self.stars_download_button = _button("Download star catalog", self.download_stars)
        self.stars_remove_button = _button("Remove star catalog", self.remove_stars)
        self.stars_cancel_button = _button("Cancel catalog download", service.cancel_catalogue)
        column.addLayout(_row(self.stars_download_button, self.stars_remove_button, self.stars_cancel_button, None))
        self.stars_progress = QProgressBar()
        column.addWidget(self.stars_progress)
        layout.addWidget(stars)

        commands = QFormLayout()
        self.install_edit, self.install_row = self._command_row(commands, "System setup command",
                                                              "Copy system setup command")
        self.root_edit, self.root_row = self._command_row(commands, "Without sudo", "Copy root command")
        self.uninstall_edit, self.uninstall_row = self._command_row(commands, "System uninstall command",
                                                                    "Copy system uninstall command")
        layout.addLayout(commands)
        layout.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.refresh)
        self.refresh()

    def _command_row(self, form: QFormLayout, title: str, button_text: str):
        edit = QLineEdit()
        edit.setReadOnly(True)
        holder = QWidget()
        row = _row(edit, _button(button_text, lambda: QGuiApplication.clipboard().setText(edit.text())))
        row.setContentsMargins(0, 0, 0, 0)
        holder.setLayout(row)
        form.addRow(title, holder)
        return edit, (form, holder)

    @staticmethod
    def _show_command(edit: QLineEdit, row: tuple, text: str) -> None:
        form, holder = row
        if edit.text() != text:
            edit.setText(text)
            edit.setCursorPosition(0)
        form.setRowVisible(holder, bool(text))

    def showEvent(self, event) -> None:  # Qt signature
        super().showEvent(event)
        if hasattr(self, "_timer"):
            self._timer.start()
            self.refresh()

    def hideEvent(self, event) -> None:  # Qt signature
        super().hideEvent(event)
        if hasattr(self, "_timer"):
            self._timer.stop()

    def save(self) -> None:
        settings = self._service.settings
        url = self.url_edit.text().strip() or packages.DEFAULT_INDEX_URL
        problem = ""
        try:
            packages.check_url(url)
        except packages.PackageError as exc:
            problem = str(exc)
            url = settings.get("index_url")         # keep the good address; save the rest
        self.url_edit.setText(url)                  # before any warning, so leaving the field cannot repeat it
        changed = False
        for key, value in (("auto_start", self.auto_check.isChecked()),
                           ("lifetime", self.lifetime_combo.currentData()),
                           ("channel", self.channel_combo.currentData()), ("index_url", url)):
            if settings.get(key) != value:
                settings.set(key, value)
                changed = True
        if problem:
            QMessageBox.warning(self, "Package web address", problem)
        if changed:
            self._service.check_again()
            self.refresh()

    def _port_changed(self, port: int) -> None:
        problem = self._service.set_port(port, self._pier)
        if problem:
            self._show_port(self._service.snapshot(self._pier).port)
            QMessageBox.warning(self, "Port", problem)
        self.refresh()

    def _show_port(self, port: int) -> None:
        self.port_spin.blockSignals(True)
        self.port_spin.setValue(port)
        self.port_spin.blockSignals(False)

    def stop_server(self) -> None:
        key = self._pier
        _confirm_if_busy(self, self._waiter, self._service, key, "Stop the server",
                         lambda: self._service.stop_server(key))

    def _refresh_server(self) -> None:
        self._service.follow()
        snap = self._service.snapshot()
        if snap.pier != self._pier or not self.port_spin.hasFocus():
            self._show_port(snap.port)
        self._pier = snap.pier
        self.pier_label.setText(_pier_text(snap))
        self.state_label.setText(f"Server: {_STATE_TEXT.get(snap.state, snap.state)}"
                                 + (f". {snap.message}" if snap.message else ""))
        self.start_button.setEnabled(snap.can_start and snap.has_install)
        self.stop_button.setEnabled(snap.can_stop)

    def _channel_changed(self) -> None:
        self._service.settings.set("channel", self.channel_combo.currentData())
        self.refresh()

    def check_updates(self) -> None:
        self._channel_changed()
        self._service.check_package()
        self.refresh()

    def remove(self) -> None:
        self._service.remove_package()
        self.refresh()

    def download(self) -> None:
        self._channel_changed()
        self._service.download_package()
        self.refresh()

    def download_stars(self) -> None:
        self._service.download_catalogue()
        self.refresh()

    def remove_stars(self) -> None:
        self._service.remove_catalogue()
        self.refresh()

    def _refresh_stars(self) -> None:
        status, have = self._service.catalogue_status(), self._service.catalogue_installed()
        if status.busy:
            text = "Downloading, then unpacking…" if status.total else "Working…"
        else:
            text = "Installed." if have else (
                f"Not installed. Without it the simulated cameras show no stars. The download is "
                f"{starcatalogue.SIZE / 1e6:.0f} MB and takes about {starcatalogue.UNPACKED_MB} MB on disk.")
            if status.text:
                text = f"{status.text}\n{text}"
            if not self._service.has_gsc():
                text += ("\nThe installed INDI package has no gsc program to read the catalog with. "
                         "Download a newer package above.")
        self.stars_label.setText(text)
        self.stars_download_button.setEnabled(not status.busy and not have)
        self.stars_remove_button.setEnabled(not status.busy and have)
        self.stars_cancel_button.setVisible(status.busy and status.total > 0)
        self.stars_progress.setVisible(status.busy)
        self.stars_progress.setRange(0, 1000 if status.total else 0)
        if status.total:
            self.stars_progress.setValue(int(1000 * status.done / status.total))

    def refresh(self) -> None:
        self._refresh_stars()
        status = self._service.package_status()
        installed = packages.installed_package()
        text = status.text or packages.update_message(installed, self._service.settings.get("channel"), None)
        if not status.text and packages.system_setup_needed(installed):
            text += " Cameras and other USB devices need one more step: press Download package to get its command."
        self.status_label.setText(text)
        self.check_button.setEnabled(not status.busy)
        self.remove_button.setEnabled(not status.busy and installed is not None)
        self.download_button.setEnabled(not status.busy)
        self.cancel_button.setVisible(status.busy and status.total > 0)
        self.progress.setVisible(status.busy)
        if status.total:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(1000 * status.done / status.total))
        else:
            self.progress.setRange(0, 0)

        commands = status.keygen_commands or status.commands
        uninstall = packages.system_uninstall_commands() if packages.system_setup_build() else packages.Commands("", "")
        self._show_command(self.install_edit, self.install_row, commands.sudo)
        self._show_command(self.root_edit, self.root_row, commands.root)
        self._show_command(self.uninstall_edit, self.uninstall_row,
                           "\n".join(c for c in (uninstall.sudo or uninstall.root,) if c))
        self._refresh_server()
        warn = bool((status.folder or installed) and self._service.any_running())      # ISRV-BIN-100
        self.running_note.setVisible(warn)
        self.stop_first_button.setVisible(warn)
