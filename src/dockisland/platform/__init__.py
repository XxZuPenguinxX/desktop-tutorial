from __future__ import annotations

import sys

from .base import Battery, Monitor, PlatformBackend, Rect
from .fake import FakeBackend

__all__ = ["Battery", "Monitor", "PlatformBackend", "Rect", "FakeBackend", "get_backend"]


def get_backend(fake: bool = False) -> PlatformBackend:
    if fake or sys.platform != "win32":
        return FakeBackend()
    from .windows import WindowsBackend

    return WindowsBackend()
