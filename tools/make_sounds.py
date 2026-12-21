#!/usr/bin/env python3
"""Synthesises the bundled soundpad sounds (original, royalty-free) into packs/sounds/sounds/*.wav"""

import os
import wave

import numpy as np

SR = 48000
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "packs", "sounds", "sounds")
rng = np.random.default_rng(7)


def t_(dur):
    return np.arange(int(dur * SR)) / SR


def env(t, a=0.003, d=0.3):
    return np.minimum(t / a, 1.0) * np.exp(-t / d)


def lp(x, k):  # one-pole low-pass, k in (0,1]
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc += k * (v - acc)
        y[i] = acc
    return y


def bp_noise(n, lo, hi):
    spec = np.fft.rfft(rng.normal(size=n))
    f = np.fft.rfftfreq(n, 1 / SR)
    spec[(f < lo) | (f > hi)] = 0
    x = np.fft.irfft(spec, n)
    return x / (np.abs(x).max() + 1e-9)


def kick808(dur=0.9, f0=150, f1=42, decay=0.45, drive=1.6):
    t = t_(dur)
    f = f1 + (f0 - f1) * np.exp(-t * 28)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) * env(t, 0.002, decay)
    x += 0.5 * np.exp(-t * 300) * rng.normal(size=len(t)) * 0.3  # click
    return np.tanh(x * drive) / np.tanh(drive)


def bass808(note_hz, dur, glide_from=None, decay=0.9):
    t = t_(dur)
    f = np.full_like(t, note_hz)
    if glide_from:
        f = note_hz + (glide_from - note_hz) * np.exp(-t * 18)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) + 0.25 * np.sin(2 * ph)
    x *= np.minimum(t / 0.004, 1) * np.exp(-t / decay)
    return np.tanh(x * 2.2) * 0.8


def cowbell(dur=0.35, f=(540, 800)):
    t = t_(dur)
    x = sum(np.sign(np.sin(2 * np.pi * fr * t)) for fr in f) * 0.5
    x = x - lp(x, 0.08)  # high-pass-ish
    return x * env(t, 0.001, 0.09) * 0.55


def hat(dur=0.06):
    t = t_(dur)
    return bp_noise(len(t), 7000, 16000) * env(t, 0.0005, 0.018) * 0.35


def clap(dur=0.25):
    t = t_(dur)
    n = bp_noise(len(t), 900, 5000)
    e = np.zeros_like(t)
    for off in (0, 0.011, 0.023):
        e += np.where(t >= off, np.exp(-(t - off) / 0.012), 0)
    e += np.where(t > 0.03, np.exp(-(t - 0.03) / 0.09), 0) * 0.7
    return n * e * 0.45


def place(buf, x, at, gain=1.0):
    i = int(at * SR)
    j = min(len(buf), i + len(x))
    if i < len(buf):
        buf[i:j] += x[: j - i] * gain


def write(name, x):
    os.makedirs(OUT, exist_ok=True)
    x = x / (np.abs(x).max() + 1e-9) * 0.89
    fade = int(0.01 * SR)
    x[-fade:] *= np.linspace(1, 0, fade)
    pcm = (x * 32767).astype(np.int16)
    with wave.open(os.path.join(OUT, name), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print("wrote", name, f"{len(x) / SR:.2f}s")


def boom():
    x = kick808(1.6, 180, 38, 0.7, 2.4)
    t = t_(1.6)
    x += 0.35 * np.sin(2 * np.pi * 55 * t) * env(t, 0.01, 0.6)
    rev = np.convolve(
        x, np.exp(-np.arange(int(0.25 * SR)) / (0.06 * SR)) * rng.normal(size=int(0.25 * SR)) * 0.02
    )[: len(x)]
    return x + rev


def whoosh():
    d = 0.9
    t = t_(d)
    rng.normal(size=len(t))
    out = np.zeros_like(t)
    # sweeping band via a few overlapping band-passed slices
    for k in range(12):
        c = k / 11
        lo, hi = 300 + 3500 * c, 900 + 6000 * c
        seg = bp_noise(len(t), lo, hi)
        w = np.exp(-((t / d - c) ** 2) / 0.012)
        out += seg * w
    return out * np.sin(np.pi * t / d) ** 1.5


def ding():
    t = t_(2.2)
    parts = [(1.0, 1.0, 1.4), (2.76, 0.5, 0.8), (5.40, 0.25, 0.5), (8.93, 0.12, 0.3)]
    return sum(a * np.sin(2 * np.pi * 1318 * r * t) * env(t, 0.001, d) for r, a, d in parts)


def airhorn():
    out = np.zeros(int(2.2 * SR))
    for start, dur in ((0.0, 0.32), (0.4, 0.32), (0.8, 1.2)):
        t = t_(dur)
        vib = 1 + 0.006 * np.sin(2 * np.pi * 6 * t)
        x = sum((2 * ((f * vib * t) % 1) - 1) for f in (466.0, 470.5, 932.0 * 0.999))
        x = lp(x, 0.35)
        x *= np.minimum(t / 0.02, 1) * np.minimum((dur - t) / 0.03, 1)
        place(out, np.tanh(x * 1.5), start)
    return out


def bass_drop():
    t = t_(2.4)
    f = 30 + 600 * np.exp(-t * 3.2)
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.tanh(np.sin(ph) * 3) * np.minimum(t / 0.01, 1) * np.exp(-t / 1.4)
    place(x, kick808(1.2, 160, 40, 0.5, 2.0), 0.0, 0.8)
    return x


def thunder(dur=1.6):
    """A crack followed by a low rolling rumble."""
    t = t_(dur)
    crack = bp_noise(len(t), 1500, 9000) * env(t, 0.001, 0.05)
    rumble = lp(bp_noise(len(t), 30, 400), 0.05) * 6 * env(t, 0.04, 0.7)
    rumble *= 0.6 + 0.4 * np.sin(2 * np.pi * 3.1 * t) ** 2
    return crack * 0.8 + rumble


def old_god(dur=4.2):
    """💪 Overdriven, crushed and loud on purpose: a sub hit, a distorted minor chord, thunder cracks."""
    out = np.zeros(int(dur * SR))
    t = t_(dur)
    place(out, kick808(1.8, 200, 34, 0.9, 3.0), 0.0, 1.2)
    chord = sum(
        np.sign(np.sin(2 * np.pi * f * t)) * 0.5 + np.sin(2 * np.pi * f * 0.5 * t) for f in (55, 65.4, 82.4)
    )
    out += chord * np.minimum(t / 0.05, 1) * np.exp(-t / 2.2) * 0.35
    for at in (0.3, 1.1, 1.6, 2.4, 3.0):
        place(out, thunder(), at, rng.uniform(0.5, 0.9))
    out = np.tanh(out * 4.0)  # overdrive
    out = np.round(out * 12) / 12  # 4-bit crush
    held = np.repeat(out[::6], 6)[: len(out)]  # 8 kHz sample-rate crush
    return lp(held, 0.5)


def phonk(bars=2, bpm=130):
    """Original drift-phonk style loop: 808 + cowbell melody + hats + clap."""
    beat = 60 / bpm
    dur = bars * 4 * beat + 0.8
    buf = np.zeros(int(dur * SR))
    # cowbell melody (in 16ths), two pitches per hit like a classic phonk bell
    mel = [
        (0, (540, 800)),
        (3, (540, 800)),
        (6, (600, 880)),
        (8, (540, 800)),
        (10, (480, 720)),
        (11, (540, 800)),
        (14, (600, 880)),
    ]
    for bar in range(bars):
        b0 = bar * 4 * beat
        for step, f in mel:
            place(buf, cowbell(0.3, f), b0 + step * beat / 4, 0.9)
        for k in range(16):
            place(buf, hat(), b0 + k * beat / 4, 0.8 if k % 2 == 0 else 0.45)
        place(buf, clap(), b0 + 1 * beat, 1.0)
        place(buf, clap(), b0 + 3 * beat, 1.0)
        place(buf, kick808(0.5, 170, 50, 0.18, 2.0), b0, 1.0)
        place(buf, kick808(0.5, 170, 50, 0.18, 2.0), b0 + 2.5 * beat, 0.9)
        notes = [
            (0, 0.75 * beat * 2, 41.2, 82.4),
            (2.5, beat * 1.4, 49.0, None),
            (3.5, beat * 0.5, 55.0, 49.0),
        ]
        for at, d, hz, gl in notes:
            place(buf, bass808(hz, d + 0.2, gl, 0.6), b0 + at * beat, 1.1)
    return buf


if __name__ == "__main__":
    write("boom.wav", boom())
    write("whoosh.wav", whoosh())
    write("ding.wav", ding())
    write("airhorn.wav", airhorn())
    write("bass_drop.wav", bass_drop())
    write("edit_phonk.wav", phonk())
    write("old_god.wav", old_god())
