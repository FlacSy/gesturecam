from __future__ import annotations

import json

from gesturecam import config
from gesturecam.packs.loader import Binding


def test_roundtrip(tmp_path):
    s = config.Settings()
    s.profiles["friends"].bindings = {"ok": Binding("core.emoji", {"emoji": "🦄"}, "sounds.ding")}
    s.audio = s.audio.__class__(denoise_strength=0.5)
    path = tmp_path / "settings.json"
    config.save(s, path)
    loaded = config.load(path)
    assert loaded.profiles["friends"].bindings == s.profiles["friends"].bindings
    assert loaded.audio.denoise_strength == 0.5
    assert loaded.output_size == (1280, 720)
    assert loaded.api.token == s.api.token


def test_unknown_and_missing_keys(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {"version": 1, "quality": "low", "from_the_future": 1, "audio": {"monitor": False, "x": 2}}
        )
    )
    s = config.load(path)
    assert s.quality == "low" and s.audio.monitor is False and s.audio.to_call is True
    assert set(s.profiles) == {"work", "friends", "stream"}


def test_broken_file_is_kept_aside(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    s = config.load(path)
    assert s.version == config.VERSION
    assert (tmp_path / "settings.old.json").exists()
    assert config.load(path).api.token == s.api.token  # defaults were written, the token is stable


def test_prerelease_file_is_replaced(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"camera": 0, "effects": {"like": True}}))
    s = config.load(path)
    assert s.camera == "" and (tmp_path / "settings.old.json").exists()


def test_first_load_persists_token(tmp_path):
    path = tmp_path / "settings.json"
    assert config.load(path).api.token == config.load(path).api.token


def test_work_profile_is_quiet():
    work = config.default_profiles()["work"]
    assert not work.reactions and not work.sounds and work.background == "blur"
