from __future__ import annotations

import json
import zipfile

import pytest

from gesturecam.packs.loader import Binding, PackError, PackManager

MANIFEST = {
    "id": "extra",
    "version": "1.0",
    "name": {"en": "Extra"},
    "effects": [
        {"id": "boom", "class": "effects.py:Boom", "icon": "💥"},
        {"id": "hearts2", "class": "gesturecam.effects.builtin.hearts:Hearts", "icon": "💖"},
    ],
    "sounds": [{"id": "pop", "file": "pop.wav"}],
    "bindings": {"thumbs_up": {"effect": "extra.hearts2"}},
}
CODE = """
from gesturecam.effects.base import Effect
class Boom(Effect):
    def draw(self, scene):
        pass
"""


def make_pack(tmp_path, manifest=MANIFEST, extra_files=None):
    archive = tmp_path / "extra.gcpack"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("extra/pack.json", json.dumps(manifest))
        z.writestr("extra/effects.py", CODE)
        z.writestr("extra/pop.wav", b"RIFF")
        for name, data in (extra_files or {}).items():
            z.writestr(name, data)
    return archive


def test_builtin_packs_load(packs):
    assert {"core", "fun", "sounds"} <= set(packs.packs)
    assert not packs.errors
    assert "core.emoji" in packs.effects
    assert "sounds.edit_phonk" in packs.sounds
    assert packs.default_bindings()["z_hands"] == Binding(effect="fun.edit", sound="sounds.edit_phonk")


def test_install_untrusted_pack_skips_code(tmp_path, packs):
    pm = PackManager(packs.builtin_dir, tmp_path / "user")
    pm.install(make_pack(tmp_path))
    pm.load()
    assert "extra.hearts2" in pm.effects
    assert "extra.boom" not in pm.effects  # code is not run until the pack is trusted
    assert pm.default_bindings()["thumbs_up"].effect == "extra.hearts2"  # user packs override built-ins
    pm.load(trusted={"extra"})
    assert "extra.boom" in pm.effects


def test_disabled_pack_contributes_nothing(packs):
    pm = PackManager(packs.builtin_dir, packs.user_dir)
    pm.load(disabled={"fun"})
    assert "fun.edit" not in pm.effects and "fun" in pm.packs


def test_zip_slip_is_rejected(tmp_path, packs):
    pm = PackManager(packs.builtin_dir, tmp_path / "user")
    with pytest.raises(PackError):
        pm.install(make_pack(tmp_path, extra_files={"extra/../../evil.txt": "x"}))
    assert not (tmp_path / "evil.txt").exists()


def test_by_name_imports_are_limited_to_gesturecam(tmp_path, packs):
    manifest = dict(MANIFEST, effects=[{"id": "x", "class": "os:system"}])
    pm = PackManager(packs.builtin_dir, tmp_path / "user")
    pm.install(make_pack(tmp_path, manifest))
    pm.load()
    assert "extra.x" not in pm.effects


def test_binding_roundtrip():
    b = Binding(effect="core.emoji", params={"emoji": "🦄"}, sound="sounds.boom")
    assert Binding.from_json(b.to_json()) == b
    assert Binding.from_json({}).empty


def test_finds_loopback_device_with_quoted_label(tmp_path, monkeypatch):
    import os

    from gesturecam.output import virtual_camera

    for dev, name in (
        ("video0", "Webcam: Webcam"),
        ("video42", 'GestureCam"'),
        ("video43", '"OBS Virtual Camera'),
    ):
        (tmp_path / dev).mkdir()
        (tmp_path / dev / "name").write_text(name + "\n")
    real_isdir, real_listdir, real_open = os.path.isdir, os.listdir, open
    base = "/sys/class/video4linux"
    monkeypatch.setattr(os.path, "isdir", lambda p: True if p == base else real_isdir(p))
    monkeypatch.setattr(os, "listdir", lambda p: real_listdir(tmp_path) if p == base else real_listdir(p))
    monkeypatch.setattr(
        "builtins.open", lambda p, *a, **k: real_open(str(p).replace(base, str(tmp_path)), *a, **k)
    )
    assert virtual_camera.find_loopback_device() == "/dev/video42"
