"""Hand-shape rules on MediaPipe's 21 hand landmarks.

Landmarks are an (21, 2) array of normalised image coordinates (x right, y down). Indices:
0 wrist; thumb 1-4; index 5-8; middle 9-12; ring 13-16; pinky 17-20 (MCP, PIP, DIP, TIP).
All thresholds are relative to the hand size, so they work at any distance from the camera.
"""

from __future__ import annotations

import numpy as np

WRIST, THUMB_TIP, INDEX_MCP, INDEX_TIP, MIDDLE_MCP, MIDDLE_TIP = 0, 4, 5, 8, 9, 12
FINGERS = {"index": (8, 6), "middle": (12, 10), "ring": (16, 14), "pinky": (20, 18)}  # tip, pip

Landmarks = np.ndarray


def _d(a, b) -> float:
    return float(np.hypot(a[0] - b[0], a[1] - b[1]))


def size(lm: Landmarks) -> float:
    """Wrist to middle-finger knuckle: a stable measure of how big the hand is in the image."""
    return _d(lm[WRIST], lm[MIDDLE_MCP]) + 1e-6


def extended(lm: Landmarks, finger: str) -> bool:
    tip, pip = FINGERS[finger]
    return _d(lm[tip], lm[WRIST]) > _d(lm[pip], lm[WRIST]) * 1.12


def folded(lm: Landmarks, finger: str) -> bool:
    return not extended(lm, finger)


def thumb_out(lm: Landmarks) -> bool:
    return _d(lm[THUMB_TIP], lm[MIDDLE_MCP]) > 0.75 * size(lm)


def center(lm: Landmarks) -> tuple[float, float]:
    c = lm.mean(axis=0)
    return float(c[0]), float(c[1])


def is_open(lm: Landmarks) -> bool:
    return all(extended(lm, f) for f in FINGERS)


def is_fist(lm: Landmarks) -> bool:
    return all(folded(lm, f) for f in FINGERS)


# ---- one hand ---------------------------------------------------------------------------------------------


def is_rock(lm: Landmarks) -> bool:
    """🤘 index and pinky up, middle and ring folded (thumb either way)."""
    return extended(lm, "index") and extended(lm, "pinky") and folded(lm, "middle") and folded(lm, "ring")


def is_shaka(lm: Landmarks) -> bool:
    """🤙 thumb and pinky out, the rest folded."""
    return (
        thumb_out(lm)
        and extended(lm, "pinky")
        and folded(lm, "index")
        and folded(lm, "middle")
        and folded(lm, "ring")
    )


def is_ok(lm: Landmarks) -> bool:
    """👌 thumb tip on index tip, other three fingers extended."""
    return (
        _d(lm[THUMB_TIP], lm[INDEX_TIP]) < 0.33 * size(lm)
        and extended(lm, "middle")
        and extended(lm, "ring")
        and extended(lm, "pinky")
    )


def is_finger_heart(lm: Landmarks) -> bool:
    """🫰 thumb and index tips crossed, other fingers folded."""
    s = size(lm)
    return (
        _d(lm[THUMB_TIP], lm[INDEX_TIP]) < 0.3 * s
        and _d(lm[THUMB_TIP], lm[INDEX_MCP]) > 0.45 * s
        and folded(lm, "middle")
        and folded(lm, "ring")
        and folded(lm, "pinky")
    )


def is_l_shape(lm: Landmarks) -> bool:
    """Index and thumb out, the rest folded (half of the Z gesture)."""
    return (
        extended(lm, "index")
        and thumb_out(lm)
        and folded(lm, "middle")
        and folded(lm, "ring")
        and folded(lm, "pinky")
    )


# ---- two hands --------------------------------------------------------------------------------------------


def _pair_size(a: Landmarks, b: Landmarks) -> float:
    return (size(a) + size(b)) / 2


def is_heart_hands(a: Landmarks, b: Landmarks) -> bool:
    """🫶 index tips touch on top, thumb tips touch at the bottom."""
    s = _pair_size(a, b)
    index_tips_above = (a[INDEX_TIP][1] + b[INDEX_TIP][1]) / 2 < (
        a[THUMB_TIP][1] + b[THUMB_TIP][1]
    ) / 2 - 0.35 * s
    return (
        _d(a[INDEX_TIP], b[INDEX_TIP]) < 0.55 * s
        and _d(a[THUMB_TIP], b[THUMB_TIP]) < 0.65 * s
        and index_tips_above
    )


def is_z_hands(a: Landmarks, b: Landmarks) -> bool:
    """Two L-shapes, one above the other, index fingers pointing horizontally in opposite directions."""
    if not (is_l_shape(a) and is_l_shape(b)):
        return False
    top, bottom = (a, b) if a[WRIST][1] < b[WRIST][1] else (b, a)
    if bottom[INDEX_TIP][1] - top[INDEX_TIP][1] < 0.6 * _pair_size(a, b):
        return False
    vt = top[INDEX_TIP] - top[INDEX_MCP]
    vb = bottom[INDEX_TIP] - bottom[INDEX_MCP]
    horizontal = abs(vt[0]) > abs(vt[1]) * 1.2 and abs(vb[0]) > abs(vb[1]) * 1.2
    return bool(horizontal and vt[0] * vb[0] < 0)


def is_pray(a: Landmarks, b: Landmarks) -> bool:
    """🙏 open palms pressed together, fingers up."""
    s = _pair_size(a, b)
    return (
        is_open(a)
        and is_open(b)
        and _d(a[MIDDLE_TIP], b[MIDDLE_TIP]) < 0.5 * s
        and _d(a[WRIST], b[WRIST]) < 0.9 * s
        and a[MIDDLE_TIP][1] < a[WRIST][1]
        and b[MIDDLE_TIP][1] < b[WRIST][1]
    )


def is_fist_bump(a: Landmarks, b: Landmarks) -> bool:
    """🤜🤛 two fists touching side by side."""
    s = _pair_size(a, b)
    return (
        is_fist(a)
        and is_fist(b)
        and _d(a[MIDDLE_MCP], b[MIDDLE_MCP]) < 1.25 * s
        and abs(a[MIDDLE_MCP][1] - b[MIDDLE_MCP][1]) < 0.6 * s
    )


def is_raise_hands(a: Landmarks, b: Landmarks) -> bool:
    """🙌 both open palms high in the frame."""
    return is_open(a) and is_open(b) and a[WRIST][1] < 0.42 and b[WRIST][1] < 0.42
