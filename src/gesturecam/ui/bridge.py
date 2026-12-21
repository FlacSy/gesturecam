"""Moves frames and core events from worker threads onto the Qt thread."""

from __future__ import annotations

import threading
from typing import Any

import numpy as np
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from ..core import Core


class Bridge(QObject):
    frame = Signal(QImage)
    notified = Signal(str, dict)  # Core events; not "event": QObject.event is a method

    def __init__(self, core: Core) -> None:
        super().__init__()
        self.wants_frames = True
        self._pending = threading.Event()  # a frame is queued and not painted yet: drop new ones
        core.pipeline.on_frame = self._on_frame
        core.subscribe(self._on_event)

    def _on_frame(self, bgr: np.ndarray) -> None:
        if not self.wants_frames or self._pending.is_set():
            return
        h, w = bgr.shape[:2]
        image = QImage(bgr.data, w, h, bgr.strides[0], QImage.Format.Format_BGR888).copy()
        self._pending.set()
        self.frame.emit(image)

    def frame_shown(self) -> None:
        self._pending.clear()

    def _on_event(self, name: str, data: dict[str, Any]) -> None:
        self.notified.emit(name, data)
