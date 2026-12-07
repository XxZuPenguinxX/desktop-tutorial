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
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
WINEVENTPROC = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
                                  wintypes.LONG, wintypes.DWORD, wintypes.DWORD)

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


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HANDLE),
        ("hIcon", wintypes.HANDLE),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HANDLE),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HANDLE),
    ]


class APPBARDATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uCallbackMessage", wintypes.UINT),
        ("uEdge", wintypes.UINT),
        ("rc", wintypes.RECT),
        ("lParam", wintypes.LPARAM),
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
# windows and messages
WM_TIMECHANGE, WM_DISPLAYCHANGE, WM_POWERBROADCAST, WM_HOTKEY, WM_APP = 0x1E, 0x7E, 0x218, 0x312, 0x8000
PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC = 0x7, 0x12
WS_POPUP = 0x80000000
WS_EX_TRANSPARENT, WS_EX_LAYERED = 0x20, 0x80000
LWA_ALPHA = 0x2
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
PM_REMOVE = 0x1
QS_ALLINPUT = 0x4FF
# WinEvent hooks
EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_MINIMIZESTART, EVENT_SYSTEM_MINIMIZEEND = 0x3, 0x16, 0x17
EVENT_OBJECT_LOCATIONCHANGE = 0x800B
WINEVENT_OUTOFCONTEXT, WINEVENT_SKIPOWNPROCESS = 0x0, 0x2
# appbars
ABM_NEW, ABM_REMOVE, ABM_QUERYPOS, ABM_SETPOS = 0, 1, 2, 3
ABN_POSCHANGED = 1
ABE_LEFT, ABE_TOP, ABE_RIGHT, ABE_BOTTOM = 0, 1, 2, 3
SPI_SETWORKAREA, SPIF_SENDCHANGE = 0x2F, 0x2
# processes, waiting, message boxes
PROCESS_TERMINATE, PROCESS_QUERY_LIMITED_INFORMATION, SYNCHRONIZE = 0x1, 0x1000, 0x100000
WAIT_OBJECT_0, WAIT_TIMEOUT, WAIT_FAILED = 0x0, 0x102, 0xFFFFFFFF
MB_OK, MB_ICONINFORMATION, MB_SETFOREGROUND, MB_TOPMOST = 0x0, 0x40, 0x10000, 0x40000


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
GetWindowThreadProcessId = _decl(user32.GetWindowThreadProcessId,
                                 [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD)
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

RegisterClassExW = _decl(user32.RegisterClassExW, [ctypes.POINTER(WNDCLASSEXW)], wintypes.ATOM)
UnregisterClassW = _decl(user32.UnregisterClassW, [wintypes.LPCWSTR, wintypes.HANDLE], wintypes.BOOL)
CreateWindowExW = _decl(user32.CreateWindowExW,
                        [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                         ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HANDLE,
                         wintypes.HANDLE, ctypes.c_void_p], wintypes.HWND)
DestroyWindow = _decl(user32.DestroyWindow, [wintypes.HWND], wintypes.BOOL)
DefWindowProcW = _decl(user32.DefWindowProcW, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM],
                       LRESULT)
IsWindow = _decl(user32.IsWindow, [wintypes.HWND], wintypes.BOOL)
ShowWindow = _decl(user32.ShowWindow, [wintypes.HWND, ctypes.c_int], wintypes.BOOL)
MoveWindow = _decl(user32.MoveWindow, [wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       wintypes.BOOL], wintypes.BOOL)
SetLayeredWindowAttributes = _decl(user32.SetLayeredWindowAttributes,
                                   [wintypes.HWND, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD], wintypes.BOOL)
RegisterWindowMessageW = _decl(user32.RegisterWindowMessageW, [wintypes.LPCWSTR], wintypes.UINT)
RegisterHotKey = _decl(user32.RegisterHotKey, [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT],
                       wintypes.BOOL)
UnregisterHotKey = _decl(user32.UnregisterHotKey, [wintypes.HWND, ctypes.c_int], wintypes.BOOL)
PeekMessageW = _decl(user32.PeekMessageW, [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
                                           wintypes.UINT, wintypes.UINT], wintypes.BOOL)
TranslateMessage = _decl(user32.TranslateMessage, [ctypes.POINTER(wintypes.MSG)], wintypes.BOOL)
DispatchMessageW = _decl(user32.DispatchMessageW, [ctypes.POINTER(wintypes.MSG)], LRESULT)
PostMessageW = _decl(user32.PostMessageW, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM],
                     wintypes.BOOL)
MsgWaitForMultipleObjects = _decl(user32.MsgWaitForMultipleObjects,
                                  [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL,
                                   wintypes.DWORD, wintypes.DWORD], wintypes.DWORD)
SystemParametersInfoW = _decl(user32.SystemParametersInfoW,
                              [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT], wintypes.BOOL)
SetWinEventHook = _decl(user32.SetWinEventHook,
                        [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, WINEVENTPROC, wintypes.DWORD,
                         wintypes.DWORD, wintypes.DWORD], wintypes.HANDLE)
UnhookWinEvent = _decl(user32.UnhookWinEvent, [wintypes.HANDLE], wintypes.BOOL)
LockWorkStation = _decl(user32.LockWorkStation, [], wintypes.BOOL)
MessageBoxW = _decl(user32.MessageBoxW, [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT],
                    ctypes.c_int)

# ---- kernel32 / shell32 / shcore
GetSystemPowerStatus = _decl(kernel32.GetSystemPowerStatus, [ctypes.POINTER(SYSTEM_POWER_STATUS)], wintypes.BOOL)
SHQueryUserNotificationState = _decl(shell32.SHQueryUserNotificationState, [ctypes.POINTER(ctypes.c_int)],
                                     ctypes.c_long)
GetDpiForMonitor = _decl(shcore.GetDpiForMonitor,
                         [wintypes.HMONITOR, ctypes.c_int, ctypes.POINTER(wintypes.UINT),
                          ctypes.POINTER(wintypes.UINT)], ctypes.c_long)


GetModuleHandleW = _decl(kernel32.GetModuleHandleW, [wintypes.LPCWSTR], wintypes.HMODULE)
OpenProcess = _decl(kernel32.OpenProcess, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE)
CloseHandle = _decl(kernel32.CloseHandle, [wintypes.HANDLE], wintypes.BOOL)
TerminateProcess = _decl(kernel32.TerminateProcess, [wintypes.HANDLE, wintypes.UINT], wintypes.BOOL)
WaitForSingleObject = _decl(kernel32.WaitForSingleObject, [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD)
CreateEventW = _decl(kernel32.CreateEventW, [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR],
                     wintypes.HANDLE)
SetEvent = _decl(kernel32.SetEvent, [wintypes.HANDLE], wintypes.BOOL)
SHAppBarMessage = _decl(shell32.SHAppBarMessage, [wintypes.DWORD, ctypes.POINTER(APPBARDATA)], ctypes.c_size_t)


powrprof = ctypes.WinDLL("powrprof", use_last_error=True)
SetSuspendState = _decl(powrprof.SetSuspendState, [wintypes.BOOLEAN, wintypes.BOOLEAN, wintypes.BOOLEAN],
                        wintypes.BOOLEAN)


def set_dpi_aware() -> None:
    """Per-monitor DPI awareness for a process without Qt: otherwise Windows scales our coordinates for us
    and every rectangle we send to the shell is wrong on a 125% screen."""
    try:
        fn = user32.SetProcessDpiAwarenessContext          # Windows 10 1607+
        fn.argtypes = [wintypes.HANDLE]
        fn.restype = wintypes.BOOL
        if fn(wintypes.HANDLE(-4)):                          # PER_MONITOR_AWARE_V2
            return
    except AttributeError:
        pass
    try:
        shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        user32.SetProcessDPIAware()


def check(name: str, ok: bool) -> bool:
    """Log GetLastError when a call that signals failure by returning 0 fails."""
    if not ok:
        log.warning("%s failed: %s", name, ctypes.WinError(ctypes.get_last_error()))
    return bool(ok)
