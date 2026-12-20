"""Segmentation mask clean-up."""

from __future__ import annotations

import numpy as np


class MaskFilter:
    """Motion-adaptive temporal smoothing.

    Where the mask barely changes (static edges) it is smoothed to remove flicker; where it changes a lot (you
    moved) it follows immediately — a plain moving average leaves a ghost "trail" behind moving arms.
    """

    def __init__(self, calm: float = 0.35, sensitivity: float = 4.0) -> None:
        self.calm, self.sensitivity = calm, sensitivity
        self._prev: np.ndarray | None = None

    def __call__(self, mask: np.ndarray) -> np.ndarray:
        if self._prev is None or self._prev.shape != mask.shape:
            self._prev = mask.astype(np.float32, copy=True)
            return self._prev
        alpha = np.clip(np.abs(mask - self._prev) * self.sensitivity, self.calm, 1.0)
        self._prev += alpha * (mask - self._prev)
        return self._prev

    def reset(self) -> None:
        self._prev = None
