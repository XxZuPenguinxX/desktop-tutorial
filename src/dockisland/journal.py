"""Undo journal: before changing the system, record how to put it back.

Replayed at every startup (even in safe mode), by the watchdog (2B) and by restore_taskbar.cmd.
"""
from __future__ import annotations

import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)


class Journal:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _load(self) -> list[dict]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception as e:  # noqa: BLE001
            log.error("undo journal unreadable (%s); ignoring", e)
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
        os.replace(tmp, self.path)

    def pending(self) -> list[dict]:
        return self._load()

    def record(self, kind: str, data: dict[str, Any] | None = None) -> str:
        """Call BEFORE making the change. Returns an id to pass to clear() after a clean undo."""
        entry = {"id": uuid.uuid4().hex[:8], "kind": kind, "data": data or {}, "ts": time.time()}
        self._save(self._load() + [entry])
        log.info("journal: recorded %s %s", kind, entry["id"])
        return entry["id"]

    def clear(self, entry_id: str) -> None:
        self._save([e for e in self._load() if e.get("id") != entry_id])


def recover(journal: Journal, undo: Callable[[str, dict], bool]) -> int:
    """Undo pending changes, newest first. Entries that fail stay for the next attempt."""
    done = 0
    for e in reversed(journal.pending()):
        try:
            ok = bool(undo(e.get("kind", ""), e.get("data", {})))
        except Exception:  # noqa: BLE001
            log.exception("journal: undo of %s failed", e.get("kind"))
            ok = False
        if ok:
            journal.clear(e["id"])
            done += 1
            log.warning("journal: recovered %s (%s)", e.get("kind"), e.get("id"))
        else:
            log.error("journal: could not undo %s (%s); keeping entry", e.get("kind"), e.get("id"))
    return done
