from dockisland.platform import FakeBackend, get_backend
from dockisland.platform.base import Battery, Monitor, Rect


def test_fake_defaults():
    b = FakeBackend()
    mons = b.monitors()
    assert len(mons) == 1 and mons[0].primary
    assert b.battery() == Battery(80, False)
    assert b.fullscreen_app_active() is False


def test_fake_scriptable():
    b = FakeBackend()
    b.set_battery(None)
    b.set_fullscreen(True)
    b.set_monitors([Monitor("a", Rect(0, 0, 10, 10), Rect(0, 0, 10, 10), 1.5, True)])
    assert b.battery() is None
    assert b.fullscreen_app_active() is True
    assert b.monitors()[0].scale == 1.5


def test_get_backend_fake_flag():
    assert get_backend(fake=True).name == "fake"
