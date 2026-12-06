"""Versioned JSON config. Stores only user diffs, written atomically, keeps a .bak."""
from __future__ import annotations

import copy
import json
import logging
import math
import os
import re
import shutil
from pathlib import Path
from typing import Any, Callable

from .hotkey import parse_hotkey
from .lock import atomic_replace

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
        "mode": "floating",          # floating = no space reserved | fixed = AppBar: windows stop below the island
        "reserve_height": 48,        # logical pixels reserved at the top in fixed mode
    },
    "rescue": {
        "hotkey": "ctrl+alt+shift+f12",   # held by the watchdog: stops DockIsland and restores the taskbar; "" = off
    },
    "watchdog": {
        "enabled": True,
        "hung_seconds": 20,          # no heartbeat for this long = the app is frozen and gets ended
    },
}

# version N -> function upgrading data from N to N+1
MIGRATIONS: dict[int, Callable[[dict], dict]] = {
    0: lambda d: d,
}


def _enum(*allowed: str) -> Callable[[Any], Any]:
    def check(v: Any) -> Any:
        if v not in allowed:
            raise ValueError(f"must be one of {', '.join(allowed)}")
        return v
    return check


def _hex_color(v: Any) -> Any:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
        raise ValueError("must look like #RRGGBB")
    return v


def _hotkey(v: Any) -> Any:
    parse_hotkey(v)  # raises ValueError when unusable
    return v.strip().lower()


def _clamp(lo: float, hi: float) -> Callable[[Any], Any]:
    """Out-of-range numbers are clamped; NaN/Infinity (which json.loads accepts) are rejected."""
    def check(v: Any) -> Any:
        if isinstance(v, float) and not math.isfinite(v):  # ints never are NaN/inf (and isfinite(10**400) overflows)
            raise ValueError("must be a finite number")
        return type(v)(min(max(v, lo), hi))
    return check


# Value-range rules on top of the type check (dotted key -> normalizer; raises ValueError if unusable).
# language must stay in sync with i18n.STRINGS (tested).
CONSTRAINTS: dict[str, Callable[[Any], Any]] = {
    "language": _enum("vi", "en"),
    "theme.mode": _enum("dark", "light"),
    "theme.accent": _hex_color,
    "theme.radius_scale": _clamp(0.0, 2.0),
    "theme.motion_scale": _clamp(0.0, 3.0),
    "island.top_margin": _clamp(0, 400),
    "island.mode": _enum("floating", "fixed"),
    "island.reserve_height": _clamp(16, 200),
    "rescue.hotkey": _hotkey,
    "watchdog.hung_seconds": _clamp(10, 120),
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
            try:
                out[key] = CONSTRAINTS[here](user[key]) if here in CONSTRAINTS else user[key]
            except (ValueError, OverflowError) as e:
                log.warning("config: %s=%r is invalid (%s), using default", here, user[key], e)
                out[key] = copy.deepcopy(dflt)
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
        self._eff: dict | None = None  # cache of the merged config; reset whenever _user changes

    # ---- loading
    def _read(self, p: Path) -> dict:
        data = json.loads(p.read_text(encoding="utf-8-sig"))  # Notepad / PowerShell may add a BOM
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
                self._keep_copy_of_bad_file()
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
        if isinstance(version, bool) or not isinstance(version, int) or version < 0:
            version = 0
        if version > CURRENT_VERSION:
            log.warning("config version %s is newer than app (%s): read-only", version, CURRENT_VERSION)
            self.read_only = True
        else:
            while version < CURRENT_VERSION:
                step = MIGRATIONS.get(version)
                try:
                    if step is None:
                        raise LookupError(f"no migration from version {version}")
                    data = step(data)
                except Exception as e:  # noqa: BLE001
                    # A bug in a migration must not stop startup, and must not overwrite the user's file.
                    log.error("config migration from version %s failed (%s): read-only", version, e)
                    self.load_error = f"migration from version {version} failed: {e}"
                    self.read_only = True
                    break
                version += 1
        self._user = data
        self._eff = None

    def _keep_copy_of_bad_file(self) -> None:
        """The first save() after a failed load would overwrite the broken file: keep it for the user."""
        try:
            shutil.copy2(self.path, self.path.with_suffix(self.path.suffix + ".corrupt"))
        except OSError:
            pass

    # ---- access
    def _cached(self) -> dict:
        if self._eff is None:
            self._eff = _merge(DEFAULTS, self._user)
        return self._eff

    def effective(self) -> dict:
        return copy.deepcopy(self._cached())

    def get(self, dotted: str) -> Any:
        node: Any = self._cached()  # cached: the UI reads settings every tick, no re-merge/deepcopy each time
        for part in dotted.split("."):
            node = node[part]
        return copy.deepcopy(node) if isinstance(node, dict) else node

    def set(self, dotted: str, value: Any) -> None:
        parts = dotted.split(".")
        dflt: Any = DEFAULTS
        for p in parts:
            dflt = dflt[p]  # KeyError for unknown keys: intentional
        if isinstance(dflt, dict) or not _type_ok(dflt, value):
            raise TypeError(f"invalid value for {dotted}: {value!r}")
        if dotted in CONSTRAINTS:
            value = CONSTRAINTS[dotted](value)  # ValueError for unusable values, clamps numbers into range
        node = self._user
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = value
        self._user = _prune(self._user, DEFAULTS)
        self._eff = None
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
            try:
                self._read(self.path)
            except Exception:  # noqa: BLE001
                # The current file is broken (we may be running from the .bak): do not overwrite the good backup with it.
                log.warning("config file is unreadable: keeping the existing .bak untouched")
                self._keep_copy_of_bad_file()
            else:
                shutil.copy2(self.path, self.path.with_suffix(self.path.suffix + ".bak"))
        atomic_replace(tmp, self.path)
        self.last_written = data
