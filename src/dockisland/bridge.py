"""Python <-> QML bridge. Exposes plain data only; no OS calls from QML."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from . import i18n
from .config import Config
from .platform.base import PlatformBackend


BATTERY_POLL_MS = 15_000
FULLSCREEN_POLL_MS = 1_000


def ms_until_next_tick(now: datetime, per_second: bool) -> int:
    """Milliseconds until the clock text can change (+10 ms so we land after the boundary)."""
    into = now.microsecond // 1000
    if per_second:
        return max(10, 1000 - into + 10)
    return max(10, (60 - now.second) * 1000 - into + 10)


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
        self._fs_pending = False
        self._running = False
        # No single 1 s poll: each thing ticks only as often as it can change.
        self._clock_timer = QTimer(self)          # next minute boundary (next second with show_seconds)
        self._clock_timer.setSingleShot(True)
        self._clock_timer.setTimerType(Qt.TimerType.PreciseTimer)  # coarse timers may fire seconds early
        self._clock_timer.timeout.connect(self._tick_clock)
        self._battery_timer = QTimer(self)
        self._battery_timer.setInterval(BATTERY_POLL_MS)
        self._battery_timer.timeout.connect(self._tick_battery)
        # Fullscreen is polled every second until 2C replaces it with a foreground-window event hook.
        # It also keeps the Python interpreter waking up, which is what lets the Ctrl+C handler run.
        self._fs_timer = QTimer(self)
        self._fs_timer.setInterval(FULLSCREEN_POLL_MS)
        self._fs_timer.timeout.connect(self._tick_fullscreen)
        self.refresh()

    @Slot()
    def showMenu(self) -> None:
        self.menuRequested.emit()

    def start(self) -> None:
        self._running = True
        self._schedule_clock()
        self._battery_timer.start()
        self._fs_timer.start()

    def config_changed(self) -> None:
        self._clock = ""  # force re-format
        self.refresh()
        self.settingsChanged.emit()

    def refresh(self) -> None:
        """Update everything now (startup, config change, tests). Timers call the _tick_* parts."""
        self._tick_clock()
        self._tick_battery()
        self._tick_fullscreen(immediate=True)

    def _schedule_clock(self) -> None:
        self._clock_timer.start(ms_until_next_tick(datetime.now(), bool(self._cfg.get("island.show_seconds"))))

    def _tick_clock(self) -> None:
        now = datetime.now()
        fmt = ("%H:%M" if self._cfg.get("island.clock_24h") else "%I:%M %p")
        if self._cfg.get("island.show_seconds"):
            fmt = fmt.replace("%M", "%M:%S")
        clock = now.strftime(fmt)
        if clock != self._clock:
            self._clock = clock
            self._date = i18n.format_date(now, self._cfg.get("language"))
            self.clockChanged.emit()
        if self._running:
            self._schedule_clock()  # also picks up a changed show_seconds

    def _tick_battery(self) -> None:
        b = self._backend.battery()
        pct, chg = (b.percent, b.charging) if b else (-1, False)
        if (pct, chg) != (self._battery_percent, self._battery_charging):
            self._battery_percent, self._battery_charging = pct, chg
            self.batteryChanged.emit()

    def _tick_fullscreen(self, immediate: bool = False) -> None:
        fs = self._backend.fullscreen_app_active()
        if fs == self._fullscreen:
            self._fs_pending = False
            return
        if fs and not immediate and not self._fs_pending:
            # Windows reports "busy" for about a second while a window is activated or maximized (seen on a
            # real PC with the taskbar hidden). Hide only if it is still true on the next poll; show at once.
            self._fs_pending = True
            return
        self._fs_pending = False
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
