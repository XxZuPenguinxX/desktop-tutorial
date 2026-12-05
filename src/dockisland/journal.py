"""Undo journal: before changing the system, record how to put it back.

Replayed at every startup (even in safe mode), by the watchdog (2B) and by tools\\restore_taskbar.cmd.

Rules (see docs/STATE.md):
- record() BEFORE the change; if recording fails the change must not happen.
- undo handlers must be idempotent: an entry may be replayed by several actors until it is cleared.
- an entry whose undo failed STAYS; nobody deletes the whole file "to be clean".
- read-modify-write happens under a cross-process lock, so the app and the watchdog cannot lose entries.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from .lock import FileLock, _process_lock, atomic_replace

log = logging.getLogger(__name__)


class JournalBusy(RuntimeError):
    """The journal lock could not be taken in time."""


class Journal:
    def __init__(self, path: Path, lock_timeout: float = 5.0) -> None:
        self.path = Path(path)
        self._lock = FileLock(self.path.with_name(self.path.name + ".lock"))
        self._timeout = lock_timeout

    # ---- file access
    def _read_entries(self) -> list[dict]:
        """Raises OSError if the file cannot be read right now, ValueError if its content is not a journal."""
        if not self.path.exists():
            return []
        data = json.loads(self.path.read_text(encoding="utf-8-sig"))  # -sig: tolerate a BOM
        if not isinstance(data, list):
            raise ValueError("top level must be a list")
        return [e for e in data if isinstance(e, dict) and "id" in e]

    def _load(self, strict: bool = False) -> list[dict]:
        """strict (used before rewriting the file): an unreadable file raises instead of being treated as empty,
        so a transient read error can never wipe entries."""
        try:
            return self._read_entries()
        except OSError as e:
            if strict:
                raise
            log.warning("undo journal temporarily unreadable (%s)", e)
            return []
        except (ValueError, RecursionError) as e:  # ValueError includes JSONDecodeError and UnicodeDecodeError
            # Never silently overwrite what we cannot parse: keep a copy so a human can still recover it.
            keep = self.path.with_name(self.path.name + ".corrupt")
            try:
                shutil.copy2(self.path, keep)
            except OSError:
                pass
            log.error("undo journal unreadable (%s); copy kept at %s", e, keep)
            return []

    def _save(self, entries: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not entries:
            self.path.unlink(missing_ok=True)
            return
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(entries, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        atomic_replace(tmp, self.path)

    def _modify(self, fn: Callable[[list[dict]], list[dict]]) -> None:
        with _process_lock:
            if not self._lock.acquire(self._timeout):
                raise JournalBusy(f"journal lock busy: {self._lock.path}")
            try:
                self._save(fn(self._load(strict=True)))
            finally:
                self._lock.release()

    # ---- API
    def pending(self) -> list[dict]:
        return self._load()  # replace is atomic, so reading without the lock is safe

    def record(self, kind: str, data: dict[str, Any] | None = None) -> str:
        """Call BEFORE making the change. Returns an id to pass to clear() after a clean undo.
        Raises (JournalBusy / OSError) if the entry could not be saved: then do NOT make the change."""
        entry_id = uuid.uuid4().hex[:8]
        entry = {"id": entry_id, "kind": kind, "data": data or {}, "ts": time.time()}
        self._modify(lambda entries: entries + [entry])
        log.info("journal: recorded %s %s", kind, entry_id)
        return entry_id

    def clear(self, entry_id: str) -> None:
        self._modify(lambda entries: [e for e in entries if e.get("id") != entry_id])


def recover(journal: Journal, undo: Callable[[str, dict], bool]) -> int:
    """Undo pending changes, newest first. Entries that fail stay for the next attempt."""
    done = 0
    for e in reversed(journal.pending()):
        try:
            ok = bool(undo(e.get("kind", ""), e.get("data", {})))
        except Exception:  # noqa: BLE001
            log.exception("journal: undo of %s failed", e.get("kind"))
            ok = False
        if not ok:
            log.error("journal: could not undo %s (%s); keeping entry", e.get("kind"), e.get("id"))
            continue
        try:
            journal.clear(e["id"])
        except Exception:  # noqa: BLE001  (undo is idempotent: it will simply run again next time)
            log.exception("journal: undone but could not clear %s", e.get("id"))
            continue
        done += 1
        log.warning("journal: recovered %s (%s)", e.get("kind"), e.get("id"))
    return done
