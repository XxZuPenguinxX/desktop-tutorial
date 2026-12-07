"""The Win32 layer for real (CI and your machine). Nothing here changes the work area, the taskbar or Explorer,
except test_real_appbar_cycle, which only runs on CI (it reserves space for a moment)."""
import ctypes
import os
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")

if sys.platform == "win32":
    from ctypes import wintypes

    from dockisland.appbar import AppBarController
    from dockisland.journal import Journal
    from dockisland.platform.windows import WindowsBackend
    from dockisland.platform.windows import winapi as w
    from dockisland.platform.windows.appbar import Win32Shell
    from dockisland.platform.windows.msgwindow import MessageWindow


def pump(seconds=0.5):
    msg = wintypes.MSG()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while w.PeekMessageW(ctypes.byref(msg), None, 0, 0, w.PM_REMOVE):
            w.TranslateMessage(ctypes.byref(msg))
            w.DispatchMessageW(ctypes.byref(msg))
        time.sleep(0.01)


def test_message_window_delivers_posted_messages():
    got = []
    win = MessageWindow(lambda m, wp, lp: got.append((m, wp, lp)) or (0 if m == w.WM_APP + 1 else None))
    try:
        assert win.hwnd and w.IsWindow(win.hwnd)
        assert w.PostMessageW(win.hwnd, w.WM_APP + 1, 7, 9)
        pump()
        assert (w.WM_APP + 1, 7, 9) in got
    finally:
        win.destroy()
    assert not w.IsWindow(win.hwnd or 1) and win.hwnd == 0


def test_a_failing_handler_cannot_crash_the_window():
    def bad(m, wp, lp):
        raise RuntimeError("boom")
    win = MessageWindow(bad)
    try:
        assert w.PostMessageW(win.hwnd, w.WM_APP + 2, 0, 0)
        pump(0.3)
        assert w.IsWindow(win.hwnd)
    finally:
        win.destroy()


def test_hotkey_registration_roundtrip():
    from dockisland.hotkey import parse_hotkey

    mods, vk = parse_hotkey("ctrl+alt+shift+f24")           # nobody binds F24
    win = MessageWindow(lambda *a: None)
    try:
        assert w.RegisterHotKey(win.hwnd, 77, mods, vk), ctypes.WinError(ctypes.get_last_error())
        assert not w.RegisterHotKey(win.hwnd, 78, mods, vk)  # same combo twice is refused (error 1409)
        assert w.UnregisterHotKey(win.hwnd, 77)
    finally:
        win.destroy()


def test_system_events_are_translated():
    backend = WindowsBackend()
    seen = []
    backend.start_system_events(seen.append)
    try:
        hwnd = backend._events_window.hwnd
        w.PostMessageW(hwnd, w.RegisterWindowMessageW("TaskbarCreated"), 0, 0)   # to our window only, no broadcast
        w.PostMessageW(hwnd, w.WM_POWERBROADCAST, w.PBT_APMRESUMEAUTOMATIC, 0)
        w.PostMessageW(hwnd, w.WM_POWERBROADCAST, 0x4, 0)                         # PBT_APMSUSPEND: not an event for us
        w.PostMessageW(hwnd, w.WM_TIMECHANGE, 0, 0)
        pump()
    finally:
        backend.stop_system_events()
    assert seen == ["taskbar_created", "resume", "time_changed"]


def test_backend_undo_of_appbar_entries_is_safe_without_a_real_appbar():
    b = WindowsBackend()
    gone = {"hwnd": 0x7FFF0, "monitor": "\\\\.\\NOPE9", "edge": "top", "thickness": 40, "orig": [0, 0, 100, 100]}
    assert b.undo("appbar", gone) is True                     # monitor not connected: nothing to restore
    assert b.undo("appbar", {"hwnd": 1}) is True              # garbage: dropped, never retried forever
    assert b.undo("test.noop", {}) is True and b.undo("unknown.kind", {}) is False


def test_monitors_are_physical_pixels_with_a_scale():
    mons = WindowsBackend().monitors()
    assert mons and any(m.primary for m in mons)
    assert all(m.geometry.w > 0 and m.scale >= 1.0 for m in mons)


# ---- the real watchdog process, on a harmless child standing in for the app
def watchdog(pid, hung="30", hotkey=""):
    env = dict(os.environ, DOCKISLAND_NO_DIALOG="1")
    return subprocess.Popen([sys.executable, "-m", "dockisland.watchdog", "--app-pid", str(pid), "--hung-seconds", hung,
                             "--hotkey", hotkey], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, env=env)


@pytest.fixture
def child():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    yield p
    p.kill()


def test_watchdog_notices_the_app_dying_without_the_pipe(child):
    wd = watchdog(child.pid)
    try:
        wd.stdin.write(b'{"cmd":"hb"}\n')
        wd.stdin.flush()
        time.sleep(1.5)
        assert wd.poll() is None                                # app alive: keeps watching
        child.kill()
        assert wd.wait(30) == 0                                 # process handle noticed it (the pipe is still open)
    finally:
        wd.kill()


def test_watchdog_ends_a_frozen_app(child):
    wd = watchdog(child.pid, hung="1.5")                        # the child never sends a heartbeat
    try:
        assert wd.wait(30) == 0
        assert child.wait(10) is not None                       # TerminateProcess really ended it
    finally:
        wd.kill()


def test_watchdog_leaves_after_bye(child):
    wd = watchdog(child.pid)
    try:
        wd.stdin.write(b'{"cmd":"bye"}\n')
        wd.stdin.flush()
        assert wd.wait(30) == 0 and child.poll() is None        # a clean goodbye never kills the app
    finally:
        wd.kill()


# ---- the shell itself: only on CI, it reserves space for a moment
@pytest.mark.skipif(not os.environ.get("CI"), reason="reserves real work area; runs on CI only")
def test_real_appbar_cycle(tmp_path):
    backend = WindowsBackend()
    primary = next(m for m in backend.monitors() if m.primary)
    journal = Journal(tmp_path / "j.json")
    win = MessageWindow(lambda *a: None, w.WS_EX_TOOLWINDOW | w.WS_EX_NOACTIVATE | w.WS_EX_LAYERED | w.WS_EX_TRANSPARENT)
    ctl = AppBarController(win.hwnd, Win32Shell(win.hwnd), journal, backend.monitors)
    try:
        if not ctl.reserve(primary.id, 40):
            pytest.skip("this runner's shell refused an appbar")
        pump(0.5)
        now = next(m for m in backend.monitors() if m.id == primary.id)
        assert now.work_area.y > primary.work_area.y, (primary.work_area, now.work_area)
        assert [e["kind"] for e in journal.pending()] == ["appbar"]
        ctl.release()
        pump(0.5)
        back = next(m for m in backend.monitors() if m.id == primary.id)
        assert back.work_area == primary.work_area and journal.pending() == []
    finally:
        ctl.release()
        win.destroy()


def test_foreground_hooks_install_filter_and_remove():
    from dockisland.platform.windows.winevents import ForegroundHooks

    calls = []
    hooks = ForegroundHooks(lambda: calls.append("event"))
    try:
        assert hooks.active
        fg = hooks._foreground
        hooks._callback = lambda: 1 / 0
        hooks._on_event(0, w.EVENT_SYSTEM_MINIMIZESTART, 0, 0, 0, 0, 0)       # a failing handler must not raise
        hooks._callback = lambda: calls.append("event")
        hooks._on_event(0, w.EVENT_OBJECT_LOCATIONCHANGE, 0x1234, 0, 0, 0, 0)  # not the foreground window
        hooks._on_event(0, w.EVENT_OBJECT_LOCATIONCHANGE, fg or 0x1234, -8, 0, 0, 0)  # the caret
        assert calls == []
        hooks._on_event(0, w.EVENT_SYSTEM_MINIMIZEEND, 0, 0, 0, 0, 0)
        assert calls == ["event"]
        if fg:
            hooks._on_event(0, w.EVENT_OBJECT_LOCATIONCHANGE, fg, 0, 0, 0, 0)  # the foreground window itself
            assert calls == ["event", "event"]
    finally:
        hooks.close()
    assert not hooks.active and not hooks._location_hook
    hooks._on_event(0, w.EVENT_SYSTEM_MINIMIZEEND, 0, 0, 0, 0, 0)              # a late queued event after close
    assert calls == ["event"] or calls == ["event", "event"]                   # ... reaches nobody
    n = len(calls)
    hooks._on_event(0, w.EVENT_SYSTEM_MINIMIZEEND, 0, 0, 0, 0, 0)
    assert len(calls) == n
    hooks.close()                                                              # closing twice is harmless


def test_backend_foreground_events_start_and_stop():
    backend = WindowsBackend()
    assert backend.start_foreground_events(lambda: None) is True
    assert backend.start_foreground_events(lambda: None) is True              # second start: still one set of hooks
    backend.stop_foreground_events()
    backend.stop_foreground_events()


def test_power_actions_call_the_right_things_without_running_them(monkeypatch):
    """Everything is replaced by a recorder: this test must never sleep, lock or shut down the machine."""
    import threading

    import dockisland.platform.windows as winmod

    backend = WindowsBackend()
    launched = []
    monkeypatch.setattr(winmod.subprocess, "Popen", lambda args, **kw: launched.append((args, kw)))
    assert backend.power_action("restart") and backend.power_action("shutdown") and backend.power_action("signout")
    assert [a[1:] for a, _ in launched] == [["/r", "/t", "0"], ["/s", "/t", "0"], ["/l"]]
    assert all(a[0].lower().endswith("shutdown.exe") and os.path.isabs(a[0]) for a, _ in launched)
    assert all(kw["creationflags"] == 0x08000000 for _, kw in launched)

    locked = []
    monkeypatch.setattr(winmod.w, "LockWorkStation", lambda: locked.append(1) or 1)
    assert backend.power_action("lock") and locked == [1]

    done, seen = threading.Event(), []
    monkeypatch.setattr(winmod.w, "SetSuspendState", lambda *a: (seen.append(a), done.set()))
    assert backend.power_action("sleep")
    assert done.wait(5) and seen == [(False, False, False)]

    assert backend.power_action("format-disk") is False
    assert len(launched) == 3
