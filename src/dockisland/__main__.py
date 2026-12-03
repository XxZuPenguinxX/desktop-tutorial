from __future__ import annotations

import argparse
import logging

from . import __version__
from .log import setup_logging
from .platform import get_backend


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="dockisland")
    p.add_argument("--fake", action="store_true", help="use the fake backend (no OS changes)")
    p.add_argument("--debug", action="store_true")
    p.add_argument("--version", action="version", version=__version__)
    args = p.parse_args(argv)
    setup_logging(args.debug)
    backend = get_backend(fake=args.fake)
    logging.getLogger(__name__).info("DockIsland %s, backend=%s", __version__, backend.name)
    from .app import run  # import Qt lazily so --version stays fast

    return run(backend)


if __name__ == "__main__":
    raise SystemExit(main())
