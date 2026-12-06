"""AppBar logic: keep space free at the top of one monitor so maximized windows stop below the island.

Platform neutral on purpose: the sequencing (journal first, register, position, give back, verify) is where the
bugs would be, so it runs against an `AppBarShell` that tests can fake. The Windows shell is platform/windows/appbar.py.
Every change is journaled BEFORE it is made (kind "appbar"), so the work area can be given back by the watchdog, by the
next app start, or by tools\\restore_taskbar.cmd even if everything crashed."""
from __future__ import annotations

import logging
import time
from typing import Callable, Protocol

from .geometry import EDGES, appbar_rect, thickness_px, workarea_to_restore
from .journal import Journal
from .platform.base import Monitor, Rect

log = logging.getLogger(__name__)


class AppBarShell(Protocol):
    """The few shell operations an appbar needs."""

    def window_exists(self, hwnd: int) -> bool: ...
    def remove(self, hwnd: int, edge: str) -> None: ...
    def set_workarea(self, rect: Rect) -> bool: ...
    def prepare(self) -> None: ...
    def show(self) -> None: ...
    def hide(self) -> None: ...
    def register(self) -> bool: ...
    def query_pos(self, edge: str, rect: Rect) -> Rect: ...
    def set_pos(self, edge: str, rect: Rect) -> None: ...
    def move_window(self, rect: Rect) -> None: ...


def undo_appbar(data: dict, shell: AppBarShell, monitors: Callable[[], list[Monitor]], settle: float = 1.0,
                sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> bool:
    """Idempotent undo of one "appbar" journal entry. True = nothing left to undo (or nothing we can undo)."""
    try:
        hwnd = int(data.get("hwnd") or 0)
        name, edge, thickness = str(data["monitor"]), str(data["edge"]), int(data["thickness"])
        orig = Rect(*(int(v) for v in data["orig"]))
        if edge not in EDGES:
            raise ValueError(edge)
    except (KeyError, TypeError, ValueError):
        log.error("malformed appbar journal entry %r: dropping it", data)
        return True
    if hwnd and shell.window_exists(hwnd):         # the registration is keyed by window: remove it by the book
        shell.remove(hwnd, edge)
    deadline = clock() + settle                    # the shell recomputes the work area a moment later
    while True:
        mon = next((m for m in monitors() if m.id == name), None)
        if mon is None:
            return True                            # monitor is gone: Windows already recomputed what is left
        fix = workarea_to_restore(orig, edge, thickness, mon.work_area)
        if fix is None:
            return True
        if clock() >= deadline:
            break
        sleep(0.1)
    ok = shell.set_workarea(fix)
    if ok:
        log.warning("work area on %s was still reduced; put back by hand: %s", name, fix)
    return ok


class AppBarController:
    """One appbar, on one monitor at a time, owned by window `hwnd`."""

    def __init__(self, hwnd: int, shell: AppBarShell, journal: Journal, monitors: Callable[[], list[Monitor]],
                 settle: float = 1.0) -> None:
        self.hwnd = hwnd
        self._shell = shell
        self._journal = journal
        self._monitors = monitors
        self._settle = settle
        self._registered = False
        self._prepared = False
        self._entry: str | None = None       # journal id
        self._data: dict | None = None       # what the journal says
        self._orig: Rect | None = None       # work area before our first reservation on this monitor
        self._monitor_id: str | None = None

    @property
    def registered(self) -> bool:
        return self._registered

    def _find(self, name: str) -> Monitor | None:
        mons = self._monitors()
        return (next((m for m in mons if m.id == name), None) or next((m for m in mons if m.primary), None)
                or (mons[0] if mons else None))

    def reserve(self, name: str, height: int, force: bool = False) -> bool:
        """Keep `height` logical px free at the top of monitor `name`. force: the registration is lost (new Explorer)."""
        mon = self._find(name)
        if mon is None:
            log.error("no monitor to reserve space on")
            return False
        thickness = appbar_rect(mon.geometry, "top", thickness_px(height, mon.scale)).h
        if self._registered and self._monitor_id != mon.id:
            self.release()                    # moved to another monitor: give the old one back first
        if force:
            self._registered = False          # a new Explorer has an empty list of appbars
        orig = self._orig if (self._monitor_id == mon.id and self._orig is not None) else mon.work_area
        data = {"hwnd": self.hwnd, "monitor": mon.id, "edge": "top", "thickness": thickness,
                "orig": [orig.x, orig.y, orig.w, orig.h]}
        had_entry = self._entry is not None
        if not self._sync_journal(data):
            return False                      # could not record how to undo: change nothing
        self._orig, self._monitor_id = orig, mon.id
        if not self._registered and not self._register():
            if not had_entry:
                self._drop_entry()            # nothing was changed, so there is nothing to undo
            return False
        return self._position(mon, thickness)

    def _sync_journal(self, data: dict) -> bool:
        if self._data == data:
            return True
        try:
            new = self._journal.record("appbar", data)    # new entry first, then drop the old: never a gap
        except Exception:  # noqa: BLE001
            log.exception("cannot record the undo entry; reserving nothing")
            return False
        old, self._entry, self._data = self._entry, new, data
        if old:
            try:
                self._journal.clear(old)
            except Exception:  # noqa: BLE001  (the old entry is harmless: undo is idempotent)
                log.exception("could not clear the old journal entry")
        return True

    def _drop_entry(self) -> None:
        entry, self._entry, self._data = self._entry, None, None
        self._orig = self._monitor_id = None
        if entry:
            try:
                self._journal.clear(entry)
            except Exception:  # noqa: BLE001
                log.exception("could not clear the journal entry")

    def _register(self) -> bool:
        if not self._prepared:
            self._shell.prepare()
            self._prepared = True
        self._shell.show()
        if not self._shell.register():
            log.error("the shell refused the appbar registration")
            return False
        self._registered = True
        log.info("appbar registered (hwnd %#x)", self.hwnd)
        return True

    def _position(self, mon: Monitor, thickness: int) -> bool:
        q = self._shell.query_pos("top", appbar_rect(mon.geometry, "top", thickness))  # may move us below another appbar
        rect = Rect(q.x, q.y, q.w, thickness)                                          # ...but the height stays ours
        self._shell.set_pos("top", rect)                                               # this shrinks the work area
        self._shell.move_window(rect)
        log.info("appbar on %s: top %d px at (%d,%d) %dx%d", mon.id, thickness, rect.x, rect.y, rect.w, rect.h)
        return True

    def release(self) -> None:
        """Give the space back and verify the work area really is back; the journal entry is cleared only then."""
        data, entry = self._data, self._entry
        was, self._registered = self._registered, False
        if was:
            self._shell.hide()
        if data is None:
            return
        if undo_appbar(data, self._shell, self._monitors, self._settle):
            self._entry = self._data = None
            self._orig = self._monitor_id = None
            if entry:
                try:
                    self._journal.clear(entry)
                except Exception:  # noqa: BLE001
                    log.exception("could not clear the journal entry (undo is idempotent, so this is harmless)")
        else:
            log.error("could not verify the work area; journal entry kept for the next recovery")
