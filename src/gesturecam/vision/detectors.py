"""Thin wrappers around the MediaPipe Tasks API (VIDEO mode, monotonic timestamps)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .gestures import Hand


def _image(rgb: np.ndarray):
    import mediapipe as mp

    return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))


def _base(model: Path):
    from mediapipe.tasks import python as mp_python

    return mp_python.BaseOptions(model_asset_path=str(model))


class _Clock:
    """MediaPipe VIDEO mode needs strictly increasing millisecond timestamps."""

    def __init__(self) -> None:
        self.last = -1

    def __call__(self, seconds: float) -> int:
        ms = max(int(seconds * 1000), self.last + 1)
        self.last = ms
        return ms


class HandTracker:
    def __init__(self, model: Path, max_hands: int = 2) -> None:
        from mediapipe.tasks.python import vision

        options = vision.GestureRecognizerOptions(
            base_options=_base(model),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=max_hands,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._task = vision.GestureRecognizer.create_from_options(options)
        self._clock = _Clock()

    def detect(self, rgb: np.ndarray, t: float) -> list[Hand]:
        result = self._task.recognize_for_video(_image(rgb), self._clock(t))
        hands = []
        for i, landmarks in enumerate(result.hand_landmarks or []):
            label, score = "None", 0.0
            if result.gestures and i < len(result.gestures) and result.gestures[i]:
                top = result.gestures[i][0]
                label, score = top.category_name or "None", float(top.score)
            hands.append(Hand(np.array([(p.x, p.y) for p in landmarks], np.float32), label, score))
        return hands

    def close(self) -> None:
        self._task.close()


class PersonSegmenter:
    def __init__(self, model: Path) -> None:
        from mediapipe.tasks.python import vision

        options = vision.ImageSegmenterOptions(
            base_options=_base(model),
            running_mode=vision.RunningMode.VIDEO,
            output_confidence_masks=True,
            output_category_mask=False,
        )
        self._task = vision.ImageSegmenter.create_from_options(options)
        self._clock = _Clock()

    def segment(self, rgb: np.ndarray, t: float) -> np.ndarray:
        """Person probability (float32, same size as ``rgb``)."""
        masks = self._task.segment_for_video(_image(rgb), self._clock(t)).confidence_masks
        person = masks[1] if len(masks) > 1 else masks[0]  # selfie model: [background, person] or [person]
        return np.array(person.numpy_view(), np.float32).reshape(rgb.shape[:2])

    def close(self) -> None:
        self._task.close()


class FaceFinder:
    def __init__(self, model: Path) -> None:
        from mediapipe.tasks.python import vision

        options = vision.FaceDetectorOptions(
            base_options=_base(model), running_mode=vision.RunningMode.VIDEO, min_detection_confidence=0.5
        )
        self._task = vision.FaceDetector.create_from_options(options)
        self._clock = _Clock()

    def find(self, rgb: np.ndarray, t: float):
        """Biggest face as (box, eyes) in normalised coordinates, or None.

        box = (x, y, w, h); eyes = ((x, y), (x, y)).
        """
        h, w = rgb.shape[:2]
        best, area = None, 0.0
        for d in self._task.detect_for_video(_image(rgb), self._clock(t)).detections or []:
            b = d.bounding_box
            if b.width * b.height > area and len(d.keypoints) >= 2:
                best, area = d, b.width * b.height
        if best is None:
            return None
        b, k = best.bounding_box, best.keypoints
        box = (b.origin_x / w, b.origin_y / h, b.width / w, b.height / h)
        return box, ((k[0].x, k[0].y), (k[1].x, k[1].y))

    def close(self) -> None:
        self._task.close()
