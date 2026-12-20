"""Any emoji, flying in one of several styles. Closer (bigger) ones pass in front of you, the rest behind."""

from __future__ import annotations

import math
from enum import Enum

import numpy as np

from ...render.scene import EMOJI, Layer, Scene
from ..anim import hdr, springs
from ..base import Effect, EffectContext, PopEmoji
from ..particles import Sparks


class Flight(str, Enum):
    BURST = "burst"  # explodes out of the hand
    FOUNTAIN = "fountain"  # sprays up and falls in arcs
    RISE = "rise"  # floats up from the bottom
    RAIN = "rain"  # tumbles down from the top
    SWIRL = "swirl"  # spirals out of the hand


COUNT = {Flight.BURST: 38, Flight.FOUNTAIN: 64, Flight.RISE: 30, Flight.RAIN: 70, Flight.SWIRL: 42}


class EmojiFlight(Effect):
    duration = 4.6

    def __init__(
        self, ctx: EffectContext, origin=None, emoji: str = "✨", style: str = "burst", **params
    ) -> None:
        super().__init__(ctx, origin, **params)
        W, H, r = self.W, self.H, self.rng
        try:
            self.style = Flight(style)
        except ValueError:
            self.style = Flight.BURST
        self.layer = ctx.emoji_layer(emoji)
        n = self.n = COUNT[self.style]
        ox, oy = self.origin
        self.size = r.uniform(0.045, 0.11, n) * H
        self.front = r.random(n) < 0.3
        self.size[self.front] *= 1.45
        self.rot = r.uniform(0, math.tau, (n, 3))
        self.rot[:, 2] = r.uniform(-0.3, 0.3, n)
        self.spin = r.uniform(-1, 1, (n, 3)) * np.array([2.5, 3.0, 2.2])
        self.age = np.zeros(n)
        self.phase = r.uniform(0, math.tau, n)
        self.sway = np.zeros(n)
        self.gravity, self.drag = 0.0, 0.0
        at_hand = np.c_[np.full(n, ox), np.full(n, oy)]

        if self.style is Flight.BURST:
            a, s = r.uniform(0, math.tau, n), r.uniform(0.55, 1.45, n) * H
            self.pos, self.vel = at_hand, np.c_[np.cos(a) * s, np.sin(a) * s - 0.35 * H]
            self.delay, self.life = r.uniform(0, 0.12, n), r.uniform(1.8, 2.8, n)
            self.gravity, self.drag = 1.0 * H, 1.3
            self.spin[:, 2] *= 1.8
        elif self.style is Flight.FOUNTAIN:
            a, s = -math.pi / 2 + r.uniform(-0.42, 0.42, n), r.uniform(1.05, 1.5, n) * H
            self.pos, self.vel = at_hand, np.c_[np.cos(a) * s, np.sin(a) * s]
            self.delay, self.life = np.sort(r.uniform(0.05, 1.9, n)), r.uniform(1.8, 2.4, n)
            self.gravity, self.drag = 1.45 * H, 0.35
        elif self.style is Flight.RISE:
            self.pos = np.c_[r.uniform(0.04, 0.96, n) * W, H * r.uniform(1.06, 1.25, n)]
            self.vel = np.c_[r.uniform(-0.02, 0.02, n) * H, -r.uniform(0.24, 0.4, n) * H]
            self.delay, self.life = r.uniform(0.0, 1.6, n), np.full(n, 4.4)
            self.gravity = -0.03 * H
            self.sway = r.uniform(0.02, 0.045, n) * H
            self.spin *= 0.5
        elif self.style is Flight.RAIN:
            self.pos = np.c_[r.uniform(0.0, 1.0, n) * W, -r.uniform(0.06, 0.2, n) * H]
            self.vel = np.c_[r.uniform(-0.03, 0.03, n) * H, r.uniform(0.25, 0.45, n) * H]
            self.delay, self.life = r.uniform(0.0, 2.6, n), np.full(n, 3.6)
            self.gravity, self.drag = 0.25 * H, 0.6
            self.sway = r.uniform(0.02, 0.05, n) * H
        else:  # SWIRL: position is parametric, not simulated
            self.pos, self.vel = at_hand, np.zeros((n, 2))
            self.delay, self.life = np.linspace(0.0, 1.4, n), r.uniform(2.0, 2.6, n)
            self.theta0 = self.delay * 7.0
            self.radial = r.uniform(0.28, 0.4, n) * H

        self.pop = PopEmoji(self.layer, self.origin, H * 0.3) if self.style is not Flight.RAIN else None
        self.sparks = Sparks(r)
        if self.style in (Flight.BURST, Flight.SWIRL, Flight.FOUNTAIN):
            self.sparks.burst(
                self.origin,
                36,
                (0.3 * H, 0.9 * H),
                (0.3, 0.7),
                hdr((1.0, 0.9, 0.6), 3.0),
                1.6 * self.u,
                drag=4.0,
                gravity=0.3 * H,
            )

    def update(self, dt: float) -> None:
        super().update(dt)
        active = self.t > self.delay
        col = active[:, None]
        self.age = np.where(active, self.age + dt, 0.0)
        if self.style is Flight.SWIRL:
            theta = self.theta0 + self.age * 3.2
            rad = self.radial * self.age
            self.pos = np.c_[
                self.origin[0] + np.cos(theta) * rad,
                self.origin[1] + np.sin(theta) * rad * 0.75 - self.age * 0.12 * self.H,
            ]
        else:
            vel = self.vel * np.where(col, math.exp(-self.drag * dt), 1.0)
            vel[:, 1] += np.where(active, self.gravity * dt, 0.0)
            self.vel = vel
            self.pos = self.pos + np.where(col, vel * dt, 0.0)
        self.rot += np.where(col, self.spin * dt, 0.0)
        self.sparks.update(dt)

    def draw(self, scene: Scene) -> None:
        visible = (self.t > self.delay) & (self.age < self.life)
        if visible.any():
            tt = self.age
            fade = np.clip(tt / 0.1, 0, 1) * np.clip((self.life - tt) / (0.28 * self.life), 0, 1)
            rows = np.zeros((self.n, EMOJI.width), np.float32)
            rows[:, 0] = self.pos[:, 0] + np.sin(tt * 2.2 + self.phase) * self.sway
            rows[:, 1] = self.pos[:, 1]
            rows[:, 2] = self.size * np.maximum(springs(tt, 2.4, 0.42), 0.02)
            # rock in X/Y so they never turn edge-on; spin freely in the image plane
            rows[:, 3] = 0.45 * np.sin(self.rot[:, 0])
            rows[:, 4] = 0.55 * np.sin(self.rot[:, 1])
            rows[:, 5] = self.rot[:, 2] * (0.35 if self.style in (Flight.RISE, Flight.SWIRL) else 1.0)
            rows[:, 6] = fade
            rows[:, 7] = self.layer
            scene[Layer.FRONT].emoji.add(rows[visible & self.front])
            scene[Layer.BACK].emoji.add(rows[visible & ~self.front])
        scene[Layer.FRONT].glow.add(self.sparks.rows())
        if self.pop:
            self.pop.draw(scene, self.t, self.H)

    @property
    def done(self) -> bool:
        return self.t > float(np.max(self.delay + self.life)) or self.t > self.duration + 2.0
