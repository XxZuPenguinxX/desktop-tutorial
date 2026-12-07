"""Windows backend (ctypes): read-only queries, island window styles, system/foreground events, power actions.
Taskbar changes (AppBar) live in appbar.py and run in the watchdog process."""
from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import threading
from ctypes import wintypes
from typing import Callable, Optional

from ..base import Battery, Monitor, PlatformBackend, Rect

if sys.platform != "win32":  # pragma: no cover
    raise ImportError("Windows backend is only available on Windows")

from . import winapi as w  # noqa: E402

log = logging.getLogger(__name__)


def _rect(r: wintypes.RECT) -> Rect:
    return Rect(r.left, r.top, r.right - r.left, r.bottom - r.top)


class WindowsBackend(PlatformBackend):
    name = "windows"
    _last_fs: Optional[bool] = None

    # ---- monitors
    def monitors(self) -> list[Monitor]:
        found: list[Monitor] = []

        def cb(hmon, _hdc, _rect_ptr, _lparam):
            info = w.MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(w.MONITORINFOEXW)
            if w.GetMonitorInfoW(hmon, ctypes.byref(info)):
                found.append(Monitor(
                    id=info.szDevice,
                    geometry=_rect(info.rcMonitor),
                    work_area=_rect(info.rcWork),
                    scale=self._scale_for(hmon),
                    primary=bool(info.dwFlags & w.MONITORINFOF_PRIMARY),
                ))
            return True

        w.check("EnumDisplayMonitors", w.EnumDisplayMonitors(None, None, w.MONITORENUMPROC(cb), 0))
        return found

    @staticmethod
    def _scale_for(hmon) -> float:
        dx, dy = wintypes.UINT(96), wintypes.UINT(96)
        hr = w.GetDpiForMonitor(hmon, w.MDT_EFFECTIVE_DPI, ctypes.byref(dx), ctypes.byref(dy))
        return dx.value / 96.0 if hr == 0 else 1.0

    # ---- battery
    def battery(self) -> Optional[Battery]:
        st = w.SYSTEM_POWER_STATUS()
        if not w.check("GetSystemPowerStatus", w.GetSystemPowerStatus(ctypes.byref(st))):
            return None
        if st.BatteryFlag == 128 or st.BatteryLifePercent == 255:  # no battery / unknown
            return None
        return Battery(int(st.BatteryLifePercent), st.ACLineStatus == 1)

    # ---- fullscreen (official shell state, same signal Windows uses to mute notifications)
    def _foreground_desc(self) -> str:
        hwnd = w.GetForegroundWindow()
        if not hwnd:
            return "no foreground window"
        cls = ctypes.create_unicode_buffer(256)
        title = ctypes.create_unicode_buffer(256)
        w.GetClassNameW(hwnd, cls, 256)
        w.GetWindowTextW(hwnd, title, 256)
        return f"class={cls.value!r} title={title.value[:60]!r}"

    def fullscreen_app_active(self) -> bool:
        state = ctypes.c_int(0)
        hr = w.SHQueryUserNotificationState(ctypes.byref(state))
        result = hr == 0 and state.value in (
            w.QUNS_BUSY, w.QUNS_RUNNING_D3D_FULL_SCREEN, w.QUNS_PRESENTATION_MODE)
        if result != self._last_fs:
            self._last_fs = result
            log.info("fullscreen -> %s (QUNS=%s, %s)", result, state.value, self._foreground_desc())
        return result

    def shift_held(self) -> bool:
        return bool(w.GetAsyncKeyState(w.VK_SHIFT) & 0x8000)

    # ---- undo journal
    def undo(self, kind: str, data: dict) -> bool:
        if kind == "appbar":
            from ...appbar import undo_appbar
            from .appbar import Win32Shell

            return undo_appbar(data, Win32Shell(), self.monitors)
        return super().undo(kind, data)

    # ---- system events (GUI thread)
    _events_window = None

    def start_system_events(self, callback: Callable[[str], None]) -> None:
        """Explorer restarted ("taskbar_created"), PC woke up ("resume"), clock was changed ("time_changed")."""
        from .msgwindow import MessageWindow

        if self._events_window is not None:
            return
        taskbar_created = w.RegisterWindowMessageW("TaskbarCreated")

        def handler(msg: int, wparam: int, lparam: int) -> Optional[int]:
            kind = None
            if msg == taskbar_created:
                kind = "taskbar_created"
            elif msg == w.WM_POWERBROADCAST and wparam in (w.PBT_APMRESUMEAUTOMATIC, w.PBT_APMRESUMESUSPEND):
                kind = "resume"
            elif msg == w.WM_TIMECHANGE:
                kind = "time_changed"
            if kind is None:
                return None
            log.info("system event: %s", kind)
            callback(kind)
            return 0

        self._events_window = MessageWindow(handler)

    def stop_system_events(self) -> None:
        win, self._events_window = self._events_window, None
        if win is not None:
            win.destroy()

    # ---- foreground events (GUI thread)
    _fg_hooks = None

    def start_foreground_events(self, callback: Callable[[], None]) -> bool:
        from .winevents import ForegroundHooks

        if self._fg_hooks is None:
            hooks = ForegroundHooks(callback)
            if hooks.active:
                self._fg_hooks = hooks
            else:
                hooks.close()
            log.info("foreground event hooks: %s", "on" if hooks.active else "unavailable (polling only)")
        return self._fg_hooks is not None

    def stop_foreground_events(self) -> None:
        hooks, self._fg_hooks = self._fg_hooks, None
        if hooks is not None:
            hooks.close()

    # ---- power
    def power_action(self, kind: str) -> bool:
        from ...power import shutdown_args

        if kind == "lock":
            return w.check("LockWorkStation", w.LockWorkStation())
        if kind == "sleep":
            # SetSuspendState returns only after the PC has woken up again, so it must not block the GUI thread
            # (the watchdog would count the missing heartbeats). Sleep, not hibernate; not forced.
            threading.Thread(target=w.SetSuspendState, args=(False, False, False), daemon=True,
                             name="dockisland-sleep").start()
            return True
        args = shutdown_args(kind)
        if args is None:
            log.error("unknown power action %r", kind)
            return False
        args[0] = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "shutdown.exe")
        try:
            subprocess.Popen(args, creationflags=0x08000000)       # CREATE_NO_WINDOW  # noqa: S603
        except OSError as e:
            log.error("power action %s failed: %s", kind, e)
            return False
        return True

    # ---- island window
    def prepare_overlay_window(self, hwnd: int) -> str:
        """Tool window (no taskbar button / Alt-Tab entry), never takes focus, topmost."""
        h = wintypes.HWND(hwnd)
        ex = w.GetWindowLongPtrW(h, w.GWL_EXSTYLE)
        new = (ex | w.WS_EX_TOOLWINDOW | w.WS_EX_NOACTIVATE) & ~w.WS_EX_APPWINDOW
        if new != ex:
            w.SetWindowLongPtrW(h, w.GWL_EXSTYLE, new)
        w.check("SetWindowPos", w.SetWindowPos(
            h, wintypes.HWND(w.HWND_TOPMOST), 0, 0, 0, 0,
            w.SWP_NOMOVE | w.SWP_NOSIZE | w.SWP_NOACTIVATE | w.SWP_FRAMECHANGED))
        now = w.GetWindowLongPtrW(h, w.GWL_EXSTYLE)
        desc = (f"hwnd={hwnd:#x} exstyle={now:#x} TOOLWINDOW={bool(now & w.WS_EX_TOOLWINDOW)} "
                f"NOACTIVATE={bool(now & w.WS_EX_NOACTIVATE)} TOPMOST={bool(now & w.WS_EX_TOPMOST)}")
        log.info("overlay window prepared: %s", desc)
        return desc
