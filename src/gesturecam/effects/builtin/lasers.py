"""🤘 Laser show behind you: sweeping beams from below and from the top corners, haze, strobe on the beat."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ...render.scene import Layer, Scene, StreakMode, streak_row
from ..anim import envelope, hdr
from ..base import Effect, EffectContext, PopEmoji
from ..palettes import LASERS
from ..particles import Sparks

BPM = 138


@dataclass
class _Beam:
    x: float
    y: float
    base: float
    amplitude: float
    speed: float
    phase: float
    color_index: int


class Lasers(Effect):
    duration = 5.2

    def __init__(self, ctx: EffectContext, origin=None, emoji: str = "🤘", **params) -> None:
        super().__init__(ctx, origin, **params)
        W, H, r = self.W, self.H, self.rng
        self.pop = PopEmoji(ctx.emoji_layer(emoji), self.origin, H * 0.33, life=2.4)
        up = -math.pi / 2
        sources = [
            (0.18 * W, H + 10, up, 2),
            (0.5 * W, H + 10, up, 2),
            (0.82 * W, H + 10, up, 2),
            (-10, -10, math.pi / 4, 1),
            (W + 10, -10, 3 * math.pi / 4, 1),
        ]
        self.beams = [
            _Beam(
                x,
                y,
                base + (j - 0.5) * 0.4 * (count == 2),
                r.uniform(0.35, 0.65),
                r.uniform(1.0, 2.2),
                r.uniform(0, math.tau),
                (i + j) % len(LASERS),
            )
            for i, (x, y, base, count) in enumerate(sources)
            for j in range(count)
        ]
        self.embers = Sparks(r)

    def update(self, dt: float) -> None:
        super().update(dt)
        if self.t < self.duration - 1.0:
            n = max(1, int(70 * dt))
            pos = np.c_[self.rng.uniform(0, self.W, n), np.full(n, self.H + 5.0)]
            vel = np.c_[self.rng.uniform(-30, 30, n), -self.rng.uniform(0.15, 0.35, n) * self.H]
            self.embers.emit(
                pos,
                vel,
                self.rng.uniform(0.8, 1.6, n),
                hdr((1.0, 0.45, 0.12), 2.5),
                1.6 * self.u,
                drag=0.6,
                trail=0.04,
            )
        self.embers.update(dt)

    def draw(self, scene: Scene) -> None:
        t = self.t
        e = envelope(t, self.duration, 0.25, 0.9)
        scene.darken = max(scene.darken, 0.62 * e)
        scene.desat = max(scene.desat, 0.25 * e)
        scene.haze = max(scene.haze, 1.0 * e)
        beat = t * BPM / 60.0
        pulse = math.exp(-6.0 * (beat - int(beat)))
        reach = math.hypot(self.W, self.H) * 1.2
        light = np.zeros(3, np.float32)
        rows = []
        for b in self.beams:
            angle = b.base + math.sin(t * b.speed + b.phase) * b.amplitude
            color = np.asarray(LASERS[(b.color_index + int(beat) // 2) % len(LASERS)], np.float32)
            end = (b.x + math.cos(angle) * reach, b.y + math.sin(angle) * reach)
            rows.append(
                streak_row((b.x, b.y), end, 2.4 * self.u, color * (1.4 + 0.8 * pulse) * e, StreakMode.BEAM)
            )
            light += color
        scene[Layer.BACK].glow.add(rows)
        scene.light += light / len(self.beams) * (0.25 + 0.55 * pulse) * e
        scene[Layer.BACK].glow.add(self.embers.rows())
        self.pop.draw(scene, t, self.H)
