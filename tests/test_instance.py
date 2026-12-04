"""Single instance, restart arguments, crash-dialog restart, bridge timers."""
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from dockisland.__main__ import main
from dockisland.app import build_spawn_args
from dockisland.bridge import BATTERY_POLL_MS, FULLSCREEN_POLL_MS, Bridge, ms_until_next_tick
from dockisland.config import Config
from dockisland.crashdialog import stop_crashed_app
from dockisland.lock import SingleInstance
from dockisland.platform import FakeBackend


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_second_copy_exits_with_code_3_without_touching_anything(monkeypatch):
    monkeypatch.setenv("DOCKISLAND_ALLOW_OFFSCREEN", "1")   # on Windows main() would otherwise unset QT_QPA_PLATFORM
    data = Path(os.environ["DOCKISLAND_DATA_DIR"])
    first = SingleInstance(data)
    assert first.acquire()
    try:
        assert main(["--fake"]) == 3
        assert not (data / "undo_journal.json").exists()
    finally:
        first.release()


def test_two_real_processes_only_one_runs(tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", DOCKISLAND_DATA_DIR=str(tmp_path),
               DOCKISLAND_NO_DIALOG="1", DOCKISLAND_ALLOW_OFFSCREEN="1")
    cmd = [sys.executable, "-m", "dockisland", "--fake"]
    first = subprocess.Popen(cmd, env=env)
    try:
        pid_file = tmp_path / "dockisland.pid"
        for _ in range(150):                               # the file exists a moment before its content does
            if pid_file.exists() and pid_file.read_text().strip().isdigit():
                break
            time.sleep(0.1)
        # not first.pid: inside a venv on Windows Popen returns the launcher, the app is its child
        assert pid_file.read_text().strip().isdigit()
        assert subprocess.run(cmd, env=env, timeout=40).returncode == 3
        assert first.poll() is None                       # the first one is untouched
    finally:
        first.terminate()
        first.wait(20)


def test_restart_args_keep_fake_and_wait_for_the_old_process():
    args = build_spawn_args(["--fake", "--config", "x.json", "--safe", "--simulate-crash"], safe=False, fake=True)
    assert args[1:3] == ["-m", "dockisland"]
    assert "--fake" in args and "--safe" not in args and "--simulate-crash" not in args
    assert args[args.index("--config") + 1] == "x.json"
    assert args[-2:] == ["--wait-for-instance", "8.0"]


def test_restart_never_drops_fake_and_never_adds_it_to_a_real_session():
    assert "--fake" in build_spawn_args([], safe=False, fake=True)      # argv lost --fake: backend still says fake
    assert "--fake" not in build_spawn_args([], safe=True, fake=False)
    assert "--safe" in build_spawn_args(["--fake"], safe=True, fake=True)


def test_restart_args_do_not_pile_up_wait_flags():
    a = build_spawn_args(["--wait-for-instance", "3", "--debug"], safe=False, fake=False)
    assert a.count("--wait-for-instance") == 1 and "--debug" in a and "3" not in a


def test_crash_dialog_restart_stops_the_crashed_process():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    stop_crashed_app(p.pid)
    assert p.wait(20) is not None
    stop_crashed_app(p.pid)          # already gone: no exception
    stop_crashed_app(None)
    stop_crashed_app(os.getpid())    # never kills itself


def test_clock_tick_alignment():
    assert ms_until_next_tick(datetime(2026, 1, 1, 12, 0, 0, 0), per_second=False) == 60_010
    assert ms_until_next_tick(datetime(2026, 1, 1, 12, 0, 59, 500_000), per_second=False) == 510
    assert ms_until_next_tick(datetime(2026, 1, 1, 12, 0, 30, 250_000), per_second=True) == 760
    assert ms_until_next_tick(datetime(2026, 1, 1, 12, 0, 0, 999_999), per_second=True) >= 10


def test_bridge_does_not_poll_every_second(qapp, tmp_path):
    cfg = Config(tmp_path / "config.json")
    cfg.load()
    br = Bridge(FakeBackend(), cfg)
    assert not br._clock_timer.isActive()                # nothing runs before start()
    br.start()
    assert br._clock_timer.isActive() and br._battery_timer.isActive() and br._fs_timer.isActive()
    assert br._clock_timer.remainingTime() > 1_000 or datetime.now().second >= 58   # minute clock: not per second
    assert br._battery_timer.interval() == BATTERY_POLL_MS >= 10_000
    assert br._fs_timer.interval() == FULLSCREEN_POLL_MS
    cfg.set("island.show_seconds", True)
    br.config_changed()                                  # show_seconds on: next tick is within a second
    assert br._clock_timer.remainingTime() <= 1_010
    cfg.set("island.show_seconds", False)
    br.config_changed()
    assert br._clock_timer.remainingTime() > 1_000 or datetime.now().second >= 58
