import json
import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication

from dockisland.app import build_engine
from dockisland.bridge import Bridge
from dockisland.config import Config
from dockisland.placement import IslandPlacer
from dockisland.platform import FakeBackend
from dockisland.platform.base import Battery


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def make_cfg(tmp_path, read_only=False):
    c = Config(tmp_path / "config.json", read_only=read_only)
    c.load()
    return c


def pump(app, seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def test_bridge_reflects_backend(qapp, tmp_path):
    fb = FakeBackend()
    br = Bridge(fb, make_cfg(tmp_path))
    assert br.batteryPercent == 80 and not br.batteryCharging
    fb.set_battery(Battery(10, True))
    fb.set_fullscreen(True)
    br.refresh()
    assert br.batteryPercent == 10 and br.batteryCharging and br.fullscreen
    fb.set_battery(None)
    br.refresh()
    assert br.batteryPercent == -1


def test_qml_loads_and_binds(qapp, tmp_path):
    fb = FakeBackend()
    svc = build_engine(qapp, fb, make_cfg(tmp_path))
    root = svc.engine.rootObjects()[0]
    clock = root.findChild(QObject, "clockText")
    battery = root.findChild(QObject, "batteryText")
    date = root.findChild(QObject, "dateText")
    assert clock.property("text") == svc.bridge.clock
    assert battery.property("text") == "80%"
    assert "tháng" in date.property("text")
    fb.set_battery(Battery(12, True))
    svc.bridge.refresh()
    assert battery.property("text") == "+12%"
    fb.set_fullscreen(True)
    svc.bridge.refresh()
    assert root.property("visible") is False


def test_safe_mode_badge(qapp, tmp_path):
    svc = build_engine(qapp, FakeBackend(), make_cfg(tmp_path, True), safe_mode=True)
    root = svc.engine.rootObjects()[0]
    safe = root.findChild(QObject, "safeText")
    assert safe.property("visible") is True and safe.property("text") == "CHẾ ĐỘ AN TOÀN"


def test_theme_follows_config_and_reduce_motion(qapp, tmp_path):
    cfg = make_cfg(tmp_path)
    svc = build_engine(qapp, FakeBackend(), cfg)
    assert svc.theme.spatialDefault == 500
    svc.cfgsvc.set("theme.reduce_motion", True)
    assert svc.theme.spatialDefault == 0 and svc.theme.effectsDefault == 0
    svc.cfgsvc.set("theme.reduce_motion", False)
    svc.cfgsvc.set("theme.mode", "light")
    assert svc.theme.textColor == "#1D1B20"
    svc.cfgsvc.set("island.show_battery", False)
    root = svc.engine.rootObjects()[0]
    assert root.findChild(QObject, "batteryText").property("visible") is False


def test_hot_reload_external_edit_but_not_own_writes(qapp, tmp_path):
    cfg = make_cfg(tmp_path)
    svc = build_engine(qapp, FakeBackend(), cfg)
    hits = []
    svc.cfgsvc.changed.connect(lambda: hits.append(1))
    cfg.set("theme.mode", "light")      # own write: must NOT trigger reload
    pump(qapp, 0.6)
    assert hits == []
    cfg.path.write_text(json.dumps({"version": 1, "theme": {"mode": "dark", "accent": "#FF0000"}}))
    pump(qapp, 0.8)                      # external edit: debounced, reloaded once
    assert len(hits) == 1
    assert svc.theme.accent == "#FF0000" and svc.theme.textColor == "#E6E1E5"


def test_right_click_requests_menu(qapp, tmp_path):
    br = Bridge(FakeBackend(), make_cfg(tmp_path))
    hits = []
    br.menuRequested.connect(lambda: hits.append(1))
    br.showMenu()
    assert hits == [1]


def test_island_is_placed_on_chosen_screen(qapp, tmp_path):
    cfg = make_cfg(tmp_path)
    svc = build_engine(qapp, FakeBackend(), cfg)
    root = svc.engine.rootObjects()[0]
    placer = IslandPlacer(qapp, root, cfg)
    placer.apply()
    screen = qapp.primaryScreen().geometry()
    assert root.property("x") == screen.x() + (screen.width() - root.property("width")) // 2
    assert root.property("y") == screen.y() + 8
    cfg.set("island.top_margin", 40)
    placer.apply()
    assert root.property("y") == screen.y() + 40
    cfg.set("island.monitor", "does-not-exist")      # unknown monitor: stays on primary, no crash
    placer.apply()
    assert root.property("y") == screen.y() + 40


def test_fake_backend_records_overlay_window():
    fb = FakeBackend()
    assert "hwnd=7" in fb.prepare_overlay_window(7)
    assert fb.overlay_windows == [7]


def test_fullscreen_must_hold_before_hiding_but_shows_at_once(qapp, tmp_path):
    clock = [100.0]
    fb = FakeBackend()
    br = Bridge(fb, make_cfg(tmp_path), monotonic=lambda: clock[0])
    fb.set_fullscreen(True)
    br._tick_fullscreen()
    assert not br.fullscreen              # one-second blip while a window is activated/maximized
    clock[0] += 0.5
    fb.set_fullscreen(False)
    br._tick_fullscreen()
    clock[0] += 0.1
    fb.set_fullscreen(True)
    br._tick_fullscreen()
    clock[0] += 1.0                       # the blip ended in between: the clock started again 1.0 s ago
    br._tick_fullscreen()
    assert not br.fullscreen
    clock[0] += 0.4
    br._tick_fullscreen()
    assert br.fullscreen                  # held for 1.4 s
    fb.set_fullscreen(False)
    br._tick_fullscreen()
    assert not br.fullscreen              # leaving fullscreen shows the island at once