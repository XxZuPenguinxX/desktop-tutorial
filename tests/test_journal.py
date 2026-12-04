from dockisland.journal import Journal, recover


def test_record_pending_clear(tmp_path):
    j = Journal(tmp_path / "j.json")
    a = j.record("taskbar_autohide", {"original": 2})
    b = j.record("appbar", {"hwnd": 1})
    assert [e["kind"] for e in j.pending()] == ["taskbar_autohide", "appbar"]
    j.clear(a)
    assert [e["id"] for e in j.pending()] == [b]
    j.clear(b)
    assert not (tmp_path / "j.json").exists()  # empty journal leaves no file


def test_recover_newest_first_and_keeps_failures(tmp_path):
    j = Journal(tmp_path / "j.json")
    j.record("one")
    j.record("two")
    j.record("three")
    order = []

    def undo(kind, data):
        order.append(kind)
        if kind == "two":
            raise RuntimeError("boom")
        return kind != "one" or False

    assert recover(j, undo) == 1                   # only "three" succeeded
    assert order == ["three", "two", "one"]
    assert sorted(e["kind"] for e in j.pending()) == ["one", "two"]   # failures kept for next attempt


def test_corrupt_journal_is_ignored(tmp_path):
    p = tmp_path / "j.json"
    p.write_text("{ nope")
    j = Journal(p)
    assert j.pending() == []
    j.record("x")                                  # and can be written again
    assert len(j.pending()) == 1


# ---- review fixes: undo failure keeps the entry, corrupt copy, BOM, cross-process lock, strict rewrite
import json
import multiprocessing as mp

import pytest

from dockisland.journal import JournalBusy
from dockisland.lock import FileLock, SingleInstance


def test_failed_undo_keeps_exactly_that_entry(tmp_path):
    j = Journal(tmp_path / "j.json")
    keep = j.record("taskbar_autohide", {"original": 2})
    gone = j.record("appbar")
    assert recover(j, lambda kind, data: kind == "appbar") == 1
    assert [e["id"] for e in j.pending()] == [keep]
    assert j.pending()[0]["data"] == {"original": 2}


def test_clear_failure_does_not_lose_the_entry(tmp_path, monkeypatch):
    j = Journal(tmp_path / "j.json", lock_timeout=0.1)
    j.record("x")
    monkeypatch.setattr(j, "clear", lambda _id: (_ for _ in ()).throw(JournalBusy("busy")))
    assert recover(j, lambda *_: True) == 0             # undone but not cleared: not counted, entry stays for a retry
    assert len(j.pending()) == 1


def test_corrupt_journal_is_copied_before_being_overwritten(tmp_path):
    p = tmp_path / "j.json"
    p.write_text("{ nope")
    j = Journal(p)
    j.record("x")
    assert (tmp_path / "j.json.corrupt").read_text() == "{ nope"
    assert [e["kind"] for e in j.pending()] == ["x"]


def test_bom_and_non_list_files(tmp_path):
    p = tmp_path / "j.json"
    entry = {"id": "a1", "kind": "k", "data": {}, "ts": 1}
    p.write_bytes(b"\xef\xbb\xbf" + json.dumps([entry]).encode())     # PowerShell 5.1 writes a BOM
    assert Journal(p).pending() == [entry]
    p.write_text(json.dumps(entry))                                    # a bare object (the 5.1 unrolling bug)
    assert Journal(p).pending() == []
    assert (tmp_path / "j.json.corrupt").exists()


def test_unreadable_file_never_gets_overwritten(tmp_path, monkeypatch):
    j = Journal(tmp_path / "j.json")
    j.record("precious")
    real = Journal._read_entries

    def flaky(self):
        raise PermissionError("file is locked by another process")

    monkeypatch.setattr(Journal, "_read_entries", flaky)
    with pytest.raises(PermissionError):
        j.record("new")                                  # refuses instead of replacing the file with only "new"
    monkeypatch.setattr(Journal, "_read_entries", real)
    assert [e["kind"] for e in j.pending()] == ["precious"]


def test_record_fails_loudly_when_lock_is_held_elsewhere(tmp_path):
    j = Journal(tmp_path / "j.json", lock_timeout=0.2)
    other = FileLock(tmp_path / "j.json.lock")
    assert other.acquire()
    try:
        with pytest.raises(JournalBusy):
            j.record("x")                                # caller must not make the system change
    finally:
        other.release()
    j.record("x")


def _hammer(path, tag, n, barrier):
    j = Journal(path)
    barrier.wait(30)                                       # start together so the writes really interleave
    for i in range(n):
        j.record(f"{tag}{i}")


def test_two_processes_do_not_lose_entries(tmp_path):
    p = tmp_path / "j.json"
    ctx = mp.get_context("spawn")
    barrier = ctx.Barrier(3)
    procs = [ctx.Process(target=_hammer, args=(p, t, 40, barrier)) for t in ("a", "b", "c")]
    [x.start() for x in procs]
    [x.join(60) for x in procs]
    assert all(x.exitcode == 0 for x in procs)
    kinds = [e["kind"] for e in Journal(p).pending()]
    assert len(kinds) == 120 and len(set(kinds)) == 120     # read-modify-write under the lock: nothing lost


def test_single_instance_lock(tmp_path):
    a, b = SingleInstance(tmp_path), SingleInstance(tmp_path)
    assert a.acquire()
    assert (tmp_path / "dockisland.pid").read_text() == str(__import__("os").getpid())
    assert not b.acquire()                                 # second copy refused
    assert not b.acquire(wait=0.2)
    a.release()
    assert not (tmp_path / "dockisland.pid").exists()
    assert b.acquire()                                     # free again
    b.release()


def _hold_then_die(path, ready):
    inst = SingleInstance(path)
    assert inst.acquire()
    ready.set()
    __import__("os")._exit(0)                              # crash: no release() runs


def test_lock_dies_with_the_process(tmp_path):
    ctx = mp.get_context("spawn")
    ready = ctx.Event()
    p = ctx.Process(target=_hold_then_die, args=(tmp_path, ready))
    p.start()
    p.join(30)
    inst = SingleInstance(tmp_path)
    assert inst.acquire(wait=2)                            # no stale lock after a crash
    inst.release()


def test_wait_for_instance_waits_for_release(tmp_path):
    import threading
    import time

    a, b = SingleInstance(tmp_path), SingleInstance(tmp_path)
    a.acquire()
    threading.Timer(0.3, a.release).start()
    t0 = time.monotonic()
    assert b.acquire(wait=3)
    assert 0.2 < time.monotonic() - t0 < 2.5
    b.release()
