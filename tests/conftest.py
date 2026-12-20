from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from gesturecam.packs.loader import PackManager

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def packs() -> PackManager:
    pm = PackManager(ROOT / "packs", ROOT / "tests" / "_no_user_packs")
    pm.load()
    return pm


@pytest.fixture(scope="session")
def renderer():
    try:
        from gesturecam.render.renderer import Renderer

        r = Renderer(640, 360)
    except Exception as e:  # no OpenGL 3.3 available
        pytest.skip(f"OpenGL unavailable: {e}")
    yield r
    r.release()


@pytest.fixture
def camera_frame() -> tuple[np.ndarray, np.ndarray]:
    """A flat grey 'room' with a person-shaped mask in the middle."""
    frame = np.full((360, 640, 3), (150, 165, 180), np.uint8)
    mask = np.zeros((144, 256), np.float32)
    mask[50:, 100:156] = 1.0
    return frame, mask
