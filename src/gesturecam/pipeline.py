"""Camera → analysis → effects → GPU render → virtual camera / preview.

Threads:
  * camera     — grabs frames as fast as the device sends them (vision.camera.Camera)
  * analysis   — hands, gestures and the face on a small copy of the latest frame; never blocks rendering,
                 so a slow CPU makes gestures react a little later instead of making the video stutter
  * render     — owns the GL context: segmentation (needs to match the frame), Center Stage, effects, render,
                 output. Quality steps down automatically when frames take longer than the budget.

``FrameProcessor`` is the per-frame logic without threads, so it can be tested and reused.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .config import Profile, Settings
from .effects.engine import EffectEngine
from .packs.loader import Binding, PackManager
from .render.renderer import Background, Renderer, RenderOptions
from .vision.framing import AutoFramer, FramingSettings
from .vision.gestures import GestureClassifier, GestureTrigger, Hand
from .vision.mask import MaskFilter

log = logging.getLogger(__name__)

ANALYSIS_WIDTH = 640
QUALITY_LEVELS = ("low", "medium", "high")


@dataclass
class Analysis:
    """What the analysis thread saw in one frame (coordinates normalised to the camera frame)."""

    seq: int = 0
    hands: list[Hand] = field(default_factory=list)
    face: tuple[float, float, float, float] | None = None
    eyes: tuple[tuple[float, float], tuple[float, float]] | None = None


@dataclass
class Stats:
    fps: float = 0.0
    camera_fps: float = 0.0
    render_ms: float = 0.0
    analysis_ms: float = 0.0
    quality: str = "high"
    camera: str = ""
    virtual_camera: str = ""


def small_rgb(bgr: np.ndarray, width: int = ANALYSIS_WIDTH) -> np.ndarray:
    h, w = bgr.shape[:2]
    if w > width:
        bgr = cv2.resize(bgr, (width, round(h * width / w)), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def resolve_bindings(profile: Profile, packs: PackManager) -> dict[str, Binding]:
    """A profile's own bindings, or the defaults suggested by packs when it has none yet."""
    return profile.bindings if profile.bindings is not None else packs.default_bindings()


class AutoBrightness:
    """Picks a gamma that brings the average brightness of a dark frame towards a comfortable level.

    Works on a sparse sample of pixels, so it costs a fraction of a millisecond. Bright frames get gamma 1
    (left untouched); the change is smoothed over about a second so it never pumps.
    """

    TARGET = 0.38
    MAX_GAMMA = 1.9  # stronger lifts mostly amplify sensor noise

    def __init__(self) -> None:
        self.gamma = 1.0

    def update(self, frame: np.ndarray, dt: float) -> float:
        luma = float(frame[::24, ::24, 1].mean()) / 255.0  # green ≈ luma
        if luma <= 0.002:
            wanted = self.MAX_GAMMA
        elif luma >= self.TARGET:
            wanted = 1.0
        else:  # luma ** (1 / gamma) == TARGET
            wanted = float(np.clip(np.log(luma) / np.log(self.TARGET), 1.0, self.MAX_GAMMA))
        self.gamma += (wanted - self.gamma) * min(1.0, dt * 1.5)
        return self.gamma


class AutoQuality:
    """Steps quality down quickly when frames are slow and back up slowly when there is headroom."""

    def __init__(self, fps: int, start: str = "high") -> None:
        self.budget = 1.0 / fps
        self.level = QUALITY_LEVELS.index(start)
        self._avg = 0.0
        self._since_change = 0.0

    def update(self, frame_time: float, dt: float) -> str | None:
        """Feed the GPU+CPU time of one frame; returns a new level name when it should change."""
        self._avg += (frame_time - self._avg) * min(1.0, dt * 2.0)
        self._since_change += dt
        if self._since_change < 2.0:
            return None
        if self._avg > 0.85 * self.budget and self.level > 0:
            self.level -= 1
        elif (
            self._avg < 0.35 * self.budget
            and self.level < len(QUALITY_LEVELS) - 1
            and self._since_change > 15
        ):
            self.level += 1
        else:
            return None
        self._since_change = 0.0
        return QUALITY_LEVELS[self.level]


class FrameProcessor:
    """Everything that happens to a frame after analysis. Use it from the thread that owns the GL context."""

    def __init__(
        self,
        settings: Settings,
        packs: PackManager,
        renderer: Renderer,
        play_sound: Callable[[Path], object] | None = None,
    ) -> None:
        self.settings = settings
        self.packs = packs
        self.renderer = renderer
        self.play_sound = play_sound
        w, h = renderer.width, renderer.height
        self.engine = EffectEngine(packs.effects, w, h, renderer.atlas.layer)
        self.framer = AutoFramer(16 / 9, w / h, FramingSettings(max_zoom=settings.max_zoom))
        self.mask_filter = MaskFilter()
        self.brightness = AutoBrightness()
        self.classifier = GestureClassifier()
        self.trigger = GestureTrigger(hold_frames=settings.hold_frames)
        self.on_gesture: Callable[[str], None] | None = None
        self._frozen: tuple[np.ndarray, np.ndarray | None] | None = None
        self._last_analysis = -1
        self._background_image = ""
        self.apply_profile(settings.profile)

    # ------------------------------------------------------------------------------------------ settings

    @property
    def profile(self) -> Profile:
        return self.settings.profile

    def apply_profile(self, profile: Profile) -> None:
        self.framer.settings.enabled = profile.center_stage
        if profile.background == "image" and profile.background_image != self._background_image:
            image = cv2.imread(profile.background_image) if profile.background_image else None
            if image is not None:
                self.renderer.set_background_image(image)
            self._background_image = profile.background_image
        if not profile.reactions:
            self.engine.clear()

    def bindings(self) -> dict[str, Binding]:
        return resolve_bindings(self.profile, self.packs)

    # ------------------------------------------------------------------------------------------ actions

    def fire(self, gesture: str, where: tuple[float, float] | None = None) -> bool:
        """Run what is bound to a gesture. ``where`` is in output pixels."""
        binding = self.bindings().get(gesture)
        if binding is None or binding.empty or not self.profile.reactions:
            return False
        if binding.effect:
            self.engine.trigger(binding.effect, where, binding.params)
        if binding.sound:
            self.sound(binding.sound)
        if self.on_gesture:
            self.on_gesture(gesture)
        return True

    def sound(self, sound_id: str) -> bool:
        spec = self.packs.sounds.get(sound_id)
        if spec is None or self.play_sound is None or not self.profile.sounds:
            return False
        self.play_sound(spec.path)
        return True

    # ------------------------------------------------------------------------------------------ per frame

    def _to_output(self, u: float, v: float) -> tuple[float, float]:
        return self.framer.to_output(u, v, self.renderer.width, self.renderer.height)

    def _consume(self, analysis: Analysis, now: float) -> None:
        if analysis.seq == self._last_analysis:
            return
        self._last_analysis = analysis.seq
        if analysis.eyes is not None:
            (lx, ly), (rx, ry) = analysis.eyes
            self.engine.face = (self._to_output(lx, ly), self._to_output(rx, ry))
        else:
            self.engine.face = None
        gesture, where = self.classifier(analysis.hands, now, analysis.face)
        fired = self.trigger.update(gesture, now, instant=gesture == "wave")
        if fired:
            self.fire(fired, self._to_output(*where) if where else None)

    def wants_segmentation(self) -> bool:
        return self.profile.background != "camera" or (
            self.profile.effects_behind and bool(self.engine.active)
        )

    def process(
        self, frame: np.ndarray, mask: np.ndarray | None, analysis: Analysis, dt: float, now: float
    ) -> np.ndarray:
        """``frame`` is the full-resolution camera image, ``mask`` the raw person mask (or None)."""
        self._consume(analysis, now)
        if mask is not None:
            mask = self.mask_filter(mask)
        else:
            self.mask_filter.reset()

        if self.engine.wants_freeze:
            if self._frozen is None:
                self._frozen = (frame.copy(), None if mask is None else mask.copy())
            frame, mask = self._frozen
        else:
            self._frozen = None

        h, w = frame.shape[:2]
        aspect = w / h
        if abs(aspect - self.framer.camera_aspect) > 1e-3:
            self.framer.set_aspects(aspect, self.renderer.width / self.renderer.height)
        crop = self.framer.update(analysis.face, dt)

        gamma = self.brightness.update(frame, dt) if self.settings.auto_brightness else 1.0
        background = {"camera": Background.CAMERA, "blur": Background.BLUR, "image": Background.IMAGE}
        opts = RenderOptions(
            crop=crop,
            background=background.get(self.profile.background, Background.CAMERA),
            behind=self.profile.effects_behind and mask is not None,
            bloom=self.settings.bloom,
            time=now,
            gain=self.settings.brightness,
            denoise=self.settings.video_denoise,
            gamma=gamma,
        )
        scene = self.engine.step(dt)
        return self.renderer.render(frame, mask, scene, opts)


class Pipeline:
    """Runs the camera, analysis and render threads. Thread-safe entry points: trigger/sound/fire/settings."""

    def __init__(
        self,
        settings: Settings,
        packs: PackManager,
        models_dir: Path,
        play_sound: Callable[[Path], object] | None = None,
    ) -> None:
        self.settings = settings
        self.packs = packs
        self.models_dir = models_dir
        self.play_sound = play_sound
        self.stats = Stats()
        self.error: str | None = None
        self.on_frame: Callable[[np.ndarray], None] | None = None  # called from the render thread
        self.on_gesture: Callable[[str], None] | None = None
        self._commands: list[Callable[[FrameProcessor], object]] = []
        self._lock = threading.Lock()
        self._analysis = Analysis()
        self._latest: tuple[int, np.ndarray] | None = None
        self._latest_cond = threading.Condition()
        self._running = False
        self._threads: list[threading.Thread] = []
        self._processor: FrameProcessor | None = None

    # ------------------------------------------------------------------------------------------ control

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self.error = None
        self._threads = [
            threading.Thread(target=self._render_loop, name="render", daemon=True),
            threading.Thread(target=self._analysis_loop, name="analysis", daemon=True),
        ]
        for t in self._threads:
            t.start()

    def stop(self) -> None:
        self._running = False
        with self._latest_cond:
            self._latest_cond.notify_all()
        for t in self._threads:
            t.join(timeout=3)
        self._threads = []

    @property
    def running(self) -> bool:
        return self._running

    def _post(self, command: Callable[[FrameProcessor], object]) -> None:
        with self._lock:
            self._commands.append(command)

    def trigger(self, effect_id: str, params: dict | None = None) -> None:
        self._post(lambda p: p.engine.trigger(effect_id, None, params))

    def fire(self, gesture: str) -> None:
        self._post(lambda p: p.fire(gesture))

    def sound(self, sound_id: str) -> None:
        self._post(lambda p: p.sound(sound_id))

    def clear(self) -> None:
        self._post(lambda p: p.engine.clear())

    def settings_changed(self) -> None:
        """Call after editing ``settings`` (profile switch, toggles); applied on the next frame."""
        self._post(lambda p: p.apply_profile(self.settings.profile))

    # ------------------------------------------------------------------------------------------ threads

    def _wants_face(self, proc: FrameProcessor | None) -> bool:
        profile = self.settings.profile
        # reactions need it too: 💪 is a fist next to the head
        return profile.center_stage or profile.reactions or (proc is not None and proc.engine.needs_face)

    def _wait_for_frame(self, seen: int) -> tuple[int, np.ndarray] | None:
        """The newest frame if it is newer than ``seen`` (waits up to half a second)."""

        def fresh() -> bool:
            return self._latest is not None and self._latest[0] != seen

        with self._latest_cond:
            self._latest_cond.wait_for(lambda: not self._running or fresh(), 0.5)
            return self._latest if self._running and fresh() else None

    def _analysis_loop(self) -> None:
        from .vision import detectors, models

        try:
            hands = detectors.HandTracker(models.path(self.models_dir, "gesture_recognizer.task"))
            faces = detectors.FaceFinder(models.path(self.models_dir, "face_detector.tflite"))
        except Exception as e:  # missing / broken models
            log.exception("analysis models failed to load")
            self.error = f"gesture models: {e}"
            return
        seen = 0
        try:
            while self._running:
                latest = self._wait_for_frame(seen)
                if latest is None:
                    continue
                seen, rgb = latest
                started = time.perf_counter()
                now = time.monotonic()
                result = Analysis(seq=seen)
                if self.settings.profile.reactions:
                    result.hands = hands.detect(rgb, now)
                if self._wants_face(self._processor):
                    found = faces.find(rgb, now)
                    if found is not None:
                        result.face, result.eyes = found
                self._analysis = result
                ms = (time.perf_counter() - started) * 1000
                self.stats.analysis_ms += (ms - self.stats.analysis_ms) * 0.1
        finally:
            hands.close()
            faces.close()

    def _render_loop(self) -> None:
        from .output.virtual_camera import VirtualCamera
        from .vision import controls, detectors, models
        from .vision.camera import Camera

        s = self.settings
        camera = vcam = segmenter = None
        try:
            camera = Camera(s.camera or "0", *s.capture_size, s.fps)
            controls.apply(camera.source, s.camera_controls)
            self.stats.camera = f"{camera.source} {camera.size[0]}x{camera.size[1]} {camera.format}"
            start_quality = "high" if s.quality == "auto" else s.quality
            renderer = Renderer(*s.output_size, quality=start_quality)
            proc = FrameProcessor(s, self.packs, renderer, self.play_sound)
            proc.on_gesture = self.on_gesture
            self._processor = proc
            segmenter = detectors.PersonSegmenter(models.path(self.models_dir, "selfie_segmenter.tflite"))
            vcam_retry = 0.0  # monotonic time of the next attempt to open the virtual camera

            def open_virtual_camera(now: float) -> VirtualCamera | None:
                """The device can appear later (module loaded after start), so retry every few seconds."""
                nonlocal vcam_retry
                if not s.virtual_camera or now < vcam_retry:
                    return None
                try:
                    opened = VirtualCamera(*s.output_size, s.fps)
                except Exception as e:
                    vcam_retry = now + 3.0
                    if self.error != str(e):
                        log.warning("virtual camera unavailable: %s", e)
                    self.stats.virtual_camera = ""
                    self.error = str(e)
                    return None
                self.stats.virtual_camera = opened.device
                self.error = None
                return opened

            vcam = open_virtual_camera(time.monotonic())
            auto = AutoQuality(s.fps, start_quality) if s.quality == "auto" else None
            self.stats.quality = start_quality
            seq, last = 0, time.monotonic()
            while self._running and camera.alive:
                frame = camera.next(seq)
                if frame is None:
                    continue
                seq = frame.seq
                started = time.perf_counter()
                now = time.monotonic()
                interval, last = now - last, now
                dt = min(interval, 0.1)  # effects must not jump after a stall

                rgb = small_rgb(frame.image)
                with self._latest_cond:
                    self._latest = (seq, rgb)
                    self._latest_cond.notify_all()
                with self._lock:
                    commands, self._commands = self._commands, []
                for command in commands:
                    command(proc)

                mask = segmenter.segment(rgb, now) if proc.wants_segmentation() else None
                out = proc.process(frame.image, mask, self._analysis, dt, now)
                if vcam is None:
                    vcam = open_virtual_camera(now)
                if vcam is not None:
                    vcam.send(out)
                if self.on_frame:
                    self.on_frame(out)

                spent = time.perf_counter() - started
                self.stats.render_ms += (spent * 1000 - self.stats.render_ms) * 0.1
                self.stats.fps += (1 / max(interval, 1e-3) - self.stats.fps) * 0.1
                self.stats.camera_fps = camera.measured_fps
                if auto is not None and (level := auto.update(spent, dt)):
                    log.info("quality → %s (%.1f ms per frame)", level, spent * 1000)
                    renderer.set_quality(level)
                    self.stats.quality = level
            if camera.error:
                self.error = camera.error
        except Exception as e:
            log.exception("pipeline stopped")
            self.error = str(e)
        finally:
            self._running = False
            self._processor = None
            for closable in (vcam, segmenter, camera):
                if closable is not None:
                    closable.close()
