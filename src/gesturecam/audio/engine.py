"""Audio: your microphone (noise-suppressed) + soundpad sounds -> a virtual microphone for calls,
and the sounds alone -> your headphones.

            mic ─► gain ─► RNNoise ─┐
                                    ├─► limiter ─► virtual mic ("GestureCam Mic" / VB-Cable)
   soundpad ─► mixer ("call") ──────┘
   soundpad ─► mixer ("monitor") ───────────────► headphones

Noise suppression is applied to the voice only, before the sounds are added, so they stay clean.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

import numpy as np

from . import denoise
from .mixer import Mixer, soft_limit

log = logging.getLogger(__name__)
SAMPLE_RATE = 48000
BLOCK = 480  # 10 ms


@dataclass(frozen=True)
class AudioSettings:
    to_call: bool = True  # route mic + sounds into the virtual microphone
    monitor: bool = True  # hear the sounds yourself
    denoise: bool = True
    denoise_strength: float = 1.0  # 0..1
    sound_volume: float = 0.8
    mic_gain: float = 1.0
    mic_device: str | None = None  # None = system default


class Backend(Protocol):
    name: str

    def start(self, engine: AudioEngine) -> None: ...
    def stop(self) -> None: ...
    def status(self) -> str: ...


class AudioEngine:
    def __init__(self, settings: AudioSettings | None = None, backend: Backend | None = None) -> None:
        self.settings = settings or AudioSettings()
        self.mixer = Mixer()
        self._denoiser: denoise.Denoiser | None = None
        self.error: str | None = None
        self.backend = backend
        self.running = False

    # ---------------------------------------------------------------- control

    def start(self) -> None:
        if self.running:
            return
        if self.backend is None:
            from .backends import default_backend

            self.backend = default_backend()
        self._sync_outputs()
        try:
            self.backend.start(self)
            self.running = True
            self.error = None
        except Exception as e:
            log.exception("audio backend failed")
            self.error = str(e)

    def stop(self) -> None:
        if self.backend and self.running:
            self.backend.stop()
        self.running = False
        if self._denoiser:
            self._denoiser.close()
            self._denoiser = None

    def configure(self, **changes) -> None:
        """Change settings; restarts the backend only when routing changes."""
        old = self.settings
        self.settings = replace(old, **changes)
        self._sync_outputs()
        routing = ("to_call", "monitor", "mic_device")
        if self.running and any(getattr(old, k) != getattr(self.settings, k) for k in routing):
            self.stop()
            self.start()

    def _sync_outputs(self) -> None:
        self.mixer.set_output("call", self.settings.to_call)
        self.mixer.set_output("monitor", self.settings.monitor)

    def play(self, path: str | Path) -> bool:
        try:
            self.mixer.play(path, self.settings.sound_volume)
            return True
        except Exception as e:
            log.warning("cannot play %s: %s", path, e)
            self.error = f"cannot play {Path(path).name}: {e}"
            return False

    def stop_sounds(self) -> None:
        self.mixer.stop_all()

    def status(self) -> str:
        if self.error:
            return self.error
        return self.backend.status() if self.backend else "off"

    # ---------------------------------------------------------------- DSP (called from audio threads)

    def process_call(self, mic: np.ndarray) -> np.ndarray:
        s = self.settings
        voice = np.asarray(mic, np.float32) * s.mic_gain
        if s.denoise and denoise.available():
            if self._denoiser is None:
                self._denoiser = denoise.Denoiser(s.denoise_strength)
            self._denoiser.strength = s.denoise_strength
            voice = self._denoiser.process(voice)
        return soft_limit(voice + self.mixer.read("call", len(voice)))

    def process_monitor(self, frames: int) -> np.ndarray:
        return soft_limit(self.mixer.read("monitor", frames))

    @property
    def speech_probability(self) -> float:
        return self._denoiser.speech_probability if self._denoiser else 0.0
