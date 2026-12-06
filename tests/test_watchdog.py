"""Watchdog decisions (core with a fake OS) and the real process speaking the real protocol."""
import json
import os
import subprocess
import sys
import threading
import time

import pytest

from dockisland import watchdog as wd
from dockisland.watchdog import FakeOs, Inbox, WatchdogCore


def make(hung=10.0, t0=100.0):
    osl = FakeOs()
    return osl, WatchdogCore(osl, hung, t0)


def cmd(**kw):
    return ("cmd", kw)


# ---- core
def test_heartbeat_keeps_the_app_alive_and_silence_ends_it():
    osl, core = make()
    for t in range(101, 111):
        core.tick(t)
    assert not core.done
    core.handle(cmd(cmd="hb"), 110.5)
    for t in range(111, 120):
        core.tick(t)
    assert not core.done
    core.tick(121)                       # 10.5 s without a heartbeat
    assert core.done and core.reason == "hung"
    assert osl.actions == ["kill_app", "release", "recover", "stop_hotkey", "message hung_done"]


def test_end_of_stdin_cleans_up_quietly():
    osl, core = make()
    core.handle(("eof", None), 101)
    assert core.reason == "app-gone"
    assert osl.actions == ["release", "recover", "stop_hotkey"]      # no kill (already dead), no message


def test_bye_is_quiet_too():
    osl, core = make()
    core.handle(cmd(cmd="bye"), 101)
    assert core.reason == "bye" and "kill_app" not in osl.actions and not any(a.startswith("message") for a in osl.actions)


def test_rescue_hotkey_kills_cleans_and_tells_the_user():
    osl, core = make()
    core.handle(("hotkey", None), 101)
    assert core.reason == "rescue"
    assert osl.actions == ["kill_app", "release", "recover", "stop_hotkey", "message rescue_done"]


def test_dead_app_process_is_noticed_without_eof():
    osl, core = make()
    osl.alive = False
    core.tick(101)
    assert core.reason == "app-gone" and "kill_app" not in osl.actions


def test_pc_sleep_is_not_a_hang():
    osl, core = make(hung=10)
    core.handle(cmd(cmd="hb"), 100)
    core.tick(101)
    core.tick(5000)                      # we were frozen for ~80 minutes (sleep): the app was frozen with us
    for t in range(5001, 5010):          # normal 1 s ticks after waking up, still no heartbeat
        core.tick(t)
    assert not core.done
    core.tick(5011)
    assert core.reason == "hung"         # a real hang after waking up is still caught


def test_reserve_release_and_bad_input():
    osl, core = make()
    core.handle(cmd(cmd="reserve", monitor="\\\\.\\DISPLAY1", height=48), 101)
    core.handle(cmd(cmd="reserve", monitor="x", height=-5), 101)
    core.handle(cmd(cmd="reserve", monitor=5, height=48), 101)
    core.handle(cmd(cmd="reserve", monitor="x", height=True), 101)
    core.handle(cmd(cmd="reserve", monitor="x", height=99999), 101)
    core.handle(("cmd", "not a dict"), 101)
    core.handle(cmd(cmd="nonsense"), 101)
    core.handle(cmd(cmd="release"), 102)
    assert osl.actions == ["reserve \\\\.\\DISPLAY1 48", "release"] and not core.done


def test_any_valid_command_counts_as_a_heartbeat():
    osl, core = make(hung=10)
    core.handle(cmd(cmd="reserve", monitor="m", height=40), 109)
    core.tick(115)
    assert not core.done


def test_taskbar_created_reregisters_after_a_delay_with_force():
    osl, core = make()
    core.handle(cmd(cmd="reserve", monitor="m", height=40), 101)
    core.handle(("taskbar_created", None), 102)
    core.tick(102.1)
    assert osl.actions == ["reserve m 40"]                           # Explorer is not ready yet
    core.handle(cmd(cmd="hb"), 103)
    core.tick(104)
    assert osl.actions == ["reserve m 40", "reserve m 40 force"]


def test_changes_without_a_reservation_do_nothing():
    osl, core = make()
    core.handle(("taskbar_created", None), 101)
    core.handle(("display_changed", None), 101)
    core.tick(103)
    assert osl.actions == []


def test_display_changes_are_debounced_into_one_refresh():
    osl, core = make()
    core.handle(cmd(cmd="reserve", monitor="m", height=40), 101)
    for _ in range(5):
        core.handle(("display_changed", None), 101.0)
    core.handle(cmd(cmd="hb"), 101.4)
    core.tick(101.4)
    core.tick(102)
    core.tick(103)
    assert osl.actions == ["reserve m 40", "reserve m 40"]


def test_refresh_storm_is_cut_off():
    osl, core = make(hung=10_000)
    core.handle(cmd(cmd="reserve", monitor="m", height=40), 100)
    t = 100.0
    for _ in range(18):                  # 18 notifications within 9 s
        core.handle(("appbar_changed", None), t)
        t += 0.5
        core.tick(t)
    refreshes = [a for a in osl.actions if a.startswith("reserve")]
    assert 1 < len(refreshes) <= 1 + wd.MAX_REFRESH


def test_a_failing_step_does_not_stop_the_cleanup():
    class Bad(FakeOs):
        def release(self):
            raise RuntimeError("boom")

        def kill_app(self):
            raise RuntimeError("boom")

    osl = Bad()
    core = WatchdogCore(osl, 10, 0)
    core.handle(("hotkey", None), 1)
    assert core.done and osl.actions == ["recover", "stop_hotkey", "message rescue_done"]


def test_finish_runs_once():
    osl, core = make()
    core.handle(("eof", None), 101)
    core.handle(("hotkey", None), 102)
    core.tick(500)
    assert osl.actions.count("release") == 1


# ---- inbox / runner / reader
def test_run_loop_processes_stdin_events_then_eof():
    osl = FakeOs()
    inbox = Inbox()
    inbox.wake = osl.wake
    core = WatchdogCore(osl, 60, osl.now())
    t = threading.Thread(target=wd.run, args=(core, osl, inbox, 0.05))
    t.start()
    inbox.put(cmd(cmd="reserve", monitor="m", height=30))
    inbox.put(cmd(cmd="release"))
    inbox.put(("eof", None))
    t.join(5)
    assert not t.is_alive() and osl.actions[:2] == ["reserve m 30", "release"] and core.reason == "app-gone"


def test_reader_ignores_garbage_and_reports_eof():
    import io

    inbox = Inbox()
    data = b'{"cmd":"hb"}\nthis is not json\n\n[1,2]\n{"cmd":"bye"}\n'
    wd.start_stdin_reader(io.BytesIO(data), inbox).join(5)
    assert inbox.drain() == [("cmd", {"cmd": "hb"}), ("cmd", {"cmd": "bye"}), ("eof", None)]


# ---- the real process
def spawn(tmp_path, hung="30", extra=()):
    log = tmp_path / "actions.log"
    env = dict(os.environ, DOCKISLAND_DATA_DIR=str(tmp_path / "data"))
    p = subprocess.Popen([sys.executable, "-m", "dockisland.watchdog", "--fake-os", str(log), "--hung-seconds", hung, *extra],
                         stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    return p, log


def send(p, **kw):
    p.stdin.write((json.dumps(kw) + "\n").encode())
    p.stdin.flush()


def actions(log):
    return log.read_text(encoding="utf-8").split() if log.exists() else []


def wait_for(pred, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


def test_process_clean_bye(tmp_path):
    p, log = spawn(tmp_path)
    send(p, cmd="hb")
    send(p, cmd="reserve", monitor="m", height=48)
    send(p, cmd="bye")
    assert p.wait(20) == 0
    assert actions(log) == ["reserve", "m", "48", "release", "recover", "stop_hotkey", "close"]


def test_process_cleans_up_when_the_app_pipe_closes(tmp_path):
    p, log = spawn(tmp_path)
    send(p, cmd="reserve", monitor="m", height=48)
    assert wait_for(lambda: "reserve" in actions(log))
    p.stdin.close()                      # what the OS does when the app is killed
    assert p.wait(20) == 0
    assert "release" in actions(log) and "kill_app" not in actions(log)


def test_process_ends_a_frozen_app(tmp_path):
    p, log = spawn(tmp_path, hung="1.5")
    send(p, cmd="hb")
    try:
        assert p.wait(20) == 0           # no more heartbeats: it gives up on the app by itself
    finally:
        p.kill()
    a = actions(log)
    assert a[:4] == ["kill_app", "release", "recover", "stop_hotkey"] and "message" in a


def test_process_survives_garbage_on_stdin(tmp_path):
    p, log = spawn(tmp_path)
    p.stdin.write(b"\xff\xfe garbage\n{broken\n")
    p.stdin.flush()
    send(p, cmd="bye")
    assert p.wait(20) == 0
