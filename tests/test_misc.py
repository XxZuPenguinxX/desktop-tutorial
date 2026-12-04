import json
import zipfile
from datetime import datetime

from dockisland import i18n
from dockisland.diagnose import create_bundle, sanitize
from dockisland.platform import FakeBackend


def test_i18n_vietnamese_diacritics():
    assert i18n.tr("vi", "safe_mode") == "CHẾ ĐỘ AN TOÀN"
    assert i18n.format_date(datetime(2026, 12, 3), "vi") == "Thứ Năm, 3 tháng 12"
    assert i18n.format_date(datetime(2026, 12, 3), "en") == "Thursday, December 3"
    assert i18n.tr("xx", "charging") == "Charging"  # unknown language falls back


def test_sanitize_removes_home(tmp_path, monkeypatch):
    from pathlib import Path

    assert str(Path.home()) not in sanitize(f"error in {Path.home()}/x")


def test_diagnose_bundle(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCKISLAND_DATA_DIR", str(tmp_path / "state"))
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"version": 1}))
    z = create_bundle(FakeBackend(), cfg, tmp_path / "out")
    with zipfile.ZipFile(z) as zf:
        names = zf.namelist()
        assert "info.txt" in names and "config.json" in names
        info = zf.read("info.txt").decode()
        assert "Backend: fake" in info and "Monitor fake-1" in info
