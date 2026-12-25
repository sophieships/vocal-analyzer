"""Rooms and microphones a take is replayed through."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from scipy.fft import irfft, next_fast_len, rfft
from scipy.signal import butter, fftconvolve, resample_poly, sosfilt

from benchmarks.live_pitch_rooms.voices import CLIPS, RATE, read_clip

Noise = Callable[[int, np.random.Generator, str], np.ndarray]


def _shaped(n: int, rng: np.random.Generator, slope: float, low_hz: float) -> np.ndarray:
    """Noise whose power falls ``slope`` dB per octave above ``low_hz``."""
    size = next_fast_len(n, real=True)
    spectrum = rfft(rng.normal(0, 1, size))
    f = np.maximum(np.arange(len(spectrum)) * RATE / size, low_hz)
    return irfft(spectrum * (f / low_hz) ** (-slope / 6.02), size)[:n]


def _unit(x: np.ndarray) -> np.ndarray:
    return x / np.sqrt(np.mean(x**2))


def room_tone(n: int, rng: np.random.Generator, half: str) -> np.ndarray:
    return _unit(_shaped(n, rng, 3, 50))


def fan(n: int, rng: np.random.Generator, half: str) -> np.ndarray:
    """Broad low noise with the blades' tone and two of its harmonics."""
    t = np.arange(n) / RATE
    blade = rng.uniform(85, 160)
    tone = sum(
        a * np.sin(2 * np.pi * k * blade * t + rng.uniform(0, 6))
        for k, a in ((1, 1), (2, 0.5), (3, 0.3))
    )
    return _unit(_unit(_shaped(n, rng, 5, 80)) + 0.5 * _unit(tone))


def mains_hum(n: int, rng: np.random.Generator, half: str) -> np.ndarray:
    """An ungrounded cable: a steady 50 Hz tone with odd harmonics."""
    t = np.arange(n) / RATE
    return _unit(sum(np.sin(2 * np.pi * 50 * k * t + k) / k for k in (1, 3, 5, 7)))


def rumble(n: int, rng: np.random.Generator, half: str) -> np.ndarray:
    """Air conditioning or a desk: nearly all the power is below 60 Hz."""
    return _unit(sosfilt(butter(2, 45, fs=RATE, output="sos"), _shaped(n, rng, 6, 15)))


def traffic(n: int, rng: np.random.Generator, half: str) -> np.ndarray:
    """Low noise that swells as cars pass, with an engine note below the voice."""
    t = np.arange(n) / RATE
    swell = 0.3 + np.sin(2 * np.pi * t / rng.uniform(3, 6) + rng.uniform(0, 6)) ** 2
    engine = np.cumsum(rng.uniform(35, 60) * (1 + 0.1 * np.sin(2 * np.pi * t / 4))) / RATE
    hum = sum(np.sin(2 * np.pi * k * engine) / k for k in range(1, 6))
    return _unit(swell * (_unit(_shaped(n, rng, 6, 40)) + 0.4 * _unit(hum)))


def music(n: int, rng: np.random.Generator, half: str) -> np.ndarray:
    """Three-note chords and a drum, changing every half second."""
    out = np.zeros(n)
    step = RATE // 2
    for start in range(0, n, step):
        m = min(step, n - start)
        t = np.arange(m) / RATE
        root = 110 * 2 ** (rng.integers(0, 24) / 12)
        for ratio in (1, 1.26, 1.5):
            for k in range(1, 6):
                out[start : start + m] += (
                    np.sin(2 * np.pi * k * root * ratio * t) / k * np.exp(-2 * t)
                )
        out[start : start + m] += 2 * rng.normal(0, 1, m) * np.exp(-40 * t)
    return _unit(out)


def talker(n: int, rng: np.random.Generator, half: str) -> np.ndarray:
    """Someone else speaking: a public clip from the same half, from a random point."""
    x = np.concatenate([read_clip(path) for path in CLIPS[half]])
    return _unit(np.take(x, np.arange(n) + rng.integers(len(x)), mode="wrap"))


def _echo(x: np.ndarray, rng: np.random.Generator, rt60: float, wet_db: float) -> np.ndarray:
    n = int(rt60 * RATE)
    tail = rng.normal(0, 1, n) * 10 ** (-3 * np.arange(n) / n)
    tail[: int(0.004 * RATE)] = 0
    tail *= 10 ** (wet_db / 20) / np.sqrt(np.sum(tail**2))
    return x + fftconvolve(x, tail)[: len(x)]


def _phone_gain(x: np.ndarray) -> np.ndarray:
    """A phone's automatic gain: quick to turn down, slow to turn up, 30 dB at most."""
    hop = RATE // 100
    gain, gains = 1.0, []
    for start in range(0, len(x), hop):
        level = np.sqrt(np.mean(x[start : start + hop] ** 2)) + 1e-9
        want = min(0.1 / level, 31.6)
        gain += (want - gain) * (0.5 if want < gain else 0.03)
        gains.append(gain)
    at = np.arange(len(x)) / hop
    return np.clip(x * np.interp(at, np.arange(len(gains)) + 0.5, gains), -1, 1)


def _bluetooth(x: np.ndarray) -> np.ndarray:
    """A headset's narrow band: 300-3400 Hz at 8 kHz in 8-bit mu-law."""
    y = sosfilt(butter(4, (300, 3400), "bandpass", fs=RATE, output="sos"), x)
    y = np.clip(resample_poly(y, 1, 6), -1, 1)
    code = np.round(127 * np.sign(y) * np.log1p(255 * abs(y)) / np.log(256)) / 127
    y = np.sign(code) * (np.exp(abs(code) * np.log(256)) - 1) / 255
    return resample_poly(y, 6, 1)[: len(x)]


@dataclass(frozen=True)
class Room:
    """What happens to a take before the app hears it. Levels are RMS over the voice."""

    noise: Noise = room_tone
    snr_db: float = 50
    level_dbfs: float = -26
    rt60: float = 0
    wet_db: float = 0
    phone_gain: bool = False
    bluetooth: bool = False
    skip_lead: bool = False  # the learner is already speaking when the take starts
    offset: float = 0  # a sound card that adds a constant to every sample

    def apply(self, voice: np.ndarray, rng: np.random.Generator, half: str) -> np.ndarray:
        """``voice`` has 0.1 RMS while voiced. Return float32 microphone samples."""
        x = _echo(voice, rng, self.rt60, self.wet_db) if self.rt60 else voice
        x = x + 0.1 * 10 ** (-self.snr_db / 20) * self.noise(len(x), rng, half)
        x = x * 10 ** ((self.level_dbfs + 20) / 20)
        x = _phone_gain(x) if self.phone_gain else x
        x = _bluetooth(x) if self.bluetooth else x
        return np.clip(x + self.offset, -1, 1).astype(np.float32)


ROOMS: dict[str, Room] = {
    "quiet room": Room(),
    "quiet room, soft voice (-40 dBFS)": Room(level_dbfs=-40),
    "quiet room, very soft voice (-46 dBFS)": Room(level_dbfs=-46),
    "quiet room, speaking at the start": Room(skip_lead=True),
    "speaking at the start, soft voice (-40 dBFS)": Room(level_dbfs=-40, skip_lead=True),
    **{f"fan, {s} dB": Room(fan, s) for s in (20, 10, 5)},
    "fan, 20 dB, soft voice (-40 dBFS)": Room(fan, 20, -40),
    **{f"low rumble, {s} dB": Room(rumble, s) for s in (10, 0, -5)},
    "low rumble, 0 dB, soft voice (-40 dBFS)": Room(rumble, 0, -40),
    "mains hum, 15 dB, soft voice (-40 dBFS)": Room(mains_hum, 15, -40),
    "constant offset of 1%, soft voice (-40 dBFS)": Room(level_dbfs=-40, offset=0.01),
    **{f"traffic, {s} dB": Room(traffic, s) for s in (20, 10, 5)},
    **{f"music, {s} dB": Room(music, s) for s in (20, 10)},
    **{f"second talker, {s} dB": Room(talker, s) for s in (20, 10)},
    "echo, small room": Room(rt60=0.4, wet_db=-6),
    "echo, tiled room": Room(rt60=0.9, wet_db=0),
    "phone gain control": Room(room_tone, 35, -36, phone_gain=True),
    "phone gain control and fan, 20 dB": Room(fan, 20, -36, phone_gain=True),
    "Bluetooth narrow band": Room(bluetooth=True),
    "Bluetooth narrow band and fan, 20 dB": Room(fan, 20, bluetooth=True),
}
