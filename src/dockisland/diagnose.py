"""`--diagnose`: bundle logs + sanitized config + system info into one zip to send to the developer."""
from __future__ import annotations

import getpass
import platform
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from . import __version__
from .paths import data_dir, log_dir
from .platform import PlatformBackend


def sanitize(text: str) -> str:
    """Remove the user's name and home path from text."""
    out = text.replace(str(Path.home()), "<HOME>")
    try:
        user = getpass.getuser()
        if user:
            out = out.replace(user, "<USER>")
    except Exception:  # noqa: BLE001
        pass
    return out


def collect_info(backend: PlatformBackend) -> str:
    lines = [
        f"DockIsland {__version__}",
        f"Python {sys.version.split()[0]} ({platform.architecture()[0]})",
        f"OS: {platform.platform()}",
        f"Backend: {backend.name}",
    ]
    try:
        import PySide6
        from PySide6.QtCore import qVersion

        lines.append(f"PySide6 {PySide6.__version__}, Qt {qVersion()}")
    except Exception as e:  # noqa: BLE001
        lines.append(f"PySide6: unavailable ({e})")
    for m in backend.monitors():
        g, w = m.geometry, m.work_area
        lines.append(f"Monitor {m.id}: {g.w}x{g.h} at ({g.x},{g.y}), work {w.w}x{w.h}, "
                     f"scale {m.scale}, primary={m.primary}")
    bat = backend.battery()
    lines.append(f"Battery: {bat.percent}% charging={bat.charging}" if bat else "Battery: none")
    lines.append(f"Fullscreen app active: {backend.fullscreen_app_active()}")
    return "\n".join(lines) + "\n"


def create_bundle(backend: PlatformBackend, config_path: Path, out_dir: Path | None = None) -> Path:
    out_dir = out_dir or data_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    zpath = out_dir / f"dockisland-diagnose-{stamp}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("info.txt", sanitize(collect_info(backend)))
        if config_path.exists():
            z.writestr("config.json", sanitize(config_path.read_text(encoding="utf-8", errors="replace")))
        for lf in sorted(log_dir().glob("dockisland.log*")):
            z.writestr(f"logs/{lf.name}", sanitize(lf.read_text(encoding="utf-8", errors="replace")))
    return zpath
