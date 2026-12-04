"""Crash handling: report file + dialog shown by a separate process (this one may be broken)."""
from __future__ import annotations

import faulthandler
import logging
import os
import platform
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path

from . import __version__
from .diagnose import sanitize
from .paths import data_dir, log_dir

log = logging.getLogger(__name__)
_reported = False
_fh_file = None


def enable_faulthandler() -> None:
    """Native crashes (Qt, DLL) leave a Python traceback in faulthandler.log."""
    global _fh_file
    try:
        _fh_file = open(log_dir() / "faulthandler.log", "a", encoding="utf-8")  # noqa: SIM115
        faulthandler.enable(_fh_file, all_threads=True)
    except Exception:  # noqa: BLE001
        log.exception("faulthandler not enabled")


def crashes_dir() -> Path:
    d = data_dir() / "crashes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_report(exc_type, exc, tb) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = crashes_dir() / f"crash-{stamp}.txt"
    text = (
        f"DockIsland {__version__}\nPython {sys.version.split()[0]}\nOS: {platform.platform()}\n\n"
        + "".join(traceback.format_exception(exc_type, exc, tb))
    )
    path.write_text(sanitize(text), encoding="utf-8")
    return path


def spawn_dialog(report: Path) -> None:
    if os.environ.get("DOCKISLAND_NO_DIALOG"):
        return
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    subprocess.Popen([sys.executable, "-m", "dockisland.crashdialog", str(report), str(os.getpid())],  # noqa: S603
                     creationflags=flags, close_fds=True)


def handle(exc_type, exc, tb) -> Path | None:
    """Only the first exception per run opens a dialog (a repeating error must not spam windows)."""
    global _reported
    if _reported:
        return None
    _reported = True
    try:
        report = write_report(exc_type, exc, tb)
        spawn_dialog(report)
        return report
    except Exception:  # noqa: BLE001
        log.exception("crash report failed")
        return None
