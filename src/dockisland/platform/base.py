"""Platform interface. All OS access goes through this; QML never sees it directly."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int


@dataclass(frozen=True)
class Monitor:
    id: str
    geometry: Rect          # full monitor, physical pixels
    work_area: Rect         # excluding taskbar/appbars, physical pixels
    scale: float            # 1.0 = 100%, 1.25 = 125%
    primary: bool


@dataclass(frozen=True)
class Battery:
    percent: int            # 0-100
    charging: bool


class PlatformBackend(ABC):
    """Everything the app needs from the OS. Phase 1A: read-only queries only."""

    name: str = "base"

    @abstractmethod
    def monitors(self) -> list[Monitor]: ...

    @abstractmethod
    def battery(self) -> Optional[Battery]:
        """None when there is no battery (desktop PC)."""

    @abstractmethod
    def fullscreen_app_active(self) -> bool:
        """True when a fullscreen app/game covers the primary monitor."""

    def shift_held(self) -> bool:
        """True when the Shift key is held (used at startup to enter safe mode)."""
        return False

    def undo(self, kind: str, data: dict) -> bool:
        """Undo one journal entry. Return True when done (or nothing to undo). 2B adds real kinds."""
        return kind.startswith("test.")

    def prepare_overlay_window(self, hwnd: int) -> str:
        """Make a native window behave like an overlay (tool window, no focus, topmost)."""
        return ""

    def start_system_events(self, callback: Callable[[str], None]) -> None:
        """Report "taskbar_created" (Explorer restarted), "resume" (woke from sleep) and "time_changed".
        Call on the GUI thread; the callback runs on it too."""

    def stop_system_events(self) -> None: ...

    def start_foreground_events(self, callback: Callable[[], None]) -> bool:
        """Call `callback` (GUI thread) whenever the foreground window changes, is minimized/restored or resized,
        so fullscreen checks do not need a fast poll. Returns False when events are not available (the caller
        then polls faster)."""
        return False

    def stop_foreground_events(self) -> None: ...

    def power_action(self, kind: str) -> bool:
        """kind: sleep | lock | restart | shutdown | signout (see power.py). True = started."""
        return False
