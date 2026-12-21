from __future__ import annotations

import numpy as np
import pytest

from gesturecam import config
from gesturecam.packs.loader import Binding
from gesturecam.pipeline import Analysis, AutoQuality, FrameProcessor, small_rgb
from gesturecam.vision.gestures import Hand


def test_auto_quality_steps_down_then_up():
    q = AutoQuality(fps=30, start="high")
    changes = [q.update(0.05, 1 / 30) for _ in range(90)]  # 50 ms frames on a 33 ms budget
    assert "medium" in changes
    changes = [q.update(0.002, 1 / 30) for _ in range(30 * 20)]
    assert "high" in changes


def test_small_rgb_keeps_aspect():
    out = small_rgb(np.zeros((1080, 1920, 3), np.uint8))
    assert out.shape == (360, 640, 3)


@pytest.mark.gl
def test_processor_fires_binding_and_renders(packs, renderer, camera_frame):
    settings = config.Settings()
    settings.profiles["friends"].bindings = {"ok": Binding("core.emoji", {"emoji": "👌"}, "sounds.ding")}
    played = []
    proc = FrameProcessor(settings, packs, renderer, played.append)
    fired = []
    proc.on_gesture = fired.append

    assert proc.fire("ok", (100.0, 100.0))
    assert fired == ["ok"] and played and played[0].name.endswith(".wav")
    assert proc.engine.active

    frame, mask = camera_frame
    out = proc.process(frame, mask, Analysis(seq=1), 1 / 30, 1.0)
    assert out.shape == (renderer.height, renderer.width, 3)


@pytest.mark.gl
def test_work_profile_ignores_gestures(packs, renderer):
    settings = config.Settings(active_profile="work")
    proc = FrameProcessor(settings, packs, renderer, lambda _p: None)
    assert not proc.fire("thumbs_up")
    assert not proc.sound("sounds.ding")


@pytest.mark.gl
def test_freeze_frame_holds_the_image(packs, renderer, camera_frame):
    proc = FrameProcessor(config.Settings(), packs, renderer)
    frame, mask = camera_frame
    proc.engine.trigger("fun.edit")
    proc.process(frame, mask, Analysis(), 1 / 30, 0.0)
    proc.process(255 - frame, mask, Analysis(), 1 / 30, 0.03)
    assert proc._frozen is not None and np.array_equal(proc._frozen[0], frame)
    proc.engine.clear()
    proc.process(255 - frame, mask, Analysis(), 1 / 30, 0.06)
    assert proc._frozen is None


def test_hand_gesture_reaches_trigger(packs, monkeypatch):
    """Hold 👌 for enough analysed frames and the binding fires once."""
    from gesturecam.vision import gestures

    proc = FrameProcessor.__new__(FrameProcessor)  # no GL needed for this path
    proc.settings = config.Settings()
    proc.packs = packs
    proc.classifier = gestures.GestureClassifier()
    proc.trigger = gestures.GestureTrigger(hold_frames=3)
    proc._last_analysis = -1
    proc.engine = type("E", (), {"face": None})()
    proc.framer = type("F", (), {"to_output": staticmethod(lambda u, v, w, h: (u * w, v * h))})()
    proc.renderer = type("R", (), {"width": 1280, "height": 720})()
    fired = []
    proc.fire = lambda g, where=None: fired.append(g) or True
    monkeypatch.setattr(gestures, "classify", lambda hands, score=0.55, face=None: ("ok", (0.5, 0.5)))
    hand = Hand(np.zeros((21, 2), np.float32), "None", 0.9)
    for i in range(6):
        proc._consume(Analysis(seq=i + 1, hands=[hand]), i / 30)
    assert fired == ["ok"]


@pytest.mark.gl
def test_pipeline_threads_end_to_end(packs, tmp_path, monkeypatch, renderer):
    """Camera → analysis thread → render thread → frames out, with the camera and ML models stubbed."""
    import time

    from gesturecam.pipeline import Pipeline
    from gesturecam.vision import camera, detectors

    class FakeCamera:
        def __init__(self, source, width, height, fps):
            self.source, self.size, self.format, self.error = source, (1280, 720), "FAKE", None
            self.alive, self._seq, self.measured_fps = True, 0, 60.0

        def next(self, after, timeout=1.0):
            time.sleep(1 / 60)
            self._seq += 1
            image = np.full((720, 1280, 3), (self._seq % 255, 120, 200), np.uint8)
            return camera.Frame(image, self._seq, time.monotonic())

        def close(self):
            self.alive = False

    class Stub:
        def __init__(self, *_a, **_k):
            pass

        def detect(self, *_a):
            return []

        def find(self, *_a):
            return (0.4, 0.3, 0.2, 0.3), ((0.45, 0.4), (0.55, 0.4))

        def segment(self, rgb, _t):
            return np.ones(rgb.shape[:2], np.float32)

        def close(self):
            pass

    monkeypatch.setattr(camera, "Camera", FakeCamera)
    for name in ("HandTracker", "FaceFinder", "PersonSegmenter"):
        monkeypatch.setattr(detectors, name, Stub)

    settings = config.Settings(output_size=(640, 360), virtual_camera=False, quality="low")
    settings.profiles["friends"].center_stage = True
    pipeline = Pipeline(settings, packs, tmp_path)
    frames = []
    pipeline.on_frame = lambda f: frames.append(f.shape)
    pipeline.start()
    pipeline.trigger("core.hearts")
    deadline = time.monotonic() + 10
    while len(frames) < 20 and time.monotonic() < deadline and pipeline.running:
        time.sleep(0.05)
    pipeline.stop()
    assert pipeline.error is None, pipeline.error
    assert len(frames) >= 20 and frames[0] == (360, 640, 3)
    assert pipeline.stats.camera.startswith("0 1280x720")


def test_auto_brightness_lifts_dark_frames_only():
    from gesturecam.pipeline import AutoBrightness

    dark, bright = np.full((720, 1280, 3), 25, np.uint8), np.full((720, 1280, 3), 170, np.uint8)
    a = AutoBrightness()
    for _ in range(120):
        g = a.update(dark, 1 / 30)
    assert 1.5 < g <= AutoBrightness.MAX_GAMMA
    assert (25 / 255) ** (1 / g) > 0.25  # visibly brighter
    for _ in range(120):
        g = a.update(bright, 1 / 30)
    assert g == pytest.approx(1.0, abs=0.02)


@pytest.mark.gl
def test_virtual_camera_is_retried_until_it_appears(packs, tmp_path, monkeypatch, renderer):
    import time

    from gesturecam.output import virtual_camera
    from gesturecam.pipeline import Pipeline
    from gesturecam.vision import camera, detectors

    class FakeCamera:
        def __init__(self, source, width, height, fps):
            self.source, self.size, self.format, self.error = source, (640, 360), "FAKE", None
            self.alive, self._seq, self.measured_fps = True, 0, 30.0

        def next(self, after, timeout=1.0):
            time.sleep(1 / 60)
            self._seq += 1
            return camera.Frame(np.zeros((360, 640, 3), np.uint8), self._seq, time.monotonic())

        def close(self):
            self.alive = False

    class Stub:
        def __init__(self, *_a, **_k):
            pass

        def detect(self, *_a):
            return []

        def find(self, *_a):
            return None

        def segment(self, rgb, _t):
            return np.ones(rgb.shape[:2], np.float32)

        def close(self):
            pass

    attempts = []

    class FlakyVirtualCamera:
        def __init__(self, *_a):
            attempts.append(time.monotonic())
            if len(attempts) == 1:
                raise RuntimeError("v4l2loopback is not loaded")
            self.device = "/dev/video42"
            self.frames = 0

        def send(self, _frame):
            self.frames += 1

        def close(self):
            pass

    monkeypatch.setattr(camera, "Camera", FakeCamera)
    monkeypatch.setattr(virtual_camera, "VirtualCamera", FlakyVirtualCamera)
    for name in ("HandTracker", "FaceFinder", "PersonSegmenter"):
        monkeypatch.setattr(detectors, name, Stub)
    monkeypatch.setattr(time, "monotonic", lambda real=time.monotonic: real() + 3.5 * (len(attempts) >= 1))

    settings = config.Settings(output_size=(640, 360), quality="low")
    pipeline = Pipeline(settings, packs, tmp_path)
    pipeline.start()
    deadline = time.perf_counter() + 5
    while len(attempts) < 2 and time.perf_counter() < deadline:
        time.sleep(0.05)
    time.sleep(0.1)
    pipeline.stop()
    assert len(attempts) == 2
    assert pipeline.stats.virtual_camera == "/dev/video42" and pipeline.error is None
