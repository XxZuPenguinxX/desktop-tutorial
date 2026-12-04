"""Windows backend. Phase 1A: read-only queries via ctypes; no taskbar changes."""
from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes
from typing import Optional

from ..base import Battery, Monitor, PlatformBackend, Rect

if sys.platform != "win32":  # pragma: no cover
    raise ImportError("Windows backend is only available on Windows")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

log = logging.getLogger(__name__)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
shell32.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
shell32.SHQueryUserNotificationState.restype = ctypes.c_long
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int

# SHQueryUserNotificationState values that mean a full-screen app/presentation is active
QUNS_BUSY, QUNS_RUNNING_D3D_FULL_SCREEN, QUNS_PRESENTATION_MODE = 2, 3, 4

MONITORINFOF_PRIMARY = 1


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
        ("szDevice", wintypes.WCHAR * 32),
    ]


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
)

user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), MONITORENUMPROC, wintypes.LPARAM]
user32.EnumDisplayMonitors.restype = wintypes.BOOL
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)]
user32.GetMonitorInfoW.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
kernel32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(SYSTEM_POWER_STATUS)]
kernel32.GetSystemPowerStatus.restype = wintypes.BOOL

user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
VK_SHIFT = 0x10

GWL_STYLE = -16
WS_CAPTION = 0x00C00000
MONITOR_DEFAULTTONEAREST = 2


def _rect(r: wintypes.RECT) -> Rect:
    return Rect(r.left, r.top, r.right - r.left, r.bottom - r.top)


class WindowsBackend(PlatformBackend):
    name = "windows"

    def monitors(self) -> list[Monitor]:
        found: list[Monitor] = []

        def cb(hmon, _hdc, _rect_ptr, _lparam):
            info = MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(MONITORINFOEXW)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                found.append(
                    Monitor(
                        id=info.szDevice,
                        geometry=_rect(info.rcMonitor),
                        work_area=_rect(info.rcWork),
                        scale=1.0,  # TODO 2A: real per-monitor DPI (GetDpiForMonitor)
                        primary=bool(info.dwFlags & MONITORINFOF_PRIMARY),
                    )
                )
            return True

        user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
        return found

    def battery(self) -> Optional[Battery]:
        st = SYSTEM_POWER_STATUS()
        if not kernel32.GetSystemPowerStatus(ctypes.byref(st)):
            return None
        if st.BatteryFlag == 128 or st.BatteryLifePercent == 255:  # no battery / unknown
            return None
        return Battery(int(st.BatteryLifePercent), st.ACLineStatus == 1)

    _last_fs: Optional[bool] = None

    def _foreground_desc(self) -> str:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "no foreground window"
        cls = ctypes.create_unicode_buffer(256)
        title = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        user32.GetWindowTextW(hwnd, title, 256)
        return f"class={cls.value!r} title={title.value[:60]!r}"

    def fullscreen_app_active(self) -> bool:
        """Official shell state (the same signal Windows uses to suppress notifications).
        The old size-based guess flagged maximized/borderless windows and the desktop."""
        state = ctypes.c_int(0)
        hr = shell32.SHQueryUserNotificationState(ctypes.byref(state))
        result = hr == 0 and state.value in (QUNS_BUSY, QUNS_RUNNING_D3D_FULL_SCREEN, QUNS_PRESENTATION_MODE)
        if result != self._last_fs:
            self._last_fs = result
            log.info("fullscreen -> %s (QUNS=%s, %s)", result, state.value, self._foreground_desc())
        return result

    def shift_held(self) -> bool:
        return bool(user32.GetAsyncKeyState(VK_SHIFT) & 0x8000)
