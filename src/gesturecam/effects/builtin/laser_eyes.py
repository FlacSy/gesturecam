"""👀 Your eyes charge up red, then fire two beams that sweep the room; sparks fly where they hit."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ...render.scene import Layer, Scene, StreakMode, streak_row
from ..anim import envelope, hdr, smooth
from ..base import Effect, EffectContext, Eyes, FaceFollower
from ..particles import Sparks

CHARGE_TIME = 0.45


@dataclass(frozen=True)
class Palette:
    eye: tuple[float, float, float]  # glow around the eye
    core: tuple[float, float, float]  # hot centre
    beam: tuple[float, float, float]
    spark_hot: tuple[float, float, float]
    spark: tuple[float, float, float]
    light: tuple[float, float, float]  # light cast on the room


PALETTES = {
    "red": Palette(
        (1.0, 0.1, 0.05),
        (1.0, 0.85, 0.8),
        (1.0, 0.07, 0.04),
        (1.0, 0.9, 0.6),
        (1.0, 0.3, 0.08),
        (1.0, 0.12, 0.06),
    ),
    "blue": Palette(
        (0.1, 0.45, 1.0),
        (0.8, 0.92, 1.0),
        (0.1, 0.4, 1.0),
        (0.75, 0.9, 1.0),
        (0.2, 0.5, 1.0),
        (0.15, 0.4, 1.0),
    ),
}


class LaserEyes(Effect):
    duration = 4.6
    needs_face = True

    def __init__(self, ctx: EffectContext, origin=None, color: str = "red", **params) -> None:
        super().__init__(ctx, origin, **params)
        self.palette = PALETTES.get(color, PALETTES["red"])
        self.face = FaceFollower(self.W, self.H)
        self.sparks = Sparks(self.rng)
        self.phase = self.rng.uniform(0, math.tau)
        self.side = 1 if self.rng.random() < 0.5 else -1

    def set_face(self, eyes: Eyes | None) -> None:
        self.face.update(eyes)

    def _angle(self) -> float:
        """Sweep below the horizon, like scanning the room."""
        t = max(0.0, self.t - CHARGE_TIME)
        return (
            math.pi / 2 + self.side * 1.05 * math.sin(t * 1.15 + self.phase * 0.2) + 0.12 * math.sin(t * 5.3)
        )

    def _hit(self, p, angle: float) -> tuple[float, float, float, float]:
        """Where a ray from ``p`` leaves the frame."""
        dx, dy = math.cos(angle), math.sin(angle)
        hits = []
        if dx > 1e-4:
            hits.append((self.W - p[0]) / dx)
        if dx < -1e-4:
            hits.append(-p[0] / dx)
        if dy > 1e-4:
            hits.append((self.H - p[1]) / dy)
        if dy < -1e-4:
            hits.append(-p[1] / dy)
        t = min([h for h in hits if h > 0] or [self.W])
        return p[0] + dx * t, p[1] + dy * t, dx, dy

    def _firing(self) -> bool:
        return CHARGE_TIME < self.t < self.duration - 0.5

    def update(self, dt: float) -> None:
        super().update(dt)
        if self._firing():
            angle = self._angle()
            for eye in self.face.eye_points():
                hx, hy, dx, dy = self._hit(eye, angle)
                n = max(1, int(220 * dt))
                a = math.atan2(-dy, -dx) + self.rng.uniform(-1.2, 1.2, n)  # bounce back from the impact
                s = self.rng.uniform(0.25, 0.8, n) * self.H
                colors = np.where(
                    self.rng.random((n, 1)) < 0.4,
                    hdr(self.palette.spark_hot, 3.5),
                    hdr(self.palette.spark, 3.0),
                )
                self.sparks.emit(
                    (hx, hy),
                    np.c_[np.cos(a) * s, np.sin(a) * s],
                    self.rng.uniform(0.25, 0.6, n),
                    colors,
                    1.6 * self.u,
                    drag=2.5,
                    gravity=0.9 * self.H,
                    trail=0.05,
                )
        self.sparks.update(dt)

    def draw(self, scene: Scene) -> None:
        t = self.t
        e = envelope(t, self.duration, 0.3, 0.6)
        charge = smooth(t / CHARGE_TIME)
        fire = smooth((t - CHARGE_TIME) / 0.08) * smooth((self.duration - 0.5 - t) / 0.3)
        flicker = 0.85 + 0.15 * math.sin(t * 41) * math.sin(t * 17.3)
        scene.darken = max(scene.darken, 0.38 * e)
        scene.desat = max(scene.desat, 0.2 * e)
        pal = self.palette
        scene.light += np.array(pal.light, np.float32) * (0.25 * charge + 0.55 * fire) * flicker * e
        if 0 < t - CHARGE_TIME < 0.1:
            scene.flash = max(scene.flash, 0.18)

        front = scene[Layer.FRONT]
        reach = math.hypot(self.W, self.H) * 1.3
        angle = self._angle()
        for ex, ey in self.face.eye_points():
            glow = (0.04 + 0.02 * fire) * self.H
            front.glow.add(
                streak_row((ex, ey), (ex, ey), glow, hdr(pal.eye, 2.2 * charge * flicker), StreakMode.SPARK)
            )
            front.glow.add(
                streak_row((ex, ey), (ex, ey), glow * 0.32, hdr(pal.core, 4.0 * charge), StreakMode.SPARK)
            )
            if fire > 0.01:
                end = (ex + math.cos(angle) * reach, ey + math.sin(angle) * reach)
                front.glow.add(
                    streak_row(
                        (ex, ey), end, 0.012 * self.H, hdr(pal.beam, 2.6), StreakMode.EYE, fire * flicker
                    )
                )
        front.glow.add(self.sparks.rows())

    @property
    def done(self) -> bool:
        return self.t >= self.duration and not len(self.sparks)
