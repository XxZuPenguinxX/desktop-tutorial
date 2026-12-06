"""Watchdog: a small separate process that outlives a crash or a freeze of the app.

It holds what must be undone when the app is gone (the AppBar reservation, pending journal entries) and the
rescue hotkey. There is no Qt here on purpose: the less code runs in this process, the less can go wrong in it.

Protocol, app -> watchdog, one JSON object per line on stdin:
    {"cmd": "hb"}                                           heartbeat (every ~2 s)
    {"cmd": "reserve", "monitor": "<name>", "height": 48}   keep `height` logical px free at the top of that monitor
    {"cmd": "release"}                                      give the space back
    {"cmd": "bye"}                                          clean shutdown
The end of stdin (the app died, even by kill -9) means "app gone".

What it does when the app is gone, frozen (no heartbeat for --hung-seconds) or the rescue hotkey is pressed:
end the app if needed, give the AppBar space back, replay the undo journal, then (hotkey/frozen only) tell the user.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import queue
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, BinaryIO, Callable, Protocol

log = logging.getLogger("watchdog")

TICK = 1.0             # seconds between checks
SLEEP_GAP = 5.0        # two of OUR ticks this far apart = the whole PC was asleep or frozen, not the app
REFRESH_DELAY = 0.5    # debounce for "display / appbar changed"
SHELL_DELAY = 1.5      # after TaskbarCreated the new Explorer needs a moment before it accepts an appbar
MAX_REFRESH = 6        # more refreshes than this within REFRESH_WINDOW = a notification loop: ignore for a while
REFRESH_WINDOW = 10.0

Event = tuple[str, Any]


class OsLayer(Protocol):
    """Everything that touches the real system. The Windows implementation is platform/windows/watchdog_os.py."""

    def wait(self, timeout: float) -> list[Event]: ...
    def wake(self) -> None: ...
    def now(self) -> float: ...
    def app_alive(self) -> bool: ...
    def kill_app(self) -> None: ...
    def reserve(self, monitor: str, height: int, force: bool = False) -> bool: ...
    def release(self) -> None: ...
    def recover(self) -> int: ...
    def stop_hotkey(self) -> None: ...
    def show_message(self, key: str) -> None: ...
    def close(self) -> None: ...


class WatchdogCore:
    """The decisions, with no I/O of its own: events in, calls on the OS layer out. Fully testable."""

    def __init__(self, osl: OsLayer, hung_seconds: float, now: float) -> None:
        self.osl = osl
        self.hung = float(hung_seconds)
        self._last_beat = self._last_tick = now
        self._want: tuple[str, int] | None = None
        self._refresh_at: float | None = None
        self._force = False
        self._refreshes: list[float] = []
        self.done = False
        self.reason = ""
        self.exit_code = 0

    # ---- helpers
    def _safe(self, fn: Callable[[], Any], what: str, default: Any = None) -> Any:
        """One failing step must never stop the next one: cleanup is exactly when things are already broken."""
        try:
            return fn()
        except Exception:  # noqa: BLE001
            log.exception("%s failed", what)
            return default

    def _allow_refresh(self, now: float) -> bool:
        self._refreshes = [t for t in self._refreshes if now - t < REFRESH_WINDOW]
        if len(self._refreshes) >= MAX_REFRESH:
            log.warning("too many appbar refreshes (%d in %.0f s); ignoring this one", len(self._refreshes), REFRESH_WINDOW)
            return False
        self._refreshes.append(now)
        return True

    def _schedule_refresh(self, now: float, delay: float, force: bool = False) -> None:
        if self._want is None:
            return
        self._force = self._force or force
        at = now + delay
        self._refresh_at = at if self._refresh_at is None else max(self._refresh_at, at)

    # ---- inputs
    def handle(self, ev: Event, now: float) -> None:
        if self.done:
            return
        kind, payload = ev
        if kind == "cmd":
            self._command(payload, now)
        elif kind == "eof":
            self._finish("app-gone")
        elif kind == "hotkey":
            self._finish("rescue", kill=True, message="rescue_done")
        elif kind == "taskbar_created":
            self._schedule_refresh(now, SHELL_DELAY, force=True)  # the old registration died with the old Explorer
        elif kind in ("appbar_changed", "display_changed"):
            self._schedule_refresh(now, REFRESH_DELAY)

    def _command(self, cmd: Any, now: float) -> None:
        name = cmd.get("cmd") if isinstance(cmd, dict) else None
        if name == "hb":
            self._last_beat = now
        elif name == "reserve":
            monitor, height = cmd.get("monitor"), cmd.get("height")
            if (isinstance(monitor, str) and isinstance(height, int) and not isinstance(height, bool)
                    and 1 <= height <= 1000):
                self._last_beat = now
                self._want = (monitor, height)
                self._safe(lambda: self.osl.reserve(monitor, height), "reserve")
            else:
                log.warning("ignoring bad reserve command: %r", cmd)
        elif name == "release":
            self._last_beat = now
            self._want = None
            self._refresh_at = None
            self._safe(self.osl.release, "release")
        elif name == "bye":
            self._finish("bye")
        else:
            log.debug("ignoring command %r", cmd)

    def tick(self, now: float) -> None:
        if self.done:
            return
        if now - self._last_tick > SLEEP_GAP:
            log.info("watchdog itself was frozen for %.0f s (sleep?); the app gets a fresh heartbeat window",
                     now - self._last_tick)
            self._last_beat = now
        self._last_tick = now
        if not self._safe(self.osl.app_alive, "app_alive", default=True):
            self._finish("app-gone")
        elif now - self._last_beat > self.hung:
            self._finish("hung", kill=True, message="hung_done")
        elif self._refresh_at is not None and now >= self._refresh_at:
            force, self._force, self._refresh_at = self._force, False, None
            want = self._want
            if want is not None and self._allow_refresh(now):
                self._safe(lambda: self.osl.reserve(want[0], want[1], force=force), "refresh appbar")

    # ---- the end
    def _finish(self, reason: str, kill: bool = False, message: str | None = None) -> None:
        if self.done:
            return
        self.done, self.reason = True, reason
        log.warning("finishing: %s", reason)
        if kill:
            self._safe(self.osl.kill_app, "kill app")       # first, so nobody fights the cleanup
        self._safe(self.osl.release, "release appbar")
        n = self._safe(self.osl.recover, "journal recovery", default=0)
        if n:
            log.warning("undid %s pending change(s) from the journal", n)
        self._safe(self.osl.stop_hotkey, "stop hotkey")      # before any dialog: the next start must find it free
        if message:
            self._safe(lambda: self.osl.show_message(message), "show message")


class Inbox:
    """Thread-safe event queue. `wake` lets the OS layer's blocking wait return early."""

    def __init__(self) -> None:
        self._q: queue.SimpleQueue[Event] = queue.SimpleQueue()
        self.wake: Callable[[], None] = lambda: None

    def put(self, ev: Event) -> None:
        self._q.put(ev)
        self.wake()

    def drain(self) -> list[Event]:
        out: list[Event] = []
        while True:
            try:
                out.append(self._q.get_nowait())
            except queue.Empty:
                return out


def _read_loop(stream: BinaryIO, inbox: Inbox) -> None:
    try:
        for raw in iter(stream.readline, b""):
            text = raw.decode("utf-8", "replace").strip()
            if not text:
                continue
            try:
                obj = json.loads(text)
            except ValueError:
                log.warning("ignoring malformed line: %.80r", text)
                continue
            if isinstance(obj, dict):
                inbox.put(("cmd", obj))
    except (OSError, ValueError):
        pass  # stream closed under us: same meaning as EOF
    finally:
        inbox.put(("eof", None))


def start_stdin_reader(stream: BinaryIO, inbox: Inbox) -> threading.Thread:
    t = threading.Thread(target=_read_loop, args=(stream, inbox), name="stdin-reader", daemon=True)
    t.start()
    return t


def run(core: WatchdogCore, osl: OsLayer, inbox: Inbox, tick: float = TICK) -> None:
    while not core.done:
        events = osl.wait(tick)
        events.extend(inbox.drain())
        now = osl.now()
        for ev in events:
            core.handle(ev, now)
            if core.done:
                break
        core.tick(now)


class FakeOs:
    """Records what it is asked to do instead of doing it: tests, and `--fake-os` for development off Windows."""

    def __init__(self, log_path: Path | None = None) -> None:
        self.actions: list[str] = []
        self.alive = True
        self.reserve_result = True
        self._wake = threading.Event()
        self._log_path = log_path

    def _rec(self, what: str) -> None:
        self.actions.append(what)
        if self._log_path is not None:
            with open(self._log_path, "a", encoding="utf-8") as f:
                f.write(what + "\n")

    def wait(self, timeout: float) -> list[Event]:
        self._wake.wait(timeout)
        self._wake.clear()
        return []

    def wake(self) -> None:
        self._wake.set()

    def now(self) -> float:
        return time.monotonic()

    def app_alive(self) -> bool:
        return self.alive

    def kill_app(self) -> None:
        self._rec("kill_app")

    def reserve(self, monitor: str, height: int, force: bool = False) -> bool:
        self._rec(f"reserve {monitor} {height}" + (" force" if force else ""))
        return self.reserve_result

    def release(self) -> None:
        self._rec("release")

    def recover(self) -> int:
        self._rec("recover")
        return 0

    def stop_hotkey(self) -> None:
        self._rec("stop_hotkey")

    def show_message(self, key: str) -> None:
        self._rec(f"message {key}")

    def close(self) -> None:
        self._rec("close")


def _setup_logging(debug: bool) -> None:
    from .paths import log_dir

    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = RotatingFileHandler(log_dir() / "watchdog.log", maxBytes=500_000, backupCount=2, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    sys.excepthook = lambda t, e, tb: logging.getLogger("crash").critical("Unhandled exception", exc_info=(t, e, tb))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dockisland.watchdog")
    ap.add_argument("--app-pid", type=int, default=0)
    ap.add_argument("--hung-seconds", type=float, default=20.0)
    ap.add_argument("--hotkey", default="")
    ap.add_argument("--lang", default="vi")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--fake-os", metavar="LOGFILE", help="test/dev: record actions to this file instead of doing them")
    args = ap.parse_args(argv)
    _setup_logging(args.debug)

    inbox = Inbox()
    osl: OsLayer
    if args.fake_os:
        osl = FakeOs(Path(args.fake_os))
    elif sys.platform == "win32":
        from .platform.windows.watchdog_os import WindowsOs

        osl = WindowsOs(args.app_pid, args.hotkey, args.lang)
    else:
        print("the watchdog needs Windows (or --fake-os for development)", file=sys.stderr)
        return 2
    inbox.wake = osl.wake
    log.info("watchdog started: app pid=%s hung=%ss hotkey=%r", args.app_pid, args.hung_seconds, args.hotkey)
    core = WatchdogCore(osl, args.hung_seconds, osl.now())
    start_stdin_reader(sys.stdin.buffer, inbox)
    try:
        run(core, osl, inbox)
    except BaseException:  # noqa: BLE001  (even KeyboardInterrupt: cleanup is the whole point of this process)
        log.exception("watchdog loop crashed; cleaning up")
        core.exit_code = 1
        core._finish("watchdog-error")
    finally:
        osl.close()
    log.info("watchdog finished (%s)", core.reason)
    return core.exit_code


if __name__ == "__main__":
    code = main()
    logging.shutdown()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (OSError, ValueError, AttributeError):
            pass
    # Not SystemExit: the stdin reader thread may still be blocked in readline(), and a normal interpreter
    # shutdown then aborts the process ("could not acquire lock ... at interpreter shutdown").
    os._exit(code)
