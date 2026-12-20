from __future__ import annotations

import numpy as np
import pytest

from gesturecam.vision.framing import AutoFramer, FramingSettings, OneEuro, Spring
from gesturecam.vision.mask import MaskFilter

CAM = 16 / 9
DT = 1 / 30
FACE = (0.45, 0.25, 0.10, 0.18)


def run(framer, faces, dt=DT):
    return [framer.update(f, dt) for f in faces]


def test_disabled_gives_centered_full_crop():
    f = AutoFramer(4 / 3, 16 / 9)
    _, y, w, h = f.update(FACE, DT)
    assert abs(w - 1.0) < 1e-6 and abs(h - 0.75) < 1e-6 and abs(y - 0.125) < 1e-6  # 4:3 camera -> 16:9 output


def test_zooms_in_on_face_and_keeps_output_aspect():
    f = AutoFramer(CAM, CAM, FramingSettings(enabled=True, max_zoom=2.0))
    x, y, w, h = run(f, [FACE] * 120)[-1]
    assert 0.5 <= h < 0.8  # zoomed in, within max zoom
    assert abs(w / h - 1.0) < 1e-6  # same aspect as the camera here
    fx, fy = FACE[0] + FACE[2] / 2, FACE[1] + FACE[3] / 2
    assert x < fx < x + w and y < fy < y + h * 0.5  # face in the upper half of the shot


def test_motion_is_smooth_and_does_not_overshoot():
    f = AutoFramer(CAM, CAM, FramingSettings(enabled=True))
    run(f, [FACE] * 60)
    moved = (0.65, 0.25, 0.10, 0.18)
    xs = [c[0] + c[2] / 2 for c in run(f, [moved] * 90)]
    steps = np.diff(xs)
    assert np.all(steps >= -1e-6)  # monotonic: no overshoot / wobble
    assert steps.max() < 0.03  # no jumps between frames
    assert abs(xs[-1] - 0.70) < 0.02  # arrives


def test_jitter_inside_dead_zone_does_not_move_the_camera():
    f = AutoFramer(CAM, CAM, FramingSettings(enabled=True))
    run(f, [FACE] * 90)
    before = f.crop
    rng = np.random.default_rng(0)
    jittery = [
        (FACE[0] + rng.normal() * 0.004, FACE[1] + rng.normal() * 0.004, FACE[2], FACE[3]) for _ in range(90)
    ]
    after = run(f, jittery)[-1]
    assert max(abs(a - b) for a, b in zip(before, after, strict=True)) < 0.005


def test_lost_face_eases_back_out():
    f = AutoFramer(CAM, CAM, FramingSettings(enabled=True, lost_timeout=0.5))
    run(f, [FACE] * 60)
    assert f.crop[3] < 0.9
    run(f, [None] * 120)
    assert f.crop[3] > 0.97


def test_one_euro_and_spring_converge():
    flt, spr = OneEuro(), Spring(0.0, 0.3)
    for _ in range(200):
        a, b = flt(1.0, DT), spr.update(1.0, DT)
    assert abs(a - 1) < 1e-3 and abs(b - 1) < 1e-3


def test_mask_filter_follows_motion_without_trail():
    mf = MaskFilter()
    a = np.zeros((10, 10), np.float32)
    a[:, :5] = 1
    for _ in range(5):
        mf(a)
    b = np.zeros_like(a)
    b[:, 5:] = 1  # the person moved
    out = mf(b)
    assert out[:, :5].max() < 0.05  # no ghost where they were
    assert out[:, 5:].min() > 0.95


def test_to_output_works_before_first_update():
    f = AutoFramer(16 / 9, 16 / 9)
    assert f.to_output(0.5, 0.5, 1280, 720) == pytest.approx((640, 360))
