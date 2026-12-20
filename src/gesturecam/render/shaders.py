"""Loads GLSL sources from the ``shaders`` folder and resolves ``#include "file"`` lines."""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

SHADER_DIR = Path(__file__).with_name("shaders")
VERSION = "#version 330 core\n"
_INCLUDE = re.compile(r'^\s*#include\s+"([^"]+)"\s*$', re.MULTILINE)


def _expand(name: str, seen: tuple[str, ...]) -> str:
    if name in seen:
        raise ValueError(f"circular #include: {' -> '.join((*seen, name))}")
    source = (SHADER_DIR / name).read_text(encoding="utf-8")
    return _INCLUDE.sub(lambda m: _expand(m.group(1), (*seen, name)), source)


@cache
def load(name: str) -> str:
    """Full source of a shader file, with includes expanded and the version line prepended."""
    return VERSION + _expand(name, ())
