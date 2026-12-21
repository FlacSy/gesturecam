"""Lightning bolts: midpoint displacement with a few branches, drawn as glowing streaks."""

from __future__ import annotations

import itertools
from collections.abc import Sequence

import numpy as np

from ..render.scene import StreakMode, streak_row

Point = tuple[float, float]
Segment = tuple[Point, Point, float]  # start, end, relative width


def bolt(
    rng: np.random.Generator, start: Point, end: Point, spread: float, branches: int = 2, depth: int = 6
) -> list[Segment]:
    pts = [start, end]
    length = float(np.hypot(end[0] - start[0], end[1] - start[1])) or 1.0
    nx, ny = -(end[1] - start[1]) / length, (end[0] - start[0]) / length  # across the bolt
    for _ in range(depth):
        refined = [pts[0]]
        for a, b in itertools.pairwise(pts):
            off = rng.uniform(-spread, spread)
            along = rng.uniform(-spread, spread) * 0.3
            mid = ((a[0] + b[0]) / 2 + nx * off + ny * along, (a[1] + b[1]) / 2 + ny * off - nx * along)
            refined += [mid, b]
        pts = refined
        spread *= 0.55
    segments: list[Segment] = [(a, b, 1.0) for a, b in itertools.pairwise(pts)]
    step = length / len(pts) * 2.5
    for _ in range(branches):
        i = int(rng.integers(len(pts) // 4, len(pts) * 3 // 4))
        p = pts[i]
        side = 1.0 if rng.random() < 0.5 else -1.0
        dx, dy = (end[0] - start[0]) / length, (end[1] - start[1]) / length
        for _ in range(8):
            q = (
                p[0] + (dx + nx * side * 0.8) * step + rng.uniform(-0.5, 0.5) * step,
                p[1] + (dy + ny * side * 0.8) * step + rng.uniform(-0.5, 0.5) * step,
            )
            segments.append((p, q, 0.5))
            p = q
    return segments


def rows(segments: Sequence[Segment], width: float, color, strength: float) -> list[list[float]]:
    c = np.asarray(color, np.float32)
    return [streak_row(a, b, width * w, c * strength * w, StreakMode.SPARK) for a, b, w in segments]
