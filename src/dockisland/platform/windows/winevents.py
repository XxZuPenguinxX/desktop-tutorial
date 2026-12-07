"""WinEvent hooks (Windows only): "the foreground window changed / was minimized / was resized" without polling.

Out-of-context hooks are delivered on the thread that installed them, through its message loop, so the callback
runs on the Qt GUI thread. Events from our own process are skipped (the island's own windows).

Besides the foreground and minimize events there is one more hook, aimed at the foreground window's thread only,
for location changes: F11 in a browser or a video's fullscreen button resizes the window in place. It is moved to
the new thread on every foreground change."""
from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from typing import Callable

from ...foreground import wanted_location_event
from . import winapi as w

log = logging.getLogger(__name__)

# Windows may still deliver an event that was already queued when a hook is removed. A freed ctypes callback
# would then be a crash, so every callback object lives until the process ends (there are only ever a few).
_KEEP_ALIVE: list = []

_FLAGS = w.WINEVENT_OUTOFCONTEXT | w.WINEVENT_SKIPOWNPROCESS
# (first event, last event) of the hooks that stay installed
_RANGES = ((w.EVENT_SYSTEM_FOREGROUND, w.EVENT_SYSTEM_FOREGROUND),
           (w.EVENT_SYSTEM_MINIMIZESTART, w.EVENT_SYSTEM_MINIMIZEEND))


def _nothing() -> None:
    pass


class ForegroundHooks:
    def __init__(self, callback: Callable[[], None]) -> None:
        self._callback = callback
        self._proc = w.WINEVENTPROC(self._on_event)    # ctypes frees a callback together with its wrapper
        _KEEP_ALIVE.append((self._proc, self))
        self._handles: list[int] = []
        self._location_hook = 0
        self._foreground = 0
        for lo, hi in _RANGES:
            h = w.SetWinEventHook(lo, hi, None, self._proc, 0, 0, _FLAGS)
            if h:
                self._handles.append(int(h))
            else:
                w.check(f"SetWinEventHook({lo:#x})", False)
        self._retarget(w.GetForegroundWindow())

    @property
    def active(self) -> bool:
        return bool(self._handles)

    def _retarget(self, hwnd) -> None:
        """Watch the position/size of this window's thread only."""
        self._foreground = int(hwnd or 0)
        old, self._location_hook = self._location_hook, 0
        if old:
            w.check("UnhookWinEvent(location)", w.UnhookWinEvent(old))
        if not self._foreground:
            return
        pid = wintypes.DWORD(0)
        tid = w.GetWindowThreadProcessId(self._foreground, ctypes.byref(pid))
        if not tid:
            return
        h = w.SetWinEventHook(w.EVENT_OBJECT_LOCATIONCHANGE, w.EVENT_OBJECT_LOCATIONCHANGE, None, self._proc,
                              0, tid, _FLAGS)
        self._location_hook = int(h) if h else 0       # no hook is fine: the slow safety poll still catches it

    def _on_event(self, hook, event, hwnd, id_object, id_child, thread, time_ms) -> None:
        try:
            if event == w.EVENT_OBJECT_LOCATIONCHANGE:
                if not wanted_location_event(id_object, id_child, hwnd, self._foreground):
                    return
            elif event == w.EVENT_SYSTEM_FOREGROUND:
                self._retarget(hwnd)
            self._callback()
        except Exception:  # noqa: BLE001  (an exception must never cross back into Windows)
            log.exception("foreground event handler failed")

    def close(self) -> None:
        self._callback = _nothing                      # a late, already queued event must not reach the app
        handles, self._handles = self._handles, []
        if self._location_hook:
            handles.append(self._location_hook)
            self._location_hook = 0
        for h in handles:
            w.check("UnhookWinEvent", w.UnhookWinEvent(h))
