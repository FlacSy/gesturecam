from __future__ import annotations

import math

import numpy as np
import pytest

from gesturecam.vision.gestures import BY_ID, GestureClassifier, GestureTrigger, Hand, classify


def hand(cx, cy, fingers=(1, 1, 1, 1), thumb="out", s=0.1, mirror=False, overrides=None) -> np.ndarray:
    """A synthetic upright hand: ``fingers`` = index, middle, ring, pinky extended (1) or folded (0)."""
    pts = [(cx, cy)]
    if thumb == "out":
        pts += [
            (cx - 0.35 * s, cy - 0.15 * s),
            (cx - 0.6 * s, cy - 0.3 * s),
            (cx - 0.8 * s, cy - 0.45 * s),
            (cx - 1.0 * s, cy - 0.6 * s),
        ]
    else:
        pts += [
            (cx - 0.2 * s, cy - 0.2 * s),
            (cx - 0.3 * s, cy - 0.4 * s),
            (cx - 0.15 * s, cy - 0.6 * s),
            (cx - 0.02 * s, cy - 0.7 * s),
        ]
    for i, up in enumerate(fingers):
        x = cx - 0.25 * s + i * 0.17 * s
        pts += [(x, cy - 0.9 * s), (x, cy - 1.3 * s)]
        pts += [(x, cy - 1.6 * s), (x, cy - 1.85 * s)] if up else [(x, cy - 1.1 * s), (x, cy - 0.95 * s)]
    lm = np.array(pts, np.float32)
    if mirror:
        lm[:, 0] = 2 * cx - lm[:, 0]
    for i, p in (overrides or {}).items():
        lm[i] = p
    return lm


def l_shape(wrist, index_dir, thumb_dir, s=0.12) -> np.ndarray:
    w = np.array(wrist)
    d, t = np.array(index_dir) / np.linalg.norm(index_dir), np.array(thumb_dir) / np.linalg.norm(thumb_dir)
    mcp = w + d * s
    pts = (
        [w] + [w + t * s * k for k in (0.3, 0.6, 0.9, 1.2)] + [mcp + d * s * k for k in (0, 0.35, 0.6, 0.85)]
    )
    for k in range(3):
        base = mcp + np.array([0, 0.02 * (k + 1)])
        pts += [base, base + (w - base) * 0.15, base + (w - base) * 0.3, base + (w - base) * 0.35]
    return np.array(pts, np.float32)


@pytest.mark.parametrize(
    ("hands", "expected"),
    [
        (
            [
                Hand(
                    hand(0.5, 0.6, (0, 1, 1, 1), overrides={4: (0.47, 0.47), 8: (0.475, 0.465)}),
                    "Open_Palm",
                    0.9,
                )
            ],
            "ok",
        ),
        ([Hand(hand(0.5, 0.6, (0, 0, 0, 1)))], "shaka"),
        ([Hand(hand(0.5, 0.6, (1, 0, 0, 1), thumb="in"), "None", 0.9)], "rock"),
        ([Hand(hand(0.5, 0.6, (1, 0, 0, 1), thumb="in"), "ILoveYou", 0.9)], "rock"),
        ([Hand(hand(0.5, 0.6, (1, 0, 0, 1)), "ILoveYou", 0.9)], "love_you"),
        (
            [
                Hand(hand(0.5, 0.6, (0, 0, 0, 0), thumb="in"), "Thumb_Up", 0.8),
                Hand(hand(0.8, 0.6, (0, 0, 0, 0), thumb="in"), "Thumb_Up", 0.7),
            ],
            "thumbs_up_both",
        ),
        ([Hand(hand(0.495, 0.7)), Hand(hand(0.505, 0.7, mirror=True))], "pray"),
        (
            [
                Hand(hand(0.42, 0.6, (0, 0, 0, 0), thumb="in"), "Closed_Fist", 0.9),
                Hand(hand(0.53, 0.6, (0, 0, 0, 0), thumb="in"), "Closed_Fist", 0.9),
            ],
            "fist_bump",
        ),
        ([Hand(hand(0.25, 0.3), "Open_Palm", 0.9), Hand(hand(0.75, 0.3), "Open_Palm", 0.9)], "raise_hands"),
        (
            [Hand(hand(0.25, 0.8), "Open_Palm", 0.9), Hand(hand(0.75, 0.8), "Open_Palm", 0.9)],
            "open_palm_both",
        ),
        (
            [Hand(l_shape((0.75, 0.30), (-1, 0), (0, 1))), Hand(l_shape((0.25, 0.75), (1, 0), (0, -1)))],
            "z_hands",
        ),
    ],
)
def test_static_gestures(hands, expected):
    gid, where = classify(hands)
    assert gid == expected
    assert gid in BY_ID and where is not None


def test_z_needs_opposite_directions():
    same = [Hand(l_shape((0.75, 0.30), (-1, 0), (0, 1))), Hand(l_shape((0.25, 0.75), (-1, 0), (0, -1)))]
    assert classify(same)[0] != "z_hands"


def test_low_confidence_mediapipe_label_is_ignored():
    assert classify([Hand(hand(0.5, 0.6, (0, 0, 0, 0), thumb="in"), "Thumb_Up", 0.3)])[0] is None


def test_wave_fires_once_and_suppresses_open_palm():
    clf = GestureClassifier()
    fired = []
    for i in range(60):
        t = i / 30
        x = 0.5 + 0.06 * math.sin(t * 2 * math.pi * 2.2)
        gid, _ = clf([Hand(hand(x, 0.6), "Open_Palm", 0.9)], t)
        if gid:
            fired.append(gid)
    assert fired == ["wave"]


def test_still_palm_is_open_palm():
    clf = GestureClassifier()
    seen = {clf([Hand(hand(0.5, 0.6), "Open_Palm", 0.9)], i / 30)[0] for i in range(12)}
    assert "open_palm" in seen


def test_trigger_hold_release_and_escalation():
    trig = GestureTrigger(hold_frames=3, release_frames=3, cooldown=0.0)
    stream = ["thumbs_up"] * 6 + [None] * 4 + ["thumbs_up"] * 4 + ["thumbs_up_both"] * 10 + ["thumbs_up"] * 10
    fired = [g for i, s in enumerate(stream) if (g := trig.update(s, i / 30))]
    assert fired == ["thumbs_up", "thumbs_up", "thumbs_up_both"]  # back to one hand doesn't refire


FACE = (0.42, 0.25, 0.16, 0.22)  # x, y, w, h: a face in the middle of the frame


def fist(cx, cy) -> Hand:
    return Hand(hand(cx, cy, (0, 0, 0, 0), thumb="in"), "Closed_Fist", 0.9)


def test_fist_beside_the_head_is_a_flex():
    assert classify([fist(0.22, 0.38)], face=FACE)[0] == "flex"
    assert classify([fist(0.22, 0.38), fist(0.78, 0.38)], face=FACE)[0] == "flex_both"


def test_fist_elsewhere_stays_a_fist():
    assert classify([fist(0.22, 0.38)])[0] == "fist"  # no face: cannot tell
    assert classify([fist(0.5, 0.75)], face=FACE)[0] == "fist"  # in front of the chest
    assert classify([fist(0.25, 0.9)], face=FACE)[0] == "fist"  # down by the side
