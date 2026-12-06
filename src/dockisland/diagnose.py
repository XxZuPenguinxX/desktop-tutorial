"""`--diagnose`: bundle logs + sanitized config + system info into one zip to send to the developer."""
from __future__ import annotations

import getpass
import platform
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from . import __version__
from .paths import data_dir, log_dir
from .platform import PlatformBackend


def sanitize(text: str) -> str:
    """Remove the user's name and home path from text (any case, \\ / \\\\ separators).

    The bare user name is replaced only inside paths, or as a whole word when it is 4+ characters long:
    a short name such as "a" or "Zu" must not mangle ordinary words."""
    out = text
    home = str(Path.home())
    for variant in sorted({home, home.replace("\\", "/"), home.replace("\\", "\\\\")}, key=len, reverse=True):
        if variant:
            out = re.sub(re.escape(variant), "<HOME>", out, flags=re.IGNORECASE)
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001
        user = ""
    if user:
        name = re.escape(user)
        # ONE pass: a second pass would find "user" inside the "<USER>" we just wrote
        pattern = rf"(?<=[\\/]){name}(?=[\\/])" + (rf"|(?<!\w){name}(?!\w)" if len(user) >= 4 else "")
        out = re.sub(pattern, "<USER>", out, flags=re.IGNORECASE)
    return out


def _safe(label: str, fn) -> str:
    """Diagnostics must not fail because the thing being diagnosed is broken: record the error instead."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        return f"{label}: unavailable ({type(e).__name__}: {e})"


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
    def monitors() -> str:
        rows = []
        for m in backend.monitors():
            g, w = m.geometry, m.work_area
            rows.append(f"Monitor {m.id}: {g.w}x{g.h} at ({g.x},{g.y}), work {w.w}x{w.h}, "
                        f"scale {m.scale}, primary={m.primary}")
        return "\n".join(rows)

    def battery() -> str:
        bat = backend.battery()
        return f"Battery: {bat.percent}% charging={bat.charging}" if bat else "Battery: none"

    lines.append(_safe("Monitors", monitors))
    lines.append(_safe("Battery", battery))
    lines.append(_safe("Fullscreen", lambda: f"Fullscreen app active: {backend.fullscreen_app_active()}"))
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
        extra = [*sorted(log_dir().glob("dockisland.log*")), *sorted(log_dir().glob("watchdog.log*")),
                 log_dir() / "faulthandler.log",
                 data_dir() / "undo_journal.json", config_path.with_suffix(config_path.suffix + ".corrupt"),
                 *sorted((data_dir() / "crashes").glob("crash-*.txt"))[-3:]]
        for f in extra:
            try:
                if f.is_file():
                    z.writestr(f"{f.parent.name}/{f.name}", sanitize(f.read_text(encoding="utf-8", errors="replace")))
            except OSError as e:
                z.writestr(f"{f.parent.name}/{f.name}.error.txt", f"could not read: {e}\n")
    return zpath
