"""Camera capture in a background thread; always hands out the newest frame (no queue, no lag build-up)."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from dataclasses import dataclass

import cv2
import numpy as np

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform.startswith("win")
# our own virtual devices, never offer them as a source (that would loop the output back into the input)
_OWN_DEVICES = ("GestureCam", "OBS Virtual", "Unity Video Capture", "Dummy video device", "v4l2loopback")


@dataclass(frozen=True)
class CameraInfo:
    label: str
    source: str  # "/dev/video0", a DirectShow index ("0") or a URL


@dataclass(frozen=True)
class Frame:
    image: np.ndarray  # BGR
    seq: int
    timestamp: float  # time.monotonic() when captured


def list_cameras() -> list[CameraInfo]:
    if IS_WINDOWS:
        try:
            from pygrabber.dshow_graph import FilterGraph

            names = FilterGraph().get_input_devices()
        except Exception:
            names = []
        return [CameraInfo(n, str(i)) for i, n in enumerate(names) if not any(k in n for k in _OWN_DEVICES)]
    base = "/sys/class/video4linux"
    out = []
    if os.path.isdir(base):
        for dev in sorted(os.listdir(base), key=lambda d: int(d[5:]) if d[5:].isdigit() else 999):
            try:
                with open(os.path.join(base, dev, "name")) as f:
                    name = f.read().strip()
                with open(os.path.join(base, dev, "index")) as f:
                    index = f.read().strip()
            except OSError:
                continue
            if index == "0" and not any(k in name for k in _OWN_DEVICES):
                out.append(CameraInfo(name, f"/dev/{dev}"))
    return out


def _open(source: str, width: int, height: int, fps: int) -> cv2.VideoCapture:
    is_device = source.isdigit() or source.startswith("/dev/")
    if not is_device:
        return cv2.VideoCapture(source)  # URL (DroidCam, IP camera, RTSP) or a file
    src: int | str = int(source) if source.isdigit() else source
    cap = cv2.VideoCapture(src, cv2.CAP_DSHOW if IS_WINDOWS else cv2.CAP_V4L2)
    if IS_WINDOWS and not cap.isOpened():
        cap = cv2.VideoCapture(src, cv2.CAP_MSMF)
    # MJPG is what lets most USB webcams do 30 fps at 720p/1080p (raw YUYV is often capped at 5-10 fps)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter.fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_FPS, fps)
    # With a single V4L2 buffer the driver cannot fill the next frame while we dequeue one, which halves the
    # frame rate. The capture thread drains frames as they come, so a few buffers add no latency.
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 4)
    return cap


class Camera:
    def __init__(self, source: str, width: int = 1920, height: int = 1080, fps: int = 30) -> None:
        self.source = source
        self.cap = _open(source, width, height, fps)
        if not self.cap.isOpened():
            raise RuntimeError(f"cannot open camera {source!r}")
        self.size = (
            int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        )
        fourcc = int(self.cap.get(cv2.CAP_PROP_FOURCC))
        self.format = "".join(chr((fourcc >> 8 * i) & 0xFF) for i in range(4)).strip("\x00") or "?"
        self.measured_fps = 0.0
        self.error: str | None = None
        self._frame: Frame | None = None
        self._cond = threading.Condition()
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="camera", daemon=True)
        self._thread.start()
        log.info("camera %s: %dx%d %s", source, *self.size, self.format)

    def _loop(self) -> None:
        seq, failures, last = 0, 0, time.monotonic()
        while self._running:
            ok, image = self.cap.read()
            now = time.monotonic()
            if not ok:
                failures += 1
                if failures > 100:
                    self.error = "the camera stopped sending frames"
                    break
                time.sleep(0.01)
                continue
            failures = 0
            seq += 1
            self.measured_fps = 0.9 * self.measured_fps + 0.1 / max(now - last, 1e-3)
            last = now
            with self._cond:
                self._frame = Frame(image, seq, now)
                self.size = (image.shape[1], image.shape[0])
                self._cond.notify_all()
        self._running = False
        with self._cond:
            self._cond.notify_all()

    def next(self, after: int, timeout: float = 1.0) -> Frame | None:
        """Newest frame with ``seq > after``; waits up to ``timeout`` seconds."""
        with self._cond:
            self._cond.wait_for(
                lambda: not self._running or (self._frame is not None and self._frame.seq > after), timeout
            )
            frame = self._frame
        return frame if frame is not None and frame.seq > after else None

    @property
    def alive(self) -> bool:
        return self._running

    def close(self) -> None:
        self._running = False
        self._thread.join(timeout=1.0)
        self.cap.release()
