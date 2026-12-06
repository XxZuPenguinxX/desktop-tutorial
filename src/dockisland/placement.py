"""Where the island goes. Pure functions (tested without Qt) + a small Qt helper that re-places
the window when monitors or DPI change."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from PySide6.QtCore import QObject, QRect, QTimer, Signal

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScreenInfo:
    name: str
    x: int
    y: int
    w: int
    h: int
    primary: bool


def pick_screen(screens: list[ScreenInfo], choice: str) -> ScreenInfo | None:
    """choice: 'primary' | '1', '2', ... (left-to-right order) | a screen name. Falls back to primary."""
    if not screens:
        return None
    primary = next((s for s in screens if s.primary), screens[0])
    choice = (choice or "primary").strip()
    if choice.lower() == "primary":
        return primary
    ordered = sorted(screens, key=lambda s: (s.x, s.y))
    if choice.isdigit() and 1 <= int(choice) <= len(ordered):
        return ordered[int(choice) - 1]
    for s in screens:
        if s.name == choice:
            return s
    log.warning("island.monitor=%r not found, using primary", choice)
    return primary


def compute_position(screen: ScreenInfo, win_w: int, win_h: int, top_margin: int) -> tuple[int, int]:
    """Centered horizontally on the screen, top_margin below the screen's top edge (logical pixels)."""
    return screen.x + (screen.w - win_w) // 2, screen.y + max(0, top_margin)


class IslandPlacer(QObject):
    """Keeps the island window on the chosen screen. Re-places on monitor plug/unplug, resolution or
    DPI change (debounced: Windows sends bursts of these events).
    `placed` fires after every placement with the screen name (same name as the Windows monitor id)."""

    placed = Signal(str)

    def __init__(self, app, window, config, debounce_ms: int = 250, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.current_screen = ""
        self._app, self._win, self._cfg = app, window, config
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(debounce_ms)
        self._timer.timeout.connect(self.apply)
        app.screenAdded.connect(self._on_screen_added)
        app.screenRemoved.connect(lambda *_: self._timer.start())
        app.primaryScreenChanged.connect(lambda *_: self._timer.start())
        for s in app.screens():
            self._watch(s)

    def _watch(self, screen) -> None:
        screen.geometryChanged.connect(lambda *_: self._timer.start())
        screen.logicalDotsPerInchChanged.connect(lambda *_: self._timer.start())

    def _on_screen_added(self, screen) -> None:
        self._watch(screen)
        self._timer.start()

    def screens(self) -> list[tuple[ScreenInfo, object]]:
        prim = self._app.primaryScreen()
        out = []
        for s in self._app.screens():
            g = s.geometry()
            out.append((ScreenInfo(s.name(), g.x(), g.y(), g.width(), g.height(), s is prim), s))
        return out

    def apply(self) -> None:
        pairs = self.screens()
        info = pick_screen([p[0] for p in pairs], str(self._cfg.get("island.monitor")))
        if info is None:
            return
        qscreen = next(q for i, q in pairs if i is info)
        w, h = int(self._win.width()), int(self._win.height())
        x, y = compute_position(info, w, h, int(self._cfg.get("island.top_margin")))
        if self._win.screen() is not qscreen:
            self._win.setScreen(qscreen)
        self._win.setGeometry(QRect(x, y, w, h))
        log.info("island placed on %s at (%d,%d) size %dx%d; screen %dx%d at (%d,%d) dpr=%s",
                 info.name or "?", x, y, w, h, info.w, info.h, info.x, info.y, qscreen.devicePixelRatio())
        self.current_screen = info.name
        self.placed.emit(info.name)
