"""💀 "Skull edit": you freeze in a still frame; B&W, crushed contrast, zoom punches and shake on the beat,
RGB split, flashes, skulls popping around your face and a big skull over it on the downbeat.

Timed to 130 BPM so it lands on the bundled phonk loop (packs/sounds/edit_phonk.wav).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ...render.scene import Layer, Scene, emoji_row
from ..anim import hdr, smooth, spring
from ..base import Effect, EffectContext, Eyes, FaceFollower
from ..particles import Sparks


@dataclass
class _Skull:
    t0: float
    pos: tuple[float, float] | None  # None: sits on the face
    size: float
    spin: float
    life: float


class EditMode(Effect):
    duration = 4.6
    needs_face = True
    freezes_frame = True

    def __init__(
        self, ctx: EffectContext, origin=None, bpm: float = 130.0, emoji: str = "💀", **params
    ) -> None:
        super().__init__(ctx, origin, **params)
        self.beat = 60.0 / float(bpm)
        self.skull = ctx.emoji_layer(emoji)
        self.face = FaceFollower(self.W, self.H, smoothing=0.5)
        self.skulls: list[_Skull] = []
        self.beats_done: set[int] = set()
        self.shake = np.zeros(2)
        self.shake_vel = np.zeros(2)
        self.sparks = Sparks(self.rng)

    def set_face(self, eyes: Eyes | None) -> None:
        self.face.update(eyes)

    def _on_beat(self, n: int) -> None:
        fx, fy = self.face.face_center()
        H, r = self.H, self.rng
        self.shake_vel += r.normal(size=2) * 0.012 * H * 60
        if n % 2 == 1:  # on the clap: skulls around the face
            for _ in range(2):
                a, dist = r.uniform(0, math.tau), r.uniform(0.18, 0.32) * H
                self.skulls.append(
                    _Skull(
                        self.t,
                        (fx + math.cos(a) * dist * 1.4, fy + math.sin(a) * dist * 0.8),
                        r.uniform(0.09, 0.15) * H,
                        r.uniform(-6, 6),
                        0.55,
                    )
                )
        if n % 4 == 0:  # downbeat: a big skull on the face
            self.skulls.append(_Skull(self.t, None, 0.42 * H, 0.0, 0.38))
        self.sparks.burst(
            (fx, fy),
            18,
            (0.4 * H, 1.0 * H),
            (0.15, 0.35),
            hdr((1, 1, 1), 2.5),
            1.4 * self.u,
            drag=5,
            trail=0.06,
        )

    def update(self, dt: float) -> None:
        super().update(dt)
        n = int(self.t / self.beat)
        if self.t < self.duration - 0.5 and n not in self.beats_done:
            self.beats_done.add(n)
            self._on_beat(n)
        self.shake_vel += (-self.shake * 900 - self.shake_vel * 18) * dt  # spring back to centre
        self.shake += self.shake_vel * dt
        self.sparks.update(dt)
        self.skulls = [s for s in self.skulls if self.t - s.t0 < s.life]

    def draw(self, scene: Scene) -> None:
        t = self.t
        e = smooth(t / 0.05) * smooth((self.duration - t) / 0.5)
        phase = (t % self.beat) / self.beat
        n = int(t / self.beat)
        downbeat = n % 4 == 0
        fx, fy = self.face.face_center()

        q = scene.post
        punch = math.exp(-phase * 7.0) * (0.16 if downbeat else 0.08)
        q.zoom *= 1.0 + (punch + 0.22 * smooth(t / self.duration)) * e  # punches + slow push-in on the face
        q.center = (min(max(fx / self.W, 0.2), 0.8), min(max(fy / self.H, 0.2), 0.8))
        q.shift = (q.shift[0] + self.shake[0] / self.W * e, q.shift[1] + self.shake[1] / self.H * e)
        q.split = max(q.split, (3.0 + 16.0 * math.exp(-phase * 9.0)) * e)
        q.mono = max(q.mono, e)
        q.contrast = max(q.contrast, 1.0 + 0.65 * e)
        q.vignette = max(q.vignette, 0.75 * e)
        q.grain = max(q.grain, 0.13 * e)
        if t < 0.07 or (downbeat and phase < 0.06 and t > 0.3):
            q.invert = max(q.invert, e)
        if downbeat:
            scene.flash = max(scene.flash, 0.5 * math.exp(-phase * 14.0) * e)

        front = scene[Layer.FRONT]
        for s in self.skulls:
            lt = t - s.t0
            alpha = smooth(lt / 0.04) * smooth((s.life - lt) / 0.12)
            if s.pos is None:
                rot = (0.0, 0.25 * math.sin(lt * 20), 0.05 * math.sin(lt * 31))
                front.emoji.add(
                    emoji_row(fx, fy, s.size * (0.85 + 0.15 * spring(lt, 3.0, 0.35)), rot, alpha, self.skull)
                )
            else:
                rot = (0.3 * math.sin(lt * 9), 0.4 * math.sin(lt * 7), s.spin * lt)
                front.emoji.add(emoji_row(*s.pos, s.size * spring(lt, 3.0, 0.35), rot, alpha, self.skull))
        front.glow.add(self.sparks.rows())
