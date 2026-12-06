"""The Windows AppBar shell (thin ctypes layer). The logic is in dockisland/appbar.py."""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from ..base import Rect
from . import winapi as w

CALLBACK_MESSAGE = w.WM_APP + 10
_EDGE_CODE = {"left": w.ABE_LEFT, "top": w.ABE_TOP, "right": w.ABE_RIGHT, "bottom": w.ABE_BOTTOM}


def _abd(hwnd: int, edge: str = "top", rect: Rect | None = None) -> w.APPBARDATA:
    abd = w.APPBARDATA()
    abd.cbSize = ctypes.sizeof(w.APPBARDATA)
    abd.hWnd = hwnd
    abd.uCallbackMessage = CALLBACK_MESSAGE
    abd.uEdge = _EDGE_CODE[edge]
    if rect is not None:
        abd.rc.left, abd.rc.top, abd.rc.right, abd.rc.bottom = rect.x, rect.y, rect.x + rect.w, rect.y + rect.h
    return abd


def _rect(rc: wintypes.RECT) -> Rect:
    return Rect(rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)


class Win32Shell:
    """`hwnd` is the window that owns the appbar (0 is fine when only undoing)."""

    def __init__(self, hwnd: int = 0) -> None:
        self.hwnd = hwnd

    # ---- by window handle (also for windows of dead processes)
    def window_exists(self, hwnd: int) -> bool:
        return bool(w.IsWindow(hwnd))

    def remove(self, hwnd: int, edge: str) -> None:
        abd = _abd(hwnd, edge)
        w.SHAppBarMessage(w.ABM_REMOVE, ctypes.byref(abd))

    def set_workarea(self, rect: Rect) -> bool:
        rc = wintypes.RECT(rect.x, rect.y, rect.x + rect.w, rect.y + rect.h)
        return w.check("SystemParametersInfo(SPI_SETWORKAREA)",
                       w.SystemParametersInfoW(w.SPI_SETWORKAREA, 0, ctypes.byref(rc), w.SPIF_SENDCHANGE))

    # ---- our own window
    def prepare(self) -> None:
        # Visible but fully transparent and click-through: the shell treats it like any other appbar window.
        w.check("SetLayeredWindowAttributes", w.SetLayeredWindowAttributes(self.hwnd, 0, 0, w.LWA_ALPHA))

    def show(self) -> None:
        w.ShowWindow(self.hwnd, w.SW_SHOWNOACTIVATE)

    def hide(self) -> None:
        w.ShowWindow(self.hwnd, w.SW_HIDE)

    def register(self) -> bool:
        abd = _abd(self.hwnd)
        return bool(w.SHAppBarMessage(w.ABM_NEW, ctypes.byref(abd)))

    def query_pos(self, edge: str, rect: Rect) -> Rect:
        abd = _abd(self.hwnd, edge, rect)
        w.SHAppBarMessage(w.ABM_QUERYPOS, ctypes.byref(abd))
        return _rect(abd.rc)

    def set_pos(self, edge: str, rect: Rect) -> None:
        abd = _abd(self.hwnd, edge, rect)
        w.SHAppBarMessage(w.ABM_SETPOS, ctypes.byref(abd))

    def move_window(self, rect: Rect) -> None:
        w.check("MoveWindow", w.MoveWindow(self.hwnd, rect.x, rect.y, rect.w, rect.h, True))
