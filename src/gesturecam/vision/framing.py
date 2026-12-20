"""Center Stage: keeps your head and shoulders framed, like a gimbal operator would.

* follows the face (stable) rather than the segmentation silhouette (noisy);
* a One Euro filter removes detector jitter, a dead zone with hysteresis ignores small movements;
* motion uses critically damped springs (no overshoot), with zoom slower than pan;
* the crop is expressed in uv of the full-resolution camera frame, so zooming keeps the camera's detail.

Without Center Stage the same class produces the plain centred crop that matches the output aspect ratio.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

Rect = tuple[float, float, float, float]  # x, y, w, h in camera uv (0..1)


class OneEuro:
    """One Euro filter (Casiez et al. 2012): smooth when slow, responsive when fast."""

    def __init__(self, min_cutoff: float = 0.8, beta: float = 4.0, d_cutoff: float = 1.0) -> None:
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.x: float | None = None
        self.dx = 0.0

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x: float, dt: float) -> float:
        if self.x is None or dt <= 0:
            self.x = x
            return x
        dx = (x - self.x) / dt
        self.dx += self._alpha(self.d_cutoff, dt) * (dx - self.dx)
        cutoff = self.min_cutoff + self.beta * abs(self.dx)
        self.x += self._alpha(cutoff, dt) * (x - self.x)
        return self.x


class Spring:
    """Critically damped spring ("SmoothDamp"): eases to the target without overshoot."""

    def __init__(self, value: float, smooth_time: float, max_speed: float = math.inf) -> None:
        self.value, self.smooth_time, self.max_speed = value, smooth_time, max_speed
        self.velocity = 0.0

    def update(self, target: float, dt: float) -> float:
        if dt <= 0:
            return self.value
        omega = 2.0 / self.smooth_time
        x = omega * dt
        decay = 1.0 / (1.0 + x + 0.48 * x * x + 0.235 * x * x * x)
        max_change = self.max_speed * self.smooth_time
        change = max(-max_change, min(max_change, self.value - target))
        goal = self.value - change  # the target, possibly pulled closer by the speed limit
        temp = (self.velocity + omega * change) * dt
        self.velocity = (self.velocity - omega * temp) * decay
        value = goal + (change + temp) * decay
        if (target - self.value > 0) == (value > target):  # never pass the target
            value, self.velocity = target, 0.0
        self.value = value
        return value


@dataclass
class FramingSettings:
    enabled: bool = False
    max_zoom: float = 2.0  # how far in it may go (1 = never zoom)
    head_room: float = 0.36  # face centre sits this far from the top of the crop
    shot_size: float = 3.4  # crop height in face heights (head and shoulders)
    pan_time: float = 0.45  # seconds to settle after a move
    zoom_time: float = 0.9
    dead_zone: float = 0.07  # ignore face moves smaller than this fraction of the crop
    lost_timeout: float = 1.5  # seconds without a face before easing back out


class AutoFramer:
    def __init__(
        self, camera_aspect: float, output_aspect: float, settings: FramingSettings | None = None
    ) -> None:
        self.settings = settings or FramingSettings()
        self.camera_aspect = camera_aspect
        self.output_aspect = output_aspect
        h = self._max_height()
        self._cx, self._cy, self._h = Spring(0.5, 0.45), Spring(0.5, 0.45), Spring(h, 0.9)
        self._filters = (OneEuro(), OneEuro(), OneEuro(0.5, 2.0))
        self._target = (0.5, 0.5, h)
        self._following = False
        self._still = 0
        self._since_face = math.inf
        w = self._width_for(h)
        self.crop: Rect = ((1 - w) / 2, (1 - h) / 2, w, h)  # centred full shot until the first update

    def set_aspects(self, camera_aspect: float, output_aspect: float) -> None:
        self.camera_aspect, self.output_aspect = camera_aspect, output_aspect

    def _max_height(self) -> float:
        """Largest crop height (in camera uv) that still has the output aspect ratio and fits the camera."""
        return min(1.0, self.camera_aspect / self.output_aspect)

    def _width_for(self, h: float) -> float:
        return h * self.output_aspect / self.camera_aspect

    def update(self, face: Rect | None, dt: float) -> Rect:
        """``face``: bounding box of the main face in camera uv, or None. Returns the crop rect."""
        s = self.settings
        full_h = self._max_height()
        self._cx.smooth_time = self._cy.smooth_time = s.pan_time
        self._h.smooth_time = s.zoom_time

        if not s.enabled:
            target = (0.5, 0.5, full_h)
        elif face is not None:
            self._since_face = 0.0
            fx, fy, fw, fh = face
            cx = self._filters[0](fx + fw / 2, dt)
            cy = self._filters[1](fy + fh / 2, dt)
            size = self._filters[2](fh, dt)
            h = min(full_h, max(full_h / s.max_zoom, size * s.shot_size))
            want = (cx, cy + h * (0.5 - s.head_room), h)
            tx, ty, th = self._target
            moved = max(abs(want[0] - tx) / self._width_for(th), abs(want[1] - ty) / th)
            # Leaving the dead zone starts "following": the camera then tracks until you settle,
            # instead of stopping at the edge of the zone.
            if moved > s.dead_zone or abs(want[2] - th) / th > 0.15:
                self._following = True
            if self._following:
                self._target = want
                self._still = self._still + 1 if moved < s.dead_zone * 0.15 else 0
                if self._still >= 8:
                    self._following, self._still = False, 0
            target = self._target
        else:
            self._since_face += dt
            target = self._target if self._since_face < s.lost_timeout else (0.5, 0.5, full_h)
            self._target = target

        h = self._h.update(target[2], dt)
        h = min(max(h, full_h / max(s.max_zoom, 1.0)), full_h)
        w = self._width_for(h)
        cx = self._cx.update(target[0], dt)
        cy = self._cy.update(target[1], dt)
        x0 = min(max(cx - w / 2, 0.0), 1.0 - w)
        y0 = min(max(cy - h / 2, 0.0), 1.0 - h)
        self.crop = (x0, y0, w, h)
        return self.crop

    def to_output(self, u: float, v: float, width: int, height: int) -> tuple[float, float]:
        """Camera uv -> output pixels through the current crop."""
        x0, y0, w, h = self.crop
        return (u - x0) / w * width, (v - y0) / h * height
