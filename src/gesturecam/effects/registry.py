"""Catalogue of available effects. Filled from packs; the UI and the API read it."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from .base import Effect


@dataclass(frozen=True)
class ParamSpec:
    """A user-tweakable parameter of an effect (shown in the UI, accepted by the API)."""

    name: str
    type: str  # "emoji" | "choice" | "int" | "float"
    default: Any
    label: dict[str, str] = field(default_factory=dict)
    choices: tuple[str, ...] = ()
    min: float | None = None
    max: float | None = None


@dataclass(frozen=True)
class EffectSpec:
    id: str  # "<pack>.<name>", e.g. "core.hearts"
    cls: type[Effect]
    name: dict[str, str]  # language -> display name
    icon: str
    category: str = "reactions"
    description: dict[str, str] = field(default_factory=dict)
    params: tuple[ParamSpec, ...] = ()
    pack: str = ""

    def title(self, lang: str = "ru") -> str:
        return self.name.get(lang) or self.name.get("en") or self.id

    def defaults(self) -> dict[str, Any]:
        return {p.name: p.default for p in self.params}


class EffectRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, EffectSpec] = {}

    def add(self, spec: EffectSpec) -> None:
        if spec.id in self._specs:
            raise ValueError(f"effect id {spec.id!r} is already registered")
        self._specs[spec.id] = spec

    def remove_pack(self, pack: str) -> None:
        for key in [k for k, s in self._specs.items() if s.pack == pack]:
            del self._specs[key]

    def get(self, effect_id: str) -> EffectSpec | None:
        return self._specs.get(effect_id)

    def __contains__(self, effect_id: str) -> bool:
        return effect_id in self._specs

    def __iter__(self) -> Iterator[EffectSpec]:
        return iter(self._specs.values())

    def __len__(self) -> int:
        return len(self._specs)
