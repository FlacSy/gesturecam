"""Gesture catalogue and recognition logic on top of MediaPipe's hand results.

``GestureClassifier`` turns the hands seen in one frame into a gesture id (static shapes, two-hand shapes and
the dynamic 👋 wave). ``GestureTrigger`` decides when that becomes an event: the gesture has to be held for a
few frames, and the same gesture fires again only after the hand is released.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import hands as H


@dataclass(frozen=True)
class Gesture:
    id: str
    icon: str
    name: dict[str, str]

    def title(self, lang: str = "ru") -> str:
        return self.name.get(lang) or self.name.get("en") or self.id


def _g(gid: str, icon: str, ru: str, en: str, uk: str = "", pl: str = "") -> Gesture:
    return Gesture(gid, icon, {"ru": ru, "en": en, "uk": uk or ru, "pl": pl or en})


GESTURES: tuple[Gesture, ...] = (
    _g("thumbs_up", "👍", "Палец вверх", "Thumbs up", "Палець вгору", "Kciuk w górę"),
    _g("thumbs_up_both", "👍👍", "Два пальца вверх", "Two thumbs up", "Два пальці вгору"),
    _g("thumbs_down", "👎", "Палец вниз", "Thumbs down", "Палець вниз", "Kciuk w dół"),
    _g("thumbs_down_both", "👎👎", "Два пальца вниз", "Two thumbs down", "Два пальці вниз"),
    _g("victory", "✌️", "Виктори", "Victory"),
    _g("victory_both", "✌️✌️", "Виктори двумя руками", "Double victory", "Вікторі двома руками"),
    _g("heart_hands", "🫶", "Сердце руками", "Heart hands", "Серце руками", "Serce z dłoni"),
    _g("finger_heart", "🫰", "Сердечко пальцами", "Finger heart", "Сердечко пальцями"),
    _g("ok", "👌", "OK", "OK"),
    _g("shaka", "🤙", "Шака", "Shaka"),
    _g("wave", "👋", "Помахать", "Wave", "Помахати", "Machanie"),
    _g("pray", "🙏", "Ладони вместе", "Pray", "Долоні разом", "Złożone dłonie"),
    _g("raise_hands", "🙌", "Руки вверх", "Raise hands", "Руки вгору", "Ręce w górę"),
    _g("fist_bump", "🤜🤛", "Кулачки", "Fist bump", "Кулачки", "Żółwik"),
    _g("z_hands", "⚡", "Z руками", "Z hands", "Z руками", "Z z dłoni"),
    _g("rock", "🤘", "Коза", "Rock on", "Коза"),
    _g("rock_both", "🤘🤘", "Коза двумя руками", "Double rock", "Коза двома руками"),
    _g("love_you", "🤟", "I love you", "I love you"),
    _g("point_up", "☝️", "Указательный вверх", "Point up", "Вказівний вгору"),
    _g("point_up_both", "☝️☝️", "Два указательных", "Two fingers up", "Два вказівних"),
    _g("open_palm", "✋", "Ладонь", "Open palm", "Долоня", "Otwarta dłoń"),
    _g("open_palm_both", "✋✋", "Две ладони", "Two palms", "Дві долоні"),
    _g("fist", "✊", "Кулак", "Fist", "Кулак", "Pięść"),
    _g("fist_both", "✊✊", "Два кулака", "Two fists", "Два кулаки"),
    _g("flex", "💪", "Бицепс", "Flex", "Біцепс", "Biceps"),
    _g("flex_both", "💪💪", "Два бицепса", "Double flex", "Два біцепси", "Podwójny biceps"),
)

Face = tuple[float, float, float, float]  # x, y, w, h normalised (FaceFinder box)
BY_ID = {g.id: g for g in GESTURES}

# MediaPipe's canned gestures -> ours (one hand)
_MEDIAPIPE = {
    "Thumb_Up": "thumbs_up",
    "Thumb_Down": "thumbs_down",
    "Victory": "victory",
    "Pointing_Up": "point_up",
    "Open_Palm": "open_palm",
    "Closed_Fist": "fist",
    "ILoveYou": "love_you",
}
# gestures that have a "both hands" version
_BOTH = {"thumbs_up", "thumbs_down", "victory", "rock", "point_up", "open_palm", "fist"}
_TWO_HAND_SHAPES = (
    ("heart_hands", H.is_heart_hands),
    ("z_hands", H.is_z_hands),
    ("pray", H.is_pray),
    ("fist_bump", H.is_fist_bump),
    ("raise_hands", H.is_raise_hands),
)


@dataclass(frozen=True)
class Hand:
    landmarks: np.ndarray  # (21, 2) normalised camera coordinates
    label: str = "None"  # MediaPipe's gesture name
    score: float = 0.0

    @property
    def center(self) -> tuple[float, float]:
        return H.center(self.landmarks)


def _one_hand(hand: Hand, min_score: float) -> str | None:
    lm = hand.landmarks
    if H.is_finger_heart(lm):
        return "finger_heart"
    if H.is_ok(lm):
        return "ok"
    if H.is_shaka(lm):
        return "shaka"
    label = hand.label if hand.score >= min_score else "None"
    if H.is_rock(lm) and (label == "None" or (label == "ILoveYou" and not H.thumb_out(lm))):
        return "rock"  # 🤘 is often reported as 🤟; a tucked thumb tells them apart
    return _MEDIAPIPE.get(label)


def _is_fist(hand: Hand, min_score: float) -> bool:
    return (hand.label == "Closed_Fist" and hand.score >= min_score) or H.is_fist(hand.landmarks)


def _flexing(hand: Hand, face: Face | None, min_score: float) -> bool:
    """💪 a fist raised beside the head: level with the face, about a head width or more to the side."""
    if face is None or not _is_fist(hand, min_score):
        return False
    fx, fy, fw, fh = face
    hx, hy = hand.center
    beside = 0.75 * fw < abs(hx - (fx + fw / 2)) < 3.5 * fw
    level = fy - 0.9 * fh < hy < fy + 1.2 * fh
    return beside and level


def classify(
    hands: list[Hand], min_score: float = 0.55, face: Face | None = None
) -> tuple[str | None, tuple[float, float] | None]:
    """Gesture id seen in this frame and where (normalised), or (None, None)."""
    if not hands:
        return None, None
    flexing = [h for h in hands[:2] if _flexing(h, face, min_score)]
    if len(flexing) == 2:
        a, b = flexing
        return "flex_both", ((a.center[0] + b.center[0]) / 2, (a.center[1] + b.center[1]) / 2)
    if len(hands) >= 2:
        a, b = hands[0], hands[1]
        mid = ((a.center[0] + b.center[0]) / 2, (a.center[1] + b.center[1]) / 2)
        for gid, test in _TWO_HAND_SHAPES:
            if test(a.landmarks, b.landmarks):
                return gid, mid
        ga, gb = _one_hand(a, min_score), _one_hand(b, min_score)
        if ga and ga == gb and ga in _BOTH:
            return f"{ga}_both", mid
    if flexing:
        return "flex", flexing[0].center
    for hand in hands[:2]:
        single = _one_hand(hand, min_score)
        if single:
            return single, hand.center
    return None, None


class WaveDetector:
    """👋 an open palm swinging side to side: ``turns`` direction changes within ``window`` seconds."""

    def __init__(self, window: float = 1.2, min_swing: float = 0.025, turns: int = 3) -> None:
        self.window, self.min_swing, self.turns = window, min_swing, turns
        self.history: list[tuple[float, float]] = []
        self.last_fired = -10.0

    def update(self, hands: list[Hand], now: float) -> tuple[bool, float]:
        """Returns (waved, recent horizontal swing range)."""
        palm = next((h for h in hands if h.label == "Open_Palm" or H.is_open(h.landmarks)), None)
        if palm is None:
            self.history.clear()
            return False, 0.0
        self.history.append((now, palm.center[0]))
        self.history = [p for p in self.history if now - p[0] <= self.window]
        xs = [x for _, x in self.history]
        swing = max(xs) - min(xs)
        turns, direction, anchor = 0, 0, xs[0]
        for x in xs[1:]:
            if abs(x - anchor) >= self.min_swing:
                d = 1 if x > anchor else -1
                if direction and d != direction:
                    turns += 1
                direction, anchor = d, x
        if turns >= self.turns and now - self.last_fired > 1.5:
            self.last_fired = now
            self.history.clear()
            return True, swing
        return False, swing


class GestureClassifier:
    """Static + dynamic gestures. Call once per processed frame."""

    def __init__(self, min_score: float = 0.55) -> None:
        self.min_score = min_score
        self.wave = WaveDetector()

    def __call__(
        self, hands: list[Hand], now: float, face: Face | None = None
    ) -> tuple[str | None, tuple[float, float] | None]:
        waved, swing = self.wave.update(hands, now)
        if waved:
            palm = next((h for h in hands if h.label == "Open_Palm" or H.is_open(h.landmarks)), hands[0])
            return "wave", palm.center
        gid, where = classify(hands, self.min_score, face)
        if gid == "open_palm" and (swing > 0.02 or len(self.wave.history) < 6):
            return None, None  # a moving (or just raised) palm is probably the start of a wave
        return gid, where


class GestureTrigger:
    """Hold ``hold_frames`` to fire; re-arm after ``release_frames`` without it; ``cooldown`` between events.

    Going from a one-hand gesture to its two-hand version fires again (👍 then 👍👍), dropping back does not.
    """

    def __init__(self, hold_frames: int = 5, release_frames: int = 8, cooldown: float = 1.2) -> None:
        self.hold_frames, self.release_frames, self.cooldown = hold_frames, release_frames, cooldown
        self._candidate: str | None = None
        self._count = 0
        self._blocked: set[str] = set()
        self._released = 0
        self._last = -1e9

    def update(self, gesture: str | None, now: float, *, instant: bool = False) -> str | None:
        if gesture == self._candidate:
            self._count += 1
        else:
            self._candidate, self._count = gesture, 1
        if self._blocked:
            if gesture in self._blocked:
                self._released = 0
            else:
                self._released += 1
                if self._released >= self.release_frames:
                    self._blocked.clear()
        ready = instant or self._count >= self.hold_frames
        if gesture and ready and gesture not in self._blocked and now - self._last >= self.cooldown:
            self._last = now
            self._blocked = {gesture, gesture.removesuffix("_both")}
            self._released = 0
            return gesture
        return None
