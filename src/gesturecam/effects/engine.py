"""Runs active effects and builds the scene for the renderer every frame."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import numpy as np

from ..render.scene import Scene
from .base import Effect, EffectContext, Eyes, Point
from .registry import EffectRegistry

log = logging.getLogger(__name__)


class EffectEngine:
    def __init__(
        self,
        registry: EffectRegistry,
        width: int,
        height: int,
        emoji: Callable[[str], float | None],
        max_active: int = 4,
        seed: int | None = None,
    ) -> None:
        self.registry = registry
        self.ctx = EffectContext(width, height, np.random.default_rng(seed), emoji)
        self.max_active = max_active
        self.active: list[tuple[str, Effect]] = []
        self.scene = Scene()
        self.face: Eyes | None = None  # eye positions in output pixels, fed by the pipeline

    def trigger(
        self, effect_id: str, origin: Point | None = None, params: dict[str, Any] | None = None
    ) -> bool:
        spec = self.registry.get(effect_id)
        if spec is None:
            log.warning("unknown effect %r", effect_id)
            return False
        kwargs = {**spec.defaults(), **(params or {})}
        try:
            effect = spec.cls(self.ctx, origin, **kwargs)
        except Exception:
            log.exception("effect %s failed to start", effect_id)
            return False
        if len(self.active) >= self.max_active:
            self.active.pop(0)
        self.active.append((effect_id, effect))
        return True

    def clear(self) -> None:
        self.active.clear()

    @property
    def wants_freeze(self) -> bool:
        return any(e.freezes_frame for _, e in self.active)

    @property
    def needs_face(self) -> bool:
        return any(e.needs_face for _, e in self.active)

    def step(self, dt: float) -> Scene:
        scene = self.scene
        scene.reset()
        alive = []
        for effect_id, effect in self.active:
            try:
                if effect.needs_face:
                    effect.set_face(self.face)
                effect.update(dt)
                if not effect.done:
                    effect.draw(scene)
                    alive.append((effect_id, effect))
            except Exception:  # a broken (third-party) effect must not take the camera down
                log.exception("effect %s crashed and was stopped", effect_id)
        self.active = alive
        return scene
