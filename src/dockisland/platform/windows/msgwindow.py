"""A hidden top-level window that receives Windows messages on our behalf (Windows only).

Top-level, not message-only: broadcasts such as TaskbarCreated are only delivered to top-level windows.
Create and destroy it on the thread that runs the message loop."""
from __future__ import annotations

import ctypes
import itertools
import logging
import os
from typing import Callable, Optional

from . import winapi as w

log = logging.getLogger(__name__)
_counter = itertools.count(1)


class MessageWindow:
    """handler(msg, wparam, lparam) -> int | None. Return None to get Windows' default handling."""

    def __init__(self, handler: Callable[[int, int, int], Optional[int]],
                 ex_style: int = w.WS_EX_TOOLWINDOW | w.WS_EX_NOACTIVATE) -> None:
        self.hwnd = 0
        self._handler = handler
        self._cb = w.WNDPROC(self._wndproc)   # keep it referenced: ctypes frees a callback with its wrapper object
        self._class = f"DockIslandMsg{os.getpid()}_{next(_counter)}"
        self._hinst = w.GetModuleHandleW(None)
        wc = w.WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(wc)
        wc.lpfnWndProc = self._cb
        wc.hInstance = self._hinst
        wc.lpszClassName = self._class
        if not w.RegisterClassExW(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())
        hwnd = w.CreateWindowExW(ex_style, self._class, "DockIsland", w.WS_POPUP, 0, 0, 0, 0, None, None,
                                 self._hinst, None)
        if not hwnd:
            err = ctypes.get_last_error()
            w.UnregisterClassW(self._class, self._hinst)
            raise ctypes.WinError(err)
        self.hwnd = int(hwnd)

    def _wndproc(self, hwnd, msg, wparam, lparam) -> int:
        # Messages sent while the window is being created arrive before __init__ finished: handler must cope.
        try:
            result = self._handler(msg, wparam, lparam)
            if result is not None:
                return result
        except Exception:  # noqa: BLE001  (an exception must never cross into Windows)
            log.exception("window message handler failed (msg=%#x)", msg)
        return w.DefWindowProcW(hwnd, msg, wparam, lparam)

    def destroy(self) -> None:
        hwnd, self.hwnd = self.hwnd, 0
        if hwnd:
            w.check("DestroyWindow", w.DestroyWindow(hwnd))
            w.UnregisterClassW(self._class, self._hinst)
