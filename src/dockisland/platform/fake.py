"""Fake backend for tests and development off Windows. Fully scriptable."""
from __future__ import annotations

from typing import Callable, Optional

from .base import Battery, Monitor, PlatformBackend, Rect


class FakeBackend(PlatformBackend):
    name = "fake"

    def __init__(self) -> None:
        self._monitors = [
            Monitor("fake-1", Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1040), 1.0, True)
        ]
        self._battery: Optional[Battery] = Battery(80, False)
        self._fullscreen = False
        self._shift = False
        self.overlay_windows: list[int] = []
        self._system_callback: Optional[Callable[[str], None]] = None
        self._foreground_callback: Optional[Callable[[], None]] = None
        self.power_calls: list[str] = []

    # test hooks
    def set_monitors(self, monitors: list[Monitor]) -> None:
        self._monitors = list(monitors)

    def set_battery(self, battery: Optional[Battery]) -> None:
        self._battery = battery

    def set_fullscreen(self, value: bool) -> None:
        self._fullscreen = value

    def set_shift(self, value: bool) -> None:
        self._shift = value

    def fire_foreground_event(self) -> None:
        if self._foreground_callback is not None:
            self._foreground_callback()

    def fire_system_event(self, kind: str) -> None:
        if self._system_callback is not None:
            self._system_callback(kind)

    # interface
    def monitors(self) -> list[Monitor]:
        return list(self._monitors)

    def battery(self) -> Optional[Battery]:
        return self._battery

    def fullscreen_app_active(self) -> bool:
        return self._fullscreen

    def shift_held(self) -> bool:
        return self._shift

    def prepare_overlay_window(self, hwnd: int) -> str:
        self.overlay_windows.append(hwnd)
        return f"fake hwnd={hwnd}"

    def start_system_events(self, callback: Callable[[str], None]) -> None:
        self._system_callback = callback

    def stop_system_events(self) -> None:
        self._system_callback = None

    def start_foreground_events(self, callback: Callable[[], None]) -> bool:
        self._foreground_callback = callback
        return True

    def stop_foreground_events(self) -> None:
        self._foreground_callback = None

    def power_action(self, kind: str) -> bool:
        self.power_calls.append(kind)
        return True
