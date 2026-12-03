"""Windows backend. Phase 1A: read-only queries via ctypes; no taskbar changes."""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Optional

from ..base import Battery, Monitor, PlatformBackend, Rect

if sys.platform != "win32":  # pragma: no cover
    raise ImportError("Windows backend is only available on Windows")

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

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

    def fullscreen_app_active(self) -> bool:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        r = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
            return False
        hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return False
        mon = info.rcMonitor
        covers = (r.left <= mon.left and r.top <= mon.top and r.right >= mon.right and r.bottom >= mon.bottom)
        has_caption = bool(user32.GetWindowLongW(hwnd, GWL_STYLE) & WS_CAPTION)
        # Desktop/shell windows also cover the screen; refined in 2C (class-name exclusions)
        return covers and not has_caption

    def shift_held(self) -> bool:
        return bool(user32.GetAsyncKeyState(VK_SHIFT) & 0x8000)
