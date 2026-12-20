"""👍 A big thumbs-up pops near the hand with sparks; smaller ones float up behind you."""

from __future__ import annotations

import math

import numpy as np

from ...render.scene import Layer, Scene, emoji_row
from ..anim import hdr, smooth, spring
from ..base import Effect, EffectContext, PopEmoji
from ..palettes import GOLD
from ..particles import Sparks


class Likes(Effect):
    duration = 2.8

    def __init__(self, ctx: EffectContext, origin=None, emoji: str = "👍", **params) -> None:
        super().__init__(ctx, origin, **params)
        H = self.H
        self.layer = ctx.emoji_layer(emoji)
        self.pop = PopEmoji(self.layer, self.origin, H * 0.36)
        self.sparks = Sparks(self.rng)
        n = 46
        colors = np.where(self.rng.random((n, 1)) < 0.6, hdr(GOLD, 3.5), hdr((1, 1, 1), 3.0))
        self.sparks.burst(
            self.origin, n, (0.3 * H, 0.9 * H), (0.35, 0.8), colors, 1.8 * self.u, drag=4.0, gravity=0.3 * H
        )
        m = 7
        r = self.rng
        self.small = np.c_[
            self.origin[0] + r.uniform(-0.35, 0.35, m) * H,
            self.origin[1] + r.uniform(-0.05, 0.15, m) * H,
            r.uniform(0.15, 0.5, m),
            r.uniform(0.06, 0.1, m) * H,
            r.uniform(0, math.tau, m),
        ]

    def update(self, dt: float) -> None:
        super().update(dt)
        self.sparks.update(dt)

    def draw(self, scene: Scene) -> None:
        self.pop.draw(scene, self.t, self.H)
        scene[Layer.FRONT].glow.add(self.sparks.rows())
        for x, y, delay, size, phase in self.small:
            t = self.t - delay
            if 0 < t < 2.0:
                rot = (0.0, math.sin(t * 3 + phase) * 0.5, math.sin(t * 2 + phase) * 0.2)
                scene[Layer.BACK].emoji.add(
                    emoji_row(
                        x + math.sin(t * 2.5 + phase) * 12 * self.u,
                        y - t * self.H * 0.28,
                        size * spring(t, 2.5, 0.5),
                        rot,
                        smooth(t / 0.15) * smooth((2.0 - t) / 0.6),
                        self.layer,
                    )
                )
