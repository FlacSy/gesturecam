"""Effect base class and the context effects are created with."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import ClassVar

import numpy as np

from ..render.scene import Layer, Scene, emoji_row
from .anim import smooth, spring

Point = tuple[float, float]
Eyes = tuple[Point, Point]


@dataclass
class EffectContext:
    """Everything an effect needs from the outside world."""

    width: int
    height: int
    rng: np.random.Generator
    emoji: Callable[[str], float | None]  # emoji -> atlas layer (None if the font lacks it)

    @property
    def unit(self) -> float:
        """Pixel scale relative to 720p, for line widths and offsets."""
        return self.height / 720.0

    def emoji_layer(self, emoji: str, fallback: str = "✨") -> float:
        layer = self.emoji(emoji)
        if layer is None:
            layer = self.emoji(fallback)
        return layer if layer is not None else 0.0


class Effect:
    """One running instance of an effect.

    Subclasses simulate in :meth:`update` and push GPU instances into the scene in :meth:`draw`.
    ``origin`` is where it was triggered (usually the hand), in output pixels.
    """

    duration: ClassVar[float] = 3.0
    needs_face: ClassVar[bool] = False  # receives eye positions via set_face()
    freezes_frame: ClassVar[bool] = False  # the pipeline holds a still frame of the user while it runs

    def __init__(self, ctx: EffectContext, origin: Point | None = None, **params) -> None:
        self.ctx = ctx
        self.W, self.H = ctx.width, ctx.height
        self.u = ctx.unit
        self.rng = ctx.rng
        self.origin = np.array(origin if origin is not None else (self.W * 0.5, self.H * 0.6), np.float32)
        self.params = params
        self.t = 0.0

    def update(self, dt: float) -> None:
        self.t += dt

    def draw(self, scene: Scene) -> None:
        raise NotImplementedError

    def set_face(self, eyes: Eyes | None) -> None:
        """Eye positions in output pixels (only called when ``needs_face`` is set)."""

    @property
    def done(self) -> bool:
        return self.t >= self.duration


class FaceFollower:
    """Smooths eye positions from the face detector; falls back to a typical head position."""

    def __init__(self, width: int, height: int, smoothing: float = 0.6) -> None:
        self.width, self.height, self.k = width, height, smoothing
        self.eyes: np.ndarray | None = None

    def update(self, eyes: Eyes | None) -> None:
        if eyes is None:
            return
        e = np.asarray(eyes, np.float32)
        self.eyes = e if self.eyes is None else self.eyes + (e - self.eyes) * self.k

    def eye_points(self) -> np.ndarray:
        if self.eyes is not None:
            return self.eyes
        d = 0.045 * self.height
        y = self.height * 0.36
        return np.array([[self.width / 2 - d, y], [self.width / 2 + d, y]], np.float32)

    def face_center(self) -> Point:
        cx, cy = self.eye_points().mean(0)
        return float(cx), float(cy) + 0.035 * self.height


class PopEmoji:
    """A big emoji that springs in near the hand, wobbles in 3D, then floats away and fades."""

    def __init__(
        self,
        layer: float,
        pos,
        size: float,
        life: float = 2.3,
        delay: float = 0.0,
        rise: float = 0.05,
        spin: float = 0.6,
    ) -> None:
        self.layer, self.size, self.life, self.delay = layer, size, life, delay
        self.pos = np.asarray(pos, np.float32)
        self.rise, self.spin = rise, spin

    def draw(self, scene: Scene, t: float, height: float, layer: Layer = Layer.FRONT) -> None:
        t -= self.delay
        if not 0 <= t <= self.life:
            return
        out = smooth((self.life - t) / 0.45)
        wobble = math.exp(-2.2 * t)
        rot = (
            0.25 * wobble * math.sin(t * 7.0 + 1.0),
            self.spin * wobble * math.sin(t * 9.0),
            0.18 * wobble * math.sin(t * 6.0 + 2.0),
        )
        y = self.pos[1] - self.rise * height * t - (1 - out) * 0.08 * height
        scene[layer].emoji.add(
            emoji_row(
                self.pos[0],
                y,
                self.size * max(spring(t, 2.1, 0.38), 0.01),
                rot,
                smooth(t / 0.08) * out,
                self.layer,
            )
        )
