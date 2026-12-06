from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from . import __version__
from . import crash, crashloop
from .config import Config
from .journal import Journal, recover
from .lock import SingleInstance
from .log import setup_logging
from .paths import data_dir
from .platform import get_backend


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="dockisland")
    p.add_argument("--fake", action="store_true", help="use the fake backend (no OS changes)")
    p.add_argument("--safe", action="store_true", help="safe mode: defaults, no config writes (also: hold Shift)")
    p.add_argument("--diagnose", action="store_true", help="write a diagnostic zip and exit")
    p.add_argument("--config", type=Path, help="config file path (default: LOCALAPPDATA\\DockIsland\\config.json)")
    p.add_argument("--simulate-crash", action="store_true", help="test: write a journal entry, then die after 1.5 s")
    p.add_argument("--simulate-hang", action="store_true",
                   help="test: freeze the UI 3 s after start; the watchdog must end the process")
    p.add_argument("--wait-for-instance", type=float, default=0.0, metavar="SECONDS",
                   help="(internal) wait this long for a previous instance to exit; used by Restart")
    p.add_argument("--debug", action="store_true")
    p.add_argument("--version", action="version", version=__version__)
    args = p.parse_args(argv)
    setup_logging(args.debug)
    crash.enable_faulthandler()
    log = logging.getLogger(__name__)
    if (sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") == "offscreen"
            and not os.environ.get("DOCKISLAND_ALLOW_OFFSCREEN")):
        # leaked from tools\\test.cmd in the same console: the island would draw on an invisible screen
        log.warning("QT_QPA_PLATFORM=offscreen is set; ignoring it so the island is visible")
        os.environ.pop("QT_QPA_PLATFORM")
    backend = get_backend(fake=args.fake)
    config_path = args.config or (data_dir() / "config.json")

    if args.diagnose:
        from .diagnose import create_bundle

        print(f"Diagnostic bundle: {create_bundle(backend, config_path)}")
        return 0

    # One shell per user: two copies would both change the taskbar/work area and fight over the journal.
    instance = SingleInstance(data_dir())
    if not instance.acquire(wait=args.wait_for_instance):
        log.error("DockIsland is already running (lock %s); exiting", data_dir() / "instance.lock")
        print("DockIsland is already running (see its tray icon). Quit it from the tray menu first.", file=sys.stderr)
        return 3
    try:
        journal = Journal(data_dir() / "undo_journal.json")
        recovered = recover(journal, backend.undo)  # undo what a previous crash left behind, before anything else
        if recovered:
            log.warning("recovered %d pending change(s) from a previous run", recovered)

        # three starts in a row that never ended cleanly = something in our setup is crashing us: go safe once
        loop = False
        if backend.name != "fake" and not (args.simulate_crash or args.simulate_hang):
            try:
                loop = crashloop.register_start(data_dir())
            except Exception:  # noqa: BLE001  (a safety net must never be the thing that stops the app from starting)
                log.exception("crash-loop guard failed; continuing normally")
        safe = args.safe or backend.shift_held() or loop
        cfg = Config(config_path, read_only=safe)
        if safe:
            log.warning("SAFE MODE%s: ignoring config file, not writing settings", " (crash loop)" if loop else "")
        else:
            cfg.load()
            if cfg.load_error:
                log.error("config problem: %s", cfg.load_error)
        log.info("DockIsland %s, backend=%s", __version__, backend.name)
        from .app import run  # import Qt lazily so --version/--diagnose stay fast

        code = run(backend, cfg, safe, journal, args.simulate_crash, argv if argv is not None else sys.argv[1:],
                   simulate_hang=args.simulate_hang)
        try:
            crashloop.mark_clean_exit(data_dir())   # reached only when the Qt loop ended normally
        except Exception:  # noqa: BLE001
            log.exception("could not mark the clean exit")
        return code
    finally:
        instance.release()


if __name__ == "__main__":
    raise SystemExit(main())
