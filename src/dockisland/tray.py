"""System tray: Report bug / Restart / Safe mode / Quit. Skipped quietly when no tray exists."""
from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from . import i18n
from .power import POWER_KINDS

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
               fixed_checked: bool = False, on_power: Callable[[str], None] | None = None) -> QMenu:
    """One menu shared by the tray icon and the island's right-click.
    on_fixed (optional): adds a checkbox "reserve space for the island"; it receives the new state.
    on_power (optional): adds a "Power" submenu (sleep, lock, restart, shut down, sign out); it receives the kind."""
    menu = QMenu()

    def add(key: str, cb: Callable) -> None:
        act = QAction(i18n.tr(lang, key), menu)
        act.setObjectName(key)
        if key == "tray_fixed":
            act.setCheckable(True)
            act.setChecked(fixed_checked)
            act.triggered.connect(lambda checked, cb=cb: cb(bool(checked)))   # always hand over the new state
        else:
            act.triggered.connect(cb)
        menu.addAction(act)

    add("tray_report", on_report)
    add("tray_restart", on_restart)
    add("tray_safe", on_safe)
    if on_fixed is not None:
        add("tray_fixed", on_fixed)
    if on_power is not None:
        menu.addSeparator()
        sub = menu.addMenu(i18n.tr(lang, "tray_power"))
        sub.setObjectName("tray_power")
        for kind in POWER_KINDS:
            act = QAction(i18n.tr(lang, f"power_{kind}"), sub)
            act.setObjectName(f"power_{kind}")
            act.triggered.connect(lambda checked=False, k=kind: on_power(k))
            sub.addAction(act)
        menu.addSeparator()
    add("tray_quit", on_quit)
    return menu


def confirm_power(lang: str, kind: str) -> bool:
    """Modal "are you sure" box for actions that end the session. Defaults to No; always on top."""
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox(QMessageBox.Icon.Warning, "DockIsland", i18n.tr(lang, f"power_{kind}_ask"),
                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    box.setObjectName("power_confirm")
    box.button(QMessageBox.StandardButton.Yes).setText(i18n.tr(lang, "btn_yes"))
    box.button(QMessageBox.StandardButton.No).setText(i18n.tr(lang, "btn_no"))
    box.setDefaultButton(QMessageBox.StandardButton.No)
    box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    return box.exec() == QMessageBox.StandardButton.Yes


def setup_tray(parent, menu: QMenu) -> QSystemTrayIcon | None:
    if not QSystemTrayIcon.isSystemTrayAvailable():
        log.info("no system tray available; skipping tray icon")
        return None
    tray = QSystemTrayIcon(make_icon(), parent)
    tray.setContextMenu(menu)
    tray.setToolTip("DockIsland")
    tray.show()
    return tray
