"""GPU compositor: camera + person mask + effect instances -> BGR frame.

Passes: background blur (optional) -> effect layers (solid + emissive, back and front) -> composite with the
person mask -> bloom (dual Kawase) -> final (soft clip + post-processing) -> readback.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

import moderngl
import numpy as np

from . import shaders
from .emoji import EmojiAtlas
from .gl import create_context
from .scene import CONFETTI, EMOJI, SHAPE, STREAK, InstanceLayout, Layer, Scene

FOCAL_K = 1.3  # perspective focal length as a fraction of the output width


@dataclass(frozen=True)
class Quality:
    """GPU cost knobs. "low" is meant for GTX 1050-class or integrated graphics."""

    name: str
    effect_scale: float  # resolution of the effect layers relative to the output
    bloom_levels: int
    blur_passes: int
    shape_steps: int  # raymarch steps for 3D balloons/hearts
    haze: bool
    camera_mipmaps: bool  # sharper downscaling of a high-resolution camera


QUALITY = {
    "low": Quality("low", 0.5, 4, 2, 32, False, False),
    "medium": Quality("medium", 0.75, 5, 3, 48, True, True),
    "high": Quality("high", 1.0, 6, 3, 64, True, True),
}


class Background(IntEnum):
    CAMERA = 0
    BLUR = 1
    IMAGE = 2


@dataclass(frozen=True)
class RenderOptions:
    crop: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)  # uv rect of the camera (Center Stage)
    background: Background = Background.CAMERA
    behind: bool = True  # back-layer effects are hidden by the person
    bloom: float = 1.0
    time: float = 0.0
    denoise: float = 0.0  # temporal noise reduction of the camera image, 0..1
    gain: float = 1.0  # camera brightness multiplier
    gamma: float = 1.0  # > 1 lifts shadows (low-light boost)


class _Program:
    """A shader program with a quad VAO and forgiving uniform setters (unused uniforms get optimised out)."""

    def __init__(
        self,
        ctx: moderngl.Context,
        quad: moderngl.Buffer,
        vert: str,
        frag: str,
        instances: tuple[moderngl.Buffer, InstanceLayout] | None = None,
    ) -> None:
        self.prog = ctx.program(vertex_shader=shaders.load(vert), fragment_shader=shaders.load(frag))
        content: list[tuple] = [(quad, "2f", "in_corner")]
        if instances:
            buf, layout = instances
            content.append((buf, layout.fmt, *layout.attrs))
        self.vao = ctx.vertex_array(self.prog, content)

    def _uniform(self, name: str) -> moderngl.Uniform | None:
        member = self.prog.get(name, None)
        return member if isinstance(member, moderngl.Uniform) else None

    def set(self, **uniforms) -> _Program:
        for name, value in uniforms.items():
            if (u := self._uniform(name)) is not None:
                u.value = value
        return self

    def textures(self, **textures) -> _Program:
        for unit, (name, tex) in enumerate(textures.items()):
            tex.use(unit)
            if (u := self._uniform(name)) is not None:
                u.value = unit
        return self

    def draw(self, instances: int | None = None) -> None:
        self.vao.render(moderngl.TRIANGLE_STRIP, instances=instances or 1)


class _Target:
    def __init__(self, ctx: moderngl.Context, size: tuple[int, int], components: int = 4, dtype: str = "f2"):
        self.tex = ctx.texture(size, components, dtype=dtype)
        self.tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.tex.repeat_x = self.tex.repeat_y = False
        self.fbo = ctx.framebuffer([self.tex])
        self.size = size

    def use(self, clear: bool = False) -> None:
        self.fbo.use()
        if clear:
            self.fbo.clear(0.0, 0.0, 0.0, 0.0)

    def texel(self, scale: float = 0.5) -> tuple[float, float]:
        return scale / self.size[0], scale / self.size[1]


class _Upload:
    """A texture that is re-created when the incoming image changes size."""

    def __init__(self, ctx: moderngl.Context, components: int, dtype: str) -> None:
        self.ctx, self.components, self.dtype = ctx, components, dtype
        self.tex: moderngl.Texture | None = None
        self.mipmaps = False

    def write(self, image: np.ndarray) -> moderngl.Texture:
        h, w = image.shape[:2]
        if self.tex is None or self.tex.size != (w, h):
            if self.tex is not None:
                self.tex.release()
            self.tex = self.ctx.texture((w, h), self.components, dtype=self.dtype, alignment=1)
            self.tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.tex.repeat_x = self.tex.repeat_y = False
        self.tex.write(np.ascontiguousarray(image).tobytes())
        if self.mipmaps:
            self.tex.build_mipmaps()
            self.tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        else:
            self.tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        return self.tex


class Renderer:
    def __init__(
        self, width: int, height: int, ctx: moderngl.Context | None = None, quality: Quality | str = "high"
    ) -> None:
        self.size = (width, height)
        self.quality = QUALITY[quality] if isinstance(quality, str) else quality
        self.ctx = ctx or create_context()
        self.gpu_name: str = self.ctx.info.get("GL_RENDERER", "?")
        self.atlas = EmojiAtlas(self.ctx)
        ctx = self.ctx
        quad = ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], np.float32).tobytes())

        def fullscreen(frag: str) -> _Program:
            return _Program(ctx, quad, "fullscreen.vert", frag)

        self.p_temporal = fullscreen("temporal.frag")
        self.p_downsample = fullscreen("bg_downsample.frag")
        self.p_blur = fullscreen("blur.frag")
        self.p_composite = fullscreen("composite.frag")
        self.p_bloom_prep = fullscreen("bloom_prep.frag")
        self.p_bloom_down = fullscreen("bloom_down.frag")
        self.p_bloom_up = fullscreen("bloom_up.frag")
        self.p_final = fullscreen("final.frag")

        self._buffers: dict[str, moderngl.Buffer] = {}

        def instanced(name: str, layout: InstanceLayout) -> _Program:
            buf = ctx.buffer(reserve=4 * layout.width * 4096, dynamic=True)
            self._buffers[name] = buf
            return _Program(ctx, quad, f"{name}.vert", f"{name}.frag", (buf, layout))

        self.p_shape = instanced("shape", SHAPE)
        self.p_confetti = instanced("confetti", CONFETTI)
        self.p_streak = instanced("streak", STREAK)
        self.p_emoji = instanced("emoji", EMOJI)
        for p in (self.p_shape, self.p_confetti, self.p_streak, self.p_emoji):
            p.set(res=(float(width), float(height)), focal=float(width) * FOCAL_K)

        self.scene_target = _Target(ctx, self.size)
        self.out = _Target(ctx, self.size, 4, "f1")
        quarter = (width // 4, height // 4)
        self.blur = [_Target(ctx, quarter), _Target(ctx, quarter)]
        self.camera = _Upload(ctx, 3, "f1")
        self._history: list[_Target] = []  # ping-pong targets for temporal noise reduction
        self._history_index = 0
        self.mask = _Upload(ctx, 1, "f4")
        self.bg_image = _Upload(ctx, 3, "f1")
        self.bg_image.write(np.zeros((4, 4, 3), np.uint8))
        self.layers: dict[tuple[Layer, str], _Target] = {}
        self.bloom: list[_Target] = []
        self._allocate_quality_targets()

    def _allocate_quality_targets(self) -> None:
        """Effect layers and the bloom chain depend on the quality preset."""
        ctx, q = self.ctx, self.quality
        for t in [*self.layers.values(), *self.bloom]:
            t.fbo.release()
            t.tex.release()
        w, h = self.size
        layer_size = (max(2, round(w * q.effect_scale)), max(2, round(h * q.effect_scale)))
        self.layers = {
            (layer, kind): _Target(ctx, layer_size) for layer in Layer for kind in ("solid", "emit")
        }
        self.bloom = []
        bw, bh = layer_size[0] // 2, layer_size[1] // 2
        for _ in range(q.bloom_levels):
            self.bloom.append(_Target(ctx, (max(bw, 2), max(bh, 2)), 3))
            bw, bh = bw // 2, bh // 2
        self.camera.mipmaps = q.camera_mipmaps
        self.p_shape.set(maxSteps=q.shape_steps)

    @property
    def width(self) -> int:
        return self.size[0]

    @property
    def height(self) -> int:
        return self.size[1]

    def set_quality(self, quality: Quality | str) -> None:
        q = QUALITY[quality] if isinstance(quality, str) else quality
        if q != self.quality:
            self.quality = q
            self._allocate_quality_targets()

    # ------------------------------------------------------------------ public API

    def set_background_image(self, bgr: np.ndarray) -> None:
        """Replacement background, already fitted to the output size."""
        self.bg_image.write(np.ascontiguousarray(bgr[:, :, ::-1]))

    def render(
        self,
        camera_bgr: np.ndarray,
        mask: np.ndarray | None,
        scene: Scene,
        opts: RenderOptions | None = None,
    ) -> np.ndarray:
        """Returns a read-only (H, W, 3) uint8 BGR view of the rendered frame."""
        opts = opts or RenderOptions()
        ctx = self.ctx
        cam = self.camera.write(camera_bgr)
        msk = self.mask.write(mask if mask is not None else np.zeros((4, 4), np.float32))
        ctx.disable(moderngl.DEPTH_TEST | moderngl.CULL_FACE)
        if opts.denoise > 0.0:
            cam = self._temporal(cam, opts.denoise)
        elif self._history:
            self._release_history()

        if opts.background == Background.BLUR:
            self._blur_background(cam, msk, opts.crop, (float(opts.gain), float(opts.gamma)))
        self.atlas.prepare()
        for layer in Layer:
            self._draw_layer(scene, layer, opts.time)
        self._composite(cam, msk, scene, opts)
        self._bloom(msk, opts)
        self._final(scene, opts)
        w, h = self.size
        return np.frombuffer(self.out.fbo.read(components=3, alignment=1), np.uint8).reshape(h, w, 3)

    def release(self) -> None:
        self._release_history()
        self.atlas.release()
        self.ctx.release()

    # ------------------------------------------------------------------ passes

    def _release_history(self) -> None:
        for target in self._history:
            target.fbo.release()
            target.tex.release()
        self._history = []

    def _temporal(self, cam: moderngl.Texture, strength: float) -> moderngl.Texture:
        """Camera image with temporal noise reduction, at camera resolution."""
        reset = not self._history or self._history[0].size != cam.size
        if reset:
            self._release_history()
            self._history = [_Target(self.ctx, cam.size, 4, "f1") for _ in range(2)]
        prev = self._history[self._history_index]
        self._history_index ^= 1
        out = self._history[self._history_index]
        self.ctx.disable(moderngl.BLEND)
        out.use()
        self.p_temporal.textures(cur=cam, prev=prev.tex).set(strength=float(strength), reset=reset).draw()
        if self.quality.camera_mipmaps:
            out.tex.build_mipmaps()
            out.tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        return out.tex

    def _blur_background(
        self, cam: moderngl.Texture, msk: moderngl.Texture, crop, levels: tuple[float, float]
    ) -> None:
        self.ctx.disable(moderngl.BLEND)
        a, b = self.blur
        a.use()
        self.p_downsample.textures(src=cam, mask=msk).set(crop=tuple(crop), camLevels=levels).draw()
        bw, bh = a.size
        for i in range(self.quality.blur_passes):
            step = 1.5 + i
            for src, dst, direction in ((a, b, (step / bw, 0.0)), (b, a, (0.0, step / bh))):
                dst.use()
                self.p_blur.textures(src=src.tex).set(dir=direction).draw()
        a.tex.build_mipmaps()
        a.tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)

    def _instances(self, program: _Program, name: str, data: np.ndarray | None) -> None:
        if data is None or not len(data):
            return
        buf = self._buffers[name]
        payload = np.ascontiguousarray(data, np.float32).tobytes()
        if len(payload) > buf.size:
            buf.orphan(len(payload) * 2)
        buf.write(payload)
        program.draw(len(data))

    @staticmethod
    def _far_first(data: np.ndarray | None) -> np.ndarray | None:
        return None if data is None else data[np.argsort(-data[:, 2], kind="stable")]

    def _draw_layer(self, scene: Scene, layer: Layer, time: float) -> None:
        ctx = self.ctx
        batches = scene[layer]
        ctx.enable(moderngl.BLEND)

        self.layers[layer, "solid"].use(clear=True)
        ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA  # premultiplied alpha
        emoji = batches.emoji.data()
        if emoji is not None:
            self.p_emoji.textures(tex=self.atlas.texture).set(shadow=True)
            self._instances(self.p_emoji, "emoji", emoji)
        self.p_streak.set(time=float(time))
        self._instances(self.p_streak, "streak", batches.lines.data())
        self._instances(self.p_shape, "shape", self._far_first(batches.shapes.data()))
        self._instances(self.p_confetti, "confetti", self._far_first(batches.confetti.data()))
        if emoji is not None:
            self.p_emoji.set(shadow=False)
            self._instances(self.p_emoji, "emoji", emoji)

        self.layers[layer, "emit"].use(clear=True)
        ctx.blend_func = moderngl.ONE, moderngl.ONE  # additive light
        self._instances(self.p_streak, "streak", batches.glow.data())

    def _composite(self, cam, msk, scene: Scene, opts: RenderOptions) -> None:
        self.ctx.disable(moderngl.BLEND)
        self.scene_target.use()
        w, h = self.size
        mw, mh = msk.size
        L = self.layers
        self.p_composite.textures(
            cam=cam,
            camBlur=self.blur[0].tex,
            bgImage=self.bg_image.tex,
            mask=msk,
            backSolid=L[Layer.BACK, "solid"].tex,
            backEmit=L[Layer.BACK, "emit"].tex,
            frontSolid=L[Layer.FRONT, "solid"].tex,
            frontEmit=L[Layer.FRONT, "emit"].tex,
        ).set(
            crop=tuple(opts.crop),
            camLevels=(float(opts.gain), float(opts.gamma)),
            maskTexel=(1.0 / mw, 1.0 / mh),
            bgMode=int(opts.background),
            behind=opts.behind,
            darken=float(scene.darken),
            desat=float(scene.desat),
            haze=float(scene.haze) if self.quality.haze else 0.0,
            time=float(opts.time),
            tint=tuple(map(float, scene.tint)),
            light=tuple(map(float, np.clip(scene.light, 0.0, 3.0))),
            aspect=(w / h, 1.0),
        ).draw()

    def _bloom(self, msk, opts: RenderOptions) -> None:
        ctx = self.ctx
        L = self.layers
        self.bloom[0].use()
        self.p_bloom_prep.textures(
            backEmit=L[Layer.BACK, "emit"].tex,
            frontEmit=L[Layer.FRONT, "emit"].tex,
            backSolid=L[Layer.BACK, "solid"].tex,
            mask=msk,
        ).set(crop=tuple(opts.crop), behind=opts.behind).draw()
        for src, dst in zip(self.bloom, self.bloom[1:], strict=False):
            dst.use()
            self.p_bloom_down.textures(src=src.tex).set(texel=src.texel()).draw()
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE
        for src, dst in zip(reversed(self.bloom), list(reversed(self.bloom))[1:], strict=False):
            dst.use()
            self.p_bloom_up.textures(src=src.tex).set(texel=src.texel()).draw()
        ctx.disable(moderngl.BLEND)

    def _final(self, scene: Scene, opts: RenderOptions) -> None:
        w, h = self.size
        q = scene.post
        self.out.use()
        self.p_final.textures(scene=self.scene_target.tex, bloom=self.bloom[0].tex).set(
            bloomStrength=float(opts.bloom) * 0.55,
            flash=float(scene.flash),
            pZoom=float(q.zoom),
            pCenter=tuple(map(float, q.center)),
            pShift=tuple(map(float, q.shift)),
            pSplit=float(q.split) * w / 1280.0,
            pMono=float(q.mono),
            pContrast=float(q.contrast),
            pVignette=float(q.vignette),
            pGrain=float(q.grain),
            pFry=float(q.fry),
            pInvert=float(q.invert),
            pTint=tuple(map(float, q.tint)),
            pTime=float(opts.time),
            res=(float(w), float(h)),
        ).draw()
