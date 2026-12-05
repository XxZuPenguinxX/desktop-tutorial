"""Regressions found by the self-audit (fuzzing config/journal/sanitize, reading the whole code base)."""
from __future__ import annotations

import logging
import re
import sys
import threading
import zipfile
from pathlib import Path

import pytest

from dockisland import diagnose, lock, report
from dockisland.config import Config
from dockisland.diagnose import create_bundle, sanitize
from dockisland.journal import Journal
from dockisland.platform.fake import FakeBackend


# ---- config: numbers that json accepts but float() cannot hold
def test_huge_integer_in_config_does_not_crash(tmp_path):
    p = tmp_path / "c.json"
    p.write_text('{"island": {"top_margin": %s}, "theme": {"radius_scale": -%s}}' % ("9" * 400, "9" * 400))
    c = Config(p)
    c.load()
    assert c.get("island.top_margin") == 400 and c.get("theme.radius_scale") == 0.0


def test_huge_integer_set_is_clamped(tmp_path):
    c = Config(tmp_path / "c.json")
    c.set("island.top_margin", 10**400)
    assert c.get("island.top_margin") == 400


# ---- journal: absurdly nested JSON must be treated as a corrupt file, not crash
def test_deeply_nested_journal_is_corrupt_not_fatal(tmp_path):
    p = tmp_path / "j.json"
    p.write_text("[" * 100_000)
    j = Journal(p, lock_timeout=1)
    assert j.pending() == []
    assert p.with_name("j.json.corrupt").exists()
    eid = j.record("k", {"a": 1})
    assert [e["id"] for e in j.pending()] == [eid]


# ---- sanitize
@pytest.mark.parametrize("user", ["vboxuser", "user", "Zu", "a"])
def test_sanitize_paths_any_case_and_separator(user, monkeypatch, tmp_path):
    monkeypatch.setattr(diagnose.getpass, "getuser", lambda: user)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: Path(f"C:/Users/{user}")))
    for text in (f"C:\\Users\\{user}\\x", f"c:/users/{user.lower()}/x", f"C:\\\\Users\\\\{user}\\\\x"):
        out = sanitize(text)
        assert not re.search(rf"[\\/]{re.escape(user)}[\\/]", out, re.IGNORECASE), (text, out)
        assert "<<" not in out and ("<USER>" in out or "<HOME>" in out)


def test_sanitize_does_not_mangle_words_for_short_names(monkeypatch):
    monkeypatch.setattr(diagnose.getpass, "getuser", lambda: "a")
    assert sanitize("Zurich plan a banana") == "Zurich plan a banana"
    monkeypatch.setattr(diagnose.getpass, "getuser", lambda: "Zu")
    assert sanitize("Zurich") == "Zurich"


def test_sanitize_whole_word_for_long_names(monkeypatch):
    monkeypatch.setattr(diagnose.getpass, "getuser", lambda: "Nguyen")
    assert sanitize("hello nguyen, Nguyenx") == "hello <USER>, Nguyenx"


# ---- diagnose must work even when the backend is the thing that is broken
class BrokenBackend(FakeBackend):
    def monitors(self):
        raise OSError("EnumDisplayMonitors failed")

    def battery(self):
        raise RuntimeError("boom")


def test_bundle_survives_broken_backend_and_includes_crash_files(tmp_path, monkeypatch):
    monkeypatch.setenv("DOCKISLAND_DATA_DIR", str(tmp_path))
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "dockisland.log").write_text("log")
    (tmp_path / "logs" / "faulthandler.log").write_text("Fatal Python error")
    (tmp_path / "undo_journal.json").write_text("[]")
    (tmp_path / "crashes").mkdir()
    (tmp_path / "crashes" / "crash-1.txt").write_text("Traceback")
    z = create_bundle(BrokenBackend(), tmp_path / "config.json", tmp_path / "out")
    with zipfile.ZipFile(z) as zf:
        names = set(zf.namelist())
        info = zf.read("info.txt").decode()
    assert "logs/faulthandler.log" in names and "crashes/crash-1.txt" in names
    assert any(n.endswith("undo_journal.json") for n in names)
    assert "Monitors: unavailable" in info and "Battery: unavailable" in info


# ---- tray "Report a bug": Explorer wants one command-line string
def test_reveal_uses_single_command_string_on_windows(monkeypatch):
    calls = []
    monkeypatch.setattr(report.sys, "platform", "win32")
    monkeypatch.setattr(report.subprocess, "Popen", lambda *a, **k: calls.append(a))
    report.reveal(Path("C:/Users/A B/x.zip"))
    (args,) = calls
    assert isinstance(args[0], str) and args[0].startswith('explorer /select,"') and args[0].endswith('x.zip"')


# ---- single instance must not take the app down when the lock file cannot be opened
def test_single_instance_degrades_when_lock_file_unopenable(tmp_path, monkeypatch):
    def deny(*a, **k):
        raise PermissionError("denied")

    monkeypatch.setattr(lock.os, "open", deny)
    si = lock.SingleInstance(tmp_path)
    assert si.acquire() is True
    si.release()  # must not raise


# ---- an exception in a worker thread is reported like any other crash
def test_threading_excepthook_is_installed(monkeypatch):
    from dockisland import log as dlog

    root = logging.getLogger()
    before = list(root.handlers)
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    try:
        dlog.setup_logging()
        assert threading.excepthook is not threading.__excepthook__
    finally:
        for h in list(root.handlers):
            if h not in before:
                root.removeHandler(h)
                h.close()


def test_empty_state_env_var_falls_back_to_home(monkeypatch, tmp_path):
    from dockisland import paths

    monkeypatch.delenv("DOCKISLAND_DATA_DIR", raising=False)
    monkeypatch.setattr(paths.sys, "platform", "linux")
    monkeypatch.setenv("XDG_STATE_HOME", "")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert paths.data_dir() == tmp_path / ".local" / "state" / "DockIsland"
