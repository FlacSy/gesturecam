"""Paths to files shipped with the app (works from source, from a wheel and from a PyInstaller bundle)."""

from __future__ import annotations

import sys
from pathlib import Path

_PKG = Path(__file__).resolve().parent


def asset(*parts: str) -> Path:
    return _PKG.joinpath("assets", *parts)


def builtin_packs_dir() -> Path:
    """Packs bundled with the app: ``packs/`` in a checkout, ``gesturecam/_packs`` in a wheel or bundle."""
    candidates = [_PKG / "_packs", _PKG.parent.parent / "packs"]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.insert(0, Path(meipass) / "packs")
    for c in candidates:
        if c.is_dir():
            return c
    return candidates[-1]
