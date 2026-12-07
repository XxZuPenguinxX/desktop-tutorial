"""Python <-> QML bridge. Exposes plain data only; no OS calls from QML."""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Callable

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from . import i18n
from .config import Config
from .platform.base import PlatformBackend


log = logging.getLogger(__name__)

BATTERY_POLL_MS = 15_000
# Fullscreen is driven by window events; this slow poll is only the safety net for a missed event.
FULLSCREEN_POLL_MS = 5_000
FULLSCREEN_FALLBACK_POLL_MS = 1_000    # used instead when the backend cannot deliver window events
FULLSCREEN_EVENT_DELAY_MS = 150    # after a window event: let the shell update, and merge a burst into one check
FULLSCREEN_CONFIRM_MS = 1_300      # "fullscreen" must hold this long before the island hides (shell blips ~1 s)
_CONFIRM_TOLERANCE_S = 0.05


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
                 parent: QObject | None = None, monotonic: Callable[[], float] = time.monotonic) -> None:
        super().__init__(parent)
        self._monotonic = monotonic
        self._backend = backend
        self._cfg = config
        self._safe = safe_mode
        self._clock = ""
        self._date = ""
        self._battery_percent = -1
        self._battery_charging = False
        self._fullscreen = False
        self._fs_since: float | None = None      # when the current "fullscreen" reading began (not yet acted on)
        self._running = False
        # No single 1 s poll: each thing ticks only as often as it can change.
        self._clock_timer = QTimer(self)          # next minute boundary (next second with show_seconds)
        self._clock_timer.setSingleShot(True)
        self._clock_timer.setTimerType(Qt.TimerType.PreciseTimer)  # coarse timers may fire seconds early
        self._clock_timer.timeout.connect(self._tick_clock)
        self._battery_timer = QTimer(self)
        self._battery_timer.setInterval(BATTERY_POLL_MS)
        self._battery_timer.timeout.connect(self._tick_battery)
        # Fullscreen: the backend tells us when the foreground window changes or is resized (foreground_changed);
        # the slow poll below only catches an event that was missed.
        self._fs_timer = QTimer(self)
        self._fs_timer.setInterval(FULLSCREEN_POLL_MS)
        self._fs_timer.timeout.connect(self._tick_fullscreen)
        self._fs_event_timer = QTimer(self)       # first event of a burst -> one check shortly after
        self._fs_event_timer.setSingleShot(True)
        self._fs_event_timer.setInterval(FULLSCREEN_EVENT_DELAY_MS)
        self._fs_event_timer.timeout.connect(self._on_fs_event_timer)
        self._fs_confirm_timer = QTimer(self)     # second look: confirms a hide, or catches a lagging shell state
        self._fs_confirm_timer.setSingleShot(True)
        self._fs_confirm_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._fs_confirm_timer.setInterval(FULLSCREEN_CONFIRM_MS)
        self._fs_confirm_timer.timeout.connect(self._tick_fullscreen)
        self.refresh()

    @Slot()
    def showMenu(self) -> None:
        self.menuRequested.emit()

    def start(self) -> None:
        self._running = True
        self._schedule_clock()
        self._battery_timer.start()
        try:
            events = bool(self._backend.start_foreground_events(self.foreground_changed))
        except Exception:  # noqa: BLE001  (window events are an optimisation: never let them stop the island)
            log.exception("window events unavailable; polling for fullscreen instead")
            events = False
        self._fs_timer.setInterval(FULLSCREEN_POLL_MS if events else FULLSCREEN_FALLBACK_POLL_MS)
        self._fs_timer.start()

    def stop(self) -> None:
        self._running = False
        try:
            self._backend.stop_foreground_events()
        except Exception:  # noqa: BLE001  (shutdown must go on: the AppBar is released after this)
            log.exception("could not remove the window event hooks")
        for t in (self._clock_timer, self._battery_timer, self._fs_timer, self._fs_event_timer,
                  self._fs_confirm_timer):
            t.stop()

    def foreground_changed(self) -> None:
        """The foreground window changed, was minimized/restored or resized (called from the backend, GUI thread)."""
        if self._running and not self._fs_event_timer.isActive():
            self._fs_event_timer.start()

    def config_changed(self) -> None:
        self._clock = ""  # force re-format
        self.refresh()
        self.settingsChanged.emit()

    def refresh(self) -> None:
        """Update everything now (startup, config change, tests). Timers call the _tick_* parts."""
        self._tick_clock()
        self._tick_battery()
        self._tick_fullscreen(immediate=True)
        if self._running and not self._fs_confirm_timer.isActive():
            self._fs_confirm_timer.start()      # a second look: an immediate reading may have caught a shell blip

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

    def _on_fs_event_timer(self) -> None:
        self._tick_fullscreen()
        if not self._fs_confirm_timer.isActive():
            self._fs_confirm_timer.start()

    def _tick_fullscreen(self, immediate: bool = False) -> None:
        """Show at once when fullscreen ends; hide only after it has held for FULLSCREEN_CONFIRM_MS.
        Windows reports "busy" for about a second while a window is activated or maximized (seen on a real PC
        with the taskbar hidden), and that must not make the island flicker."""
        fs = self._backend.fullscreen_app_active()
        if fs == self._fullscreen:
            self._fs_since = None
            return
        if fs and not immediate:
            now = self._monotonic()
            if self._fs_since is None:
                self._fs_since = now
                if self._running:
                    self._fs_confirm_timer.start()
                return
            if now - self._fs_since < FULLSCREEN_CONFIRM_MS / 1000 - _CONFIRM_TOLERANCE_S:
                # Still inside the blip window. Normally the confirm timer is already running; make sure of it.
                if self._running and not self._fs_confirm_timer.isActive():
                    self._fs_confirm_timer.start()
                return
        self._fs_since = None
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
