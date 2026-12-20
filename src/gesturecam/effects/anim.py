"""Small animation helpers shared by effects."""

from __future__ import annotations

import math

import numpy as np

TAU = math.tau


def spring(t: float, freq: float = 2.0, damp: float = 0.42) -> float:
    """Step response of a damped spring: 0 → 1 with overshoot. Used for "pop in" scaling."""
    if t <= 0:
        return 0.0
    w = TAU * freq
    wd = w * math.sqrt(1 - damp * damp)
    return 1 - math.exp(-damp * w * t) * (math.cos(wd * t) + damp * w / wd * math.sin(wd * t))


def springs(t: np.ndarray, freq: float = 2.0, damp: float = 0.42) -> np.ndarray:
    """Vectorised :func:`spring`."""
    t = np.maximum(np.asarray(t, np.float64), 0.0)
    w = TAU * freq
    wd = w * math.sqrt(1 - damp * damp)
    out = 1 - np.exp(-damp * w * t) * (np.cos(wd * t) + damp * w / wd * np.sin(wd * t))
    return np.where(t > 0, out, 0.0)


def smooth(x: float) -> float:
    """Smoothstep on [0, 1]."""
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def envelope(t: float, duration: float, fade_in: float = 0.35, fade_out: float = 0.8) -> float:
    """1 in the middle of an effect, easing in at the start and out at the end."""
    return smooth(t / fade_in) * smooth((duration - t) / fade_out)


def hdr(rgb, k: float) -> np.ndarray:
    """Colour scaled above 1 so it blooms."""
    return np.asarray(rgb, np.float32) * k


def unit_circle(rng: np.random.Generator, n: int) -> np.ndarray:
    a = rng.uniform(0, TAU, n)
    return np.c_[np.cos(a), np.sin(a)]


def unit_sphere_xy(rng: np.random.Generator, n: int) -> np.ndarray:
    """XY of random directions on a sphere: denser in the middle, like a real 3D burst seen head-on."""
    d = rng.normal(size=(n, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    return d[:, :2]
