from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys

from PySide6.QtCore import QCoreApplication, QEvent, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication

from .bridge import Bridge
from .config import Config
from .configservice import ConfigService
from .journal import Journal
from .placement import IslandPlacer
from .paths import qml_dir
from .platform import PlatformBackend
from .theme import ThemeTokens

log = logging.getLogger(__name__)


class Services:
    """Keeps everything alive for the engine's lifetime."""

    def __init__(self, engine, bridge, theme, cfgsvc):
        self.engine, self.bridge, self.theme, self.cfgsvc = engine, bridge, theme, cfgsvc
        self.placer = None  # set by run() once the window exists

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


def build_spawn_args(argv: list[str], safe: bool, fake: bool, wait: float = 8.0) -> list[str]:
    """Command line for a fresh copy. The new process waits (up to `wait` s) for this one to release the
    single-instance lock. --fake is kept even if argv lost it: a fake session must never restart as the real one."""
    keep: list[str] = []
    skip_next = False
    for a in argv:
        if skip_next:
            skip_next = False
            continue
        if a in ("--safe", "--simulate-crash", "--fake"):
            continue
        if a == "--wait-for-instance":
            skip_next = True
            continue
        if a.startswith("--wait-for-instance="):
            continue
        keep.append(a)
    if fake:
        keep.append("--fake")
    if safe:
        keep.append("--safe")
    return [sys.executable, "-m", "dockisland", *keep, "--wait-for-instance", str(wait)]


def spawn_self(argv: list[str], safe: bool, fake: bool = False) -> None:
    """Start a fresh copy (used by tray Restart / Safe mode)."""
    subprocess.Popen(build_spawn_args(argv, safe, fake), close_fds=True)  # noqa: S603


def run(backend: PlatformBackend, config: Config, safe_mode: bool = False, journal: Journal | None = None,
        simulate_crash: bool = False, argv: list[str] | None = None) -> int:
    os.environ.setdefault("QT_LOGGING_RULES", "qt.text.font.db=false")  # Qt no longer ships fonts; Windows has its own
    app = QApplication(sys.argv)
    # Ctrl+C quits cleanly (Python handles the signal on the next 1 s bridge tick)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    app.setApplicationName("DockIsland")
    app.setQuitOnLastWindowClosed(False)
    svc = build_engine(app, backend, config, safe_mode)
    svc.bridge.start()
    argv = argv or []

    from .report import run_report
    from PySide6.QtGui import QCursor
    from .tray import build_menu, setup_tray

    def restart(safe: bool) -> None:
        spawn_self(argv, safe, fake=backend.name == "fake")  # the lock is released when this process exits
        app.quit()

    menu = build_menu(config.get("language"), lambda: run_report(backend, config.path),
                      lambda: restart(False), lambda: restart(True), app.quit)
    tray = setup_tray(app, menu)
    svc.bridge.menuRequested.connect(lambda: menu.popup(QCursor.pos()))  # right-click on the island
    root = svc.engine.rootObjects()[0]
    placer = IslandPlacer(app, root, config)
    svc.placer = placer
    svc.cfgsvc.changed.connect(placer.apply)

    def prepare_window() -> None:
        if root.property("visible"):
            log.info("overlay: %s", backend.prepare_overlay_window(int(root.winId())))

    root.visibleChanged.connect(prepare_window)
    placer.apply()
    prepare_window()
    log.info("island window: visible=%s x=%s y=%s w=%s h=%s; screens=%s", root.property("visible"),
             root.property("x"), root.property("y"), root.property("width"), root.property("height"),
             [(s.name(), s.geometry().getRect(), s.devicePixelRatio()) for s in app.screens()])
    if simulate_crash and journal is not None:
        journal.record("test.noop", {"note": "simulated crash"})
        log.warning("SIMULATED CRASH in 1.5 s (journal entry written)")
        QTimer.singleShot(1500, lambda: os._exit(99))
    log.info("started with backend=%s safe=%s tray=%s", backend.name, safe_mode, tray is not None)
    code = app.exec()
    if tray is not None:
        tray.hide()
    svc.close()
    return code
