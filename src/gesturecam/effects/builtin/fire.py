"""🔥 Flames lick up from the bottom of the frame with embers; warm flickering light on you."""

from __future__ import annotations

import math

import numpy as np

from ...render.scene import Layer, Scene
from ..anim import envelope, hdr
from ..base import Effect, EffectContext, PopEmoji
from ..particles import Sparks


class Fire(Effect):
    duration = 4.2

    def __init__(self, ctx: EffectContext, origin=None, emoji: str = "🔥", **params) -> None:
        super().__init__(ctx, origin, **params)
        self.pop = PopEmoji(ctx.emoji_layer(emoji), self.origin, self.H * 0.33)
        self.flames = Sparks(self.rng)
        self.embers = Sparks(self.rng)

    def update(self, dt: float) -> None:
        super().update(dt)
        W, H, r = self.W, self.H, self.rng
        if self.t < self.duration - 0.9:
            n = max(1, int(420 * dt))
            pos = np.c_[r.uniform(-0.05, 1.05, n) * W, H + r.uniform(0, 0.05, n) * H]
            vel = np.c_[r.uniform(-20, 20, n), -r.uniform(0.22, 0.45, n) * H]
            self.flames.emit(
                pos,
                vel,
                r.uniform(0.45, 0.9, n),
                hdr((1.0, 0.42, 0.08), 1.0),
                r.uniform(0.02, 0.045, n) * H,
                drag=0.8,
                gravity=-0.15 * H,
                trail=0.22,
            )
            m = max(1, int(40 * dt))
            pos = np.c_[r.uniform(0, W, m), np.full(m, float(H))]
            vel = np.c_[r.uniform(-40, 40, m), -r.uniform(0.3, 0.6, m) * H]
            self.embers.emit(
                pos,
                vel,
                r.uniform(1.0, 1.8, m),
                hdr((1.0, 0.6, 0.2), 3.0),
                1.5 * self.u,
                drag=0.5,
                trail=0.04,
            )
        if len(self.flames):  # turbulence
            self.flames.vel[:, 0] += np.sin(self.flames.pos[:, 1] * 0.02 + self.t * 6) * 120 * dt
        self.flames.update(dt)
        self.embers.update(dt)

    def draw(self, scene: Scene) -> None:
        e = envelope(self.t, self.duration, 0.3, 0.9)
        scene.darken = max(scene.darken, 0.35 * e)
        flicker = 0.8 + 0.2 * math.sin(self.t * 23) * math.sin(self.t * 7.3)
        scene.light += np.array([1.0, 0.45, 0.12], np.float32) * 0.45 * e * flicker
        f = self.flames
        if len(f):
            k = np.clip(1 - f.age / f.life, 0, 1)
            rows = f.rows(fade_power=1.0)
            # white-yellow core -> orange -> deep red as the flame cools
            rows[:, 5:8] = (
                np.c_[np.ones_like(k), 0.15 + 0.75 * k**1.5, 0.02 + 0.4 * k**4] * (k * 1.6)[:, None]
            )
            rows[:, 4] = f.width * (0.35 + 0.65 * k)
            scene[Layer.BACK].glow.add(rows)
        scene[Layer.BACK].glow.add(self.embers.rows())
        self.pop.draw(scene, self.t, self.H)
