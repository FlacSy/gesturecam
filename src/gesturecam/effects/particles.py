"""Emissive point particles (sparks, embers, flames) drawn as motion-blurred streaks."""

from __future__ import annotations

import numpy as np

from ..render.scene import STREAK, StreakMode

_FIELDS = ("pos", "vel", "age", "life", "color", "width", "drag", "gravity", "trail", "flicker")


class Sparks:
    """Structure-of-arrays particle system. All values are in output pixels / seconds."""

    def __init__(self, rng: np.random.Generator) -> None:
        self.rng = rng
        self.pos = np.zeros((0, 2), np.float32)
        self.vel = np.zeros((0, 2), np.float32)
        self.age = np.zeros(0, np.float32)
        self.life = np.zeros(0, np.float32)
        self.color = np.zeros((0, 3), np.float32)
        self.width = np.zeros(0, np.float32)
        self.drag = np.zeros(0, np.float32)
        self.gravity = np.zeros(0, np.float32)
        self.trail = np.zeros(0, np.float32)  # streak length, in seconds of travel
        self.flicker = np.zeros(0, np.float32)  # >0: twinkle after this fraction of life

    def __len__(self) -> int:
        return len(self.age)

    def emit(self, pos, vel, life, color, width, *, drag=1.5, gravity=0.0, trail=0.05, flicker=0.0) -> None:
        """Add ``len(vel)`` particles. ``pos`` may be one point or one per particle; scalars broadcast."""
        vel = np.asarray(vel, np.float32).reshape(-1, 2)
        n = len(vel)
        if not n:
            return

        def col(x, shape):
            return np.broadcast_to(np.asarray(x, np.float32), shape)

        self.pos = np.vstack([self.pos, col(pos, (n, 2))])
        self.vel = np.vstack([self.vel, vel])
        self.age = np.concatenate([self.age, np.zeros(n, np.float32)])
        self.color = np.vstack([self.color, col(color, (n, 3))])
        for name, value in (
            ("life", life),
            ("width", width),
            ("drag", drag),
            ("gravity", gravity),
            ("trail", trail),
            ("flicker", flicker),
        ):
            setattr(self, name, np.concatenate([getattr(self, name), col(value, (n,))]))

    def update(self, dt: float) -> None:
        if not len(self):
            return
        self.age += dt
        self.vel *= np.exp(-self.drag * dt)[:, None]
        self.vel[:, 1] += self.gravity * dt
        self.pos += self.vel * dt
        alive = self.age < self.life
        if not alive.all():
            for name in _FIELDS:
                setattr(self, name, getattr(self, name)[alive])

    def rows(self, mode: StreakMode = StreakMode.SPARK, fade_power: float = 1.5) -> np.ndarray:
        n = len(self)
        out = np.empty((n, STREAK.width), np.float32)
        if not n:
            return out
        k = np.clip(1 - self.age / self.life, 0, 1) ** fade_power
        if self.flicker.any():
            twinkle = (self.flicker > 0) & (self.age > self.life * self.flicker) & (self.rng.random(n) < 0.5)
            k = np.where(twinkle, k * 0.15, k)
        out[:, 0:2] = self.pos - self.vel * self.trail[:, None]
        out[:, 2:4] = self.pos
        out[:, 4] = self.width
        out[:, 5:8] = self.color * k[:, None]
        out[:, 8] = 1.0
        out[:, 9] = float(mode)
        return out

    def burst(
        self,
        origin,
        count: int,
        speed: tuple[float, float],
        life: tuple[float, float],
        color,
        width: float,
        **kw,
    ) -> None:
        """Convenience: ``count`` particles flying out of ``origin`` in random directions."""
        a = self.rng.uniform(0, 2 * np.pi, count)
        s = self.rng.uniform(*speed, count)
        self.emit(
            origin, np.c_[np.cos(a) * s, np.sin(a) * s], self.rng.uniform(*life, count), color, width, **kw
        )
