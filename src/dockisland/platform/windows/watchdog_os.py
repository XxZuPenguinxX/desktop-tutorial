"""The real OS layer of the watchdog (Windows only): message pump, rescue hotkey, AppBar, killing the app."""
from __future__ import annotations

import ctypes
import logging
import os
import time
from ctypes import wintypes
from typing import Any

from ...appbar import AppBarController
from ...hotkey import parse_hotkey
from ...i18n import tr
from ...journal import Journal, recover
from ...paths import data_dir
from . import WindowsBackend
from . import winapi as w
from .appbar import CALLBACK_MESSAGE, Win32Shell
from .msgwindow import MessageWindow

log = logging.getLogger(__name__)
HOTKEY_ID = 0x5A55
HOTKEY_RETRY_SECONDS = 5.0   # e.g. the previous watchdog (restart) still holds the key for a moment


class WindowsOs:
    def __init__(self, app_pid: int, hotkey_spec: str, lang: str) -> None:
        w.set_dpi_aware()
        self._lang = lang
        self._events: list[tuple[str, Any]] = []
        self._wake_event = w.CreateEventW(None, False, False, None)    # auto-reset
        self._backend = WindowsBackend()
        self._journal = Journal(data_dir() / "undo_journal.json")
        self._taskbar_created = w.RegisterWindowMessageW("TaskbarCreated")
        # layered + click-through + never activated: the appbar window must be invisible to the user
        self._window = MessageWindow(self._on_message, w.WS_EX_TOOLWINDOW | w.WS_EX_NOACTIVATE
                                     | w.WS_EX_LAYERED | w.WS_EX_TRANSPARENT)
        self._appbar = AppBarController(self._window.hwnd, Win32Shell(self._window.hwnd), self._journal,
                                        self._backend.monitors)
        self._app = None
        if app_pid:
            self._app = w.OpenProcess(w.PROCESS_TERMINATE | w.SYNCHRONIZE | w.PROCESS_QUERY_LIMITED_INFORMATION,
                                      False, app_pid)
            if not self._app:
                log.warning("cannot open the app process %s (%s): relying on the pipe only", app_pid,
                            ctypes.WinError(ctypes.get_last_error()))
        self._hotkey_spec = hotkey_spec
        self._hotkey_on = False
        self._next_hotkey_try = 0.0
        self._try_hotkey()

    # ---- hotkey
    def _try_hotkey(self) -> None:
        self._next_hotkey_try = time.monotonic() + HOTKEY_RETRY_SECONDS
        try:
            parsed = parse_hotkey(self._hotkey_spec)
        except ValueError as e:
            log.error("rescue hotkey %r is not usable (%s); disabled", self._hotkey_spec, e)
            self._hotkey_spec = ""
            return
        if parsed is None:
            return
        mods, vk = parsed
        if w.RegisterHotKey(self._window.hwnd, HOTKEY_ID, mods, vk):
            self._hotkey_on = True
            log.info("rescue hotkey %s registered", self._hotkey_spec)
        else:
            log.warning("rescue hotkey %s not available yet (%s); will retry", self._hotkey_spec,
                        ctypes.WinError(ctypes.get_last_error()))

    def stop_hotkey(self) -> None:
        self._hotkey_spec = ""                 # no more retries
        if self._hotkey_on:
            w.check("UnregisterHotKey", w.UnregisterHotKey(self._window.hwnd, HOTKEY_ID))
            self._hotkey_on = False

    # ---- messages
    def _on_message(self, msg: int, wparam: int, lparam: int) -> int | None:
        if msg == w.WM_HOTKEY and wparam == HOTKEY_ID:
            self._events.append(("hotkey", None))
            return 0
        if msg == CALLBACK_MESSAGE:
            if wparam == w.ABN_POSCHANGED:
                self._events.append(("appbar_changed", None))
            return 0
        if msg == self._taskbar_created:
            self._events.append(("taskbar_created", None))
            return 0
        if msg == w.WM_DISPLAYCHANGE:
            self._events.append(("display_changed", None))
        return None

    def wait(self, timeout: float) -> list[tuple[str, Any]]:
        if self._hotkey_spec and not self._hotkey_on and time.monotonic() >= self._next_hotkey_try:
            self._try_hotkey()
        handles = (wintypes.HANDLE * 1)(self._wake_event)
        w.MsgWaitForMultipleObjects(1, handles, False, max(0, int(timeout * 1000)), w.QS_ALLINPUT)
        msg = wintypes.MSG()
        while w.PeekMessageW(ctypes.byref(msg), None, 0, 0, w.PM_REMOVE):
            w.TranslateMessage(ctypes.byref(msg))
            w.DispatchMessageW(ctypes.byref(msg))
        events, self._events = self._events, []
        return events

    def wake(self) -> None:                    # any thread
        if self._wake_event:
            w.SetEvent(self._wake_event)

    def now(self) -> float:
        return time.monotonic()

    # ---- the app
    def app_alive(self) -> bool:
        if not self._app:
            return True
        return w.WaitForSingleObject(self._app, 0) != w.WAIT_OBJECT_0     # signaled = the process has exited

    def kill_app(self) -> None:
        if not self._app or not self.app_alive():
            return
        log.warning("ending the app process")
        w.check("TerminateProcess", w.TerminateProcess(self._app, 1))
        w.WaitForSingleObject(self._app, 3000)

    # ---- what we hold
    def reserve(self, monitor: str, height: int, force: bool = False) -> bool:
        return self._appbar.reserve(monitor, height, force)

    def release(self) -> None:
        self._appbar.release()

    def recover(self) -> int:
        return recover(self._journal, self._backend.undo)

    def show_message(self, key: str) -> None:
        text = tr(self._lang, key)
        if os.environ.get("DOCKISLAND_NO_DIALOG"):      # tests: nobody can click OK
            log.info("message (dialog suppressed): %s", text)
            return
        w.MessageBoxW(None, text, "DockIsland", w.MB_OK | w.MB_ICONINFORMATION | w.MB_SETFOREGROUND | w.MB_TOPMOST)

    def close(self) -> None:
        for step in (self._appbar.release, self.stop_hotkey, self._window.destroy):
            try:
                step()
            except Exception:  # noqa: BLE001
                log.exception("close step failed")
        for h in (self._app, self._wake_event):
            if h:
                w.CloseHandle(h)
        self._app = self._wake_event = None
