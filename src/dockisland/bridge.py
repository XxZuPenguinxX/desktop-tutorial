"""Python <-> QML bridge. Exposes plain data only; no OS calls from QML."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Property, QObject, QTimer, Signal

from .platform.base import PlatformBackend


class Bridge(QObject):
    clockChanged = Signal()
    batteryChanged = Signal()
    fullscreenChanged = Signal()

    def __init__(self, backend: PlatformBackend, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._backend = backend
        self._clock = ""
        self._battery_percent = -1
        self._battery_charging = False
        self._fullscreen = False
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)
        self.refresh()

    def start(self) -> None:
        self._timer.start()

    def refresh(self) -> None:
        clock = datetime.now().strftime("%H:%M")
        if clock != self._clock:
            self._clock = clock
            self.clockChanged.emit()
        b = self._backend.battery()
        pct, chg = (b.percent, b.charging) if b else (-1, False)
        if (pct, chg) != (self._battery_percent, self._battery_charging):
            self._battery_percent, self._battery_charging = pct, chg
            self.batteryChanged.emit()
        fs = self._backend.fullscreen_app_active()
        if fs != self._fullscreen:
            self._fullscreen = fs
            self.fullscreenChanged.emit()

    @Property(str, notify=clockChanged)
    def clock(self) -> str:
        return self._clock

    @Property(int, notify=batteryChanged)
    def batteryPercent(self) -> int:
        return self._battery_percent

    @Property(bool, notify=batteryChanged)
    def batteryCharging(self) -> bool:
        return self._battery_charging

    @Property(bool, notify=fullscreenChanged)
    def fullscreen(self) -> bool:
        return self._fullscreen
