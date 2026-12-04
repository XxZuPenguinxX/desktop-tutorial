from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from . import __version__
from .config import Config
from .log import setup_logging
from .paths import data_dir
from .platform import get_backend


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="dockisland")
    p.add_argument("--fake", action="store_true", help="use the fake backend (no OS changes)")
    p.add_argument("--safe", action="store_true", help="safe mode: defaults, no config writes (also: hold Shift)")
    p.add_argument("--diagnose", action="store_true", help="write a diagnostic zip and exit")
    p.add_argument("--config", type=Path, help="config file path (default: LOCALAPPDATA\\DockIsland\\config.json)")
    p.add_argument("--debug", action="store_true")
    p.add_argument("--version", action="version", version=__version__)
    args = p.parse_args(argv)
    setup_logging(args.debug)
    log = logging.getLogger(__name__)
    if sys.platform == "win32" and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        # leaked from tools\\test.cmd in the same console: the island would draw on an invisible screen
        log.warning("QT_QPA_PLATFORM=offscreen is set; ignoring it so the island is visible")
        os.environ.pop("QT_QPA_PLATFORM")
    backend = get_backend(fake=args.fake)
    config_path = args.config or (data_dir() / "config.json")

    if args.diagnose:
        from .diagnose import create_bundle

        print(f"Diagnostic bundle: {create_bundle(backend, config_path)}")
        return 0

    safe = args.safe or backend.shift_held()
    cfg = Config(config_path, read_only=safe)
    if safe:
        log.warning("SAFE MODE: ignoring config file, not writing settings")
    else:
        cfg.load()
        if cfg.load_error:
            log.error("config problem: %s", cfg.load_error)
    log.info("DockIsland %s, backend=%s", __version__, backend.name)
    from .app import run  # import Qt lazily so --version/--diagnose stay fast

    return run(backend, cfg, safe)


if __name__ == "__main__":
    raise SystemExit(main())
