"""'Report a bug': build the diagnostic zip, reveal it, put a fill-in template on the clipboard."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication

from .diagnose import create_bundle
from .platform import PlatformBackend

TEMPLATE_VI = """Báo lỗi DockIsland
Phiên/bước đang làm:
Đã làm gì (từng bước):
Thấy gì:
Mong đợi gì:
(Kèm ảnh chụp màn hình và file: {zip})"""


def create_report(backend: PlatformBackend, config_path: Path, out_dir: Path | None = None) -> tuple[Path, str]:
    zpath = create_bundle(backend, config_path, out_dir)
    return zpath, TEMPLATE_VI.format(zip=zpath.name)


def reveal(path: Path) -> None:
    if sys.platform == "win32":
        # one command-line string: Explorer needs /select,"path" exactly; a list would quote the whole argument
        subprocess.Popen(f'explorer /select,"{path}"')
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


def run_report(backend: PlatformBackend, config_path: Path) -> Path:
    zpath, template = create_report(backend, config_path)
    cb = QGuiApplication.clipboard()
    if cb is not None:
        cb.setText(template)
    reveal(zpath)
    return zpath
