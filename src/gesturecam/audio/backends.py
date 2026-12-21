"""Audio I/O backends.

* :class:`PulseBackend` (Linux, PipeWire or PulseAudio): creates a null sink plus a remapped source named
  "GestureCam Mic"; we write the processed microphone into the sink, apps record from the source.
* :class:`PortAudioBackend` (Windows; Linux fallback): a duplex stream from the microphone into a virtual
  cable (VB-Audio "CABLE Input"), apps record from "CABLE Output".
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import threading
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from .engine import AudioEngine

log = logging.getLogger(__name__)
SAMPLE_RATE = 48000
BLOCK = 480
BYTES = BLOCK * 4  # float32 mono

SINK = "gesturecam_mic_sink"
SOURCE = "gesturecam_mic"
CABLE_NAMES = ("CABLE Input", "VoiceMeeter Input", "VoiceMeeter VAIO")


# ============================================================================ Linux


class VirtualMic:
    """Null sink + remap source via ``pactl``; works with pipewire-pulse and PulseAudio."""

    def __init__(self) -> None:
        self.modules: list[str] = []

    @staticmethod
    def _pactl(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=5)

    def cleanup_stale(self) -> None:
        """Unload modules left behind by a previous run that crashed."""
        out = self._pactl("list", "short", "modules").stdout
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) >= 3 and "gesturecam_" in parts[2]:
                self._pactl("unload-module", parts[0])

    def _load(self, *args: str) -> None:
        r = self._pactl("load-module", *args)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or "pactl load-module failed")
        self.modules.append(r.stdout.strip())

    def create(self) -> None:
        self.cleanup_stale()
        self._load(
            "module-null-sink",
            f"sink_name={SINK}",
            "sink_properties=device.description=GestureCam-Mic-Output",
            "channels=1",
            f"rate={SAMPLE_RATE}",
        )
        self._load(
            "module-remap-source",
            f"master={SINK}.monitor",
            f"source_name={SOURCE}",
            'source_properties=device.description="GestureCam Mic"',
            "channels=1",
        )

    def default_source(self) -> str | None:
        """The real default microphone. When the default is our own virtual mic (PipeWire often switches to a
        newly created source) or a monitor, the first hardware microphone is used instead: recording from
        ourselves would leave only the soundpad in the call."""
        name = self._pactl("get-default-source").stdout.strip()
        if name and "gesturecam" not in name and not name.endswith(".monitor"):
            return name
        inputs = list_inputs()
        return inputs[0][0] if inputs else None

    def remove(self) -> None:
        for module in reversed(self.modules):
            self._pactl("unload-module", module)
        self.modules.clear()


class PulseBackend:
    name = "PipeWire"

    def __init__(self) -> None:
        self.mic = VirtualMic()
        self.source: str | None = None
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()
        self._engine: AudioEngine | None = None

    @staticmethod
    def available() -> bool:
        if not sys.platform.startswith("linux") or shutil.which("pactl") is None:
            return False
        try:
            import pasimple  # noqa: F401
        except ImportError:
            return False
        return True

    def start(self, engine: AudioEngine) -> None:
        self._engine = engine
        self._stop.clear()
        s = engine.settings
        if s.to_call:
            # pick the microphone before creating the virtual one, which may become the default
            available = {name for name, _ in list_inputs()}
            source = s.mic_device if s.mic_device in available else self.mic.default_source()
            if s.mic_device and s.mic_device not in available:
                log.warning("microphone %s is not connected, using %s", s.mic_device, source)
            if source is None:
                raise RuntimeError("no microphone found")
            self.source = source
            self.mic.create()
            log.info("recording from %s", source)
            self._spawn(self._call_loop, source)
        if s.monitor:
            self._spawn(self._monitor_loop)

    def _spawn(self, target, *args) -> None:
        t = threading.Thread(target=target, args=args, daemon=True, name=target.__name__)
        t.start()
        self._threads.append(t)

    def _call_loop(self, source: str) -> None:
        import pasimple

        assert self._engine is not None
        rec = pasimple.PaSimple(
            pasimple.PA_STREAM_RECORD,
            pasimple.PA_SAMPLE_FLOAT32LE,
            1,
            SAMPLE_RATE,
            "GestureCam",
            "microphone",
            device_name=source,
            fragsize=BYTES,
        )
        out = pasimple.PaSimple(
            pasimple.PA_STREAM_PLAYBACK,
            pasimple.PA_SAMPLE_FLOAT32LE,
            1,
            SAMPLE_RATE,
            "GestureCam",
            "virtual microphone",
            device_name=SINK,
            tlength=BYTES * 4,
            prebuf=BYTES,
            minreq=BYTES,
        )
        try:
            while not self._stop.is_set():
                mic = np.frombuffer(rec.read(BYTES), np.float32)
                out.write(self._engine.process_call(mic).astype(np.float32).tobytes())
        except Exception:
            log.exception("microphone loop stopped")
        finally:
            rec.close()
            out.close()

    def _monitor_loop(self) -> None:
        import pasimple

        assert self._engine is not None
        out = pasimple.PaSimple(
            pasimple.PA_STREAM_PLAYBACK,
            pasimple.PA_SAMPLE_FLOAT32LE,
            1,
            SAMPLE_RATE,
            "GestureCam",
            "soundpad",
            tlength=BYTES * 4,
            prebuf=BYTES,
            minreq=BYTES,
        )
        try:
            while not self._stop.is_set():  # write() blocks, so the server paces this loop
                out.write(self._engine.process_monitor(BLOCK).tobytes())
        except Exception:
            log.exception("monitor loop stopped")
        finally:
            out.close()

    def stop(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=1.0)
        self._threads.clear()
        self.mic.remove()

    def status(self) -> str:
        if not self.mic.modules:
            return "monitor only"
        names = dict(list_inputs())
        return f"{names.get(self.source or '', self.source)} → GestureCam Mic"


# ============================================================================ Windows / fallback


class PortAudioBackend:
    name = "PortAudio"

    def __init__(self) -> None:
        self._streams: list = []
        self.cable: int | None = None
        self.note = ""

    @staticmethod
    def available() -> bool:
        try:
            import sounddevice  # noqa: F401
        except (ImportError, OSError):
            return False
        return True

    @staticmethod
    def find_cable() -> int | None:
        import sounddevice as sd

        for i, d in enumerate(sd.query_devices()):
            if d["max_output_channels"] >= 1 and any(n.lower() in d["name"].lower() for n in CABLE_NAMES):
                return i
        return None

    def start(self, engine: AudioEngine) -> None:
        import sounddevice as sd

        s = engine.settings
        self.note = ""
        if s.to_call:
            self.cable = self.find_cable()
            if self.cable is None:
                self.note = "VB-Cable not found"
            else:

                def call(indata, outdata, frames, time, status) -> None:
                    outdata[:] = engine.process_call(indata[:, 0])[:, None]

                mic = s.mic_device if s.mic_device is not None else sd.default.device[0]
                self._open(
                    sd.Stream(
                        samplerate=SAMPLE_RATE,
                        blocksize=BLOCK,
                        device=(mic, self.cable),
                        channels=1,
                        dtype="float32",
                        callback=call,
                        latency="low",
                    )
                )
        if s.monitor:

            def monitor(outdata, frames, time, status) -> None:
                outdata[:] = engine.process_monitor(frames)[:, None]

            self._open(
                sd.OutputStream(
                    samplerate=SAMPLE_RATE,
                    blocksize=BLOCK,
                    channels=1,
                    dtype="float32",
                    callback=monitor,
                    latency="low",
                )
            )

    def _open(self, stream) -> None:
        stream.start()
        self._streams.append(stream)

    def stop(self) -> None:
        for s in self._streams:
            s.close()
        self._streams.clear()

    def status(self) -> str:
        if self.note:
            return self.note
        return "CABLE Output" if self.cable is not None else "monitor only"


def default_backend():
    if PulseBackend.available():
        return PulseBackend()
    if PortAudioBackend.available():
        return PortAudioBackend()
    raise RuntimeError("no audio backend (Linux: install pulseaudio-utils; Windows: sounddevice)")


def list_inputs() -> list[tuple[str, str]]:
    """Microphones as (id for AudioSettings.mic_device, human name); our own virtual devices are left out."""
    if PulseBackend.available():
        out = VirtualMic._pactl("list", "sources").stdout
        result, name = [], None
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("Name:"):
                name = line.split(":", 1)[1].strip()
            elif line.startswith("Description:") and name:
                description = line.split(":", 1)[1].strip()
                if not name.endswith(".monitor") and "gesturecam" not in name:
                    result.append((name, description))
                name = None
        return result
    if PortAudioBackend.available():
        import sounddevice as sd

        return [
            (d["name"], d["name"])
            for d in sd.query_devices()
            if d["max_input_channels"] > 0 and not any(n.lower() in d["name"].lower() for n in CABLE_NAMES)
        ]
    return []
