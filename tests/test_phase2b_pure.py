"""2B logic that needs no OS: hotkeys, crash-loop guard, new config keys, AppBar geometry."""
import json

import pytest

from dockisland import crashloop
from dockisland.config import Config
from dockisland.geometry import appbar_rect, thickness_px, workarea_to_restore
from dockisland.hotkey import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, parse_hotkey
from dockisland.platform.base import Rect


# ---- hotkey
def test_hotkey_default_and_empty():
    assert parse_hotkey("ctrl+alt+shift+f12") == (MOD_CONTROL | MOD_ALT | MOD_SHIFT | MOD_NOREPEAT, 0x7B)
    assert parse_hotkey("") is None and parse_hotkey("   ") is None


def test_hotkey_letters_digits_case_and_spaces():
    assert parse_hotkey(" Ctrl + Alt + R ") == (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord("R"))
    assert parse_hotkey("win+5")[1] == ord("5")
    assert parse_hotkey("ctrl+f1")[1] == 0x70 and parse_hotkey("ctrl+f24")[1] == 0x87


@pytest.mark.parametrize("bad", ["f12", "shift+a", "ctrl+ctrl+a", "ctrl+alt+ab", "ctrl+f25", "ctrl+", "+a",
                                 "ctrl+alt+", "super+a", "ctrl+enter"])
def test_hotkey_rejects(bad):
    with pytest.raises(ValueError):
        parse_hotkey(bad)


# ---- config keys
def test_config_new_defaults(tmp_path):
    c = Config(tmp_path / "c.json")
    assert c.get("island.mode") == "floating" and c.get("island.reserve_height") == 48
    assert c.get("rescue.hotkey") == "ctrl+alt+shift+f12" and c.get("watchdog.enabled") is True
    assert c.get("watchdog.hung_seconds") == 20


def test_config_validates_new_keys(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"island": {"mode": "fixed", "reserve_height": 9999},
                             "rescue": {"hotkey": "F12"}, "watchdog": {"hung_seconds": 1}}), encoding="utf-8")
    c = Config(p)
    c.load()
    assert c.get("island.mode") == "fixed"
    assert c.get("island.reserve_height") == 200          # clamped
    assert c.get("rescue.hotkey") == "ctrl+alt+shift+f12"  # invalid -> default, never a dead hotkey
    assert c.get("watchdog.hung_seconds") == 10           # clamped: too small would kill a healthy app


def test_config_hotkey_normalised_and_mode_enum(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"island": {"mode": "weird"}, "rescue": {"hotkey": " Ctrl+Alt+K "}}), encoding="utf-8")
    c = Config(p)
    c.load()
    assert c.get("rescue.hotkey") == "ctrl+alt+k" and c.get("island.mode") == "floating"


# ---- crash loop
def test_crashloop_three_unclean_starts_trigger_once(tmp_path):
    assert [crashloop.register_start(tmp_path, now=t) for t in (1000, 1010, 1020)] == [False, False, False]
    assert crashloop.register_start(tmp_path, now=1030) is True      # 3 earlier starts never ended cleanly
    assert crashloop.register_start(tmp_path, now=1040) is False     # history was reset: normal again


def test_crashloop_clean_exit_breaks_the_chain(tmp_path):
    crashloop.register_start(tmp_path, now=1000)
    crashloop.register_start(tmp_path, now=1010)
    crashloop.mark_clean_exit(tmp_path)
    crashloop.register_start(tmp_path, now=1020)
    assert crashloop.register_start(tmp_path, now=1030) is False


def test_crashloop_old_starts_expire(tmp_path):
    for t in (1000, 1010, 1020):
        crashloop.register_start(tmp_path, now=t)
    assert crashloop.register_start(tmp_path, now=1020 + crashloop.WINDOW_SECONDS + 1) is False


def test_crashloop_survives_garbage_and_missing_dir_files(tmp_path):
    (tmp_path / crashloop.HISTORY_FILE).write_text("not json {{{", encoding="utf-8")
    assert crashloop.register_start(tmp_path, now=1) is False
    (tmp_path / crashloop.HISTORY_FILE).write_text(json.dumps({"x": 1}), encoding="utf-8")
    assert crashloop.register_start(tmp_path, now=2) is False
    crashloop.mark_clean_exit(tmp_path / "does-not-exist")           # must not raise


# ---- geometry
M = Rect(0, 0, 1920, 1080)


def test_appbar_rect_edges():
    assert appbar_rect(M, "top", 60) == Rect(0, 0, 1920, 60)
    assert appbar_rect(M, "bottom", 60) == Rect(0, 1020, 1920, 60)
    assert appbar_rect(M, "left", 60) == Rect(0, 0, 60, 1080)
    assert appbar_rect(Rect(-1920, 0, 1920, 1080), "right", 10) == Rect(-10, 0, 10, 1080)
    assert appbar_rect(Rect(1920, 100, 1280, 1024), "top", 40) == Rect(1920, 100, 1280, 40)


def test_appbar_rect_limits_and_errors():
    assert appbar_rect(M, "top", 5000).h == 540 and appbar_rect(M, "top", 0).h == 1
    with pytest.raises(ValueError):
        appbar_rect(M, "middle", 10)


def test_thickness_px_scales():
    assert thickness_px(48, 1.0) == 48 and thickness_px(48, 1.25) == 60 and thickness_px(48, 1.5) == 72
    assert thickness_px(1, 0.0) >= 1


def test_workarea_restore_only_when_it_looks_like_ours():
    orig = Rect(0, 0, 1920, 1080)
    assert workarea_to_restore(orig, "top", 60, Rect(0, 60, 1920, 1020)) == orig
    assert workarea_to_restore(orig, "top", 60, Rect(0, 30, 1920, 1050)) == orig      # shell moved us a bit
    assert workarea_to_restore(orig, "top", 60, orig) is None                        # nothing to fix
    assert workarea_to_restore(orig, "top", 60, Rect(0, 200, 1920, 880)) is None     # someone else's change
    assert workarea_to_restore(orig, "bottom", 60, Rect(0, 0, 1920, 1020)) == orig
    assert workarea_to_restore(orig, "left", 60, Rect(60, 0, 1860, 1080)) == orig
    assert workarea_to_restore(orig, "right", 60, Rect(0, 0, 1860, 1080)) == orig
    assert workarea_to_restore(orig, "bogus", 60, Rect(0, 60, 1920, 1020)) is None
