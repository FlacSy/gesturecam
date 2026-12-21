from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf

from gesturecam import config
from gesturecam.packs.loader import Binding
from gesturecam.packs.my_sounds import MySounds, SoundError


@pytest.fixture
def wav(tmp_path):
    path = tmp_path / "Мой бум!.wav"
    sf.write(path, (np.sin(np.linspace(0, 400, 24000)) * 0.3).astype(np.float32), 48000)
    return path


def test_add_rename_remove(tmp_path, wav, packs):
    from gesturecam.packs.loader import PackManager

    my = MySounds(tmp_path / "packs")
    sound_id = my.add(wav)
    assert sound_id.startswith("my.") and (tmp_path / "packs" / "my" / "pack.json").exists()

    manager = PackManager(packs.builtin_dir, tmp_path / "packs")
    manager.load()
    assert manager.sounds[sound_id].title("ru") == "Мой бум!"

    my.update(sound_id, name="Взрыв", icon="💣")
    manager.load()
    assert manager.sounds[sound_id].title("ru") == "Взрыв" and manager.sounds[sound_id].icon == "💣"

    my.remove(sound_id)
    manager.load()
    assert sound_id not in manager.sounds
    assert not list((tmp_path / "packs" / "my" / "sounds").iterdir())


def test_rejects_non_audio(tmp_path):
    fake = tmp_path / "virus.mp3"
    fake.write_bytes(b"not audio at all")
    with pytest.raises(SoundError):
        MySounds(tmp_path).add(fake)
    with pytest.raises(SoundError):
        MySounds(tmp_path).add(tmp_path / "notes.txt")


def test_core_removes_deleted_sound_from_bindings(tmp_path, wav, monkeypatch):
    from gesturecam.core import Core

    monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
    core = Core(config.Settings(), settings_path=tmp_path / "settings.json")
    sound_id = core.add_sound(wav)
    assert sound_id in core.packs.sounds
    core.settings.profile.bindings = {"ok": Binding("core.hearts", {}, sound_id)}
    core.remove_sound(sound_id)
    assert core.settings.profile.bindings["ok"] == Binding("core.hearts", {}, None)
    assert sound_id not in core.packs.sounds
