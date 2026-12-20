"""Content packs: a folder (or a ``.gcpack`` zip) with ``pack.json``, assets and optionally Python effects.

Effect classes are referenced either by an importable path (``gesturecam.effects.builtin.likes:Likes``, used
by the bundled packs) or by a file inside the pack (``effects.py:Sparkles``). The second form runs code
from the pack, so it is only loaded for packs the user marked as trusted.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import logging
import shutil
import sys
import zipfile
from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..effects.base import Effect
from ..effects.registry import EffectRegistry, EffectSpec, ParamSpec

log = logging.getLogger(__name__)

MANIFEST = "pack.json"
FORMAT_VERSION = 1


class PackError(Exception):
    pass


@dataclass(frozen=True)
class SoundSpec:
    id: str  # "<pack>.<name>"
    path: Path
    name: dict[str, str]
    icon: str = "🎵"
    pack: str = ""

    def title(self, lang: str = "ru") -> str:
        return self.name.get(lang) or self.name.get("en") or self.id


@dataclass(frozen=True)
class Binding:
    """What a gesture does: an effect (with params), a sound, or both."""

    effect: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    sound: str | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.effect:
            out["effect"] = self.effect
        if self.params:
            out["params"] = dict(self.params)
        if self.sound:
            out["sound"] = self.sound
        return out

    @classmethod
    def from_json(cls, data: dict[str, Any] | None) -> Binding:
        data = data or {}
        return cls(
            effect=data.get("effect") or None,
            params=dict(data.get("params") or {}),
            sound=data.get("sound") or None,
        )

    @property
    def empty(self) -> bool:
        return not (self.effect or self.sound)


@dataclass
class Pack:
    id: str
    version: str
    path: Path
    name: dict[str, str]
    description: dict[str, str]
    author: str
    builtin: bool
    effects: list[EffectSpec] = field(default_factory=list)
    sounds: list[SoundSpec] = field(default_factory=list)
    bindings: dict[str, Binding] = field(default_factory=dict)

    def title(self, lang: str = "ru") -> str:
        return self.name.get(lang) or self.name.get("en") or self.id


def _text(value: Any) -> dict[str, str]:
    if isinstance(value, str):
        return {"en": value}
    if isinstance(value, dict):
        return {str(k): str(v) for k, v in value.items()}
    return {}


def _load_class(ref: str, pack_dir: Path, pack_id: str, allow_code: bool) -> type[Effect]:
    module_ref, _, attr = ref.partition(":")
    if not attr:
        raise PackError(f"effect class must look like 'module:Class', got {ref!r}")
    if module_ref.endswith(".py"):
        if not allow_code:
            raise PackError(f"pack {pack_id!r} contains code and is not trusted")
        file = (pack_dir / module_ref).resolve()
        if pack_dir.resolve() not in file.parents:
            raise PackError(f"{ref!r} points outside the pack")
        name = f"gesturecam_pack_{pack_id}_{file.stem}"
        spec = importlib.util.spec_from_file_location(name, file)
        if spec is None or spec.loader is None:
            raise PackError(f"cannot import {file}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    else:
        if not module_ref.startswith("gesturecam."):
            raise PackError(f"only gesturecam.* modules may be imported by name, got {module_ref!r}")
        module = importlib.import_module(module_ref)
    cls = getattr(module, attr, None)
    if not (isinstance(cls, type) and issubclass(cls, Effect)):
        raise PackError(f"{ref!r} is not an Effect subclass")
    return cls


def read_pack(path: Path, *, builtin: bool = False, allow_code: bool = False) -> Pack:
    manifest_path = path / MANIFEST
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise PackError(f"{manifest_path}: {e}") from e
    if int(data.get("format", 1)) > FORMAT_VERSION:
        raise PackError(f"{path.name}: made for a newer GestureCam")
    pack_id = str(data.get("id") or "")
    if not pack_id.isidentifier():
        raise PackError(f"{path.name}: 'id' must be a simple identifier, got {pack_id!r}")

    pack = Pack(
        id=pack_id,
        version=str(data.get("version", "0")),
        path=path,
        name=_text(data.get("name")),
        description=_text(data.get("description")),
        author=str(data.get("author", "")),
        builtin=builtin,
    )

    for item in data.get("effects", []):
        try:
            params = tuple(
                ParamSpec(
                    name=p["name"],
                    type=p.get("type", "choice"),
                    default=p.get("default"),
                    label=_text(p.get("label")),
                    choices=tuple(p.get("choices", ())),
                    min=p.get("min"),
                    max=p.get("max"),
                )
                for p in item.get("params", [])
            )
            pack.effects.append(
                EffectSpec(
                    id=f"{pack_id}.{item['id']}",
                    cls=_load_class(item["class"], path, pack_id, allow_code or builtin),
                    name=_text(item.get("name")),
                    icon=item.get("icon", "✨"),
                    category=item.get("category", "reactions"),
                    description=_text(item.get("description")),
                    params=params,
                    pack=pack_id,
                )
            )
        except (KeyError, PackError, ImportError) as e:
            log.warning("pack %s: skipping effect %s: %s", pack_id, item.get("id"), e)

    for item in data.get("sounds", []):
        file = (path / item["file"]).resolve()
        if path.resolve() not in file.parents or not file.is_file():
            log.warning("pack %s: missing sound file %s", pack_id, item.get("file"))
            continue
        pack.sounds.append(
            SoundSpec(
                id=f"{pack_id}.{item['id']}",
                path=file,
                name=_text(item.get("name")),
                icon=item.get("icon", "🎵"),
                pack=pack_id,
            )
        )

    for gesture, binding in (data.get("bindings") or {}).items():
        pack.bindings[gesture] = Binding.from_json(binding)
    return pack


class PackManager:
    """Discovers packs, keeps the effect registry and the sound list in sync with what is enabled."""

    def __init__(self, builtin_dir: Path, user_dir: Path) -> None:
        self.builtin_dir = builtin_dir
        self.user_dir = user_dir
        self.effects = EffectRegistry()
        self.sounds: dict[str, SoundSpec] = {}
        self.packs: dict[str, Pack] = {}
        self.errors: dict[str, str] = {}

    def load(self, disabled: Collection[str] = (), trusted: Collection[str] = ()) -> None:
        self.effects = EffectRegistry()
        self.sounds.clear()
        self.packs.clear()
        self.errors.clear()
        sources = [(d, True) for d in sorted(self.builtin_dir.glob("*/")) if (d / MANIFEST).is_file()]
        if self.user_dir.is_dir():
            sources += [(d, False) for d in sorted(self.user_dir.glob("*/")) if (d / MANIFEST).is_file()]
        for directory, builtin in sources:
            try:
                pack = read_pack(directory, builtin=builtin, allow_code=directory.name in trusted)
            except PackError as e:
                self.errors[directory.name] = str(e)
                log.warning("%s", e)
                continue
            if pack.id in self.packs:
                self.errors[directory.name] = f"duplicate pack id {pack.id!r}"
                continue
            self.packs[pack.id] = pack
            if pack.id in disabled:
                continue
            for spec in pack.effects:
                self.effects.add(spec)
            self.sounds.update({s.id: s for s in pack.sounds})

    def default_bindings(self) -> dict[str, Binding]:
        """Bindings suggested by packs (built-in first, so user packs can override them)."""
        out: dict[str, Binding] = {}
        for pack in sorted(self.packs.values(), key=lambda p: not p.builtin):
            out.update(pack.bindings)
        return out

    def install(self, archive: Path) -> Pack:
        """Install a ``.gcpack`` (zip with pack.json at its root or in one top folder)."""
        with zipfile.ZipFile(archive) as z:
            names = z.namelist()
            root = (
                ""
                if MANIFEST in names
                else next(
                    (
                        n.split("/")[0] + "/"
                        for n in names
                        if n.endswith("/" + MANIFEST) and n.count("/") == 1
                    ),
                    None,
                )
            )
            if root is None:
                raise PackError(f"{archive.name}: no {MANIFEST} inside")
            manifest = json.loads(z.read(root + MANIFEST))
            pack_id = str(manifest.get("id") or "")
            if not pack_id.isidentifier():
                raise PackError(f"{archive.name}: invalid pack id")
            target = self.user_dir / pack_id
            staging = self.user_dir / f".{pack_id}.installing"
            shutil.rmtree(staging, ignore_errors=True)
            staging.mkdir(parents=True)
            for member in z.infolist():
                if not member.filename.startswith(root) or member.is_dir():
                    continue
                rel = Path(member.filename[len(root) :])
                dest = (staging / rel).resolve()
                if staging.resolve() not in dest.parents:  # zip-slip
                    raise PackError(f"{archive.name}: unsafe path {member.filename!r}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(member))
        read_pack(staging)  # validate before replacing an installed version
        shutil.rmtree(target, ignore_errors=True)
        staging.rename(target)
        return read_pack(target)

    @staticmethod
    def has_code(pack: Pack) -> bool:
        """True if the pack ships Python effects (they only load once the user trusts the pack)."""
        return any(pack.path.rglob("*.py"))

    def uninstall(self, pack_id: str) -> None:
        pack = self.packs.get(pack_id)
        if pack is None or pack.builtin:
            raise PackError(f"cannot uninstall {pack_id!r}")
        shutil.rmtree(pack.path)
