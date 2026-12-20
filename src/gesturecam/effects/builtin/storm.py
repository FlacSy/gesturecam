"""👎 A storm rolls in: grey, cold grade, rain with splashes, clouds and the occasional lightning strike."""

from __future__ import annotations

import itertools
import math

import numpy as np

from ...render.scene import STREAK, Layer, Scene, StreakMode, emoji_row, streak_row
from ..anim import envelope, smooth
from ..base import Effect, EffectContext, PopEmoji
from ..particles import Sparks

BOLT_LIFE = 0.35
RAIN_COLOR = np.array([0.75, 0.82, 1.0], np.float32)


class Storm(Effect):
    duration = 4.8

    def __init__(self, ctx: EffectContext, origin=None, emoji: str = "👎", **params) -> None:
        super().__init__(ctx, origin, **params)
        W, H, r = self.W, self.H, self.rng
        self.pop = PopEmoji(ctx.emoji_layer(emoji), self.origin, H * 0.34, life=2.6, rise=-0.02)
        n = 650
        self.depth = r.random(n).astype(np.float32)  # 0 far .. 1 near
        self.x = r.uniform(-0.1, 1.1, n).astype(np.float32) * W
        self.y = r.uniform(-1.0, 1.0, n).astype(np.float32) * H
        self.speed = (r.uniform(1.4, 2.2, n) * (0.55 + 0.45 * self.depth)).astype(np.float32) * H
        self.splashes = Sparks(r)
        self.bolts: list[list] = []  # [segments, age]
        self.next_bolt = r.uniform(0.6, 1.0)
        self.flash = 0.0
        clouds = [ctx.emoji_layer("🌧"), ctx.emoji_layer("☁")]
        self.clouds = [
            (
                W * (0.12 + 0.38 * i) + r.uniform(-40, 40) * self.u,
                H * r.uniform(0.07, 0.14),
                H * r.uniform(0.30, 0.38),
                r.uniform(0, math.tau),
                clouds[i % 2],
            )
            for i in range(3)
        ]

    def _strike(self) -> None:
        """Midpoint-displacement bolt with a couple of branches."""
        W, H, r = self.W, self.H, self.rng
        x0 = r.uniform(0.15, 0.85) * W
        pts = [(x0, -10.0), (x0 + r.uniform(-0.15, 0.15) * W, r.uniform(0.6, 0.85) * H)]
        spread = 0.12 * W
        for _ in range(6):
            refined = [pts[0]]
            for a, b in itertools.pairwise(pts):
                mid = (
                    (a[0] + b[0]) / 2 + r.uniform(-spread, spread),
                    (a[1] + b[1]) / 2 + r.uniform(-spread, spread) * 0.3,
                )
                refined += [mid, b]
            pts = refined
            spread *= 0.55
        segments = [(a, b, 1.0) for a, b in itertools.pairwise(pts)]
        for _ in range(2):
            i = int(r.integers(len(pts) // 4, len(pts) * 3 // 4))
            p = pts[i]
            lean = 0.02 * W if i % 2 else -0.02 * W
            for _ in range(8):
                q = (p[0] + r.uniform(-0.05, 0.05) * W + lean, p[1] + r.uniform(0.01, 0.05) * H)
                segments.append((p, q, 0.5))
                p = q
        self.bolts.append([segments, 0.0])
        self.flash = 0.45

    def update(self, dt: float) -> None:
        super().update(dt)
        W, H = self.W, self.H
        self.y += self.speed * dt
        self.x -= self.speed * 0.12 * dt
        landed = self.y > H
        if landed.any() and self.t < self.duration - 1.0:
            for i in np.flatnonzero(landed & (self.depth > 0.55))[:6]:
                a = self.rng.uniform(-2.6, -0.5, 3)
                s = self.rng.uniform(0.05, 0.12, 3) * H
                self.splashes.emit(
                    (self.x[i], H - 4),
                    np.c_[np.cos(a) * s, np.sin(a) * s],
                    0.25,
                    (0.5, 0.55, 0.65),
                    1.2 * self.u,
                    drag=2,
                    gravity=0.8 * H,
                    trail=0.03,
                )
        self.y[landed] -= H * 1.15
        self.x[landed] = self.rng.uniform(0, 1.15, landed.sum()) * W
        self.splashes.update(dt)
        if self.next_bolt <= self.t < self.duration - 1.2:
            self._strike()
            self.next_bolt = self.t + self.rng.uniform(1.0, 1.8)
        for bolt in self.bolts:
            bolt[1] += dt
        self.bolts = [b for b in self.bolts if b[1] < BOLT_LIFE]
        self.flash = max(0.0, self.flash - dt * 2.2)

    def draw(self, scene: Scene) -> None:
        e = envelope(self.t, self.duration, 0.5, 1.0)
        scene.darken = max(scene.darken, 0.32 * e)
        scene.desat = max(scene.desat, 0.55 * e)
        scene.tint = scene.tint * (1 + (np.array([0.82, 0.9, 1.1], np.float32) - 1) * e)
        scene.flash = max(scene.flash, self.flash * 0.35)
        scene.light += np.array([0.7, 0.8, 1.0], np.float32) * self.flash * 1.2

        length = (0.025 + 0.06 * self.depth) * self.H
        rain = np.empty((len(self.depth), STREAK.width), np.float32)
        rain[:, 0] = self.x + length * 0.12
        rain[:, 1] = self.y - length
        rain[:, 2] = self.x
        rain[:, 3] = self.y
        rain[:, 4] = (0.6 + 1.4 * self.depth) * self.u
        rain[:, 5:8] = RAIN_COLOR * ((0.10 + 0.35 * self.depth) * e)[:, None]
        rain[:, 8] = 1.0
        rain[:, 9] = StreakMode.RAIN
        near = self.depth > 0.93
        scene[Layer.BACK].glow.add(rain[~near])
        close = rain[near].copy()
        close[:, 4] *= 2.2
        scene[Layer.FRONT].glow.add(close)
        splashes = self.splashes.rows(fade_power=1.0)
        splashes[:, 5:8] *= e
        scene[Layer.BACK].glow.add(splashes)

        drop_in = (1 - smooth(self.t / 0.6)) * -0.2 * self.H
        for x, y, size, phase, layer in self.clouds:
            scene[Layer.BACK].emoji.add(
                emoji_row(
                    x + math.sin(self.t * 0.6 + phase) * 15 * self.u,
                    y + drop_in,
                    size,
                    (0.0, math.sin(self.t * 0.5 + phase) * 0.2, 0.0),
                    e,
                    layer,
                )
            )
        for segments, age in self.bolts:
            k = (1 - age / BOLT_LIFE) * (0.4 + 0.6 * (self.rng.random() > 0.3))
            scene[Layer.BACK].glow.add(
                [
                    streak_row(
                        a, b, 2.2 * self.u * w, np.array([0.75, 0.85, 1.0]) * 6 * k * w, StreakMode.SPARK
                    )
                    for a, b, w in segments
                ]
            )
        self.pop.draw(scene, self.t, self.H)
