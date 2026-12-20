"""Microphone noise suppression with RNNoise (Xiph, BSD). Runs on 10 ms frames at 48 kHz.

The native library comes from the ``pyrnnoise`` wheel (prebuilt for Linux/Windows/macOS) or from the system
(``librnnoise``). Only the C API is used, through ctypes.
"""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.util
import importlib.util
import logging
import sys
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

SAMPLE_RATE = 48000
FRAME = 480  # 10 ms
_FloatPtr = ctypes.POINTER(ctypes.c_float)


def _find_library() -> str | None:
    spec = importlib.util.find_spec("pyrnnoise")  # locate the wheel without importing its heavy Python side
    if spec and spec.submodule_search_locations:
        folder = Path(next(iter(spec.submodule_search_locations)))
        name = {"win32": "rnnoise.dll", "darwin": "librnnoise.dylib"}.get(sys.platform, "librnnoise.so")
        if (folder / name).is_file():
            return str(folder / name)
    return ctypes.util.find_library("rnnoise")


class _Lib:
    _instance: ctypes.CDLL | None = None

    @classmethod
    def get(cls) -> ctypes.CDLL | None:
        if cls._instance is None:
            path = _find_library()
            if path is None:
                return None
            lib = ctypes.CDLL(path)
            lib.rnnoise_create.argtypes = [ctypes.c_void_p]
            lib.rnnoise_create.restype = ctypes.c_void_p
            lib.rnnoise_destroy.argtypes = [ctypes.c_void_p]
            lib.rnnoise_process_frame.argtypes = [ctypes.c_void_p, _FloatPtr, _FloatPtr]
            lib.rnnoise_process_frame.restype = ctypes.c_float
            cls._instance = lib
        return cls._instance


def available() -> bool:
    return _Lib.get() is not None


class Denoiser:
    """Streaming noise suppressor for mono float32 audio in [-1, 1] at 48 kHz.

    ``strength`` blends between the original (0) and fully denoised (1) signal. Accepts blocks of any length;
    output has the same length (with a fixed 10 ms latency).
    """

    def __init__(self, strength: float = 1.0) -> None:
        lib = _Lib.get()
        if lib is None:
            raise RuntimeError("RNNoise library not found (pip install pyrnnoise)")
        self._lib = lib
        self._state = lib.rnnoise_create(None)
        self.strength = strength
        self.speech_probability = 0.0
        self._in = np.zeros(0, np.float32)
        self._out = np.zeros(FRAME, np.float32)  # primes the fixed one-frame latency
        self._frame = np.zeros(FRAME, np.float32)
        self._clean = np.zeros(FRAME, np.float32)

    def process(self, block: np.ndarray) -> np.ndarray:
        block = np.asarray(block, np.float32).reshape(-1)
        self._in = np.concatenate([self._in, block])
        frames = []
        while len(self._in) >= FRAME:
            dry = self._in[:FRAME]
            self._in = self._in[FRAME:]
            self._frame[:] = dry * 32768.0  # RNNoise expects int16-scaled floats
            self.speech_probability = self._lib.rnnoise_process_frame(
                self._state, self._clean.ctypes.data_as(_FloatPtr), self._frame.ctypes.data_as(_FloatPtr)
            )
            wet = self._clean / 32768.0
            frames.append(dry + (wet - dry) * self.strength)
        if frames:
            self._out = np.concatenate([self._out, *frames])
        out, self._out = self._out[: len(block)], self._out[len(block) :]
        if len(out) < len(block):  # only before the first full frame
            out = np.pad(out, (0, len(block) - len(out)))
        return out

    def close(self) -> None:
        if self._state:
            self._lib.rnnoise_destroy(self._state)
            self._state = None

    def __del__(self) -> None:
        with contextlib.suppress(Exception):
            self.close()
