from __future__ import annotations

import wave

import numpy as np
import pytest

from gesturecam.audio import denoise
from gesturecam.audio.backends import VirtualMic
from gesturecam.audio.engine import AudioEngine, AudioSettings
from gesturecam.audio.mixer import Mixer

SR = 48000


def sine(freq: float, seconds: float, amp: float = 0.3) -> np.ndarray:
    t = np.arange(int(SR * seconds)) / SR
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


@pytest.fixture
def tone_file(tmp_path):
    path = tmp_path / "tone.wav"
    pcm = (sine(440, 1.0) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path


def in_blocks(x: np.ndarray, fn, block: int = 480) -> np.ndarray:
    return np.concatenate([fn(x[i : i + block]) for i in range(0, len(x), block)])


needs_rnnoise = pytest.mark.skipif(not denoise.available(), reason="RNNoise not installed")


@needs_rnnoise
def test_denoiser_removes_stationary_noise_and_keeps_length():
    rng = np.random.default_rng(0)
    noise = (rng.normal(size=SR * 2) * 0.05).astype(np.float32)
    d = denoise.Denoiser(strength=1.0)
    out = in_blocks(noise, d.process, block=333)  # odd block size on purpose
    assert len(out) == len(noise)
    assert np.sqrt(np.mean(out[SR:] ** 2)) < 0.25 * np.sqrt(np.mean(noise[SR:] ** 2))


@needs_rnnoise
def test_denoiser_strength_zero_is_transparent():
    x = sine(300, 0.5)
    d = denoise.Denoiser(strength=0.0)
    out = in_blocks(x, d.process)
    assert np.allclose(out[480:], x[:-480], atol=1e-5)  # identical, delayed by one 10 ms frame


def test_mixer_outputs_are_independent(tone_file):
    m = Mixer()
    m.set_output("call", True)
    m.set_output("monitor", True)
    m.play(tone_file)
    a = m.read("call", 4800)
    b = m.read("monitor", 2400)
    assert np.allclose(a[:2400], b)
    while m.playing:
        m.read("call", 4800)
        m.read("monitor", 4800)
    assert not m.playing


def test_disabled_output_does_not_keep_voices_alive(tone_file):
    m = Mixer()
    m.set_output("call", True)
    m.set_output("monitor", True)
    m.play(tone_file)
    m.set_output("monitor", False)
    for _ in range(20):
        m.read("call", 4800)
    assert not m.playing


@needs_rnnoise
def test_soundpad_is_not_touched_by_noise_suppression(tone_file):
    engine = AudioEngine(AudioSettings(monitor=False, sound_volume=1.0))
    engine._sync_outputs()
    engine.play(tone_file)
    rng = np.random.default_rng(1)
    mic = (rng.normal(size=SR) * 0.05).astype(np.float32)  # pure background noise, no voice
    out = in_blocks(mic, engine.process_call)
    tone = sine(440, 1.0)
    # what is left after removing the (clean) tone should be mostly gone noise
    residual = out[SR // 2 :] - tone[SR // 2 :]
    assert np.sqrt(np.mean(residual**2)) < 0.3 * 0.05
    assert np.corrcoef(out[SR // 2 :], tone[SR // 2 :])[0, 1] > 0.95


def test_virtual_mic_commands(monkeypatch):
    calls = []

    class Result:
        def __init__(self, out=""):
            self.stdout, self.stderr, self.returncode = out, "", 0

    def fake_run(cmd, **kw):
        calls.append(cmd[1:])
        if cmd[1] == "load-module":
            return Result(str(100 + len(calls)))
        if cmd[1:3] == ["list", "short"]:
            return Result("7\tmodule-null-sink\tsink_name=gesturecam_mic_sink\n8\tmodule-x\tother")
        if cmd[1] == "get-default-source":
            return Result("alsa_input.usb-mic")
        return Result()

    monkeypatch.setattr("subprocess.run", fake_run)
    vm = VirtualMic()
    vm.create()
    assert ["unload-module", "7"] in calls  # a stale module left by a crash is removed first
    assert any("module-remap-source" in c for c in calls)
    created = list(vm.modules)
    assert len(created) == 2
    assert vm.default_source() == "alsa_input.usb-mic"
    vm.remove()
    assert calls[-2:] == [["unload-module", created[1]], ["unload-module", created[0]]]
    assert not vm.modules


SOURCES = """Source #1
	Name: gesturecam_mic
	Description: GestureCam Mic
Source #2
	Name: alsa_output.pci.analog-stereo.monitor
	Description: Monitor of Speakers
Source #3
	Name: alsa_input.usb-webcam
	Description: Webcam Analog Stereo
"""


def test_default_source_never_records_ourselves(monkeypatch):
    """PipeWire may make the new virtual mic the default; recording from it would drop the voice."""

    class Result:
        def __init__(self, out=""):
            self.stdout, self.stderr, self.returncode = out, "", 0

    def fake_run(cmd, **kw):
        if cmd[1] == "get-default-source":
            return Result("gesturecam_mic")
        if cmd[1:] == ["list", "sources"]:
            return Result(SOURCES)
        return Result()

    monkeypatch.setattr("subprocess.run", fake_run)
    monkeypatch.setattr("gesturecam.audio.backends.PulseBackend.available", staticmethod(lambda: True))
    from gesturecam.audio.backends import list_inputs

    assert list_inputs() == [("alsa_input.usb-webcam", "Webcam Analog Stereo")]
    assert VirtualMic().default_source() == "alsa_input.usb-webcam"
