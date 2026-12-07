from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import time

from PySide6.QtCore import QCoreApplication, QEvent, QTimer, QUrl
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication

from .bridge import Bridge
from .config import Config
from .configservice import ConfigService
from .journal import Journal
from .placement import IslandPlacer
from .paths import qml_dir
from .platform import PlatformBackend
from .power import run_power
from .sigwake import SignalWake
from .supervisor import Supervisor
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
        if a in ("--safe", "--simulate-crash", "--simulate-hang", "--fake"):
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
        simulate_crash: bool = False, argv: list[str] | None = None, simulate_hang: bool = False) -> int:
    os.environ.setdefault("QT_LOGGING_RULES", "qt.text.font.db=false")  # Qt no longer ships fonts; Windows has its own
    app = QApplication(sys.argv)
    # Ctrl+C quits cleanly. SignalWake wakes Qt when the signal arrives; if that cannot be set up, a 1 s timer
    # keeps the interpreter running Python code so the handler still gets its turn.
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    sigwake = SignalWake()
    if not sigwake.start():
        pump = QTimer(app)
        pump.setInterval(1000)
        pump.timeout.connect(lambda: None)
        pump.start()
    app.setApplicationName("DockIsland")
    app.setQuitOnLastWindowClosed(False)
    svc = build_engine(app, backend, config, safe_mode)
    svc.bridge.start()
    argv = argv or []

    from .report import run_report
    from PySide6.QtGui import QCursor
    from .tray import build_menu, confirm_power, setup_tray

    def restart(safe: bool) -> None:
        spawn_self(argv, safe, fake=backend.name == "fake")  # the lock is released when this process exits
        app.quit()

    # The watchdog is a separate process that undoes our changes if we crash or freeze, and holds the rescue
    # hotkey. DOCKISLAND_FAKE_WATCHDOG=<file> runs it with a fake OS layer (tests and development off Windows).
    tray = None
    fake_wd = os.environ.get("DOCKISLAND_FAKE_WATCHDOG") if backend.name == "fake" else None
    sup: Supervisor | None = None
    if journal is not None and config.get("watchdog.enabled") and (backend.name == "windows" or fake_wd):
        sup = Supervisor(backend, config, journal, lambda: placer.current_screen,
                         notify=lambda msg: tray.showMessage("DockIsland", msg) if tray is not None else None,
                         debug=log.isEnabledFor(logging.DEBUG), fake_os=fake_wd)

    if sup is None and config.get("island.mode") == "fixed":
        log.warning("island.mode=fixed needs the watchdog (Windows, watchdog.enabled=true): staying floating")

    def set_fixed(checked: bool) -> None:
        svc.cfgsvc.set("island.mode", "fixed" if checked else "floating")

    def on_power(kind: str) -> None:
        run_power(kind, backend, lambda k: confirm_power(config.get("language"), k))

    menu = build_menu(config.get("language"), lambda: run_report(backend, config.path),
                      lambda: restart(False), lambda: restart(True), app.quit,
                      on_fixed=set_fixed if (sup is not None and not safe_mode) else None,
                      fixed_checked=config.get("island.mode") == "fixed", on_power=on_power)

    def sync_menu() -> None:  # the file may have been edited by hand
        act = menu.findChild(QAction, "tray_fixed")
        if act is not None:
            act.setChecked(config.get("island.mode") == "fixed")

    svc.cfgsvc.changed.connect(sync_menu)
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

    def on_system_event(kind: str) -> None:
        if kind == "taskbar_created":      # Explorer restarted: our window may have lost its topmost state
            QTimer.singleShot(500, prepare_window)
        else:                              # woke from sleep / clock changed: shown time, battery, fullscreen are stale
            QTimer.singleShot(1000, svc.bridge.refresh)

    backend.start_system_events(on_system_event)
    if sup is not None:
        placer.placed.connect(sup.apply)   # every placement re-asserts (or releases) the AppBar
        if not sup.start():
            log.error("watchdog could not be started; island.mode=fixed will not reserve space")
    placer.apply()
    prepare_window()
    log.info("island window: visible=%s x=%s y=%s w=%s h=%s; screens=%s", root.property("visible"),
             root.property("x"), root.property("y"), root.property("width"), root.property("height"),
             [(s.name(), s.geometry().getRect(), s.devicePixelRatio()) for s in app.screens()])
    if simulate_crash and journal is not None:
        journal.record("test.noop", {"note": "simulated crash"})
        log.warning("SIMULATED CRASH in 1.5 s (journal entry written)")
        QTimer.singleShot(1500, lambda: os._exit(99))
    if simulate_hang:
        log.warning("SIMULATED HANG in 3 s: the watchdog should end this process after watchdog.hung_seconds")
        QTimer.singleShot(3000, lambda: time.sleep(3600))
    log.info("started with backend=%s safe=%s tray=%s", backend.name, safe_mode, tray is not None)
    code = app.exec()
    for step in (svc.bridge.stop, backend.stop_system_events, sigwake.stop):
        try:                                   # one failing step must not skip releasing the AppBar below
            step()
        except Exception:  # noqa: BLE001
            log.exception("shutdown step failed: %s", getattr(step, "__qualname__", step))
    if sup is not None:
        sup.shutdown()
    if tray is not None:
        tray.hide()
    svc.close()
    return code
