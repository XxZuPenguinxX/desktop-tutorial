"""Crash-loop guard: three starts in a row that never ended cleanly (within 5 minutes) mean the next start
goes to safe mode by itself, so a broken setting or module cannot trap the user in a restart loop."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from .lock import atomic_replace

log = logging.getLogger(__name__)

HISTORY_FILE = "run_history.json"
WINDOW_SECONDS = 300.0
LIMIT = 3
KEEP = 10


def _load(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return [e for e in data if isinstance(e, dict) and isinstance(e.get("t"), (int, float))] if isinstance(data, list) else []
    except (OSError, ValueError, RecursionError):
        return []


def _save(path: Path, entries: list[dict]) -> None:
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entries[-KEEP:]), encoding="utf-8")
        atomic_replace(tmp, path)
    except OSError as e:
        log.warning("could not save run history: %s", e)  # losing this only weakens the guard


def register_start(directory: Path, now: float | None = None) -> bool:
    """Record this start. True when the previous LIMIT starts all ended without a clean exit: start in safe mode.
    The history is reset when that happens, so the start after a safe-mode run is normal again."""
    path = Path(directory) / HISTORY_FILE
    now = time.time() if now is None else now
    recent = [e for e in _load(path) if 0 <= now - e["t"] <= WINDOW_SECONDS]
    loop = len(recent) >= LIMIT and all(not e.get("clean") for e in recent[-LIMIT:])
    if loop:
        log.error("crash loop: %d starts without a clean exit in %d s; starting in safe mode", LIMIT, int(WINDOW_SECONDS))
        recent = []
    _save(path, recent + [{"t": now, "clean": False}])
    return loop


def mark_clean_exit(directory: Path) -> None:
    path = Path(directory) / HISTORY_FILE
    entries = _load(path)
    if entries:
        entries[-1]["clean"] = True
        _save(path, entries)
