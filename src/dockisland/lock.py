"""Cross-process locks that the OS releases when the process dies (even on a crash or kill).

Used for: single instance (non-blocking) and journal read-modify-write (short blocking wait).
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)


class FileLock:
    """Exclusive lock on one byte of a file. Not re-entrant: never nest on the same path."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._fd: int | None = None

    @property
    def held(self) -> bool:
        return self._fd is not None

    def _try_lock(self, fd: int) -> bool:
        try:
            if sys.platform == "win32":
                import msvcrt

                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def acquire(self, timeout: float = 0.0) -> bool:
        """Try to take the lock, retrying for `timeout` seconds. Returns False if someone else holds it."""
        if self._fd is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            if self._try_lock(fd):
                self._fd = fd
                return True
            if time.monotonic() >= deadline:
                os.close(fd)
                return False
            time.sleep(0.02)

    def release(self) -> None:
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt

                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            os.close(fd)

    def __enter__(self) -> "FileLock":
        return self

    def __exit__(self, *_: object) -> None:
        self.release()


class SingleInstance:
    """Only one DockIsland per user. Two shells reordering the taskbar/work area would fight each other.

    The lock dies with the process, so a crash never leaves a stale lock. The PID file lets
    tools\\restore_taskbar.cmd find the process; it is only a hint (the script re-checks the command line).
    """

    def __init__(self, directory: Path) -> None:
        self.dir = Path(directory)
        self._lock = FileLock(self.dir / "instance.lock")
        self.pid_file = self.dir / "dockisland.pid"

    def acquire(self, wait: float = 0.0) -> bool:
        try:
            if not self._lock.acquire(timeout=wait):
                return False
        except OSError as e:
            # Cannot even open the lock file (permissions?). The journal lock lives next to it and would fail
            # too, so no taskbar change can happen; better a running island than a silent startup crash.
            log.error("single-instance lock unavailable (%s); continuing without it", e)
            return True
        try:
            self.pid_file.write_text(str(os.getpid()), encoding="ascii")
        except OSError as e:
            log.warning("could not write pid file: %s", e)
        return True

    def release(self) -> None:
        if not self._lock.held:
            return
        try:
            if self.pid_file.read_text(encoding="ascii").strip() == str(os.getpid()):
                self.pid_file.unlink(missing_ok=True)
        except OSError:
            pass
        self._lock.release()


_process_lock = threading.Lock()  # FileLock is per file description; serialize threads of this process too


def atomic_replace(src: Path, dst: Path, attempts: int = 8) -> None:
    """os.replace with retries: on Windows another process (watcher, antivirus, indexer) that has the
    destination open makes replace fail for a few milliseconds."""
    for i in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == attempts - 1 or sys.platform != "win32":
                raise
            time.sleep(0.02 * (i + 1))
