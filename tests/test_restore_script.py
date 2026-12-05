"""tools/restore_taskbar.ps1 in dry-run mode: journal handling, confirm prompt, and the process-match pattern.
Runs with pwsh (Linux/macOS/CI) or Windows PowerShell; skipped if neither exists."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

# Every PowerShell present: PowerShell 7 (pwsh) and, on Windows, the built-in 5.1 that restore_taskbar.cmd really uses.
SHELLS = [p for p in (shutil.which("pwsh"), shutil.which("powershell")) if p]
SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "restore_taskbar.ps1"
pytestmark = pytest.mark.skipif(not SHELLS, reason="no PowerShell available")


@pytest.fixture(params=SHELLS, ids=lambda p: Path(p).stem, autouse=True)
def PS(request):
    return request.param


def run_script(PS: str, data_dir: Path, *opts: str, stdin: str | None = None):
    env = dict(os.environ, DOCKISLAND_DATA_DIR=str(data_dir), DOCKISLAND_RESTORE_DRYRUN="1")
    # -ExecutionPolicy Bypass like restore_taskbar.cmd: a default Windows 11 install (Restricted) refuses to run any .ps1
    return subprocess.run([PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), *opts], env=env, input=stdin,
                          capture_output=True, text=True, timeout=60)


def entry(kind, **data):
    return {"id": "abc12345", "kind": kind, "data": data, "ts": 1.0}


def write_journal(d: Path, entries, bom=False):
    text = json.dumps(entries)
    (d / "undo_journal.json").write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.encode())


def test_no_journal(PS, tmp_path):
    r = run_script(PS, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "nothing to undo" in r.stdout


@pytest.mark.parametrize("bom", [False, True])
def test_single_entry_is_undone_and_journal_cleared(PS, tmp_path, bom):
    # a one-element JSON array is the classic ConvertFrom-Json pitfall (it unrolls to a bare object)
    write_journal(tmp_path, [entry("taskbar_autohide", original=2)], bom=bom)
    r = run_script(PS, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "restored to 2" in r.stdout
    assert not (tmp_path / "undo_journal.json").exists()


def test_two_entries_newest_first(PS, tmp_path):
    write_journal(tmp_path, [entry("taskbar_autohide", original=2), entry("taskbar_autohide", original=3)])
    r = run_script(PS, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.index("restored to 3") < r.stdout.index("restored to 2")
    assert not (tmp_path / "undo_journal.json").exists()


def test_unknown_entry_keeps_the_whole_journal(PS, tmp_path):
    entries = [entry("taskbar_autohide", original=2), entry("something_new", x=1)]
    write_journal(tmp_path, entries)
    r = run_script(PS, tmp_path)
    assert r.returncode == 2
    assert "journal kept" in r.stdout
    assert json.loads((tmp_path / "undo_journal.json").read_text()) == entries   # untouched, nothing lost


def test_unreadable_journal_is_left_alone(PS, tmp_path):
    (tmp_path / "undo_journal.json").write_text("{ not json")
    r = run_script(PS, tmp_path)
    assert r.returncode == 2
    assert (tmp_path / "undo_journal.json").read_text() == "{ not json"


def test_confirm_declined_changes_nothing(PS, tmp_path):
    write_journal(tmp_path, [entry("taskbar_autohide", original=2)])
    r = run_script(PS, tmp_path, "confirm", stdin="n\n")
    assert r.returncode == 1 and "Cancelled" in r.stdout
    assert (tmp_path / "undo_journal.json").exists()


def test_confirm_accepted_runs(PS, tmp_path):
    r = run_script(PS, tmp_path, "confirm", stdin="y\n")
    assert r.returncode == 0, r.stdout + r.stderr


def test_process_pattern_matches_the_app_but_not_the_script_itself():  # pure regex, runs once per shell
    pattern = re.search(r"\$cmdPattern = '([^']+)'", SCRIPT.read_text()).group(1)
    pat = re.compile(pattern)
    app = r'"D:\Desktop-tutorial\.venv\Scripts\python.exe" -m dockisland --wait-for-instance 8'
    dialog = r'python.exe -m dockisland.crashdialog C:\x\crash.txt 1234'
    me = r'powershell -NoProfile -ExecutionPolicy Bypass -File "D:\dockisland\tools\restore_taskbar.ps1" autohide'
    editor = r'code.exe D:\dockisland\src\dockisland\app.py'
    assert pat.search(app) and pat.search(dialog)
    assert not pat.search(me) and not pat.search(editor)


@pytest.mark.skipif(os.name != "nt", reason="the .cmd wrapper is Windows only")
def test_cmd_wrapper_runs_the_whole_chain(tmp_path):
    """restore_taskbar.cmd -> powershell.exe -> .ps1, under whatever execution policy this machine has."""
    write_journal(tmp_path, [entry("taskbar_autohide", original=2)])
    env = dict(os.environ, DOCKISLAND_DATA_DIR=str(tmp_path), DOCKISLAND_RESTORE_DRYRUN="1")
    cmd = SCRIPT.with_suffix(".cmd")
    r = subprocess.run(["cmd", "/c", str(cmd)], env=env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "restored to 2" in r.stdout and not (tmp_path / "undo_journal.json").exists()
