"""AppBar maths. Pure (no Win32, no Qt), so it is tested on any OS. All values are physical pixels."""
from __future__ import annotations

from .platform.base import Rect

EDGES = ("left", "top", "right", "bottom")


def thickness_px(logical: int, scale: float) -> int:
    """Logical pixels (what the user sets) to physical pixels on a monitor with this scale."""
    return max(1, round(logical * max(0.25, scale)))


def appbar_rect(monitor: Rect, edge: str, thickness: int) -> Rect:
    """The strip an appbar asks for along one edge of the monitor (never more than half of it)."""
    if edge not in EDGES:
        raise ValueError(f"unknown edge {edge!r}")
    t = max(1, min(thickness, (monitor.h if edge in ("top", "bottom") else monitor.w) // 2))
    if edge == "top":
        return Rect(monitor.x, monitor.y, monitor.w, t)
    if edge == "bottom":
        return Rect(monitor.x, monitor.y + monitor.h - t, monitor.w, t)
    if edge == "left":
        return Rect(monitor.x, monitor.y, t, monitor.h)
    return Rect(monitor.x + monitor.w - t, monitor.y, t, monitor.h)


def workarea_to_restore(orig: Rect, edge: str, thickness: int, current: Rect) -> Rect | None:
    """After our appbar is gone: the work area to put back, or None when nothing is wrong.

    Only a work area that still looks like OUR reservation (shrunk from `orig` along `edge` by at most
    `thickness`) is touched. Anything else (the user moved the taskbar, another appbar came) is not ours to fix."""
    if edge == "top":
        shrunk = orig.y < current.y <= orig.y + thickness
    elif edge == "bottom":
        shrunk = orig.y + orig.h - thickness <= current.y + current.h < orig.y + orig.h
    elif edge == "left":
        shrunk = orig.x < current.x <= orig.x + thickness
    elif edge == "right":
        shrunk = orig.x + orig.w - thickness <= current.x + current.w < orig.x + orig.w
    else:
        return None
    return orig if shrunk else None
