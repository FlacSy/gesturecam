"""🎉 Confetti cannons fire from the bottom corners while more rains from above; tumbling 3D pieces."""

from __future__ import annotations

import math

import numpy as np

from ...render.scene import CONFETTI, ConfettiShape, Layer, Scene
from ..base import Effect, EffectContext, PopEmoji
from ..palettes import CONFETTI as COLORS
from ..palettes import FOIL


class Confetti(Effect):
    duration = 5.5

    def __init__(self, ctx: EffectContext, origin=None, count: int = 460, **params) -> None:
        super().__init__(ctx, origin, **params)
        W, H, r = self.W, self.H, self.rng
        n = int(count)
        cannon = r.random(n) < 0.6
        left = r.random(n) < 0.5
        angle = r.uniform(math.radians(58), math.radians(82), n)
        speed = r.uniform(1.2, 2.3, n) * H
        self.front = r.random(n) < 0.14
        self.pos = np.c_[
            np.where(cannon, np.where(left, -0.02 * W, 1.02 * W), r.uniform(0, 1, n) * W),
            np.where(cannon, H * 1.02, -r.uniform(0.02, 0.9, n) * H),
            np.where(self.front, r.uniform(-420, -120, n), r.uniform(0, 1100, n)),
        ].astype(np.float32)
        self.vel = np.c_[
            np.where(cannon, np.cos(angle) * speed * np.where(left, 1, -1), r.uniform(-0.05, 0.05, n) * H),
            np.where(cannon, -np.sin(angle) * speed, r.uniform(0.1, 0.25, n) * H),
        ].astype(np.float32)
        self.delay = np.where(cannon, r.uniform(0, 0.25, n), r.uniform(0.15, 0.6, n)).astype(np.float32)
        self.rot = r.uniform(0, math.tau, (n, 3)).astype(np.float32)
        self.spin = r.uniform(-11, 11, (n, 3)).astype(np.float32)
        self.shape = r.choice(
            [ConfettiShape.RECT, ConfettiShape.RECT, ConfettiShape.ROUND, ConfettiShape.FOIL], n
        )
        self.color = np.asarray(COLORS, np.float32)[r.integers(0, len(COLORS), n)]
        foil = self.shape == ConfettiShape.FOIL
        self.color[foil] = np.asarray(FOIL, np.float32)[r.integers(0, len(FOIL), foil.sum())]
        side = r.uniform(0.009, 0.014, n) * H
        self.size = np.c_[
            side, side * np.where(self.shape == ConfettiShape.ROUND, 1.0, r.uniform(1.6, 2.4, n))
        ]
        self.flutter = r.uniform(0, math.tau, n).astype(np.float32)
        self.pop = PopEmoji(ctx.emoji_layer("🎉"), self.origin, H * 0.3)

    def update(self, dt: float) -> None:
        super().update(dt)
        active = (self.t > self.delay)[:, None]
        drag = math.exp(-1.9 * dt)
        self.vel[:, 0] *= drag
        self.vel[:, 1] = self.vel[:, 1] * drag + self.H * 0.85 * dt
        self.flutter += dt * 5
        step = np.c_[
            self.vel[:, 0] + np.sin(self.flutter) * 0.06 * self.H, self.vel[:, 1], np.zeros(len(self.vel))
        ]
        self.pos += np.where(active, step * dt, 0)
        self.rot += np.where(active, self.spin * dt, 0)

    def draw(self, scene: Scene) -> None:
        active = self.t > self.delay
        rows = np.zeros((len(self.pos), CONFETTI.width), np.float32)
        rows[:, 0:3] = self.pos
        rows[:, 3:5] = self.size
        rows[:, 5:8] = self.rot
        rows[:, 8:11] = self.color
        rows[:, 11] = self.shape
        rows[:, 12] = np.clip((self.duration - self.t) / 1.0, 0, 1)
        scene[Layer.BACK].confetti.add(rows[active & ~self.front])
        scene[Layer.FRONT].confetti.add(rows[active & self.front])
        self.pop.draw(scene, self.t, self.H)
