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
