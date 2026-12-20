"""🎆 Shells launch from below and burst behind you (peony, willow, ring, crackle) and light the room."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ...render.scene import Layer, Scene, StreakMode, streak_row
from ..anim import envelope, hdr, unit_sphere_xy
from ..base import Effect, EffectContext
from ..palettes import FIREWORKS
from ..particles import Sparks

FLIGHT_TIME = 0.75


@dataclass
class _Shell:
    t0: float
    x: float
    apex: float
    kind: str
    color: np.ndarray
    color2: np.ndarray
    burst: bool = False

    def height(self, lt: float, ground: float) -> float:
        k = lt / FLIGHT_TIME
        return ground - (ground - self.apex) * (1 - (1 - k) ** 2.2)


class Fireworks(Effect):
    duration = 5.2

    def __init__(self, ctx: EffectContext, origin=None, shells: int = 8, **params) -> None:
        super().__init__(ctx, origin, **params)
        r = self.rng
        palette = np.asarray(FIREWORKS, np.float32)
        self.sparks = Sparks(r)
        self.trails = Sparks(r)
        self.lights: list[list] = []  # [colour, age]
        self.shells: list[_Shell] = []
        t = 0.0
        for _ in range(int(shells)):
            self.shells.append(
                _Shell(
                    t0=t,
                    x=r.uniform(0.12, 0.88) * self.W,
                    apex=r.uniform(0.12, 0.42) * self.H,
                    kind=str(r.choice(["peony", "peony", "willow", "ring", "crackle"])),
                    color=palette[r.integers(len(palette))],
                    color2=palette[r.integers(len(palette))],
                )
            )
            t += r.uniform(0.25, 0.5)

    def _burst(self, s: _Shell) -> None:
        r, H, at = self.rng, self.H, (s.x, s.apex)
        color = s.color
        if s.kind == "willow":
            n = 130
            vel = unit_sphere_xy(r, n) * r.uniform(0.85, 1.0, (n, 1)) * 0.6 * H
            color = np.array((1.0, 0.7, 0.3), np.float32)
            self.sparks.emit(
                at,
                vel,
                r.uniform(2.2, 3.0, n),
                hdr(color, 3.0),
                1.7 * self.u,
                drag=1.8,
                gravity=0.16 * H,
                trail=0.16,
            )
        elif s.kind == "ring":
            n = 120
            a = np.linspace(0, math.tau, n, endpoint=False) + r.uniform(0, 0.05, n)
            tilt, roll = r.uniform(0.3, 0.7), r.uniform(0, math.pi)
            vx, vy = np.cos(a), np.sin(a) * tilt
            vel = (
                np.c_[vx * math.cos(roll) - vy * math.sin(roll), vx * math.sin(roll) + vy * math.cos(roll)]
                * 0.7
                * H
            )
            self.sparks.emit(
                at,
                vel,
                r.uniform(1.2, 1.5, n),
                hdr(color, 4.0),
                2.0 * self.u,
                drag=1.5,
                gravity=0.12 * H,
                trail=0.06,
            )
        else:  # peony / crackle
            n = 170
            vel = unit_sphere_xy(r, n) * r.uniform(0.9, 1.0, (n, 1)) * 0.75 * H
            if s.kind == "peony":
                colors = np.where(r.random((n, 1)) < 0.7, s.color, s.color2)
            else:
                colors = np.array([1.0, 0.9, 0.7], np.float32)
            self.sparks.emit(
                at,
                vel,
                r.uniform(1.2, 1.9, n),
                hdr(colors, 4.0),
                1.9 * self.u,
                drag=1.6,
                gravity=0.22 * H,
                trail=0.06,
                flicker=0.55 if s.kind == "crackle" else 0.0,
            )
        self.sparks.emit(at, np.zeros((1, 2)), 0.12, hdr(color * 0.5 + 0.5, 2.0), 0.013 * H, drag=0, trail=0)
        self.lights.append([color, 0.0])

    def update(self, dt: float) -> None:
        super().update(dt)
        ground = self.H * 1.05
        for s in self.shells:
            lt = self.t - s.t0
            if 0 <= lt < FLIGHT_TIME:
                n = 3
                vel = np.c_[self.rng.uniform(-15, 15, n), self.rng.uniform(10, 50, n)] * self.u
                self.trails.emit(
                    (s.x, s.height(lt, ground)),
                    vel,
                    self.rng.uniform(0.25, 0.5, n),
                    hdr((1.0, 0.75, 0.4), 1.8),
                    1.5 * self.u,
                    drag=2,
                    gravity=0.2 * self.H,
                    trail=0.03,
                )
            elif lt >= FLIGHT_TIME and not s.burst:
                s.burst = True
                self._burst(s)
        self.sparks.update(dt)
        self.trails.update(dt)
        for light in self.lights:
            light[1] += dt
        self.lights = [light for light in self.lights if light[1] < 1.5]

    def draw(self, scene: Scene) -> None:
        e = envelope(self.t, self.duration, 0.4, 1.2)
        scene.darken = max(scene.darken, 0.45 * e)
        scene.desat = max(scene.desat, 0.15 * e)
        scene.haze = max(scene.haze, 0.5 * e)
        for color, age in self.lights:
            scene.light += color * 0.9 * math.exp(-3.0 * age)
        back = scene[Layer.BACK]
        back.glow.add(self.sparks.rows())
        back.glow.add(self.trails.rows())
        ground = self.H * 1.05
        for s in self.shells:
            lt = self.t - s.t0
            if 0 <= lt < FLIGHT_TIME:
                y = s.height(lt, ground)
                back.glow.add(
                    streak_row(
                        (s.x, y + 0.03 * self.H), (s.x, y), 2.2 * self.u, (3.0, 2.4, 1.5), StreakMode.SPARK
                    )
                )

    @property
    def done(self) -> bool:
        return self.t >= self.duration and not len(self.sparks)
