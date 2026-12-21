"""What effects draw each frame: GPU instance batches per layer, plus global lighting and post-processing.

Coordinates are output pixels with y pointing down. ``z`` is depth: 0 is the screen plane, positive is farther
away (smaller), negative is closer to the viewer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, IntEnum

import numpy as np


class Layer(str, Enum):
    BACK = "back"  # behind the person (occluded by the segmentation mask)
    FRONT = "front"  # in front of the person


class ShapeKind(IntEnum):
    BALLOON = 0
    HEART = 1
    SPHERE = 2


class ConfettiShape(IntEnum):
    RECT = 0
    ROUND = 1
    FOIL = 2


class StreakMode(IntEnum):
    """Must match shaders/common/streak_modes.glsl."""

    SPARK = 0  # additive, bright head at p1
    BEAM = 1  # additive laser beam with haze
    RAIN = 2  # additive, dim
    LINE = 3  # solid line (premultiplied), e.g. balloon strings
    EYE = 4  # additive widening cone (laser eyes)
    TUBE = 5  # additive neon tube


@dataclass(frozen=True)
class InstanceLayout:
    """Column layout of one instance kind; ``fmt``/``attrs`` describe the vertex buffer for moderngl."""

    fmt: str
    attrs: tuple[str, ...]
    width: int


SHAPE = InstanceLayout(
    "3f 1f 3f 3f 1f 1f/i", ("i_pos", "i_size", "i_rot", "i_color", "i_kind", "i_alpha"), 12
)
CONFETTI = InstanceLayout(
    "3f 2f 3f 3f 1f 1f/i", ("i_pos", "i_size", "i_rot", "i_color", "i_shape", "i_alpha"), 13
)
STREAK = InstanceLayout(
    "2f 2f 1f 3f 1f 1f/i", ("i_p0", "i_p1", "i_width", "i_color", "i_alpha", "i_mode"), 10
)
EMOJI = InstanceLayout("2f 1f 3f 1f 1f/i", ("i_pos", "i_size", "i_rot", "i_alpha", "i_layer"), 8)


class Batch:
    """Accumulates instance rows of one layout during a frame."""

    def __init__(self, layout: InstanceLayout) -> None:
        self.layout = layout
        self._rows: list[np.ndarray] = []

    def add(self, rows: np.ndarray | list) -> None:
        arr = np.asarray(rows, dtype=np.float32)
        if arr.size:
            self._rows.append(arr.reshape(-1, self.layout.width))

    def data(self) -> np.ndarray | None:
        return np.concatenate(self._rows) if self._rows else None

    def clear(self) -> None:
        self._rows.clear()

    def __bool__(self) -> bool:
        return bool(self._rows)


# --- row builders: keep effect code readable instead of hand-packing columns -----------------------------


def shape_row(x, y, z, size, rot, color, kind: ShapeKind, alpha) -> list[float]:
    return [x, y, z, size, *rot, *color, float(kind), alpha]


def streak_row(p0, p1, width, color, mode: StreakMode, alpha=1.0) -> list[float]:
    return [p0[0], p0[1], p1[0], p1[1], width, *color, alpha, float(mode)]


def emoji_row(x, y, size, rot, alpha, layer) -> list[float]:
    return [x, y, size, *rot, alpha, layer]


@dataclass
class PostFX:
    """Full-frame post-processing. Effects combine: zoom/tint multiply, shift adds, the rest take the max."""

    zoom: float = 1.0
    center: tuple[float, float] = (0.5, 0.5)  # uv the zoom is centred on
    shift: tuple[float, float] = (0.0, 0.0)  # uv offset (camera shake)
    split: float = 0.0  # RGB split in px at 1280-wide output
    mono: float = 0.0
    contrast: float = 1.0
    vignette: float = 0.0
    grain: float = 0.0
    invert: float = 0.0
    tint: tuple[float, float, float] = (1.0, 1.0, 1.0)
    fry: float = 0.0  # "deep-fried" meme look: pixelation, JPEG blocks, posterised oversaturated colour


@dataclass
class LayerBatches:
    shapes: Batch = field(default_factory=lambda: Batch(SHAPE))
    confetti: Batch = field(default_factory=lambda: Batch(CONFETTI))
    glow: Batch = field(default_factory=lambda: Batch(STREAK))  # additive streaks
    lines: Batch = field(default_factory=lambda: Batch(STREAK))  # solid streaks
    emoji: Batch = field(default_factory=lambda: Batch(EMOJI))

    def all(self) -> tuple[Batch, ...]:
        return self.shapes, self.confetti, self.glow, self.lines, self.emoji


class Scene:
    """Rebuilt from scratch every frame by the active effects."""

    def __init__(self) -> None:
        self.layers = {Layer.BACK: LayerBatches(), Layer.FRONT: LayerBatches()}
        self.reset()

    def __getitem__(self, layer: Layer) -> LayerBatches:
        return self.layers[layer]

    def reset(self) -> None:
        for lb in self.layers.values():
            for batch in lb.all():
                batch.clear()
        self.darken = 0.0
        self.desat = 0.0
        self.haze = 0.0
        self.flash = 0.0
        self.tint = np.ones(3, np.float32)
        self.light = np.zeros(3, np.float32)  # coloured light the effects cast on you and the room
        self.post = PostFX()

    @property
    def empty(self) -> bool:
        has_instances = any(batch for lb in self.layers.values() for batch in lb.all())
        return (
            not has_instances
            and self.darken == 0
            and self.flash == 0
            and not self.light.any()
            and self.post == PostFX()
        )
