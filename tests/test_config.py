import json

from dockisland.config import CURRENT_VERSION, DEFAULTS, Config


def test_defaults_when_missing(tmp_path):
    c = Config(tmp_path / "config.json")
    c.load()
    assert c.get("theme.mode") == "dark"
    assert c.effective()["island"] == DEFAULTS["island"]
    assert not (tmp_path / "config.json").exists()


def test_set_stores_only_diffs(tmp_path):
    p = tmp_path / "config.json"
    c = Config(p)
    c.load()
    c.set("theme.mode", "light")
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data == {"version": CURRENT_VERSION, "theme": {"mode": "light"}}
    c.set("theme.mode", "dark")  # back to default -> pruned
    assert json.loads(p.read_text(encoding="utf-8")) == {"version": CURRENT_VERSION}


def test_wrong_type_falls_back(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"version": 1, "theme": {"radius_scale": "big", "mode": "light"}}))
    c = Config(p)
    c.load()
    assert c.get("theme.radius_scale") == 1.0
    assert c.get("theme.mode") == "light"


def test_set_rejects_bad_values(tmp_path):
    c = Config(tmp_path / "config.json")
    c.load()
    import pytest

    with pytest.raises(TypeError):
        c.set("island.show_seconds", "yes")
    with pytest.raises(KeyError):
        c.set("island.nope", 1)


def test_corrupt_file_uses_backup(tmp_path):
    p = tmp_path / "config.json"
    c = Config(p)
    c.load()
    c.set("theme.mode", "light")
    c.set("island.show_seconds", True)  # second save creates .bak of the first
    p.write_text("{ not json")
    c2 = Config(p)
    c2.load()
    assert c2.load_error is not None
    assert c2.get("theme.mode") == "light"  # from backup


def test_corrupt_without_backup_uses_defaults(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("garbage")
    c = Config(p)
    c.load()
    assert c.get("theme.mode") == "dark" and c.load_error


def test_newer_version_is_read_only(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"version": 99, "theme": {"mode": "light"}}))
    c = Config(p)
    c.load()
    assert c.read_only
    c.set("island.show_seconds", True)
    assert json.loads(p.read_text())["version"] == 99  # untouched


def test_unknown_keys_preserved(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"version": 1, "future": {"x": 1}}))
    c = Config(p)
    c.load()
    c.set("theme.mode", "light")
    assert json.loads(p.read_text())["future"] == {"x": 1}


def test_read_only_never_writes(tmp_path):
    p = tmp_path / "config.json"
    c = Config(p, read_only=True)
    c.load()
    c.set("theme.mode", "light")
    assert c.get("theme.mode") == "light" and not p.exists()


def test_no_tmp_left_behind(tmp_path):
    c = Config(tmp_path / "config.json")
    c.load()
    c.set("theme.mode", "light")
    assert [f.name for f in tmp_path.iterdir() if f.name.endswith(".tmp")] == []


# ---- review fixes: value ranges, NaN, cache, .bak, migrations, BOM
import math

import pytest

from dockisland import config as cfgmod, i18n


def test_enum_regex_and_range_rules_on_load(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"version": 1, "language": "banana", "theme": {
        "mode": "banana", "accent": "red", "radius_scale": -5, "motion_scale": 1e9}, "island": {"top_margin": 99999}}))
    c = Config(p)
    c.load()
    assert c.get("language") == "vi" and c.get("theme.mode") == "dark" and c.get("theme.accent") == "#D0BCFF"
    assert c.get("theme.radius_scale") == 0.0          # clamped, not rejected
    assert c.get("theme.motion_scale") == 3.0
    assert c.get("island.top_margin") == 400


def test_nan_and_infinity_are_rejected(tmp_path):
    p = tmp_path / "config.json"
    p.write_text('{"version": 1, "theme": {"motion_scale": NaN, "radius_scale": Infinity}}')  # json.loads accepts both
    c = Config(p)
    c.load()
    assert c.get("theme.motion_scale") == 1.0 and c.get("theme.radius_scale") == 1.0
    with pytest.raises(ValueError):
        c.set("theme.motion_scale", math.nan)


def test_set_validates_values(tmp_path):
    c = Config(tmp_path / "config.json")
    c.load()
    with pytest.raises(ValueError):
        c.set("theme.mode", "banana")
    with pytest.raises(ValueError):
        c.set("theme.accent", "đỏ")
    c.set("theme.accent", "#ff8800")
    c.set("island.top_margin", -20)                    # clamped to 0
    assert c.get("island.top_margin") == 0
    assert not (tmp_path / "config.json.tmp").exists()


def test_languages_in_config_match_i18n():
    assert set(i18n.STRINGS) == {"vi", "en"}
    cfgmod.CONSTRAINTS["language"]("vi")
    cfgmod.CONSTRAINTS["language"]("en")


def test_get_is_cached_and_not_aliased(tmp_path, monkeypatch):
    c = Config(tmp_path / "config.json")
    c.load()
    calls = []
    real = cfgmod._merge
    monkeypatch.setattr(cfgmod, "_merge", lambda *a, **k: calls.append(1) or real(*a, **k))
    for _ in range(50):
        c.get("island.clock_24h")
    assert len(calls) == 1                              # merged once, not 50 times
    c.get("theme")["mode"] = "light"                    # mutating a returned dict must not leak into the cache
    c.effective()["theme"]["mode"] = "light"
    assert c.get("theme.mode") == "dark"
    c.set("theme.mode", "light")                        # set() invalidates
    assert c.get("theme.mode") == "light"
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"version": 1, "theme": {"mode": "dark"}}))
    c.load()                                            # load() invalidates
    assert c.get("theme.mode") == "dark"


def test_bak_is_not_overwritten_by_a_broken_file(tmp_path):
    p = tmp_path / "config.json"
    bak = tmp_path / "config.json.bak"
    c = Config(p)
    c.load()
    c.set("theme.mode", "light")
    c.set("island.show_seconds", True)                  # now .bak holds the light-only version
    good_bak = bak.read_bytes()
    p.write_text("{ broken")
    c2 = Config(p)
    c2.load()                                           # falls back to .bak
    assert c2.get("theme.mode") == "light"
    c2.set("island.clock_24h", False)                   # first save after a failed load
    assert bak.read_bytes() == good_bak                 # the good backup survived
    assert (tmp_path / "config.json.corrupt").read_text() == "{ broken"   # and the broken file was kept for the user
    assert json.loads(p.read_text())["island"]["clock_24h"] is False


def test_missing_migration_does_not_crash(tmp_path, monkeypatch):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"version": 0, "theme": {"mode": "light"}}))
    monkeypatch.setattr(cfgmod, "CURRENT_VERSION", 3)
    monkeypatch.setattr(cfgmod, "MIGRATIONS", {0: lambda d: d})   # nothing for 1 -> 2
    c = Config(p)
    c.load()                                            # no KeyError
    assert c.read_only and c.load_error and "migration" in c.load_error
    c.set("theme.mode", "dark")                         # and it must not overwrite the user's file
    assert json.loads(p.read_text())["theme"]["mode"] == "light"


def test_every_version_has_a_migration():
    assert all(v in cfgmod.MIGRATIONS for v in range(cfgmod.CURRENT_VERSION))


def test_utf8_bom_is_accepted(tmp_path):
    p = tmp_path / "config.json"
    p.write_bytes(b"\xef\xbb\xbf" + json.dumps({"version": 1, "theme": {"mode": "light"}}).encode())
    c = Config(p)
    c.load()
    assert c.load_error is None and c.get("theme.mode") == "light"
