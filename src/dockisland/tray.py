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
               on_quit: Callable) -> QMenu:
    """One menu shared by the tray icon and the island's right-click."""
    menu = QMenu()
    for key, cb in (("tray_report", on_report), ("tray_restart", on_restart),
                    ("tray_safe", on_safe), ("tray_quit", on_quit)):
        act = QAction(i18n.tr(lang, key), menu)
        act.setObjectName(key)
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
