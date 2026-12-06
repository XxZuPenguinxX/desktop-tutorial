"""The app side of 2B: supervisor + tray toggle + placement signal + startup guard, then the whole app as a process."""
import json
import os
import signal
import subprocess
import sys
import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from dockisland import __main__ as entry
from dockisland import crashloop
from dockisland.app import build_engine, build_spawn_args
from dockisland.config import Config
from dockisland.journal import Journal
from dockisland.placement import IslandPlacer
from dockisland.platform import FakeBackend
from dockisland.supervisor import Supervisor
from dockisland.tray import build_menu


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def pump(app, until, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if until():
            return True
        time.sleep(0.02)
    return False


def lines(path):
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def make_cfg(tmp_path, **island):
    c = Config(tmp_path / "config.json")
    c.load()
    for k, v in island.items():
        c.set(f"island.{k}", v)
    return c


# ---- supervisor with the real watchdog process (fake OS layer)
def test_supervisor_reserves_releases_and_shuts_down(qapp, tmp_path):
    log, notes = tmp_path / "wd.log", []
    cfg = make_cfg(tmp_path, mode="fixed")
    sup = Supervisor(FakeBackend(), cfg, Journal(tmp_path / "j.json"), lambda: "screen-1", notes.append,
                     fake_os=str(log))
    try:
        assert sup.start() and sup.active
        sup.apply()
        assert pump(qapp, lambda: "reserve screen-1 48" in lines(log))
        cfg.set("island.mode", "floating")
        sup.apply()
        assert pump(qapp, lambda: "release" in lines(log))
        sup.apply()                                             # nothing reserved: must not send another release
    finally:
        sup.shutdown()
    assert lines(log)[-1] == "close" and lines(log).count("release") >= 1 and notes == []


def test_supervisor_losing_the_watchdog_recovers_and_tells_the_user(qapp, tmp_path):
    log, notes = tmp_path / "wd.log", []
    journal = Journal(tmp_path / "j.json")
    journal.record("test.noop", {})                              # something only a recovery would clear
    sup = Supervisor(FakeBackend(), make_cfg(tmp_path), journal, lambda: "s", notes.append, fake_os=str(log))
    assert sup.start()
    sup._client._proc.kill()
    assert pump(qapp, lambda: not sup.active, 20)
    assert len(notes) == 1 and journal.pending() == []
    sup.apply()                                                  # after the loss: quietly does nothing
    sup.shutdown()


def test_fixed_mode_without_a_watchdog_stays_floating(qapp, tmp_path):
    sup = Supervisor(FakeBackend(), make_cfg(tmp_path, mode="fixed"), Journal(tmp_path / "j.json"), lambda: "s")
    sup.apply()                                                  # never started: must not raise
    sup.shutdown()


# ---- small pieces
def test_placement_announces_the_screen(qapp, tmp_path):
    cfg = make_cfg(tmp_path)
    svc = build_engine(qapp, FakeBackend(), cfg)
    placer = IslandPlacer(qapp, svc.engine.rootObjects()[0], cfg)
    seen = []
    placer.placed.connect(seen.append)
    placer.apply()
    assert seen == [qapp.primaryScreen().name()] and placer.current_screen == seen[0]


def test_tray_toggle_exists_only_when_offered(qapp):
    from PySide6.QtGui import QAction

    plain = build_menu("vi", lambda: 0, lambda: 0, lambda: 0, lambda: 0)
    assert plain.findChild(QAction, "tray_fixed") is None
    got = []
    menu = build_menu("en", lambda: 0, lambda: 0, lambda: 0, lambda: 0, on_fixed=got.append, fixed_checked=True)
    act = menu.findChild(QAction, "tray_fixed")
    assert act.isCheckable() and act.isChecked()
    act.trigger()
    assert got == [False]


def test_restart_command_drops_the_test_hang_flag():
    args = build_spawn_args(["--simulate-hang", "--debug"], safe=False, fake=False)
    assert "--simulate-hang" not in args and "--debug" in args


# ---- startup guard (through main())
class _Sim(FakeBackend):
    name = "sim"                                                 # anything but "fake": the guard is active


def _run_main(monkeypatch, argv):
    calls = []
    monkeypatch.setattr(entry, "get_backend", lambda fake=False: _Sim())
    import dockisland.app as appmod
    monkeypatch.setattr(appmod, "run", lambda backend, cfg, safe, *a, **k: calls.append(safe) or 0)
    assert entry.main(argv) == 0
    return calls


def test_main_goes_safe_after_three_unclean_starts(monkeypatch, tmp_path):
    monkeypatch.setenv("DOCKISLAND_DATA_DIR", str(tmp_path))
    now = time.time()
    (tmp_path / crashloop.HISTORY_FILE).write_text(
        json.dumps([{"t": now - 30 + i, "clean": False} for i in range(3)]), encoding="utf-8")
    assert _run_main(monkeypatch, ["--config", str(tmp_path / "c.json")]) == [True]
    assert _run_main(monkeypatch, ["--config", str(tmp_path / "c.json")]) == [False]   # reset: normal again


def test_main_marks_clean_exit_and_normal_starts_stay_normal(monkeypatch, tmp_path):
    monkeypatch.setenv("DOCKISLAND_DATA_DIR", str(tmp_path))
    for _ in range(5):
        assert _run_main(monkeypatch, ["--config", str(tmp_path / "c.json")]) == [False]
    hist = json.loads((tmp_path / crashloop.HISTORY_FILE).read_text())
    assert hist and all(e["clean"] for e in hist)


def test_test_flags_do_not_count_as_starts(monkeypatch, tmp_path):
    monkeypatch.setenv("DOCKISLAND_DATA_DIR", str(tmp_path))
    _run_main(monkeypatch, ["--simulate-hang", "--config", str(tmp_path / "c.json")])
    assert not (tmp_path / crashloop.HISTORY_FILE).exists()


# ---- the whole app as a process, talking to a real watchdog process (fake OS layer)
def start_app(tmp_path, mode="fixed"):
    data = tmp_path / "data"
    data.mkdir()
    cfg = Config(tmp_path / "config.json")
    cfg.load()
    cfg.set("island.mode", mode)
    wd_log = tmp_path / "wd.log"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", DOCKISLAND_DATA_DIR=str(data), DOCKISLAND_NO_DIALOG="1",
               DOCKISLAND_ALLOW_OFFSCREEN="1", DOCKISLAND_FAKE_WATCHDOG=str(wd_log))
    p = subprocess.Popen([sys.executable, "-m", "dockisland", "--fake", "--config", str(cfg.path)], env=env)
    return p, wd_log


def wait_for(pred, timeout=40.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.1)
    return False


def test_app_process_killed_watchdog_cleans_up(tmp_path):
    p, wd = start_app(tmp_path)
    try:
        assert wait_for(lambda: any(line.startswith("reserve") for line in lines(wd)))
        p.kill()                                                 # no chance to say goodbye
        p.wait(20)
        assert wait_for(lambda: "close" in lines(wd))
        tail = lines(wd)[-4:]
        assert tail == ["release", "recover", "stop_hotkey", "close"]
    finally:
        p.kill()


@pytest.mark.skipif(sys.platform == "win32", reason="Ctrl+C cannot be sent to a single process on Windows")
def test_app_quits_cleanly_and_says_goodbye(tmp_path):
    p, wd = start_app(tmp_path)
    try:
        assert wait_for(lambda: any(line.startswith("reserve") for line in lines(wd)))
        p.send_signal(signal.SIGINT)
        assert p.wait(30) == 0
        assert wait_for(lambda: "close" in lines(wd))
        assert "release" in lines(wd) and "kill_app" not in lines(wd)
    finally:
        p.kill()


def test_floating_mode_never_reserves(tmp_path):
    p, wd = start_app(tmp_path, mode="floating")
    try:
        time.sleep(4)
        assert wd.exists() is False or not any(line.startswith("reserve") for line in lines(wd))
    finally:
        p.kill()
        p.wait(20)
