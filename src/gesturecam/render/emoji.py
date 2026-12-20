"""Colour emoji: rasterised with Noto Color Emoji and kept in a GPU texture array with LRU slots."""

from __future__ import annotations

import logging
from collections import OrderedDict
from functools import cache

import cv2
import moderngl
import numpy as np
from PIL import Image, ImageDraw, ImageFont, features

from ..resources import asset

log = logging.getLogger(__name__)

SIZE = 256          # texture layer size
_FONT_PX = 109      # the only size the CBDT bitmap font provides
_FILL = 0.78        # leave padding so blurred mip levels (used for the shadow and emboss) don't clip


@cache
def _font() -> ImageFont.FreeTypeFont | None:
    path = asset("NotoColorEmoji.ttf")
    try:
        # RAQM shapes flags, skin tones and ZWJ sequences into single glyphs
        layout = ImageFont.Layout.RAQM if features.check("raqm") else ImageFont.Layout.BASIC
        return ImageFont.truetype(str(path), _FONT_PX, layout_engine=layout)
    except OSError:
        log.warning("emoji font not found at %s", path)
        return None


def rasterize(emoji: str) -> np.ndarray | None:
    """Premultiplied RGBA ``SIZE×SIZE`` image of ``emoji``, or None if the font has no such glyph."""
    font = _font()
    text = emoji.strip()
    if font is None or not text:
        return None
    canvas = Image.new("RGBA", (_FONT_PX * 5, _FONT_PX + 70), (0, 0, 0, 0))
    ImageDraw.Draw(canvas).text((10, 20), text, font=font, embedded_color=True)
    bbox = canvas.getbbox()
    if not bbox:
        return None
    glyph = np.asarray(canvas.crop(bbox))
    h, w = glyph.shape[:2]
    k = SIZE * _FILL / max(h, w)
    glyph = cv2.resize(glyph, (max(1, round(w * k)), max(1, round(h * k))),
                       interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    h, w = glyph.shape[:2]
    out = np.zeros((SIZE, SIZE, 4), np.uint8)
    y, x = (SIZE - h) // 2, (SIZE - w) // 2
    out[y:y + h, x:x + w] = glyph
    alpha = out[..., 3:4].astype(np.float32) / 255.0
    out[..., :3] = (out[..., :3] * alpha).astype(np.uint8)
    return out


class EmojiAtlas:
    """GPU texture array of emoji. ``layer(emoji)`` uploads on first use and evicts the least recently used."""

    def __init__(self, ctx: moderngl.Context, slots: int = 96) -> None:
        self.slots = slots
        self.texture = ctx.texture_array((SIZE, SIZE, slots), 4)
        self.texture.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        self.texture.anisotropy = 4.0
        self._lru: OrderedDict[str, int] = OrderedDict()
        self._missing: set[str] = set()
        self._dirty = False

    def layer(self, emoji: str) -> float | None:
        if emoji in self._lru:
            self._lru.move_to_end(emoji)
            return float(self._lru[emoji])
        if emoji in self._missing:
            return None
        image = rasterize(emoji)
        if image is None:
            self._missing.add(emoji)
            return None
        if len(self._lru) < self.slots:
            slot = len(self._lru)
        else:
            _, slot = self._lru.popitem(last=False)
        self.texture.write(image.tobytes(), viewport=(0, 0, slot, SIZE, SIZE, 1))
        self._lru[emoji] = slot
        self._dirty = True
        return float(slot)

    def prepare(self) -> None:
        """Rebuild mipmaps once per frame if anything was uploaded (the emboss and shadow read them)."""
        if self._dirty:
            self.texture.build_mipmaps()
            self._dirty = False

    def release(self) -> None:
        self.texture.release()
