"""Lets Python's signal handlers (Ctrl+C in the console) run while Qt's event loop sleeps, without a polling timer.

Python's C-level signal handler writes a byte to the "wakeup" socket; a QSocketNotifier on its other end wakes Qt,
and running that Python slot is what lets the pending Python-level handler execute."""
from __future__ import annotations

import logging
import signal
import socket

from PySide6.QtCore import QObject, QSocketNotifier

log = logging.getLogger(__name__)


class SignalWake(QObject):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._r: socket.socket | None = None
        self._w: socket.socket | None = None
        self._notifier: QSocketNotifier | None = None
        self._old_fd = -1
        self.active = False

    def start(self) -> bool:
        """False (and nothing changed) when the wakeup socket cannot be set up; the caller then polls instead."""
        if self.active:
            return True
        r = w = None
        try:
            r, w = socket.socketpair()
            r.setblocking(False)
            w.setblocking(False)
            self._old_fd = signal.set_wakeup_fd(w.fileno(), warn_on_full_buffer=False)
        except (OSError, ValueError) as e:      # ValueError: not the main thread
            log.warning("signal wakeup unavailable (%s)", e)
            for sock in (r, w):
                if sock is not None:
                    sock.close()
            return False
        self._r, self._w = r, w
        self._notifier = QSocketNotifier(r.fileno(), QSocketNotifier.Type.Read, self)
        self._notifier.activated.connect(self._drain)
        self.active = True
        return True

    def _drain(self, *_args) -> None:
        try:
            while self._r is not None and self._r.recv(4096):
                pass
        except OSError:                          # nothing left to read
            pass

    def stop(self) -> None:
        if not self.active:
            return
        self.active = False
        try:
            signal.set_wakeup_fd(self._old_fd)
        except (OSError, ValueError):
            pass
        if self._notifier is not None:
            self._notifier.setEnabled(False)
            self._notifier.deleteLater()
            self._notifier = None
        for sock in (self._r, self._w):
            if sock is not None:
                sock.close()
        self._r = self._w = None
