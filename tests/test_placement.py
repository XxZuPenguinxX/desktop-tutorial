import sys

import pytest

from dockisland.placement import ScreenInfo, compute_position, pick_screen

LEFT = ScreenInfo("\\\\.\\DISPLAY2", -1920, 0, 1920, 1080, False)       # monitor left of primary: negative x
MAIN = ScreenInfo("\\\\.\\DISPLAY1", 0, 0, 1920, 1080, True)
RIGHT = ScreenInfo("\\\\.\\DISPLAY3", 1920, -200, 2560, 1440, False)    # taller monitor above the baseline
ALL = [RIGHT, MAIN, LEFT]                                                 # deliberately unordered


def test_pick_primary_default_and_fallbacks():
    assert pick_screen(ALL, "primary") is MAIN
    assert pick_screen(ALL, "") is MAIN
    assert pick_screen(ALL, "nope") is MAIN          # unknown -> primary
    assert pick_screen(ALL, "9") is MAIN             # index out of range -> primary
    assert pick_screen([], "primary") is None


def test_pick_by_index_left_to_right_and_by_name():
    assert pick_screen(ALL, "1") is LEFT
    assert pick_screen(ALL, "2") is MAIN
    assert pick_screen(ALL, "3") is RIGHT
    assert pick_screen(ALL, "\\\\.\\DISPLAY3") is RIGHT


def test_compute_position_centered_with_margin():
    assert compute_position(MAIN, 420, 120, 8) == (750, 8)
    assert compute_position(LEFT, 420, 120, 8) == (-1920 + 750, 8)        # negative coordinates
    assert compute_position(RIGHT, 420, 120, 12) == (1920 + (2560 - 420) // 2, -200 + 12)
    assert compute_position(MAIN, 421, 120, -5) == (749, 0)               # odd width rounds down, margin >= 0


@pytest.mark.skipif(sys.platform != "win32", reason="real Win32 calls")
def test_windows_backend_smoke():
    from dockisland.platform.windows import WindowsBackend

    b = WindowsBackend()
    mons = b.monitors()
    assert mons and any(m.primary for m in mons) and all(m.scale >= 1.0 for m in mons)
    b.battery()
    b.fullscreen_app_active()
    assert isinstance(b.shift_held(), bool)
