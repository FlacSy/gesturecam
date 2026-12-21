from __future__ import annotations

import numpy as np
import pytest

from gesturecam.effects.engine import EffectEngine
from gesturecam.render.renderer import Background, RenderOptions

EYES = ((300.0, 130.0), (340.0, 130.0))


def run(engine: EffectEngine, seconds: float, dt: float = 1 / 30):
    scene = None
    for _ in range(int(seconds / dt)):
        engine.face = EYES
        scene = engine.step(dt)
    return scene


def test_every_effect_starts_and_finishes(packs):
    engine = EffectEngine(packs.effects, 640, 360, emoji=lambda e: 0.0, seed=1)
    for spec in packs.effects:
        assert engine.trigger(spec.id, (320, 200)), spec.id
        scene = run(engine, 0.8)
        assert not scene.empty, f"{spec.id} drew nothing"
        run(engine, 12)
        assert not engine.active, f"{spec.id} never finished"


def test_unknown_effect_is_rejected(packs):
    engine = EffectEngine(packs.effects, 640, 360, emoji=lambda e: 0.0)
    assert not engine.trigger("nope.nothing")


def test_broken_effect_does_not_crash_the_engine(packs):
    engine = EffectEngine(packs.effects, 640, 360, emoji=lambda e: 0.0)
    engine.trigger("core.hearts")
    _, effect = engine.active[0]
    effect.draw = lambda scene: 1 / 0
    engine.step(1 / 30)
    assert engine.active == []


def test_edit_mode_freezes_and_uses_post_fx(packs):
    engine = EffectEngine(packs.effects, 640, 360, emoji=lambda e: 0.0)
    engine.trigger("fun.edit")
    assert engine.wants_freeze and engine.needs_face
    scene = run(engine, 1.0)
    assert scene.post.mono > 0.9 and scene.post.zoom > 1.0


@pytest.mark.gl
@pytest.mark.parametrize(
    "effect_id",
    [
        "core.likes",
        "core.hearts",
        "core.balloons",
        "core.confetti",
        "core.fireworks",
        "core.lasers",
        "core.storm",
        "core.fire",
        "core.emoji",
        "fun.laser_eyes",
        "fun.edit",
    ],
)
def test_effect_renders_on_gpu(packs, renderer, camera_frame, effect_id):
    frame, mask = camera_frame
    engine = EffectEngine(packs.effects, 640, 360, emoji=renderer.atlas.layer, seed=2)
    baseline = renderer.render(frame, mask, engine.step(0.0)).astype(np.int16)
    engine.trigger(effect_id, (320, 220), {"emoji": "🦄"} if effect_id == "core.emoji" else None)
    scene = run(engine, 1.2)
    out = renderer.render(frame, mask, scene, RenderOptions(background=Background.BLUR, time=1.2))
    assert out.shape == (360, 640, 3)
    assert np.abs(out.astype(np.int16) - baseline).mean() > 1.0, f"{effect_id} left the frame unchanged"


@pytest.mark.gl
@pytest.mark.parametrize("quality", ["low", "medium", "high"])
def test_quality_presets_render_the_same_scene(packs, camera_frame, quality):
    from gesturecam.render.renderer import Renderer

    try:
        r = Renderer(640, 360, quality=quality)
    except Exception as e:
        pytest.skip(f"OpenGL unavailable: {e}")
    frame, mask = camera_frame
    hi_cam = np.ascontiguousarray(np.repeat(np.repeat(frame, 3, 0), 3, 1))  # 1920x1080 camera, 640x360 output
    engine = EffectEngine(packs.effects, 640, 360, emoji=r.atlas.layer, seed=3)
    engine.trigger("core.balloons")
    scene = run(engine, 2.5)
    out = r.render(hi_cam, mask, scene, RenderOptions(crop=(0.0, 0.0, 1.0, 1.0)))
    assert out.shape == (360, 640, 3) and out.std() > 5
    r.release()


@pytest.mark.gl
def test_temporal_denoise_removes_grain_but_keeps_motion(renderer):
    from gesturecam.render.renderer import Renderer, RenderOptions
    from gesturecam.render.scene import Scene

    renderer = Renderer(640, 360)  # fresh state: other tests leave effects and settings on the shared one

    rng = np.random.default_rng(1)
    base = np.full((360, 640, 3), 90, np.uint8)
    opts = RenderOptions(denoise=1.0, bloom=0.0)

    def noisy() -> np.ndarray:
        return np.clip(base + rng.normal(0, 8, base.shape), 0, 255).astype(np.uint8)

    for _ in range(20):
        out = renderer.render(noisy(), None, Scene(), opts).astype(np.float32)
    raw = renderer.render(noisy(), None, Scene(), RenderOptions(bloom=0.0)).astype(np.float32)
    assert out.std() < raw.std() * 0.6  # grain is clearly reduced

    moved = base.copy()
    moved[:, 320:] = 200  # half the frame changes at once
    renderer.render(noisy(), None, Scene(), opts)
    after = renderer.render(moved, None, Scene(), opts).astype(np.float32)
    assert after[:, 400:].mean() > 190  # the moving part follows immediately, no ghost
    renderer.release()
