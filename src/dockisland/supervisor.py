"""App-side owner of the watchdog: starts it, sends heartbeats, asks it to reserve the AppBar, copes with its loss."""
from __future__ import annotations

import logging
import os
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from . import i18n
from .config import Config
from .journal import Journal, recover
from .platform import PlatformBackend
from .watchdog_client import WatchdogClient, build_args

log = logging.getLogger(__name__)
HEARTBEAT_MS = 2000


class Supervisor(QObject):
    lost = Signal(str)      # emitted from the writer thread or the GUI thread; Qt delivers it on the GUI thread

    def __init__(self, backend: PlatformBackend, config: Config, journal: Journal, screen_name: Callable[[], str],
                 notify: Callable[[str], None] | None = None, debug: bool = False, fake_os: str | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._backend, self._cfg, self._journal = backend, config, journal
        self._screen_name, self._notify = screen_name, notify
        self._debug, self._fake_os = debug, fake_os
        self._client = WatchdogClient(on_dead=self.lost.emit)
        self._reserved = False
        self.active = False
        self._timer = QTimer(self)
        self._timer.setInterval(HEARTBEAT_MS)
        self._timer.timeout.connect(self._client.heartbeat)
        self.lost.connect(self._on_lost)

    def start(self) -> bool:
        args = build_args(os.getpid(), float(self._cfg.get("watchdog.hung_seconds")),
                          str(self._cfg.get("rescue.hotkey")), str(self._cfg.get("language")),
                          self._debug, self._fake_os)
        if not self._client.start(args):
            return False
        self.active = True
        self._timer.start()
        return True

    def apply(self, *_: object) -> None:
        """Make the AppBar match island.mode. Call after every placement of the island (idempotent)."""
        fixed = self._cfg.get("island.mode") == "fixed"
        if not self.active:
            if fixed:
                log.warning("island.mode=fixed needs the watchdog, which is not running: staying floating")
            return
        if fixed:
            self._client.reserve(self._screen_name(), int(self._cfg.get("island.reserve_height")))
            self._reserved = True
        elif self._reserved:
            self._client.release()
            self._reserved = False

    def _on_lost(self, reason: str) -> None:
        if not self.active:
            return
        self.active = False
        self._reserved = False
        self._timer.stop()
        log.error("watchdog lost (%s): continuing without it", reason)
        try:  # nobody else will give the space back now
            recover(self._journal, self._backend.undo)
        except Exception:  # noqa: BLE001
            log.exception("recovery after watchdog loss failed")
        if self._notify is not None:
            self._notify(i18n.tr(str(self._cfg.get("language")), "watchdog_lost"))

    def shutdown(self) -> None:
        """Normal exit: give the space back first, then let the watchdog finish."""
        self._timer.stop()
        was, self.active = self.active, False
        if was and self._reserved:
            self._client.release()
        self._client.stop()
