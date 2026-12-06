"""App-side watchdog client, against the real watchdog process (fake OS layer)."""
import os
import subprocess
import sys
import time

from dockisland.watchdog_client import WatchdogClient, build_args


def fake_args(tmp_path, hung=30.0):
    return build_args(os.getpid(), hung, "", "vi", fake_os=str(tmp_path / "actions.log"))


def wait_for(pred, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


def test_build_args():
    a = build_args(123, 20.0, "ctrl+alt+k", "en", debug=True)
    assert a[1:3] == ["-m", "dockisland.watchdog"] and "123" in a and "--debug" in a
    assert a[a.index("--hotkey") + 1] == "ctrl+alt+k" and a[a.index("--lang") + 1] == "en"
    assert "--hotkey" not in build_args(1, 20.0, "", "vi")        # empty = hotkey off: flag omitted


def test_roundtrip_with_the_real_process(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCKISLAND_DATA_DIR", str(tmp_path / "data"))
    c = WatchdogClient()
    assert c.start(fake_args(tmp_path)) and c.alive
    c.heartbeat()
    c.reserve("m", 48)
    c.release()
    assert c.stop() == 0 and not c.alive
    acts = (tmp_path / "actions.log").read_text().split("\n")
    assert acts[:2] == ["reserve m 48", "release"] and acts[-2:] == ["close", ""]


def test_reports_death_exactly_once(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCKISLAND_DATA_DIR", str(tmp_path / "data"))
    seen = []
    c = WatchdogClient(on_dead=seen.append)
    assert c.start(fake_args(tmp_path))
    assert wait_for(lambda: (tmp_path / "data" / "logs" / "watchdog.log").exists())
    c._proc.kill()
    c._proc.wait(10)
    assert wait_for(lambda: (c.heartbeat() or True) and seen)
    c.heartbeat()
    c.check()
    assert len(seen) == 1 and not c.alive
    assert c.send({"cmd": "hb"}) is False                        # no more writes to a dead process
    c.stop()                                                     # must not raise or report again
    assert len(seen) == 1


def test_stop_is_not_reported_as_death(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCKISLAND_DATA_DIR", str(tmp_path / "data"))
    seen = []
    c = WatchdogClient(on_dead=seen.append)
    assert c.start(fake_args(tmp_path))
    c.stop()
    c.check()
    c.stop()                                                     # twice is fine
    assert seen == []


def test_start_failure_is_reported_not_raised():
    c = WatchdogClient()
    assert c.start(["/definitely/not/a/program"]) is False and not c.alive
    assert c.send({"cmd": "hb"}) is False and c.stop() is None


def test_send_never_blocks_even_if_nobody_reads(tmp_path):
    c = WatchdogClient()
    assert c.start([sys.executable, "-c", "import time; time.sleep(120)"])
    t0 = time.monotonic()
    for _ in range(2000):                                        # far more than pipe + queue can hold
        c.reserve("x" * 1000, 40)
    assert time.monotonic() - t0 < 3.0                           # the GUI thread would have frozen here
    t1 = time.monotonic()
    c.stop(timeout=2.0)
    assert time.monotonic() - t1 < 8.0 and c._proc.poll() is not None
