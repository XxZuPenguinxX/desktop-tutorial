import os
import subprocess
import sys
import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QPushButton

from dockisland import crash
from dockisland.crashdialog import build_dialog
from dockisland.journal import Journal, recover
from dockisland.platform import FakeBackend
from dockisland.report import create_report
from dockisland.tray import build_menu, setup_tray


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_report_file_is_sanitized_and_dialog_throttled(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCKISLAND_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DOCKISLAND_NO_DIALOG", "1")
    monkeypatch.setattr(crash, "_reported", False)
    try:
        raise ValueError(f"bad path {os.path.expanduser('~')}/secret")
    except ValueError as e:
        first = crash.handle(type(e), e, e.__traceback__)
        second = crash.handle(type(e), e, e.__traceback__)
    assert first is not None and first.exists()
    assert second is None                                  # repeats do not open more dialogs
    text = first.read_text(encoding="utf-8")
    assert "ValueError" in text and os.path.expanduser("~") not in text


def test_ctrl_c_is_not_a_crash(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCKISLAND_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DOCKISLAND_NO_DIALOG", "1")
    monkeypatch.setattr(crash, "_reported", False)
    from dockisland.log import setup_logging

    setup_logging()
    sys.excepthook(KeyboardInterrupt, KeyboardInterrupt(), None)
    crashes = tmp_path / "crashes"
    assert not crashes.exists() or not list(crashes.glob("*.txt"))


def test_crash_dialog_has_vietnamese_buttons(qapp, tmp_path):
    dlg = build_dialog(tmp_path / "crash.txt", "vi")
    names = {b.objectName(): b.text() for b in dlg.findChildren(QPushButton)}
    assert names["crash_report"] == "Tạo gói báo lỗi"
    assert names["crash_safe"] == "Chế độ an toàn"
    assert set(names) == {"crash_report", "crash_restart", "crash_safe", "crash_close"}


def test_bug_report_bundle_and_template(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCKISLAND_DATA_DIR", str(tmp_path / "state"))
    zpath, template = create_report(FakeBackend(), tmp_path / "config.json", tmp_path / "out")
    assert zpath.exists() and zpath.name in template and "Thấy gì" in template


def test_menu_has_four_vietnamese_actions_and_tray_skipped_offscreen(qapp):
    menu = build_menu("vi", lambda: None, lambda: None, lambda: None, lambda: None)
    assert [a.text() for a in menu.actions()] == [
        "Báo lỗi…", "Khởi động lại", "Khởi động lại ở chế độ an toàn", "Thoát"]
    assert setup_tray(qapp, menu) is None            # no tray under the offscreen platform


def test_simulated_crash_leaves_journal_and_next_start_recovers(tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", DOCKISLAND_DATA_DIR=str(tmp_path), DOCKISLAND_NO_DIALOG="1",
               DOCKISLAND_ALLOW_OFFSCREEN="1")
    cmd = [sys.executable, "-m", "dockisland", "--fake", "--simulate-crash"]
    r = subprocess.run(cmd, env=env, timeout=40)
    assert r.returncode == 99                                      # died abruptly, no cleanup ran
    jpath = tmp_path / "undo_journal.json"
    assert len(Journal(jpath).pending()) == 1
    # the next start undoes it before doing anything else
    assert recover(Journal(jpath), FakeBackend().undo) == 1
    assert Journal(jpath).pending() == []
