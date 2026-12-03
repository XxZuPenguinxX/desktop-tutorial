from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from .bridge import Bridge
from .paths import qml_dir
from .platform import PlatformBackend

log = logging.getLogger(__name__)


def build_engine(app: QGuiApplication, backend: PlatformBackend) -> tuple[QQmlApplicationEngine, Bridge]:
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(qml_dir()))
    bridge = Bridge(backend)
    engine.rootContext().setContextProperty("bridge", bridge)
    engine.load(QUrl.fromLocalFile(str(qml_dir() / "Main.qml")))
    if not engine.rootObjects():
        raise RuntimeError("QML failed to load (see log)")
    return engine, bridge


def run(backend: PlatformBackend) -> int:
    app = QGuiApplication(sys.argv)
    app.setApplicationName("DockIsland")
    engine, bridge = build_engine(app, backend)
    bridge.start()
    log.info("started with backend=%s", backend.name)
    return app.exec()
