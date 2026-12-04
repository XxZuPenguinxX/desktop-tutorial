"""Versioned JSON config. Stores only user diffs, written atomically, keeps a .bak."""
from __future__ import annotations

import copy
import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)

CURRENT_VERSION = 1

DEFAULTS: dict[str, Any] = {
    "language": "vi",
    "theme": {
        "mode": "dark",              # dark | light
        "accent": "#D0BCFF",
        "radius_scale": 1.0,
        "motion_scale": 1.0,         # multiplies animation durations
        "reduce_motion": False,      # true => no animations
    },
    "island": {
        "show_battery": True,
        "show_seconds": False,
        "clock_24h": True,
        "monitor": "primary",        # primary | 1, 2, ... (left to right) | screen name
        "top_margin": 8,             # pixels below the top edge of the screen
    },
}

# version N -> function upgrading data from N to N+1
MIGRATIONS: dict[int, Callable[[dict], dict]] = {
    0: lambda d: d,
}


def _type_ok(default: Any, value: Any) -> bool:
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, float):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, type(default))


def _merge(defaults: dict, user: dict, path: str = "") -> dict:
    out: dict[str, Any] = {}
    for key, dflt in defaults.items():
        here = f"{path}{key}"
        if key not in user:
            out[key] = copy.deepcopy(dflt)
        elif isinstance(dflt, dict):
            if isinstance(user[key], dict):
                out[key] = _merge(dflt, user[key], here + ".")
            else:
                log.warning("config: %s should be an object, using default", here)
                out[key] = copy.deepcopy(dflt)
        elif _type_ok(dflt, user[key]):
            out[key] = user[key]
        else:
            log.warning("config: %s has wrong type (%r), using default", here, user[key])
            out[key] = copy.deepcopy(dflt)
    return out


def _prune(user: dict, defaults: dict) -> dict:
    out: dict[str, Any] = {}
    for key, val in user.items():
        if key in defaults and isinstance(defaults[key], dict) and isinstance(val, dict):
            sub = _prune(val, defaults[key])
            if sub:
                out[key] = sub
        elif key in defaults and val == defaults[key]:
            continue
        else:
            out[key] = val  # includes unknown keys (forward compatibility)
    return out


class Config:
    def __init__(self, path: Path, read_only: bool = False) -> None:
        self.path = Path(path)
        self.read_only = read_only
        self._user: dict[str, Any] = {}
        self.load_error: str | None = None
        self.last_written: bytes | None = None

    # ---- loading
    def _read(self, p: Path) -> dict:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level must be an object")
        return data

    def load(self) -> None:
        self.load_error = None
        data: dict | None = None
        if self.path.exists():
            try:
                data = self._read(self.path)
            except Exception as e:  # noqa: BLE001
                self.load_error = f"{self.path.name}: {e}"
                log.error("config unreadable (%s); trying backup", e)
                bak = self.path.with_suffix(self.path.suffix + ".bak")
                if bak.exists():
                    try:
                        data = self._read(bak)
                        log.warning("config restored from backup")
                    except Exception as e2:  # noqa: BLE001
                        log.error("backup unreadable too (%s); using defaults", e2)
        if data is None:
            data = {}
        version = data.pop("version", 0)
        if not isinstance(version, int):
            version = 0
        if version > CURRENT_VERSION:
            log.warning("config version %s is newer than app (%s): read-only", version, CURRENT_VERSION)
            self.read_only = True
        else:
            while version < CURRENT_VERSION:
                data = MIGRATIONS[version](data)
                version += 1
        self._user = data

    # ---- access
    def effective(self) -> dict:
        return _merge(DEFAULTS, self._user)

    def get(self, dotted: str) -> Any:
        node: Any = self.effective()
        for part in dotted.split("."):
            node = node[part]
        return node

    def set(self, dotted: str, value: Any) -> None:
        parts = dotted.split(".")
        dflt: Any = DEFAULTS
        for p in parts:
            dflt = dflt[p]  # KeyError for unknown keys: intentional
        if isinstance(dflt, dict) or not _type_ok(dflt, value):
            raise TypeError(f"invalid value for {dotted}: {value!r}")
        node = self._user
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = value
        self._user = _prune(self._user, DEFAULTS)
        self.save()

    # ---- saving
    def save(self) -> None:
        if self.read_only:
            return
        payload = {"version": CURRENT_VERSION, **self._user}
        text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        data = text.encode("utf-8")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if self.path.exists():
            shutil.copy2(self.path, self.path.with_suffix(self.path.suffix + ".bak"))
        os.replace(tmp, self.path)
        self.last_written = data
