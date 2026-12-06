"""App side of the watchdog link: starts the process and talks to it without ever blocking the GUI thread.

Writes go through a small queue and a writer thread: if the watchdog stops reading (it is stuck), only that thread
waits, never the island."""
from __future__ import annotations

import json
import logging
import queue
import subprocess
import sys
import threading
from typing import Callable

log = logging.getLogger(__name__)

CREATE_NO_WINDOW = 0x08000000


def build_args(app_pid: int, hung_seconds: float, hotkey: str, lang: str, debug: bool = False,
               fake_os: str | None = None) -> list[str]:
    args = [sys.executable, "-m", "dockisland.watchdog", "--app-pid", str(app_pid),
            "--hung-seconds", str(hung_seconds), "--lang", lang]
    if hotkey:
        args += ["--hotkey", hotkey]
    if debug:
        args.append("--debug")
    if fake_os:
        args += ["--fake-os", fake_os]
    return args


class WatchdogClient:
    def __init__(self, on_dead: Callable[[str], None] | None = None) -> None:
        self._on_dead = on_dead      # called ONCE, from any thread, when the watchdog vanished unexpectedly
        self._proc: subprocess.Popen | None = None
        self._q: queue.Queue[bytes | None] = queue.Queue(maxsize=256)
        self._writer: threading.Thread | None = None
        self._stopping = False
        self._dead = False
        self._lock = threading.Lock()

    @property
    def alive(self) -> bool:
        return self._proc is not None and not self._dead and not self._stopping and self._proc.poll() is None

    def start(self, args: list[str]) -> bool:
        try:
            self._proc = subprocess.Popen(  # noqa: S603
                args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0, close_fds=True)
        except OSError as e:
            log.error("could not start the watchdog: %s", e)
            return False
        self._writer = threading.Thread(target=self._write_loop, name="watchdog-writer", daemon=True)
        self._writer.start()
        self.send({"cmd": "hb"})
        log.info("watchdog started (pid %s)", self._proc.pid)
        return True

    # ---- commands (never block)
    def send(self, obj: dict) -> bool:
        if self._proc is None or self._stopping or self._dead:
            return False
        try:
            self._q.put_nowait((json.dumps(obj, separators=(",", ":")) + "\n").encode("ascii"))
        except queue.Full:
            log.warning("watchdog queue full; dropped %r", obj.get("cmd"))
            return False
        return True

    def heartbeat(self) -> None:
        self.send({"cmd": "hb"})
        self.check()

    def reserve(self, monitor: str, height: int) -> bool:
        return self.send({"cmd": "reserve", "monitor": monitor, "height": int(height)})

    def release(self) -> bool:
        return self.send({"cmd": "release"})

    def check(self) -> None:
        """Cheap liveness poll (GUI thread, from the heartbeat timer)."""
        p = self._proc
        if p is not None and not self._stopping and p.poll() is not None:
            self._report_dead(f"exited with code {p.returncode}")
            self._close_stdin()

    # ---- internals
    def _report_dead(self, reason: str) -> None:
        with self._lock:
            if self._dead or self._stopping:
                return
            self._dead = True
        log.error("watchdog is gone: %s", reason)
        if self._on_dead is not None:
            try:
                self._on_dead(reason)
            except Exception:  # noqa: BLE001
                log.exception("on_dead handler failed")

    def _write_loop(self) -> None:
        assert self._proc is not None and self._proc.stdin is not None
        stdin = self._proc.stdin
        while True:
            data = self._q.get()
            if data is None:
                return
            try:
                stdin.write(data)
                stdin.flush()
            except (OSError, ValueError) as e:  # BrokenPipeError is an OSError; ValueError = already closed
                self._report_dead(f"pipe: {e}")
                self._close_stdin()
                return

    def _close_stdin(self) -> None:
        """Close the pipe without ever raising: closing flushes, and flushing into a dead pipe raises."""
        try:
            if self._proc is not None and self._proc.stdin is not None:
                self._proc.stdin.close()
        except (OSError, ValueError):
            pass

    def stop(self, timeout: float = 3.0) -> int | None:
        """Clean shutdown: queued commands first, then bye. Returns the exit code, None if it had to be killed."""
        p = self._proc
        if p is None:
            return None
        with self._lock:
            already = self._stopping
            self._stopping = True
        if already:
            return p.poll()
        try:
            self._q.put_nowait(b'{"cmd":"bye"}\n')
            self._q.put_nowait(None)
        except queue.Full:
            pass
        if self._writer is not None:
            self._writer.join(timeout=1.0)
        if self._writer is not None and self._writer.is_alive():
            p.kill()  # the writer is stuck on a pipe nobody reads: the watchdog is stuck too
        else:
            self._close_stdin()
        try:
            return p.wait(timeout)
        except subprocess.TimeoutExpired:
            log.warning("watchdog did not exit in %.0f s; killing it", timeout)
            p.kill()
            p.wait()
            self._close_stdin()
            return None
