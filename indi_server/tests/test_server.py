# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""ISRV -- discovery, process control, drivers and supervision (TC-ISRV-DISC/PROC/DRV/SUP/NFR/PERM)."""

from __future__ import annotations

import os
import socket
import sys
import threading

import pytest
from galileo.bus import EventBus

from indi_server import catalogue, discovery, permissions, supervisor as sv
from indi_server.server import Process, System, busy_devices_from_xml, parse_server_args
from indi_server.service import Service
from indi_server.settings import Settings


def tc(number):
    return pytest.mark.requirement(f"TC-ISRV-{number}")


@pytest.fixture
def sup(tmp_path, bin_dir, system, clock, store_values):
    bus = EventBus()
    events = []
    for kind in (sv.IndiServerUp, sv.IndiServerDown, sv.IndiServerAdopted, sv.IndiServerFailed):
        bus.subscribe(kind, lambda e: events.append(type(e).__name__.removeprefix("IndiServer").lower()))
    server = bin_dir / ("indiserver.exe" if os.name == "nt" else "indiserver")
    supervisor = sv.Supervisor(
        Settings(store_values), fifo=tmp_path / "fifo", log=tmp_path / "server.log", system=system, clock=clock,
        bus=bus, find_install=lambda: discovery.Install(server, "2.2.5"))
    supervisor.events = events
    return supervisor


def adopted_process(sup, pid=55, fifo="/tmp/other.fifo"):
    return Process(pid, 1, ("indiserver", "-p", "7624", "-f", fifo))


# -- settings -------------------------------------------------------------------------

@tc("BIN-010")
def test_tc_isrv_bin_010_channel_defaults_to_stable_and_is_stored(store_values):
    """ISRV-BIN-010 / ISRV-NFR-020: Stable by default; the choice goes to the settings store."""
    settings = Settings(store_values)
    assert settings.get("channel") == "stable"
    settings.set("channel", "nightly")
    assert store_values["channel"] == "nightly"
    store_values.update(channel="beta", port="x", drivers="no")
    assert (settings.get("channel"), settings.get("port"), settings.get("drivers")) == ("stable", 7624, [])


# -- discovery ------------------------------------------------------------------------

@tc("DISC-010")
@pytest.mark.skipif(os.name == "nt", reason="POSIX program names")
def test_tc_isrv_disc_010_finds_only_the_galileo_package(tmp_path, bin_dir):
    """ISRV-DISC-010: only the package under its own folder is used, whatever else is on PATH."""
    found = discovery.find_install(prefix=bin_dir.parent, usage=lambda s: "INDI Library: 2.2.6")
    assert found == discovery.Install(bin_dir / "indiserver", "2.2.6")
    assert found.describe() == "Galileo INDI package 2.2.6"
    assert str(bin_dir) not in found.describe()
    assert discovery.find_install(prefix=tmp_path / "none") is None


@tc("DISC-010")
def test_tc_isrv_disc_010_version_from_usage_text():
    assert discovery.parse_version("Usage: x\nINDI Library: 2.0.4\n") == "2.0.4"
    assert discovery.parse_version("Code v2.2.5. Protocol 1.7.") == "2.2.5"
    assert discovery.parse_version("nothing") == ""


@tc("DISC-020")
def test_tc_isrv_disc_020_the_package_is_the_only_source(monkeypatch, tmp_path):
    """ISRV-DISC-020: no setting picks another program or location, and an old one is ignored."""
    from indi_server.settings import DEFAULTS
    assert not {"source", "override_path"} & set(DEFAULTS)
    other = tmp_path / "bin"
    other.mkdir()
    (other / "indiserver").write_text("#!/bin/sh")
    monkeypatch.setenv("PATH", str(other))
    assert discovery.find_install(prefix=tmp_path / "none") is None


# -- driver list ----------------------------------------------------------------------

@tc("DRV-010")
def test_tc_isrv_drv_010_catalogue_grouped_searchable_and_tolerant(bin_dir, tmp_path):
    """ISRV-DRV-010: grouped, searchable; a bad file is skipped and an unusable name ignored."""
    drivers = catalogue.load(bin_dir.parent / "share" / "indi")
    assert [d.executable for d in drivers] == ["indi_simulator_ccd", "indi_simulator_telescope"]
    assert drivers[0].labels == ["CCD Simulator", "Guide Simulator"]
    assert list(catalogue.grouped(drivers, "guide")) == ["CCDs"]
    assert catalogue.load(tmp_path / "missing") == []


@tc("DRV-050")
def test_tc_isrv_drv_050_every_device_is_listed_by_name(tmp_path):
    """ISRV-DRV-050: a program serving several devices lists each; the telescope simulator is not hidden
    behind the first mount that shares its program."""
    (tmp_path / "drivers.xml").write_text(
        '<driversList><devGroup group="Telescopes">'
        '<device label="iOptron SkyGuider Pro"><driver name="Telescope Simulator">indi_simulator_telescope</driver></device>'
        '<device label="Telescope Simulator"><driver name="Telescope Simulator">indi_simulator_telescope</driver></device>'
        '</devGroup></driversList>')
    drivers = catalogue.load(tmp_path)
    assert [label for label, _d in catalogue.devices(drivers)["Telescopes"]] == [
        "iOptron SkyGuider Pro", "Telescope Simulator"]
    assert [label for label, _d in catalogue.devices(drivers, "telescope sim")["Telescopes"]][-1] == "Telescope Simulator"
    assert drivers[0].title == "Telescope Simulator"


@tc("DRV-040")
def test_tc_isrv_drv_040_simulators_are_offered():
    assert {"indi_simulator_telescope", "indi_simulator_ccd"} <= set(catalogue.SIMULATORS)


@pytest.mark.parametrize("name", ["x\nstart evil", "a b", "-f", "", "../x", "x;y"])
def test_driver_names_that_could_inject_a_command_are_refused(sup, system, name):
    assert not catalogue.valid_driver_name(name.strip()) or "\n" in name
    sup.start()
    sup.tick()
    assert sup.set_driver(name, True)
    assert system.written == []


# -- command lines and busy devices ----------------------------------------------------

@tc("PROC-010")
def test_tc_isrv_proc_010_server_arguments():
    assert parse_server_args(["indiserver", "-v", "-p", "7625", "-f", "/tmp/f", "indi_x"]) == (7625, "/tmp/f")
    assert parse_server_args(["indiserver", "-vp", "7700"]) == (7700, "")
    assert parse_server_args(["indiserver", "-p7701", "-r", "5"]) == (7701, "")
    assert parse_server_args(["indiserver", "indi_x"]) == (7624, "")


@tc("PROC-070")
def test_tc_isrv_proc_070_only_connected_busy_devices_count():
    """ISRV-PROC-070"""
    def vector(device, name, state, element="", value=""):
        child = f'<defSwitch name="{element}">\n{value}\n</defSwitch>' if element else ""
        return f'<defSwitchVector device="{device}" name="{name}" state="{state}">{child}</defSwitchVector>\n'

    data = (vector("Cam", "CONNECTION", "Ok", "CONNECT", "On") + vector("Cam", "CCD_EXPOSURE", "Busy")
            + vector("Mount", "CONNECTION", "Ok", "CONNECT", "On") + vector("Mount", "PARK", "Ok")
            + vector("Spare", "CONNECTION", "Idle", "CONNECT", "Off") + vector("Spare", "X", "Busy"))
    assert busy_devices_from_xml(data.encode()) == ["Cam"]
    assert busy_devices_from_xml(b"<defSwitchVector device=") == []


def _one_shot_server(reply: bytes):
    listener = socket.create_server(("127.0.0.1", 0))

    def serve():
        conn, _ = listener.accept()
        with conn:
            conn.recv(100)
            if reply:
                conn.sendall(reply)
            else:
                threading.Event().wait(2.5)
        listener.close()

    threading.Thread(target=serve, daemon=True).start()
    return listener.getsockname()[1]


@tc("PROC-020")
@pytest.mark.parametrize("reply,expected", [(b'<defTextVector device="x">', "indi"), (b"", "silent"),
                                            (b"HTTP/1.1 400", "other")])
def test_tc_isrv_proc_020_probe_tells_what_holds_the_port(reply, expected):
    assert System().probe(_one_shot_server(reply)) == expected


def test_probe_free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert System().probe(port) == "free"


# -- supervision ------------------------------------------------------------------------

@tc("PROC-020")
@pytest.mark.parametrize(("platform", "expected"), [("darwin", True), ("linux", False)])
def test_tc_isrv_proc_020_macos_server_gets_indiprefix_for_driver_firmware(sup, system, monkeypatch, platform, expected):
    """ISRV-PROC-020: on macOS the QHY driver finds its firmware under $INDIPREFIX, the package's own folder."""
    monkeypatch.setattr(sv.sys, "platform", platform)
    monkeypatch.delenv("INDIPREFIX", raising=False)
    sup.start()
    assert ("INDIPREFIX" in system.env) is expected
    if expected:
        assert system.env["INDIPREFIX"] == str(sup.install.bin_dir.parent)


@tc("PROC-020")
def test_tc_isrv_proc_020_start_with_port_fifo_and_drivers(sup, system, store_values):
    """ISRV-PROC-020 / ISRV-DRV-030: selected drivers are passed; a missing one is reported, not dropped."""
    store_values["drivers"] = ["indi_simulator_ccd", "indi_gone"]
    sup.start()
    argv = system.spawned[0]
    assert argv[1:6] == ["-v", "-p", "7624", "-f", str(sup.fifo_path)]
    assert argv[6:] == ["indi_simulator_ccd"]
    assert sup.missing == ["indi_gone"]
    assert store_values["drivers"] == ["indi_simulator_ccd", "indi_gone"]
    assert system.env["PATH"].startswith(str(sup.install.bin_dir))
    assert sup.state == sv.STARTING
    sup.tick()
    assert sup.state == sv.RUNNING and sup.events == ["up"]
    assert store_values["last_pid"] == sup.pid


@tc("PROC-020")
def test_tc_isrv_proc_020_foreign_port_is_reported(sup, system):
    system.answer = "other"
    sup.start()
    assert sup.state == sv.FAILED and "in use" in sup.message and system.spawned == []


@tc("PROC-010")
def test_tc_isrv_proc_010_running_server_is_adopted(sup, system):
    """ISRV-PROC-010 / ISRV-PROC-050: adopted, never started twice, never stopped."""
    system.answer = "indi"
    system.server_list = [adopted_process(sup)]
    system.live_pids = {55}
    sup.start()
    assert (sup.state, sup.owned, system.spawned) == (sv.ADOPTED, False, [])
    assert not sup.can_stop
    sup.stop()
    sup.release()
    assert system.stopped == [] and sup.state == sv.ADOPTED
    assert sup.events == ["adopted"]


@tc("PROC-010")
def test_tc_isrv_proc_010_silent_server_without_drivers_is_adopted(sup, system):
    system.answer, system.server_list = "silent", [adopted_process(sup)]
    assert sup.check() and sup.state == sv.ADOPTED


@tc("DRV-020")
def test_tc_isrv_drv_020_drivers_on_an_adopted_server(sup, system, store_values):
    """ISRV-DRV-020: through its FIFO; without one the reason is given and nothing is sent."""
    system.answer, system.server_list = "indi", [adopted_process(sup)]
    sup.check()
    assert sup.set_driver("indi_asi_ccd", True) == ""
    assert sup.set_driver("indi_asi_ccd", False) == ""
    assert system.written == [("/tmp/other.fifo", "start indi_asi_ccd"), ("/tmp/other.fifo", "stop indi_asi_ccd")]
    system.problem = "You may not write to it."
    assert sup.driver_problem() == "You may not write to it."
    sup.set_driver("indi_x", True)
    assert len(system.written) == 2 and store_values["drivers"] == ["indi_x"]


@tc("PROC-030")
def test_tc_isrv_proc_030_stop(sup, system):
    sup.start()
    sup.tick()
    sup.stop()
    assert system.stopped == [1001] and sup.state == sv.STOPPED and sup.events == ["up", "down"]


@tc("PROC-040")
@pytest.mark.parametrize("lifetime,stopped", [("with_galileo", [1001]), ("leave_running", [])])
def test_tc_isrv_proc_040_lifetime(sup, system, store_values, lifetime, stopped):
    """ISRV-PROC-040 / ISRV-NFR-010"""
    store_values["lifetime"] = lifetime
    sup.start()
    sup.tick()
    sup.release()
    assert system.stopped == stopped


@tc("PROC-060")
def test_tc_isrv_proc_060_only_our_own_earlier_server_can_be_stopped(sup, system, store_values):
    """ISRV-PROC-060: the recorded PID is trusted only with our own FIFO."""
    store_values["last_pid"] = 55
    system.answer, system.live_pids = "indi", {55}
    system.server_list = [adopted_process(sup, fifo="/tmp/someone_elses")]
    sup.check()
    assert not sup.owned
    sup.state = sv.STOPPED
    system.server_list = [adopted_process(sup, fifo=str(sup.fifo_path))]
    sup.check()
    assert sup.owned and sup.can_stop
    sup.stop()
    assert system.stopped == [55]


@tc("SUP-020")
def test_tc_isrv_sup_020_bounded_restart_with_growing_delay(sup, system, clock):
    """ISRV-SUP-020: 1, 2, 5, 15, 30 s, then give up."""
    sup.start()
    sup.tick()
    for delay in sv.BACKOFF_S:
        system.processes[-1].code = 1
        sup.tick()
        assert sup.state == sv.RESTARTING and f"in {delay} s" in sup.message
        clock.now += delay - 0.5
        sup.tick()
        assert sup.state == sv.RESTARTING
        clock.now += 0.5
        sup.tick()
        assert sup.state == sv.STARTING
        sup.tick()
    system.processes[-1].code = 1
    sup.tick()
    assert sup.state == sv.FAILED and sup.events[-1] == "failed"
    assert len(system.spawned) == 1 + len(sv.BACKOFF_S)
    sup.start()                       # Start again clears the count
    assert sup.state == sv.STARTING


@tc("SUP-020")
def test_tc_isrv_sup_020_server_that_never_opens_its_port(sup, system, clock):
    system.opens = False
    sup.start()
    clock.now += sv.START_TIMEOUT_S + 1
    sup.tick()
    assert system.stopped and sup.state == sv.RESTARTING


@tc("SUP-030")
def test_tc_isrv_sup_030_adopted_server_going_away_publishes_down(sup, system, clock):
    system.answer, system.server_list, system.live_pids = "indi", [adopted_process(sup)], {55}
    sup.check()
    system.live_pids = set()
    clock.now += 10
    sup.tick()
    assert sup.state == sv.STOPPED and sup.events == ["adopted", "down"]


@tc("SUP-040")
def test_tc_isrv_sup_040_log_is_bounded(tmp_path):
    """ISRV-SUP-040: bounded in memory and on disk."""
    path = tmp_path / "log"
    tail = sv.LogTail(path, lines=3, max_bytes=100)
    path.write_bytes(b"a\nb\nc\nd\npart")
    tail.read()
    assert list(tail.lines) == ["b", "c", "d"]
    with path.open("ab") as handle:
        handle.write(b"ial\n" + b"x" * 200 + b"\n")
    tail.read()
    assert tail.lines[-2] == "partial" and path.stat().st_size == 0


@tc("NFR-030")
def test_tc_isrv_nfr_030_work_runs_on_the_service_thread(sup, system):
    """ISRV-NFR-030 / ISRV-PROC-010: the first look and the actions run off the calling thread."""
    settings = sup.settings
    settings.set("auto_start", True)
    sup.settings = settings.pier("")
    service = Service(settings, lambda key: sup, store=None)
    service.begin()
    try:
        assert service.submit(threading.current_thread).result(5) is not threading.current_thread()
        assert system.spawned
        service.stop_server().result(5)
        assert service.snapshot().state == sv.STOPPED
    finally:
        service.shutdown()


@tc("NFR-040")
def test_tc_isrv_nfr_040_a_failure_does_not_escape(sup, system):
    def broken(port):
        raise RuntimeError("boom")

    system.probe = broken
    service = Service(sup.settings, lambda key: sup, store=None)
    service.supervisors[""] = sup
    assert isinstance(service.check_again().exception(), RuntimeError)


# -- a server per Pier ----------------------------------------------------------------

@tc("PIER-020")
def test_tc_isrv_pier_020_ports_increment_and_the_first_pier_keeps_the_old_settings(store_values):
    """ISRV-PIER-020 / ISRV-PIER-030"""
    store_values.update(port=8000, drivers=["indi_asi_ccd"], last_pid=42)
    settings = Settings(store_values)
    settings.assign([])
    assert settings.pier("").get("port") == 8000
    assert settings.assign(["3"]) == {"": "3"}
    settings.assign(["3", "9"])
    assert (settings.pier("3").get("port"), settings.pier("3").get("drivers"), settings.pier("3").get("last_pid"),
            settings.pier("3").own_home) == (8000, ["indi_asi_ccd"], 42, False)
    assert (settings.pier("9").get("port"), settings.pier("9").get("drivers"), settings.pier("9").own_home) == (
        8001, [], True)
    settings.pier("3").set("drivers", ["indi_eqmod_telescope"])
    assert settings.pier("9").get("drivers") == []
    settings.assign(["3", "9", "12"])
    assert settings.pier("12").get("port") == 8002
    settings.assign(["9", "12"])
    assert set(store_values["piers"]) == {"9", "12"} and settings.pier("9").get("port") == 8001


@tc("PIER-040")
@pytest.mark.parametrize("local_socket", [True, False])
def test_tc_isrv_pier_040_a_second_server_gets_its_own_socket_and_home(tmp_path, bin_dir, system, clock,
                                                                        store_values, local_socket):
    """ISRV-PIER-040: without -u a second Linux server cannot bind; drivers' saved settings stay apart."""
    settings = Settings(store_values)
    settings.assign(["1", "2"])
    server = bin_dir / "indiserver"
    install = discovery.Install(server, "2.2.6", local_socket)
    made = [sv.Supervisor(settings.pier(key), fifo=tmp_path / key, log=tmp_path / f"log{key}", system=system,
                          clock=clock, find_install=lambda: install, home=home)
            for key, home in (("1", None), ("2", tmp_path / "home2"))]
    made[0].start()
    first_home = system.env.get("HOME")
    assert "-u" not in system.spawned[0]
    made[1].start()
    argv = system.spawned[1]
    assert (argv[argv.index("-u") + 1] == "/tmp/indiserver-7625") if local_socket else ("-u" not in argv)
    assert system.env["HOME"] == str(tmp_path / "home2") != first_home and (tmp_path / "home2").is_dir()


@tc("PIER-040")
def test_tc_isrv_pier_040_socket_option_is_read_from_the_usage_text():
    assert discovery.takes_socket_path(" -p p     : port\n -u path  : Path for the local connection socket\n")
    assert not discovery.takes_socket_path(" -p p     : alternate IP port\n -v       : show key events\n")


# -- permissions --------------------------------------------------------------------------

@tc("PERM-010")
def test_tc_isrv_perm_010_missing_groups(monkeypatch):
    """ISRV-PERM-010"""
    monkeypatch.setattr(permissions, "root_commands",
                        lambda cmd: type("C", (), {"sudo": "sudo " + " ".join(cmd), "root": ""})())
    probe = lambda: ({"dialout", "plugdev", "users"}, {"users", "plugdev"}, "sam")
    assert "sudo usermod -aG dialout sam" in permissions.advice(probe, platform="linux")
    assert permissions.advice(lambda: ({"dialout"}, {"dialout"}, "sam"), platform="linux") == ""
    assert permissions.advice(probe, platform="darwin") == ""


@tc("PROC-030")
@pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX processes and FIFOs")
def test_tc_isrv_proc_030_real_process_and_fifo(tmp_path):
    """ISRV-PROC-030 / -020 with real processes: a server that ignores SIGTERM is killed."""
    system = System()
    fifo = tmp_path / "f"
    system.make_fifo(fifo)
    assert system.fifo_problem(str(fifo)) == ""
    with pytest.raises(OSError, match="no server is reading"):
        system.write_fifo(str(fifo), "start x")
    stubborn = "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('up', flush=True); time.sleep(60)"
    process = system.spawn([sys.executable, "-c", stubborn], dict(os.environ), tmp_path / "log")
    assert os.getpgid(process.pid) == process.pid      # leads its own group, so its drivers go with it
    for _ in range(100):
        if (tmp_path / "log").read_bytes():
            break
        threading.Event().wait(0.1)
    system.stop(process, timeout=0.5)
    assert process.poll() is not None
