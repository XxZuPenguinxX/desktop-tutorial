"""Python <-> QML bridge. Exposes plain data only; no OS calls from QML."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from . import i18n
from .config import Config
from .platform.base import PlatformBackend


class Bridge(QObject):
    clockChanged = Signal()
    batteryChanged = Signal()
    fullscreenChanged = Signal()
    settingsChanged = Signal()
    menuRequested = Signal()

    def __init__(self, backend: PlatformBackend, config: Config, safe_mode: bool = False,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._backend = backend
        self._cfg = config
        self._safe = safe_mode
        self._clock = ""
        self._date = ""
        self._battery_percent = -1
        self._battery_charging = False
        self._fullscreen = False
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)
        self.refresh()

    @Slot()
    def showMenu(self) -> None:
        self.menuRequested.emit()

    def start(self) -> None:
        self._timer.start()

    def config_changed(self) -> None:
        self._clock = ""  # force re-format
        self.refresh()
        self.settingsChanged.emit()

    def refresh(self) -> None:
        now = datetime.now()
        fmt = ("%H:%M" if self._cfg.get("island.clock_24h") else "%I:%M %p")
        if self._cfg.get("island.show_seconds"):
            fmt = fmt.replace("%M", "%M:%S")
        clock = now.strftime(fmt)
        if clock != self._clock:
            self._clock = clock
            self._date = i18n.format_date(now, self._cfg.get("language"))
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

    @Property(str, notify=clockChanged)
    def dateText(self) -> str:
        return self._date

    @Property(int, notify=batteryChanged)
    def batteryPercent(self) -> int:
        return self._battery_percent

    @Property(bool, notify=batteryChanged)
    def batteryCharging(self) -> bool:
        return self._battery_charging

    @Property(bool, notify=fullscreenChanged)
    def fullscreen(self) -> bool:
        return self._fullscreen

    @Property(bool, notify=settingsChanged)
    def showBattery(self) -> bool:
        return bool(self._cfg.get("island.show_battery"))

    @Property(bool, constant=True)
    def safeMode(self) -> bool:
        return self._safe

    @Property(str, notify=settingsChanged)
    def safeText(self) -> str:
        return i18n.tr(self._cfg.get("language"), "safe_mode")
