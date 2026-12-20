"""🎈 Glossy 3D balloons on strings rise from below, at different depths, behind you."""

from __future__ import annotations

import itertools
import math

import numpy as np

from ...render.renderer import FOCAL_K
from ...render.scene import SHAPE, Layer, Scene, ShapeKind, StreakMode, streak_row
from ..base import Effect, EffectContext
from ..palettes import BALLOON

STRING_SEGMENTS = 7


class Balloons(Effect):
    duration = 7.0

    def __init__(self, ctx: EffectContext, origin=None, count: int = 18, **params) -> None:
        super().__init__(ctx, origin, **params)
        W, H, r = self.W, self.H, self.rng
        n = int(count)
        self.focal = W * FOCAL_K
        self.x = r.uniform(0.02, 0.98, n) * W
        self.z = np.sort(r.uniform(-250, 1500, n))[::-1].copy()
        self.radius = r.uniform(0.10, 0.13, n) * H
        s = self._scale()
        # start just below the frame in projected space and rise at a similar on-screen speed
        self.y0 = H / 2 + (H / 2 + self.radius * s * 1.2 + r.uniform(0, 0.15, n) * H) / s
        self.speed = r.uniform(0.26, 0.36, n) * H / s
        self.delay = np.sort(r.uniform(0, 1.8, n))
        self.phase = r.uniform(0, math.tau, n)
        palette = np.asarray(BALLOON, np.float32)
        self.color = palette[r.permutation(n) % len(palette)]

    def _scale(self) -> np.ndarray:
        return self.focal / (self.focal + self.z)

    def draw(self, scene: Scene) -> None:
        tt = np.maximum(self.t - self.delay, 0)
        x = self.x + np.sin(tt * 0.9 + self.phase) * 0.03 * self.H
        y = self.y0 - self.speed * tt * (1 + 0.04 * tt)
        roll = np.sin(tt * 1.1 + self.phase) * 0.14
        fade = float(np.clip((self.duration - self.t) / 0.8, 0, 1))

        rows = np.zeros((len(x), SHAPE.width), np.float32)
        rows[:, 0], rows[:, 1], rows[:, 2], rows[:, 3] = x, y, self.z, self.radius
        rows[:, 4] = 0.1 * np.sin(tt * 0.8 + self.phase)
        rows[:, 5] = tt * 0.35 + self.phase
        rows[:, 6] = roll
        rows[:, 7:10] = self.color
        rows[:, 10] = ShapeKind.BALLOON
        rows[:, 11] = fade
        scene[Layer.BACK].shapes.add(rows)
        scene[Layer.BACK].lines.add(self._strings(tt, x, y, roll, fade))

    def _strings(self, tt, x, y, roll, fade) -> list:
        """Strings are 2D lines, so they are projected on the CPU with the shader's perspective."""
        s = self._scale()
        cx, cy = self.W / 2, self.H / 2
        rows = []
        for i in range(len(x)):
            knot_x = x[i] + math.sin(roll[i]) * self.radius[i] * 0.98
            knot_y = y[i] + math.cos(roll[i]) * self.radius[i] * 0.98
            length = self.radius[i] * 2.4
            pts = []
            for k in range(STRING_SEGMENTS + 1):
                f = k / STRING_SEGMENTS
                sway = math.sin(tt[i] * 2.6 + f * 3.0 + self.phase[i]) * self.radius[i] * 0.10 * f
                px, py = knot_x + sway, knot_y + f * length
                pts.append((cx + (px - cx) * s[i], cy + (py - cy) * s[i]))
            width = 1.1 * s[i] * self.u + 0.4
            rows += [
                streak_row(a, b, width, (0.82, 0.82, 0.85), StreakMode.LINE, 0.85 * fade)
                for a, b in itertools.pairwise(pts)
            ]
        return rows
