"""Pure helpers for the foreground / fullscreen event hooks (the Win32 part lives in platform/windows/winevents.py)."""
from __future__ import annotations

OBJID_WINDOW = 0      # the window itself (not its caret, cursor, scroll bars, ...)
CHILDID_SELF = 0


def wanted_location_event(id_object: int, id_child: int, hwnd: int | None, foreground_hwnd: int | None) -> bool:
    """A move/resize event matters only when it is the foreground window's own frame: F11 and video fullscreen
    resize that window in place, with no foreground change. Carets, cursors and child controls are noise."""
    return (id_object == OBJID_WINDOW and id_child == CHILDID_SELF
            and bool(hwnd) and bool(foreground_hwnd) and hwnd == foreground_hwnd)
