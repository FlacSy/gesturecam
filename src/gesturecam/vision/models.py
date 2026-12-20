"""MediaPipe task models: where they live and how to fetch them (Apache 2.0, downloaded from Google)."""

from __future__ import annotations

import hashlib
import logging
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)
BASE = "https://storage.googleapis.com/mediapipe-models"


@dataclass(frozen=True)
class Model:
    file: str
    url: str
    min_size: int  # sanity check against truncated downloads / HTML error pages


MODELS = (
    Model(
        "gesture_recognizer.task",
        f"{BASE}/gesture_recognizer/gesture_recognizer/float16/latest/gesture_recognizer.task",
        4_000_000,
    ),
    Model(
        "selfie_segmenter.tflite",
        f"{BASE}/image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite",
        100_000,
    ),
    Model(
        "face_detector.tflite",
        f"{BASE}/face_detector/blaze_face_short_range/float16/latest/blaze_face_short_range.tflite",
        100_000,
    ),
)


def path(models_dir: Path, name: str) -> Path:
    return models_dir / name


def missing(models_dir: Path) -> list[Model]:
    return [
        m
        for m in MODELS
        if not (models_dir / m.file).is_file() or (models_dir / m.file).stat().st_size < m.min_size
    ]


def download(
    models_dir: Path,
    progress: Callable[[float], None] | None = None,
    cancelled: Callable[[], bool] = lambda: False,
) -> None:
    """Fetch whatever is missing. ``progress`` gets 0..1; raises on failure (partial files are discarded)."""
    todo = missing(models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    for i, model in enumerate(todo):
        target = models_dir / model.file
        part = target.with_suffix(target.suffix + ".part")
        digest = hashlib.sha256()
        with urllib.request.urlopen(model.url, timeout=30) as response, open(part, "wb") as f:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while chunk := response.read(1 << 16):
                if cancelled():
                    part.unlink(missing_ok=True)
                    raise InterruptedError("download cancelled")
                f.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress and total:
                    progress((i + done / total) / len(todo))
        if part.stat().st_size < model.min_size:
            part.unlink(missing_ok=True)
            raise OSError(f"{model.file}: download looks truncated")
        part.replace(target)
        log.info("downloaded %s (sha256 %s)", model.file, digest.hexdigest()[:16])
    if progress:
        progress(1.0)
