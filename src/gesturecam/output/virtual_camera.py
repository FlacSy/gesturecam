"""Virtual camera output: v4l2loopback on Linux, OBS Virtual Camera (or Unity Capture) on Windows."""

from __future__ import annotations

import logging
import os
import sys

import numpy as np

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform.startswith("win")
LINUX_LABEL = "GestureCam"


def find_loopback_device() -> str | None:
    """The v4l2loopback device labelled "GestureCam" (see packaging/linux/gesturecam-v4l2loopback.conf)."""
    base = "/sys/class/video4linux"
    if not os.path.isdir(base):
        return None
    for dev in sorted(os.listdir(base)):
        try:
            with open(os.path.join(base, dev, "name")) as f:
                # quotes survive in the name when several labels are passed as card_label="A","B"
                if f.read().strip().strip("'\"") == LINUX_LABEL:
                    return f"/dev/{dev}"
        except OSError:
            continue
    return None


def setup_hint() -> str:
    if IS_WINDOWS:
        return (
            "Install OBS Studio (obsproject.com) and press “Start Virtual Camera” in it once, so Windows "
            "registers the “OBS Virtual Camera” device. OBS does not need to stay open."
        )
    return (
        "The v4l2loopback kernel module is not loaded. Run: "
        "sudo modprobe v4l2loopback video_nr=42 card_label=GestureCam exclusive_caps=1"
    )


class VirtualCamera:
    def __init__(self, width: int, height: int, fps: int) -> None:
        import pyvirtualcam

        if IS_WINDOWS:
            self.cam = pyvirtualcam.Camera(width, height, fps, fmt=pyvirtualcam.PixelFormat.BGR)
        else:
            device = find_loopback_device()
            if device is None:
                raise RuntimeError(setup_hint())
            self.cam = pyvirtualcam.Camera(
                width, height, fps, fmt=pyvirtualcam.PixelFormat.BGR, device=device, backend="v4l2loopback"
            )
        self.device: str = self.cam.device
        log.info("virtual camera on %s", self.device)

    def send(self, frame: np.ndarray) -> None:
        self.cam.send(frame)

    def close(self) -> None:
        self.cam.close()
