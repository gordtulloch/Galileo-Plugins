# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""ISRV -- the Control Panel panel, the Options page and the plugin lifecycle (TC-ISRV-UI/NFR)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6 import QtWidgets

import indi_server
from indi_server import discovery, packages, supervisor as sv, ui
from indi_server.service import PackageStatus, Service
from indi_server.settings import Settings

HELP_DIR = Path(indi_server.__file__).parent / "help"


def tc(number):
    return pytest.mark.requirement(f"TC-ISRV-{number}")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def service(tmp_path, bin_dir, system, clock, store_values):
    server = bin_dir / ("indiserver.exe" if os.name == "nt" else "indiserver")
    supervisor = sv.Supervisor(Settings(store_values), fifo=tmp_path / "fifo", log=tmp_path / "log", system=system,
                               clock=clock, find_install=lambda: discovery.Install(server, "2.2.5"))
    service = Service(supervisor, store=None)        # not begun: actions run at once
    service.check_again()
    return service


def _items(tree):
    return {tree.topLevelItem(g).child(i).text(1): tree.topLevelItem(g).child(i)
            for g in range(tree.topLevelItemCount()) for i in range(tree.topLevelItem(g).childCount())}


@tc("UI-010")
def test_tc_isrv_ui_010_panel_shows_state_source_drivers_and_log(app, service, system, store_values):
    """ISRV-UI-010 / ISRV-DRV-020"""
    from PySide6.QtCore import Qt
    panel = ui.ServerPanel(service)
    panel.refresh()
    assert panel.state_label.text() == "Server: Stopped"
    assert "Galileo INDI package 2.2.5" in panel.source_label.text()
    assert panel.start_button.isEnabled() and not panel.stop_button.isEnabled()
    _items(panel.tree)["indi_simulator_ccd"].setCheckState(0, Qt.CheckState.Checked)
    assert store_values["drivers"] == ["indi_simulator_ccd"]
    panel.start_button.click()
    service.submit(service.supervisor.tick)
    panel.refresh()
    assert panel.state_label.text() == "Server: Running" and panel.stop_button.isEnabled()
    _items(panel.tree)["indi_simulator_telescope"].setCheckState(0, Qt.CheckState.Checked)
    assert system.written[-1][1] == "start indi_simulator_telescope"
    panel.search_edit.setText("telescope")
    assert set(_items(panel.tree)) == {"indi_simulator_telescope"}


@tc("PROC-070")
def test_tc_isrv_proc_070_busy_devices_need_confirmation(app, service, system, monkeypatch):
    """ISRV-PROC-070"""
    panel = ui.ServerPanel(service)
    service.start_server()
    service.submit(service.supervisor.tick)
    system.busy = ["CCD Simulator"]
    answers = [QtWidgets.QMessageBox.StandardButton.No, QtWidgets.QMessageBox.StandardButton.Yes]
    asked = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: asked.append(a[2]) or answers.pop(0)))
    panel.stop_server()
    assert service.snapshot().state == sv.RUNNING and "CCD Simulator" in asked[0]
    panel.stop_server()
    assert service.snapshot().state == sv.STOPPED


@tc("UI-020")
def test_tc_isrv_ui_020_options_are_saved(app, service, store_values):
    """ISRV-UI-020"""
    page = ui.OptionsPage(service)
    page.channel_combo.setCurrentIndex(page.channel_combo.findData("nightly"))
    page.port_spin.setValue(7700)
    page.auto_check.setChecked(True)
    page.lifetime_combo.setCurrentIndex(page.lifetime_combo.findData("leave_running"))
    page.save_button.click()
    assert (store_values["channel"], store_values["port"], store_values["auto_start"], store_values["lifetime"]) == (
        "nightly", 7700, True, "leave_running")
    assert any("nobody has reviewed" in w.text() for w in page.findChildren(QtWidgets.QLabel))


@tc("BIN-040")
@pytest.mark.parametrize("button", ["download_button", "check_button"])
def test_tc_isrv_bin_040_the_chosen_channel_is_used_without_saving(app, service, store_values, monkeypatch, button):
    """ISRV-BIN-040: picking Nightly and pressing Download asks for Nightly, not the saved Stable."""
    seen = []
    monkeypatch.setattr(service, "download_package", lambda: seen.append(service.settings.get("channel")))
    monkeypatch.setattr(service, "check_package", lambda: seen.append(service.settings.get("channel")))
    page = ui.OptionsPage(service)
    assert service.settings.get("channel") == "stable"
    page.channel_combo.setCurrentIndex(page.channel_combo.findData("nightly"))
    getattr(page, button).click()
    assert seen == ["nightly"]


@tc("BIN-100")
def test_tc_isrv_bin_100_command_with_a_running_server_offers_to_stop_it(app, service, monkeypatch):
    """ISRV-BIN-050 / -100"""
    monkeypatch.setattr(packages, "installed_package", lambda: None)
    page = ui.OptionsPage(service)
    assert page.install_edit.text() == ""
    service.start_server()
    service.submit(service.supervisor.tick)
    service._package_status = PackageStatus(folder="/tmp/p",
                                            commands=packages.Commands("sudo /tmp/p/install.sh --system --user a", ""))
    page.refresh()
    assert page.install_edit.text() == "sudo /tmp/p/install.sh --system --user a"
    assert not page.stop_first_button.isHidden()
    page.stop_first_button.click()
    page.refresh()
    assert page.stop_first_button.isHidden()


@tc("UI-030")
@pytest.mark.parametrize("cls", [ui.ServerPanel, ui.OptionsPage])
def test_tc_isrv_ui_030_every_control_has_help(app, service, cls):
    """ISRV-UI-030"""
    from galileo import help as help_content
    from galileo.ui.help import audit, tag_help_screen
    help_content.register_dir(HELP_DIR)
    try:
        page = tag_help_screen(cls(service), "plugin.IndiServerPlugin")
        assert audit(page) == []
    finally:
        help_content.unregister_dir(HELP_DIR)


@tc("NFR-010")
def test_tc_isrv_nfr_010_inert_on_windows(app, monkeypatch):
    """ISRV-NFR-010"""
    monkeypatch.setattr(indi_server.sys, "platform", "win32")
    plugin = indi_server.IndiServerPlugin()
    plugin.activate(None)
    assert plugin._service is None
    panel = plugin.build_page()
    assert "Windows" in panel.findChildren(QtWidgets.QLabel)[0].text()
    assert plugin.build_options_page() is not None
    plugin.deactivate()


@tc("NFR-010")
@pytest.mark.parametrize("lifetime,stopped", [("with_galileo", True), ("leave_running", False)])
def test_tc_isrv_nfr_010_disabling_stops_unless_left_running(service, system, store_values, lifetime, stopped):
    store_values["lifetime"] = lifetime
    plugin = indi_server.IndiServerPlugin()
    plugin.supported, plugin._service = True, service
    service.start_server()
    service.submit(service.supervisor.tick)
    plugin.on_enabled_changed(False)
    assert bool(system.stopped) is stopped


@tc("NFR-020")
def test_tc_isrv_nfr_020_settings_go_to_the_database(tmp_path, monkeypatch):
    """ISRV-NFR-020"""
    from galileo.library.database import db, init_db
    from galileo.plugins import PluginSettings
    init_db(tmp_path / "isrv.db")
    try:
        settings = Settings(PluginSettings("plugin.IndiServerPlugin"))
        settings.set("drivers", ["indi_asi_ccd"])
        assert Settings(PluginSettings("plugin.IndiServerPlugin")).get("drivers") == ["indi_asi_ccd"]
    finally:
        db.close()


def test_loads_through_the_galileo_plugin_manager(app, tmp_path, monkeypatch):
    """A zip of the plugin installs, registers its panel, Options page and help, and unloads."""
    import sys
    import zipfile

    from galileo import plugins
    from galileo.library.database import db, init_db

    source = Path(indi_server.__file__).parent
    archive = tmp_path / "plugin.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.write(source.parent / "plugin.toml", "plugin.toml")
        for item in [*source.glob("*.py"), *source.glob("help/*.md")]:
            zf.write(item, item.relative_to(source.parent).as_posix())
    monkeypatch.setattr("galileo.platform.get_plugins_dir", lambda: tmp_path / "plugins")
    monkeypatch.setattr(sys, "platform", "win32")         # no server thread in this test
    (tmp_path / "plugins").mkdir()
    init_db(tmp_path / "load.db")
    saved = {name: module for name, module in sys.modules.items() if name.split(".")[0] == "indi_server"}
    for name in saved:
        del sys.modules[name]
    try:
        manager = plugins.PluginManager()
        manager.install(archive)
        registry = manager.get_ui_registry()
        assert [p.label for p in registry.get_equipment_panels("aux")] == ["INDI Server"]
        assert [p.options_label for p in registry.get_options_plugins()] == ["INDI Server"]
        manager.remove("indi_server")
        assert registry.get_equipment_panels("aux") == []
    finally:
        sys.modules.update(saved)
        db.close()
