"""Soundpad mixer: decoded sounds are mixed into several outputs (the call, your headphones) independently."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

SAMPLE_RATE = 48000


@lru_cache(maxsize=64)
def load_sound(path: str) -> np.ndarray:
    """Decode an audio file to mono float32 at 48 kHz (wav/flac/ogg/mp3 via libsndfile)."""
    import soundfile as sf

    data, rate = sf.read(path, dtype="float32", always_2d=True)
    mono = data.mean(axis=1)
    if rate != SAMPLE_RATE:
        n = round(len(mono) * SAMPLE_RATE / rate)
        mono = np.interp(np.linspace(0, len(mono) - 1, n), np.arange(len(mono)), mono).astype(np.float32)
    return np.ascontiguousarray(mono, np.float32)


@dataclass
class _Voice:
    samples: np.ndarray
    gain: float
    positions: dict[str, int] = field(default_factory=dict)  # read position per active output

    def finished(self) -> bool:
        return all(p >= len(self.samples) for p in self.positions.values())


class Mixer:
    """Thread-safe. Each active output (e.g. ``"call"``, ``"monitor"``) reads every voice at its own pace;
    a voice is dropped once all outputs that were active when it started have played it to the end."""

    def __init__(self) -> None:
        self._voices: list[_Voice] = []
        self._outputs: set[str] = set()
        self._lock = threading.Lock()

    def set_output(self, name: str, active: bool) -> None:
        with self._lock:
            if active:
                self._outputs.add(name)
            else:
                self._outputs.discard(name)
                for v in self._voices:
                    v.positions.pop(name, None)
                self._voices = [v for v in self._voices if v.positions and not v.finished()]

    def play(self, path: str | Path, gain: float = 1.0) -> None:
        samples = load_sound(str(path))
        with self._lock:
            if self._outputs:
                self._voices.append(_Voice(samples, float(gain), dict.fromkeys(self._outputs, 0)))

    def stop_all(self) -> None:
        with self._lock:
            self._voices.clear()

    @property
    def playing(self) -> bool:
        with self._lock:
            return bool(self._voices)

    def read(self, output: str, frames: int) -> np.ndarray:
        out = np.zeros(frames, np.float32)
        with self._lock:
            for v in self._voices:
                pos = v.positions.get(output)
                if pos is None:
                    continue
                chunk = v.samples[pos : pos + frames]
                out[: len(chunk)] += chunk * v.gain
                v.positions[output] = pos + frames
            self._voices = [v for v in self._voices if not v.finished()]
        return out


def soft_limit(x: np.ndarray) -> np.ndarray:
    """Transparent below ~-3 dBFS, smoothly limits peaks above instead of clipping."""
    return np.tanh(x * 1.1) / np.tanh(1.1) if np.abs(x).max(initial=0.0) > 0.7 else x
