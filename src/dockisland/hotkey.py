"""Parse hotkey specs such as "ctrl+alt+shift+f12" (pure, shared by config validation and the watchdog)."""
from __future__ import annotations

import re

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
_MODS = {"alt": MOD_ALT, "ctrl": MOD_CONTROL, "shift": MOD_SHIFT, "win": MOD_WIN}


def parse_hotkey(spec: str) -> tuple[int, int] | None:
    """Return (modifiers, virtual-key code), or None for an empty spec (= hotkey disabled).
    Raises ValueError for anything else that is not usable. At least one of ctrl/alt/win is required:
    a global hotkey made of Shift + letter would hijack ordinary typing."""
    spec = (spec or "").strip().lower()
    if not spec:
        return None
    parts = [p.strip() for p in spec.split("+")]
    key, mods = parts[-1], parts[:-1]
    if not mods or any(m not in _MODS for m in mods) or len(set(mods)) != len(mods):
        raise ValueError("write it like ctrl+alt+shift+f12")
    flags = 0
    for m in mods:
        flags |= _MODS[m]
    if not flags & (MOD_CONTROL | MOD_ALT | MOD_WIN):
        raise ValueError("needs ctrl, alt or win")
    fn = re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", key)
    if fn:
        vk = 0x70 + int(fn.group(1)) - 1
    elif re.fullmatch(r"[a-z0-9]", key):
        vk = ord(key.upper())
    else:
        raise ValueError("the last part must be f1-f24, a letter or a digit")
    return flags | MOD_NOREPEAT, vk
