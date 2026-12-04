"""Tiny separate process: shown when the main app crashed. Usage: python -m dockisland.crashdialog <report>"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QVBoxLayout

from . import i18n
from .config import Config
from .paths import data_dir
from .platform import get_backend
from .report import run_report


def stop_crashed_app(pid: int | None) -> None:
    """The crashed process may still be running (an exception in a Qt slot does not end it). Only one
    DockIsland may run, so stop it before starting the new one."""
    if not pid or pid == os.getpid():
        return
    try:
        os.kill(pid, signal.SIGTERM)  # TerminateProcess on Windows
    except OSError:
        pass  # already gone


def build_dialog(report: Path, lang: str, crashed_pid: int | None = None) -> QDialog:
    dlg = QDialog()
    dlg.setWindowTitle("DockIsland")
    lay = QVBoxLayout(dlg)
    label = QLabel(i18n.tr(lang, "crash_text"))
    label.setWordWrap(True)
    lay.addWidget(label)

    def add(key: str, slot) -> QPushButton:
        b = QPushButton(i18n.tr(lang, key))
        b.setObjectName(key)
        b.clicked.connect(slot)
        lay.addWidget(b)
        return b

    def restart(safe: bool) -> None:
        stop_crashed_app(crashed_pid)
        args = [sys.executable, "-m", "dockisland", "--wait-for-instance", "8"] + (["--safe"] if safe else [])
        subprocess.Popen(args, close_fds=True)  # noqa: S603
        dlg.accept()

    add("crash_report", lambda: (run_report(get_backend(), data_dir() / "config.json"),
                                 QDesktopServices.openUrl(QUrl.fromLocalFile(str(report.parent)))))
    add("crash_restart", lambda: restart(False))
    add("crash_safe", lambda: restart(True))
    add("crash_close", dlg.reject)
    return dlg


def main() -> int:
    report = Path(sys.argv[1]) if len(sys.argv) > 1 else data_dir() / "crashes"
    crashed_pid = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else None
    cfg = Config(data_dir() / "config.json", read_only=True)
    cfg.load()
    app = QApplication(sys.argv)
    dlg = build_dialog(report, cfg.get("language"), crashed_pid)
    dlg.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
