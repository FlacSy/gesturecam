"""💪 "Old god": the picture goes deep-fried and cold blue, your eyes charge and fire blue lasers, lightning
strikes around you with white flashes, the frame shakes, and flexed arms pop up beside you."""

from __future__ import annotations

import math

import numpy as np

from ...render.scene import Layer, Scene
from .. import lightning
from ..anim import envelope, smooth
from ..base import Effect, EffectContext, Eyes, PopEmoji
from .laser_eyes import LaserEyes

BOLT_LIFE = 0.28
BOLT_COLOR = (0.55, 0.75, 1.0)


class OldGod(Effect):
    duration = 5.0
    needs_face = True

    def __init__(self, ctx: EffectContext, origin=None, emoji: str = "💪", **params) -> None:
        super().__init__(ctx, origin, **params)
        W, H = self.W, self.H
        self.lasers = LaserEyes(ctx, origin, color="blue")
        arm = ctx.emoji_layer(emoji)
        ox, oy = self.origin
        other = W - ox if abs(ox - W / 2) > 0.08 * W else ox + 0.3 * W * (1 if ox < W / 2 else -1)
        self.arms = [
            PopEmoji(arm, (ox, oy), H * 0.26, life=3.8, delay=0.25),
            PopEmoji(arm, (other, oy), H * 0.22, life=3.6, delay=0.4),
        ]
        self.bolts: list[tuple[list[lightning.Segment], float]] = []  # segments, birth time
        self.next_bolt = 0.3
        self.flash = 0.0
        self.shake = np.zeros(2)
        self.shake_vel = np.zeros(2)
        self.kick(1.6)

    def set_face(self, eyes: Eyes | None) -> None:
        self.lasers.set_face(eyes)

    def kick(self, strength: float) -> None:
        angle = self.rng.uniform(0, math.tau)
        self.shake_vel += np.array((math.cos(angle), math.sin(angle))) * 0.9 * self.H * strength

    def _strike(self) -> None:
        """A bolt from above the frame down to somewhere around you."""
        W, H, r = self.W, self.H, self.rng
        fx, _ = self.lasers.face.face_center()
        side = 1.0 if r.random() < 0.5 else -1.0
        end = (
            float(np.clip(fx + side * r.uniform(0.18, 0.45) * W, 0.03 * W, 0.97 * W)),
            float(r.uniform(0.35, 0.95) * H),
        )
        start = (end[0] + r.uniform(-0.15, 0.15) * W, -0.05 * H)
        self.bolts.append((lightning.bolt(r, start, end, 0.08 * W, branches=3), self.t))
        self.flash = 0.75
        self.kick(1.0)

    def update(self, dt: float) -> None:
        super().update(dt)
        self.lasers.update(dt)
        if self.next_bolt <= self.t < self.duration - 0.9:
            self._strike()
            self.next_bolt = self.t + self.rng.uniform(0.22, 0.55)
        self.bolts = [(s, born) for s, born in self.bolts if self.t - born < BOLT_LIFE]
        self.flash = max(0.0, self.flash - dt * 4.0)
        self.shake_vel += (-self.shake * 900 - self.shake_vel * 16) * dt  # stiff spring: short jolts
        self.shake += self.shake_vel * dt

    def draw(self, scene: Scene) -> None:
        t, W, H = self.t, self.W, self.H
        e = envelope(t, self.duration, 0.25, 0.7)

        self.lasers.draw(scene)

        back = scene[Layer.BACK]
        for segments, born in self.bolts:
            age = (t - born) / BOLT_LIFE
            k = (1 - age) * (0.5 + 0.5 * (self.rng.random() > 0.35))  # flicker
            back.glow.add(lightning.rows(segments, 2.6 * self.u, BOLT_COLOR, 7.0 * k))
        scene.flash = max(scene.flash, self.flash * 0.55)
        scene.light += np.array(BOLT_COLOR, np.float32) * self.flash * 1.3
        scene.darken = max(scene.darken, 0.3 * e)

        rumble = 0.004 * math.sin(t * 61.0) * math.sin(t * 23.0) * e
        q = scene.post
        q.fry = max(q.fry, smooth(t / 0.3) * e)
        q.shift = (
            q.shift[0] + self.shake[0] / W * e + rumble,
            q.shift[1] + self.shake[1] / H * e + rumble * 0.7,
        )
        q.zoom *= 1.0 + 0.05 * e + 0.04 * self.flash
        q.split = max(q.split, (2.0 + 6.0 * self.flash) * e)
        q.contrast = max(q.contrast, 1.0 + 0.35 * e)
        q.vignette = max(q.vignette, 0.5 * e)
        q.tint = (q.tint[0] * (1 - 0.12 * e), q.tint[1] * (1 - 0.02 * e), q.tint[2] * (1 + 0.15 * e))

        for arm in self.arms:
            arm.draw(scene, t, H)

    @property
    def done(self) -> bool:
        return self.t >= self.duration and self.lasers.done
