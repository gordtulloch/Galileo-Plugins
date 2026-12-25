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


def make_service(tmp_path, bin_dir, system, clock, store_values) -> Service:
    """A service that was never begun, so actions run at once."""
    server = bin_dir / ("indiserver.exe" if os.name == "nt" else "indiserver")
    settings = Settings(store_values)

    def make(key):
        return sv.Supervisor(settings.pier(key), fifo=tmp_path / f"fifo{key}", log=tmp_path / f"log{key}",
                             system=system, clock=clock, find_install=lambda: discovery.Install(server, "2.2.5"))

    return Service(settings, make, store=None)


@pytest.fixture
def service(tmp_path, bin_dir, system, clock, store_values):
    service = make_service(tmp_path, bin_dir, system, clock, store_values)
    service.follow()
    service.check_again()
    return service


def _items(tree):
    return {tree.topLevelItem(g).child(i).text(1): tree.topLevelItem(g).child(i)
            for g in range(tree.topLevelItemCount()) for i in range(tree.topLevelItem(g).childCount())}


def _chosen(panel):
    from PySide6.QtCore import Qt
    items = (panel.selected_list.item(i) for i in range(panel.selected_list.count()))
    return {i.data(Qt.ItemDataRole.UserRole): i for i in items}


@tc("UI-010")
def test_tc_isrv_ui_010_drivers_move_between_the_two_columns(app, service, system, store_values):
    """ISRV-UI-010 / ISRV-DRV-020 / ISRV-DRV-050"""
    panel = ui.ServerPanel(service)
    panel.refresh()
    assert panel.state_label.text() == "Server: Stopped"
    assert "Galileo INDI package 2.2.5" in panel.source_label.text()
    assert panel.start_button.isEnabled() and not panel.stop_button.isEnabled()
    assert not panel.select_button.isEnabled() and not panel.deselect_button.isEnabled()
    _items(panel.tree)["indi_simulator_ccd"].setSelected(True)
    panel.select_button.click()
    assert store_values["piers"][""]["drivers"] == ["indi_simulator_ccd"]
    assert set(_chosen(panel)) == {"indi_simulator_ccd"} and "indi_simulator_ccd" not in _items(panel.tree)
    assert "Press Start" in panel.run_hint.text()
    panel.start_button.click()
    service.submit(service.supervisor().tick)
    panel.refresh()
    assert panel.state_label.text() == "Server: Running" and panel.stop_button.isEnabled()
    _items(panel.tree)["indi_simulator_telescope"].setSelected(True)
    panel.select_button.click()
    assert system.written[-1][1] == "start indi_simulator_telescope"
    _chosen(panel)["indi_simulator_telescope"].setSelected(True)
    panel.deselect_button.click()
    assert system.written[-1][1] == "stop indi_simulator_telescope"
    assert "indi_simulator_telescope" in _items(panel.tree)
    panel.search_edit.setText("telescope")
    assert set(_items(panel.tree)) == {"indi_simulator_telescope"}


@tc("DRV-050")
@pytest.mark.parametrize("width", [900, 1600])
def test_tc_isrv_drv_050_the_two_columns_are_each_half_the_page(app, service, width):
    """ISRV-DRV-050"""
    panel = ui.ServerPanel(service)
    panel.resize(width, 900)
    panel.show()
    app.processEvents()
    left, right = panel.tree.parentWidget(), panel.selected_list.parentWidget()
    assert panel.search_edit.width() > 0.6 * left.width()
    assert abs(left.width() - right.width()) <= 1
    assert left.width() + right.width() > 0.85 * width
    panel.close()


@tc("PIER-030")
def test_tc_isrv_pier_030_the_page_follows_the_selected_pier(app, service, system, store_values):
    """ISRV-PIER-010 / -020 / -030 / -050: each Pier has its own port, drivers and server."""
    from types import SimpleNamespace
    north = SimpleNamespace(key="1", name="North")
    south = SimpleNamespace(key="2", name="South")
    selected = [north]
    service.all_piers = lambda: (north, south)
    service.current_pier = lambda: selected[0]
    panel = ui.ServerPanel(service)
    panel.refresh()
    assert panel.pier_label.text() == "Pier “North”: port 7624"
    panel.set_drivers(["indi_simulator_ccd"], True)
    assert service.server_for("1") is None
    panel.start_button.click()
    assert service.server_for("1") == ("localhost", 7624)

    selected[0] = south
    panel.refresh()
    assert panel.pier_label.text() == "Pier “South”: port 7625"
    assert panel.state_label.text() == "Server: Stopped" and not _chosen(panel)
    panel.set_drivers(["indi_simulator_ccd"], True)
    assert "also selected for Pier “North”" in panel.driver_note.text()
    panel.start_button.click()
    service.submit(service.supervisor().tick)
    assert [argv[argv.index("-p") + 1] for argv in system.spawned] == ["7624", "7625"]
    panel.stop_server()
    assert service.snapshot("2").state == sv.STOPPED and service.snapshot("1").state != sv.STOPPED

    assert "Pier “North”" in service.set_port(7624)          # ISRV-PIER-020: two cannot share a port
    assert service.set_port(7700) == "" and service.snapshot().port == 7700

    service.all_piers, service.current_pier = lambda: (south,), lambda: south
    service.follow()                                           # North was deleted: its server stops
    assert set(service.supervisors) == {"2"} and 1001 in system.stopped


@tc("PROC-070")
def test_tc_isrv_proc_070_busy_devices_need_confirmation(app, service, system, monkeypatch):
    """ISRV-PROC-070"""
    panel = ui.ServerPanel(service)
    service.start_server()
    service.submit(service.supervisor().tick)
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
    assert (store_values["channel"], store_values["piers"][""]["port"], store_values["auto_start"],
            store_values["lifetime"]) == ("nightly", 7700, True, "leave_running")
    page.start_button.click()                                  # ISRV-UI-040
    service.submit(service.supervisor().tick)
    page.refresh()
    assert page.state_label.text() == "Server: Running" and page.stop_button.isEnabled()
    page.stop_button.click()
    page.refresh()
    assert page.state_label.text() == "Server: Stopped"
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
    service.submit(service.supervisor().tick)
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


@tc("GSC-040")
def test_tc_isrv_gsc_040_the_settings_page_offers_the_catalog(app, service, tmp_path, monkeypatch):
    """ISRV-GSC-040"""
    from indi_server import starcatalogue
    service.catalogue_dir, service.catalogue_work = tmp_path / "gsc", tmp_path / "work"

    def fetch(folder, work, progress, cancelled):
        (folder / "bin").mkdir(parents=True)
        for name in (".complete", "bin/regions.bin", "bin/regions.ind"):
            (folder / name).write_text("x")

    monkeypatch.setattr(starcatalogue, "download", fetch)
    page = ui.OptionsPage(service)
    assert "Not installed" in page.stars_label.text() and "no gsc program" in page.stars_label.text()
    assert page.stars_download_button.isEnabled() and not page.stars_remove_button.isEnabled()
    service.download_catalogue().result(5)
    page.refresh()
    assert page.stars_label.text().startswith("Installed.") and page.stars_remove_button.isEnabled()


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
    service.submit(service.supervisor().tick)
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
