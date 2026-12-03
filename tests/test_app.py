import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import QObject

from dockisland.app import build_engine
from dockisland.bridge import Bridge
from dockisland.platform import FakeBackend
from dockisland.platform.base import Battery


@pytest.fixture(scope="module")
def qapp():
    return QGuiApplication.instance() or QGuiApplication([])


def test_bridge_reflects_backend(qapp):
    fb = FakeBackend()
    br = Bridge(fb)
    assert br.batteryPercent == 80 and not br.batteryCharging
    fb.set_battery(Battery(10, True))
    fb.set_fullscreen(True)
    br.refresh()
    assert br.batteryPercent == 10 and br.batteryCharging and br.fullscreen
    fb.set_battery(None)
    br.refresh()
    assert br.batteryPercent == -1


def test_qml_loads_and_binds(qapp):
    fb = FakeBackend()
    engine, bridge = build_engine(qapp, fb)
    root = engine.rootObjects()[0]
    clock = root.findChild(QObject, "clockText")
    battery = root.findChild(QObject, "batteryText")
    assert clock is not None and clock.property("text") == bridge.clock
    assert battery.property("text") == "80%"
    fb.set_battery(Battery(12, True))
    bridge.refresh()
    assert battery.property("text") == "+12%"
    fb.set_fullscreen(True)
    bridge.refresh()
    assert root.property("visible") is False
