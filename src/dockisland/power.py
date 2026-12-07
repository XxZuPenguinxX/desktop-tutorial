"""Power actions of the island menu (sleep, lock, restart, shut down, sign out). Pure helpers, tested on any OS."""
from __future__ import annotations

import logging
from typing import Callable

log = logging.getLogger(__name__)

POWER_KINDS = ("sleep", "lock", "restart", "shutdown", "signout")
NEEDS_CONFIRM = frozenset({"restart", "shutdown", "signout"})   # one mis-click must not end the user's session

_SHUTDOWN_ARGS = {
    "restart": ["shutdown", "/r", "/t", "0"],     # no /f: programs with unsaved work still get to object
    "shutdown": ["shutdown", "/s", "/t", "0"],
    "signout": ["shutdown", "/l"],
}


def shutdown_args(kind: str) -> list[str] | None:
    """Command line of the kinds that go through shutdown.exe; None for the others."""
    args = _SHUTDOWN_ARGS.get(kind)
    return list(args) if args else None


def run_power(kind: str, backend, confirm: Callable[[str], bool]) -> bool:
    """Ask first when it ends the session, then let the backend do it. True = the action was started."""
    if kind not in POWER_KINDS:
        log.error("unknown power action %r", kind)
        return False
    if kind in NEEDS_CONFIRM and not confirm(kind):
        log.info("power action %s cancelled by the user", kind)
        return False
    log.warning("power action: %s", kind)
    return bool(backend.power_action(kind))
