"""Phase 2C: fullscreen detection driven by window events, power actions, Ctrl+C wake-up."""
import signal
import threading
import time

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox

from dockisland import bridge as bridge_mod
from dockisland import i18n
from dockisland.app import build_engine
from dockisland.bridge import FULLSCREEN_FALLBACK_POLL_MS, FULLSCREEN_POLL_MS, Bridge
from dockisland.config import Config
from dockisland.foreground import wanted_location_event
from dockisland.platform.base import PlatformBackend
from dockisland.platform.fake import FakeBackend
from dockisland.power import NEEDS_CONFIRM, POWER_KINDS, run_power, shutdown_args
from dockisland.sigwake import SignalWake
from dockisland.tray import build_menu, confirm_power


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def make_cfg(tmp_path):
    c = Config(tmp_path / "config.json")
    c.load()
    return c


def wait_until(app, cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return cond()


def pump(app, seconds):
    wait_until(app, lambda: False, seconds)


@pytest.fixture
def fast(monkeypatch):
    """Shrink the fullscreen delays so the real timers can be tested in well under a second."""
    monkeypatch.setattr(bridge_mod, "FULLSCREEN_EVENT_DELAY_MS", 20)
    monkeypatch.setattr(bridge_mod, "FULLSCREEN_CONFIRM_MS", 150)


class CountingBackend(FakeBackend):
    def __init__(self):
        super().__init__()
        self.fs_calls = 0

    def fullscreen_app_active(self):
        self.fs_calls += 1
        return super().fullscreen_app_active()


class NoEventsBackend(FakeBackend):
    def start_foreground_events(self, callback):
        return False


# ---------------------------------------------------------------- fullscreen, event driven
def test_safety_poll_is_slow_and_fallback_is_not():
    assert FULLSCREEN_POLL_MS >= 5_000
    assert FULLSCREEN_FALLBACK_POLL_MS == 1_000


def test_foreground_event_hides_and_shows_without_polling(qapp, tmp_path, fast):
    fb = FakeBackend()
    br = Bridge(fb, make_cfg(tmp_path))
    br.start()
    try:
        assert br._fs_timer.interval() == FULLSCREEN_POLL_MS
        fb.set_fullscreen(True)
        fb.fire_foreground_event()
        assert not br.fullscreen                                     # nothing happens synchronously
        assert wait_until(qapp, lambda: br.fullscreen, 1.0)          # the 5 s poll cannot be what did this
        fb.set_fullscreen(False)
        fb.fire_foreground_event()
        assert wait_until(qapp, lambda: not br.fullscreen, 1.0)
    finally:
        br.stop()


def test_blip_shorter_than_the_confirm_time_never_hides(qapp, tmp_path, fast):
    fb = FakeBackend()
    br = Bridge(fb, make_cfg(tmp_path))
    changes = []
    br.fullscreenChanged.connect(lambda: changes.append(br.fullscreen))
    br.start()
    try:
        fb.set_fullscreen(True)
        fb.fire_foreground_event()
        pump(qapp, 0.07)                       # the first look has happened and saw "fullscreen"
        fb.set_fullscreen(False)               # a window was only being activated
        pump(qapp, 0.4)
        assert changes == [] and not br.fullscreen
    finally:
        br.stop()


def test_a_burst_of_events_is_one_check(qapp, tmp_path, fast):
    fb = CountingBackend()
    br = Bridge(fb, make_cfg(tmp_path))
    br.start()
    try:
        before = fb.fs_calls
        for _ in range(200):
            fb.fire_foreground_event()
        pump(qapp, 0.1)
        assert fb.fs_calls - before <= 2
    finally:
        br.stop()


def test_second_look_catches_a_shell_that_lags_behind(qapp, tmp_path, fast):
    fb = FakeBackend()
    br = Bridge(fb, make_cfg(tmp_path))
    br.start()
    try:
        fb.set_fullscreen(True)
        br.refresh()
        assert br.fullscreen
        fb.fire_foreground_event()             # alt-tab away, but the shell still says "fullscreen" at first
        pump(qapp, 0.07)
        assert br.fullscreen
        fb.set_fullscreen(False)               # the shell catches up silently: no further event arrives
        assert wait_until(qapp, lambda: not br.fullscreen, 1.0)
    finally:
        br.stop()


def test_confirm_timer_is_rearmed_if_it_ran_out_early(qapp, tmp_path):
    clock = [50.0]
    fb = FakeBackend()
    br = Bridge(fb, make_cfg(tmp_path), monotonic=lambda: clock[0])
    br.start()
    try:
        fb.set_fullscreen(True)
        br._tick_fullscreen()
        br._fs_confirm_timer.stop()            # as if it had fired a little early and returned
        clock[0] += 0.5
        br._tick_fullscreen()
        assert br._fs_confirm_timer.isActive() and not br.fullscreen
    finally:
        br.stop()


def test_without_window_events_the_bridge_polls_every_second(qapp, tmp_path):
    br = Bridge(NoEventsBackend(), make_cfg(tmp_path))
    br.start()
    try:
        assert br._fs_timer.isActive() and br._fs_timer.interval() == FULLSCREEN_FALLBACK_POLL_MS
    finally:
        br.stop()


def test_a_backend_that_cannot_hook_events_does_not_stop_the_island(qapp, tmp_path):
    class Broken(FakeBackend):
        def start_foreground_events(self, callback):
            raise RuntimeError("no hooks today")

        def stop_foreground_events(self):
            raise RuntimeError("cannot unhook")

    br = Bridge(Broken(), make_cfg(tmp_path))
    br.start()                                 # must not raise
    assert br._fs_timer.isActive() and br._fs_timer.interval() == FULLSCREEN_FALLBACK_POLL_MS
    br.stop()                                  # must not raise, and still stops everything
    assert not br._fs_timer.isActive()


def test_an_immediate_refresh_gets_a_second_look(qapp, tmp_path, fast):
    fb = FakeBackend()
    br = Bridge(fb, make_cfg(tmp_path))
    br.start()
    try:
        fb.set_fullscreen(True)
        br.refresh()                           # e.g. a settings change that happened during a shell blip
        assert br.fullscreen
        fb.set_fullscreen(False)               # the blip was not real; no window event will announce that
        assert wait_until(qapp, lambda: not br.fullscreen, 1.0)
    finally:
        br.stop()


def test_stop_releases_the_hooks_and_every_timer(qapp, tmp_path):
    fb = FakeBackend()
    br = Bridge(fb, make_cfg(tmp_path))
    br.start()
    assert fb._foreground_callback is not None
    br.stop()
    assert fb._foreground_callback is None
    for t in (br._clock_timer, br._battery_timer, br._fs_timer, br._fs_event_timer, br._fs_confirm_timer):
        assert not t.isActive()
    br.foreground_changed()                    # late event after stop: ignored
    assert not br._fs_event_timer.isActive()


def test_island_window_follows_foreground_events(qapp, tmp_path, fast):
    fb = FakeBackend()
    svc = build_engine(qapp, fb, make_cfg(tmp_path))
    svc.bridge.start()
    try:
        root = svc.engine.rootObjects()[0]
        assert root.property("visible") is True
        fb.set_fullscreen(True)
        fb.fire_foreground_event()
        assert wait_until(qapp, lambda: root.property("visible") is False, 1.0)
        fb.set_fullscreen(False)
        fb.fire_foreground_event()
        assert wait_until(qapp, lambda: root.property("visible") is True, 1.0)
    finally:
        svc.bridge.stop()
        svc.close()


def test_location_events_only_for_the_foreground_window_frame():
    assert wanted_location_event(0, 0, 0x10, 0x10)
    assert not wanted_location_event(-8, 0, 0x10, 0x10)       # the caret
    assert not wanted_location_event(0, 1, 0x10, 0x10)        # a child element
    assert not wanted_location_event(0, 0, 0x11, 0x10)        # another window
    assert not wanted_location_event(0, 0, None, 0x10)
    assert not wanted_location_event(0, 0, 0x10, 0)           # no foreground window


def test_base_backend_has_no_events_and_does_nothing_dangerous():
    class Bare(PlatformBackend):
        name = "bare"

        def monitors(self):
            return []

        def battery(self):
            return None

        def fullscreen_app_active(self):
            return False

        def shift_held(self):
            return False

        def prepare_overlay_window(self, hwnd):
            return ""

    b = Bare()
    assert b.start_foreground_events(lambda: None) is False
    assert b.power_action("shutdown") is False


# ---------------------------------------------------------------- power
def test_shutdown_args():
    assert shutdown_args("restart") == ["shutdown", "/r", "/t", "0"]
    assert shutdown_args("shutdown") == ["shutdown", "/s", "/t", "0"]
    assert shutdown_args("signout") == ["shutdown", "/l"]
    assert shutdown_args("sleep") is None and shutdown_args("lock") is None and shutdown_args("x") is None
    for kind in NEEDS_CONFIRM:                 # never forced: a program with unsaved work may still object
        assert "/f" not in (shutdown_args(kind) or [])
    args = shutdown_args("restart")
    args.append("junk")
    assert "junk" not in shutdown_args("restart")           # callers get a copy


def test_run_power_asks_before_ending_the_session():
    fb = FakeBackend()
    asked = []

    def no(kind):
        asked.append(kind)
        return False

    def yes(kind):
        asked.append(kind)
        return True

    assert run_power("restart", fb, no) is False and fb.power_calls == []
    assert run_power("shutdown", fb, yes) is True
    assert run_power("sleep", fb, no) is True                # sleep and lock lose nothing: no question
    assert run_power("lock", fb, no) is True
    assert asked == ["restart", "shutdown"]
    assert fb.power_calls == ["shutdown", "sleep", "lock"]
    assert run_power("format-disk", fb, yes) is False        # unknown kinds never reach the backend
    assert "format-disk" not in fb.power_calls


def test_run_power_reports_a_backend_that_failed():
    class Failing(FakeBackend):
        def power_action(self, kind):
            return False

    assert run_power("lock", Failing(), lambda k: True) is False


def test_power_menu_and_texts(qapp):
    got = []
    menu = build_menu("vi", lambda: 0, lambda: 0, lambda: 0, lambda: 0, on_power=got.append)
    top = [a.objectName() for a in menu.actions()]
    assert top[-1] == "tray_quit" and "tray_power" in [a.menu().objectName() for a in menu.actions() if a.menu()]
    sub = menu.findChild(QMenu, "tray_power")
    assert [a.objectName() for a in sub.actions()] == [f"power_{k}" for k in POWER_KINDS]
    for act in sub.actions():
        act.trigger()
    assert got == list(POWER_KINDS)
    plain = build_menu("vi", lambda: 0, lambda: 0, lambda: 0, lambda: 0)
    assert plain.findChild(QMenu, "tray_power") is None
    for lang in ("vi", "en"):                                # every text exists in both languages
        keys = ["tray_power", "btn_yes", "btn_no"] + [f"power_{k}" for k in POWER_KINDS]
        keys += [f"power_{k}_ask" for k in NEEDS_CONFIRM]
        for key in keys:
            assert i18n.tr(lang, key) != key, (lang, key)
            assert i18n.STRINGS[lang].get(key), (lang, key)


@pytest.mark.parametrize("answer", [True, False])
def test_confirm_dialog_defaults_to_no(qapp, answer):
    seen = {}

    def click():
        box = QApplication.activeModalWidget()
        if box is None:
            QTimer.singleShot(20, click)
            return
        seen["text"] = box.text()
        seen["default_is_no"] = box.defaultButton() is box.button(QMessageBox.StandardButton.No)
        box.button(QMessageBox.StandardButton.Yes if answer else QMessageBox.StandardButton.No).click()

    def failsafe():
        box = QApplication.activeModalWidget()
        if box is not None:
            box.reject()

    QTimer.singleShot(20, click)
    QTimer.singleShot(5000, failsafe)
    assert confirm_power("en", "shutdown") is answer
    assert seen["text"] == i18n.tr("en", "power_shutdown_ask")
    assert seen["default_is_no"]


# ---------------------------------------------------------------- Ctrl+C without a polling timer
def test_signal_wakes_a_sleeping_event_loop(qapp):
    got = []
    loop = QEventLoop()
    old = signal.signal(signal.SIGINT, lambda *_: (got.append(1), loop.quit()))
    wake = SignalWake()
    try:
        assert wake.start() and wake.active
        QTimer.singleShot(5000, loop.quit)                   # failsafe: without the wake-up this is what ends it
        threading.Timer(0.2, lambda: signal.raise_signal(signal.SIGINT)).start()
        t0 = time.monotonic()
        loop.exec()
        assert got == [1], "the Python-level handler did not run while the event loop was idle"
        assert time.monotonic() - t0 < 3
    finally:
        wake.stop()
        signal.signal(signal.SIGINT, old)


def test_signal_wake_start_stop_are_idempotent_and_restore_state(qapp):
    wake = SignalWake()
    assert wake.start() and wake.start()
    wake.stop()
    wake.stop()
    assert not wake.active
    assert signal.set_wakeup_fd(-1) == -1                    # nothing of ours is left installed


def test_signal_wake_reports_failure_off_the_main_thread(qapp):
    result = []
    t = threading.Thread(target=lambda: result.append(SignalWake().start()))
    t.start()
    t.join()
    assert result == [False]
