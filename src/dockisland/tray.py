"""System tray: Report bug / Restart / Safe mode / Quit. Skipped quietly when no tray exists."""
from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from . import i18n

log = logging.getLogger(__name__)


def make_icon() -> QIcon:
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#2B2930"))
    p.setPen(QColor("#D0BCFF"))
    p.drawRoundedRect(2, 10, 28, 12, 6, 6)
    p.end()
    return QIcon(pm)


def build_menu(lang: str, on_report: Callable, on_restart: Callable, on_safe: Callable,
               on_quit: Callable, on_fixed: Callable[[bool], None] | None = None,
               fixed_checked: bool = False) -> QMenu:
    """One menu shared by the tray icon and the island's right-click.
    on_fixed (optional): adds a checkbox "reserve space for the island"; it receives the new state."""
    menu = QMenu()
    items: list[tuple[str, Callable]] = [("tray_report", on_report), ("tray_restart", on_restart),
                                         ("tray_safe", on_safe)]
    if on_fixed is not None:
        items.append(("tray_fixed", on_fixed))
    items.append(("tray_quit", on_quit))
    for key, cb in items:
        act = QAction(i18n.tr(lang, key), menu)
        act.setObjectName(key)
        if key == "tray_fixed":
            act.setCheckable(True)
            act.setChecked(fixed_checked)
            act.triggered.connect(lambda checked, cb=cb: cb(bool(checked)))   # always hand over the new state
        else:
            act.triggered.connect(cb)
        menu.addAction(act)
    return menu


def setup_tray(parent, menu: QMenu) -> QSystemTrayIcon | None:
    if not QSystemTrayIcon.isSystemTrayAvailable():
        log.info("no system tray available; skipping tray icon")
        return None
    tray = QSystemTrayIcon(make_icon(), parent)
    tray.setContextMenu(menu)
    tray.setToolTip("DockIsland")
    tray.show()
    return tray
