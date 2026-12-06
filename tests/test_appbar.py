"""AppBar sequencing against a model of the Windows shell (runs on any OS)."""
import dataclasses

import pytest

from dockisland.appbar import AppBarController, undo_appbar
from dockisland.geometry import thickness_px
from dockisland.journal import Journal
from dockisland.platform.base import Monitor, Rect

M1 = Monitor("\\\\.\\DISPLAY1", Rect(0, 0, 1920, 1080), Rect(0, 0, 1920, 1080), 1.0, True)
M2 = Monitor("\\\\.\\DISPLAY2", Rect(1920, 0, 2560, 1440), Rect(1920, 0, 2560, 1440), 1.25, False)
HWND = 123


class FakeShell:
    """Just enough of Explorer: a registered appbar shrinks the work area, removing it gives it back."""

    def __init__(self, *mons):
        self.mons = {m.id: m for m in mons}
        self.calls = []
        self.windows = {HWND}
        self.registered_on = None
        self.register_ok = True
        self.restores_on_remove = True
        self.set_workarea_ok = True
        self.other_top = 0
        self.original = {m.id: m.work_area for m in mons}

    def monitors(self):
        return list(self.mons.values())

    def _mon_at(self, rect):
        return next(m for m in self.mons.values()
                    if m.geometry.x <= rect.x < m.geometry.x + m.geometry.w and m.geometry.y <= rect.y < m.geometry.y + m.geometry.h)

    def _set_work(self, m, rect):
        self.mons[m.id] = dataclasses.replace(m, work_area=rect)

    # AppBarShell
    def window_exists(self, hwnd):
        return hwnd in self.windows

    def remove(self, hwnd, edge):
        self.calls.append("remove")
        if self.registered_on and self.restores_on_remove:
            self._set_work(self.mons[self.registered_on], self.original[self.registered_on])
        self.registered_on = None

    def set_workarea(self, rect):
        self.calls.append(("set_workarea", rect))
        if self.set_workarea_ok:
            self._set_work(self._mon_at(rect), rect)
        return self.set_workarea_ok

    def prepare(self):
        self.calls.append("prepare")

    def show(self):
        self.calls.append("show")

    def hide(self):
        self.calls.append("hide")

    def register(self):
        self.calls.append("register")
        return self.register_ok

    def query_pos(self, edge, rect):
        self.calls.append(("query_pos", edge, rect))
        return Rect(rect.x, rect.y + self.other_top, rect.w, rect.h)

    def set_pos(self, edge, rect):
        self.calls.append(("set_pos", edge, rect))
        m = self._mon_at(rect)
        self.registered_on = m.id
        g = m.geometry
        self._set_work(m, Rect(g.x, rect.y + rect.h, g.w, g.y + g.h - rect.y - rect.h))

    def move_window(self, rect):
        self.calls.append(("move_window", rect))


@pytest.fixture
def env(tmp_path):
    shell = FakeShell(M1, M2)
    journal = Journal(tmp_path / "j.json")
    order = []
    real_record = journal.record
    journal.record = lambda kind, data=None: (order.append("journal.record"), real_record(kind, data))[1]
    shell.calls = order                     # one shared timeline: journal and shell calls interleaved
    ctl = AppBarController(HWND, shell, journal, shell.monitors, settle=0)
    return shell, journal, ctl


def entries(journal):
    return [e for e in journal.pending() if e["kind"] == "appbar"]


def test_reserve_journals_before_it_changes_anything(env):
    shell, journal, ctl = env
    assert ctl.reserve(M1.id, 48)
    kinds = [c if isinstance(c, str) else c[0] for c in shell.calls]
    assert kinds == ["journal.record", "prepare", "show", "register", "query_pos", "set_pos", "move_window"]
    (e,) = entries(journal)
    assert e["data"] == {"hwnd": HWND, "monitor": M1.id, "edge": "top", "thickness": 48, "orig": [0, 0, 1920, 1080]}
    assert shell.mons[M1.id].work_area == Rect(0, 48, 1920, 1032)


def test_thickness_follows_the_monitor_scale(env):
    shell, journal, ctl = env
    assert ctl.reserve(M2.id, 48)
    assert entries(journal)[0]["data"]["thickness"] == thickness_px(48, 1.25) == 60
    assert shell.mons[M2.id].work_area == Rect(1920, 60, 2560, 1380)
    assert shell.mons[M1.id].work_area == M1.work_area        # the other monitor is untouched


def test_same_request_again_only_repositions(env):
    shell, journal, ctl = env
    ctl.reserve(M1.id, 48)
    shell.calls.clear()
    assert ctl.reserve(M1.id, 48)
    kinds = [c if isinstance(c, str) else c[0] for c in shell.calls]
    assert kinds == ["query_pos", "set_pos", "move_window"] and len(entries(journal)) == 1


def test_new_height_updates_the_journal_but_keeps_the_true_original(env):
    shell, journal, ctl = env
    ctl.reserve(M1.id, 48)
    assert ctl.reserve(M1.id, 80)
    (e,) = entries(journal)                                   # exactly one entry, never two for the same bar
    assert e["data"]["thickness"] == 80 and e["data"]["orig"] == [0, 0, 1920, 1080]
    assert shell.mons[M1.id].work_area.y == 80


def test_force_registers_again_without_touching_the_journal(env):
    shell, journal, ctl = env
    ctl.reserve(M1.id, 48)
    first = entries(journal)[0]["id"]
    shell.calls.clear()
    assert ctl.reserve(M1.id, 48, force=True)                 # Explorer restarted: its appbar list was emptied
    assert "register" in shell.calls and "journal.record" not in shell.calls
    assert entries(journal)[0]["id"] == first


def test_release_gives_the_space_back_and_clears_the_journal(env):
    shell, journal, ctl = env
    ctl.reserve(M1.id, 48)
    ctl.release()
    assert shell.mons[M1.id].work_area == M1.work_area and entries(journal) == []
    assert "hide" in shell.calls and not any(isinstance(c, tuple) and c[0] == "set_workarea" for c in shell.calls)
    ctl.release()                                             # twice is harmless
    assert not ctl.registered


def test_release_fixes_the_work_area_by_hand_when_the_shell_does_not(env):
    shell, journal, ctl = env
    shell.restores_on_remove = False                          # the "owner died" case: shell keeps the old reduction
    ctl.reserve(M1.id, 48)
    ctl.release()
    assert shell.mons[M1.id].work_area == M1.work_area
    assert ("set_workarea", M1.work_area) in shell.calls and entries(journal) == []


def test_failed_fix_keeps_the_entry_for_the_next_recovery(env):
    shell, journal, ctl = env
    shell.restores_on_remove = False
    shell.set_workarea_ok = False
    ctl.reserve(M1.id, 48)
    ctl.release()
    assert len(entries(journal)) == 1


def test_moving_to_another_monitor_releases_the_first(env):
    shell, journal, ctl = env
    ctl.reserve(M1.id, 48)
    assert ctl.reserve(M2.id, 48)
    assert shell.mons[M1.id].work_area == M1.work_area and shell.mons[M2.id].work_area.y == 60
    (e,) = entries(journal)
    assert e["data"]["monitor"] == M2.id and e["data"]["orig"] == [1920, 0, 2560, 1440]


def test_unknown_monitor_name_falls_back_to_primary(env):
    shell, journal, ctl = env
    assert ctl.reserve("\\\\.\\DISPLAY9", 48)
    assert entries(journal)[0]["data"]["monitor"] == M1.id


def test_if_the_undo_cannot_be_recorded_nothing_is_changed(env):
    shell, journal, ctl = env

    def boom(kind, data=None):
        raise OSError("disk full")
    journal.record = boom
    shell.calls = []
    assert ctl.reserve(M1.id, 48) is False
    assert shell.calls == [] and shell.mons[M1.id].work_area == M1.work_area


def test_refused_registration_leaves_no_journal_entry(env):
    shell, journal, ctl = env
    shell.register_ok = False
    assert ctl.reserve(M1.id, 48) is False
    assert entries(journal) == [] and not ctl.registered


def test_another_top_appbar_pushes_us_down_but_the_height_stays(env):
    shell, journal, ctl = env
    shell.other_top = 30
    ctl.reserve(M1.id, 48)
    assert ("move_window", Rect(0, 30, 1920, 48)) in shell.calls


# ---- undo (what the watchdog, the next start and the restore script run)
def entry_data(**kw):
    d = {"hwnd": HWND, "monitor": M1.id, "edge": "top", "thickness": 48, "orig": [0, 0, 1920, 1080]}
    d.update(kw)
    return d


def test_undo_after_everything_crashed_restores_the_work_area():
    shell = FakeShell(M1)
    shell.windows = set()                                     # the owner window died with its process
    shell._set_work(M1, Rect(0, 48, 1920, 1032))              # ...and Explorer kept the reduced work area
    assert undo_appbar(entry_data(), shell, shell.monitors, settle=0)
    assert shell.mons[M1.id].work_area == M1.work_area and "remove" not in shell.calls


def test_undo_removes_a_live_registration_first():
    shell = FakeShell(M1)
    shell.registered_on = M1.id
    shell._set_work(M1, Rect(0, 48, 1920, 1032))
    assert undo_appbar(entry_data(), shell, shell.monitors, settle=0)
    assert "remove" in shell.calls and shell.mons[M1.id].work_area == M1.work_area


def test_undo_is_idempotent_and_leaves_foreign_changes_alone():
    shell = FakeShell(M1)
    assert undo_appbar(entry_data(), shell, shell.monitors, settle=0)
    assert not any(isinstance(c, tuple) for c in shell.calls)          # work area was fine: nothing set by hand
    shell._set_work(M1, Rect(0, 300, 1920, 780))              # looks like someone else's work, not our 48 px
    assert undo_appbar(entry_data(), shell, shell.monitors, settle=0)
    assert shell.mons[M1.id].work_area.y == 300


def test_undo_when_the_monitor_is_gone_or_the_entry_is_garbage():
    shell = FakeShell(M2)
    assert undo_appbar(entry_data(), shell, shell.monitors, settle=0)           # DISPLAY1 not there any more
    for bad in ({}, {"hwnd": 1}, entry_data(edge="middle"), entry_data(orig=[1, 2]), entry_data(thickness="x")):
        assert undo_appbar(bad, shell, shell.monitors, settle=0) is True        # cannot be undone: drop, do not loop
