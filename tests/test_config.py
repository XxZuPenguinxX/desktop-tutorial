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
