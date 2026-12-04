"""Qt wrapper: watches the config directory, debounces, ignores our own writes."""
from __future__ import annotations

import logging

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

from .config import Config

log = logging.getLogger(__name__)


class ConfigService(QObject):
    changed = Signal()

    def __init__(self, config: Config, debounce_ms: int = 200, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.config = config
        config.path.parent.mkdir(parents=True, exist_ok=True)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.addPath(str(config.path.parent))
        self._watcher.directoryChanged.connect(self._kick)
        self._watcher.fileChanged.connect(self._kick)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(debounce_ms)
        self._timer.timeout.connect(self._check)
        self._last_seen = self._read_current()
        self._rewatch_file()

    def _read_current(self) -> bytes | None:
        try:
            return self.config.path.read_bytes() if self.config.path.exists() else None
        except OSError:
            return self._last_seen if hasattr(self, "_last_seen") else None

    def _rewatch_file(self) -> None:
        p = str(self.config.path)
        if self.config.path.exists() and p not in self._watcher.files():
            self._watcher.addPath(p)

    def _kick(self, *_: str) -> None:
        self._timer.start()

    def _check(self) -> None:
        self._rewatch_file()  # editors that replace the file drop the file watch
        current = self._read_current()
        if current == self._last_seen or (current is not None and current == self.config.last_written):
            self._last_seen = current
            return  # nothing changed, or our own write
        log.info("config changed on disk, reloading")
        self._last_seen = current
        self.config.last_written = current
        self.config.load()
        self.changed.emit()

    def set(self, dotted: str, value) -> None:
        self.config.set(dotted, value)
        self._last_seen = self._read_current()
        self.changed.emit()
