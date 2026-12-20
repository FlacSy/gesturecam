"""Headless OpenGL context creation."""

from __future__ import annotations

import logging
import sys

import moderngl

log = logging.getLogger(__name__)


def create_context() -> moderngl.Context:
    """OpenGL 3.3 context without a window: EGL on Linux (works on Wayland/X11/headless), WGL on Windows."""
    backends: tuple[str | None, ...] = ("egl", None) if sys.platform.startswith("linux") else (None,)
    errors = []
    for backend in backends:
        try:
            if backend:
                ctx = moderngl.create_standalone_context(require=330, backend=backend)  # type: ignore[arg-type]  # stub bug
            else:
                ctx = moderngl.create_standalone_context(require=330)
            log.info("OpenGL %s on %s", ctx.info.get("GL_VERSION"), ctx.info.get("GL_RENDERER"))
            return ctx
        except Exception as e:  # moderngl raises plain Exceptions per backend
            errors.append(f"{backend or 'default'}: {e}")
    raise RuntimeError("Could not create an OpenGL 3.3 context — " + "; ".join(errors))


def is_software(ctx: moderngl.Context) -> bool:
    renderer = ctx.info.get("GL_RENDERER", "").lower()
    return any(s in renderer for s in ("llvmpipe", "softpipe", "swrast", "microsoft basic"))
