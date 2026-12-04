from __future__ import annotations

import logging
import os
import signal
import sys

from PySide6.QtCore import QCoreApplication, QEvent, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from .bridge import Bridge
from .config import Config
from .configservice import ConfigService
from .paths import qml_dir
from .platform import PlatformBackend
from .theme import ThemeTokens

log = logging.getLogger(__name__)


class Services:
    """Keeps everything alive for the engine's lifetime."""

    def __init__(self, engine, bridge, theme, cfgsvc):
        self.engine, self.bridge, self.theme, self.cfgsvc = engine, bridge, theme, cfgsvc

    def close(self) -> None:
        """Tear the UI down before the Python objects it binds to (avoids 'of null' errors on exit)."""
        for obj in self.engine.rootObjects():
            obj.setProperty("visible", False)
        self.engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def build_engine(app: QGuiApplication, backend: PlatformBackend, config: Config,
                 safe_mode: bool = False) -> Services:
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(qml_dir()))
    theme = ThemeTokens(config)
    bridge = Bridge(backend, config, safe_mode)
    cfgsvc = ConfigService(config)

    def on_changed() -> None:
        theme.refresh()
        bridge.config_changed()

    cfgsvc.changed.connect(on_changed)
    ctx = engine.rootContext()
    ctx.setContextProperty("Theme", theme)
    ctx.setContextProperty("bridge", bridge)
    engine.load(QUrl.fromLocalFile(str(qml_dir() / "Main.qml")))
    if not engine.rootObjects():
        raise RuntimeError("QML failed to load (see log)")
    return Services(engine, bridge, theme, cfgsvc)


def run(backend: PlatformBackend, config: Config, safe_mode: bool = False) -> int:
    os.environ.setdefault("QT_LOGGING_RULES", "qt.text.font.db=false")  # Qt no longer ships fonts; Windows has its own
    app = QGuiApplication(sys.argv)
    # Ctrl+C quits cleanly (Python handles the signal on the next 1 s bridge tick)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    app.setApplicationName("DockIsland")
    svc = build_engine(app, backend, config, safe_mode)
    svc.bridge.start()
    root = svc.engine.rootObjects()[0]
    log.info("island window: visible=%s x=%s y=%s w=%s h=%s; screens=%s", root.property("visible"),
             root.property("x"), root.property("y"), root.property("width"), root.property("height"),
             [(s.name(), s.geometry().getRect(), s.devicePixelRatio()) for s in app.screens()])
    log.info("started with backend=%s safe=%s", backend.name, safe_mode)
    code = app.exec()
    svc.close()
    return code
