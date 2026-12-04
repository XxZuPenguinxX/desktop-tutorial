"""All Win32 declarations in one place. Every function has argtypes and restype (a missing
declaration makes ctypes truncate 64-bit handles), and failures are logged with GetLastError."""
from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

if sys.platform != "win32":  # pragma: no cover
    raise ImportError("winapi is only available on Windows")

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
shcore = ctypes.WinDLL("shcore", use_last_error=True)

LONG_PTR = ctypes.c_ssize_t

# ---- structures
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

# ---- constants
MONITORINFOF_PRIMARY = 1
MONITOR_DEFAULTTONEAREST = 2
MDT_EFFECTIVE_DPI = 0
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CAPTION = 0x00C00000
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_NOACTIVATE = 0x08000000
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 0x1, 0x2, 0x4, 0x10
SWP_FRAMECHANGED = 0x20
HWND_TOPMOST = -1
QUNS_BUSY, QUNS_RUNNING_D3D_FULL_SCREEN, QUNS_PRESENTATION_MODE = 2, 3, 4
VK_SHIFT = 0x10


def _decl(fn, argtypes, restype):
    fn.argtypes = argtypes
    fn.restype = restype
    return fn


# ---- user32
EnumDisplayMonitors = _decl(user32.EnumDisplayMonitors,
                            [wintypes.HDC, ctypes.POINTER(wintypes.RECT), MONITORENUMPROC, wintypes.LPARAM],
                            wintypes.BOOL)
GetMonitorInfoW = _decl(user32.GetMonitorInfoW, [wintypes.HMONITOR, ctypes.POINTER(MONITORINFOEXW)], wintypes.BOOL)
GetForegroundWindow = _decl(user32.GetForegroundWindow, [], wintypes.HWND)
GetWindowRect = _decl(user32.GetWindowRect, [wintypes.HWND, ctypes.POINTER(wintypes.RECT)], wintypes.BOOL)
GetWindowLongPtrW = _decl(user32.GetWindowLongPtrW, [wintypes.HWND, ctypes.c_int], LONG_PTR)
SetWindowLongPtrW = _decl(user32.SetWindowLongPtrW, [wintypes.HWND, ctypes.c_int, LONG_PTR], LONG_PTR)
SetWindowPos = _decl(user32.SetWindowPos,
                     [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                      wintypes.UINT], wintypes.BOOL)
MonitorFromWindow = _decl(user32.MonitorFromWindow, [wintypes.HWND, wintypes.DWORD], wintypes.HMONITOR)
GetAsyncKeyState = _decl(user32.GetAsyncKeyState, [ctypes.c_int], ctypes.c_short)
GetClassNameW = _decl(user32.GetClassNameW, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int)
GetWindowTextW = _decl(user32.GetWindowTextW, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int)

# ---- kernel32 / shell32 / shcore
GetSystemPowerStatus = _decl(kernel32.GetSystemPowerStatus, [ctypes.POINTER(SYSTEM_POWER_STATUS)], wintypes.BOOL)
SHQueryUserNotificationState = _decl(shell32.SHQueryUserNotificationState, [ctypes.POINTER(ctypes.c_int)],
                                     ctypes.c_long)
GetDpiForMonitor = _decl(shcore.GetDpiForMonitor,
                         [wintypes.HMONITOR, ctypes.c_int, ctypes.POINTER(wintypes.UINT),
                          ctypes.POINTER(wintypes.UINT)], ctypes.c_long)


def check(name: str, ok: bool) -> bool:
    """Log GetLastError when a call that signals failure by returning 0 fails."""
    if not ok:
        log.warning("%s failed: %s", name, ctypes.WinError(ctypes.get_last_error()))
    return bool(ok)
