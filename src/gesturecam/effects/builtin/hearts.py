"""❤️ A big glossy 3D heart beats near the hand; dozens of smaller hearts rise behind you."""

from __future__ import annotations

import math

import numpy as np

from ...render.scene import SHAPE, Layer, Scene, ShapeKind, shape_row
from ..anim import envelope, hdr, smooth, spring, springs
from ..base import Effect, EffectContext
from ..palettes import HEARTS
from ..particles import Sparks


class Hearts(Effect):
    duration = 4.2
    BIG_LIFE = 2.6

    def __init__(self, ctx: EffectContext, origin=None, **params) -> None:
        super().__init__(ctx, origin, **params)
        W, H, r = self.W, self.H, self.rng
        n = 36
        from_bottom = r.random(n) < 0.55
        self.x = np.where(
            from_bottom, r.uniform(0.05, 0.95, n) * W, self.origin[0] + r.uniform(-0.3, 0.3, n) * H
        )
        self.y0 = np.where(
            from_bottom, H * r.uniform(1.05, 1.25, n), self.origin[1] + r.uniform(-0.05, 0.1, n) * H
        )
        self.z = r.uniform(-150, 1300, n)
        self.size = r.uniform(0.035, 0.07, n) * H
        self.speed = r.uniform(0.17, 0.32, n) * H
        self.delay = r.uniform(0.05, 1.4, n)
        self.phase = r.uniform(0, math.tau, n)
        self.color = np.asarray(HEARTS, np.float32)[r.integers(0, len(HEARTS), n)]
        self.sparks = Sparks(r)
        self.sparks.burst(
            self.origin,
            30,
            (0.3 * H, 0.8 * H),
            (0.4, 0.8),
            hdr((1.0, 0.45, 0.6), 3.0),
            1.8 * self.u,
            drag=4.0,
            gravity=0.2 * H,
        )

    def update(self, dt: float) -> None:
        super().update(dt)
        self.sparks.update(dt)

    def draw(self, scene: Scene) -> None:
        t, H = self.t, self.H
        scene.light += np.array([1.0, 0.35, 0.5], np.float32) * 0.10 * envelope(t, self.duration, 0.3, 1.0)
        if t < self.BIG_LIFE:
            out = smooth((self.BIG_LIFE - t) / 0.5)
            wobble = math.exp(-1.3 * t)
            beat = 1 + 0.06 * max(0.0, math.sin(t * 7.5)) ** 8
            rot = (0.15 * wobble * math.sin(t * 5), 0.9 * wobble * math.sin(t * 4.5), 0.08 * math.sin(t * 3))
            y = self.origin[1] - t * 0.04 * H - (1 - out) * 0.1 * H
            scene[Layer.FRONT].shapes.add(
                shape_row(
                    self.origin[0],
                    y,
                    -100,
                    H * 0.15 * spring(t, 1.9, 0.36) * beat,
                    rot,
                    (0.97, 0.07, 0.2),
                    ShapeKind.HEART,
                    smooth(t / 0.06) * out,
                )
            )
        scene[Layer.FRONT].glow.add(self.sparks.rows())

        tt = t - self.delay
        visible = tt > 0
        if not visible.any():
            return
        tt = np.maximum(tt, 0)
        rows = np.zeros((len(tt), SHAPE.width), np.float32)
        rows[:, 0] = self.x + np.sin(tt * 1.8 + self.phase) * 0.03 * H
        rows[:, 1] = self.y0 - self.speed * tt
        rows[:, 2] = self.z
        rows[:, 3] = self.size * springs(tt, 2.2, 0.45)
        rows[:, 4] = 0.2 * np.sin(tt * 2 + self.phase)
        rows[:, 5] = 0.9 * np.sin(tt * 1.6 + self.phase)
        rows[:, 6] = 0.25 * np.sin(tt * 1.3 + self.phase)
        rows[:, 7:10] = self.color
        rows[:, 10] = ShapeKind.HEART
        rows[:, 11] = np.clip(tt / 0.15, 0, 1) * np.clip((self.duration - t) / 0.8, 0, 1)
        scene[Layer.BACK].shapes.add(rows[visible])
