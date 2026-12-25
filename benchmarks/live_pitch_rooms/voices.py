"""Takes with a known pitch: synthetic voices, and public clips where two methods agree.

A synthetic take is quiet, then phrases separated by pauses. Every sample's pitch and
envelope are chosen before any sound is made, so no pitch tracker supplies the answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import lfilter, resample_poly

RATE = 48_000
GRID_S = 0.010
LOWEST_HZ, HIGHEST_HZ = 70.0, 600.0
KINDS = ("steady", "glide", "vibrato", "creak", "breathy", "soft", "words")
TAKES_PER_KIND = 6
# A frame counts as voice from 20 dB below the phrase's level; between that and
# complete silence there is no agreed answer, so those frames are not scored.
VOICED_ENVELOPE = 0.1
REPO = Path(__file__).resolve().parents[2]
# One clip tunes, the others are only for the final check.
CLIPS = {
    "tune": ("web/app/sample/sample.wav",),
    "check": ("spikes/fixtures/cmu-slt-a0001.wav", "web/browser-speech/fixtures/jfk.wav"),
}
# F1-F4 in Hz for /a i u e o/, scaled per voice.
_VOWELS = (
    (730, 1090, 2440, 3400),
    (270, 2290, 3010, 3700),
    (300, 870, 2240, 3300),
    (530, 1840, 2480, 3500),
    (570, 840, 2410, 3300),
)


@dataclass(frozen=True)
class Take:
    """Sound at 0.1 RMS over its voiced part, with its answer every ``GRID_S`` seconds."""

    name: str
    kind: str
    audio: np.ndarray
    truth_hz: np.ndarray  # NaN where the voice is absent or has no agreed pitch
    absent: np.ndarray  # True where nobody is speaking
    phrases: tuple[tuple[float, float], ...]  # start and end of each voiced stretch, seconds


def _formants(x: np.ndarray, scale: float, vowel: tuple[int, ...]) -> np.ndarray:
    for centre, width in zip(vowel, (80, 100, 140, 200), strict=True):
        r = np.exp(-np.pi * width / RATE)
        c = 2 * r * np.cos(2 * np.pi * centre * scale / RATE)
        x = lfilter([1 - c + r * r], [1, -c, r * r], x)
    return x


def _phrase(kind: str, hz: float, rng: np.random.Generator) -> tuple[np.ndarray, ...]:
    """One phrase's sound, pitch and envelope."""
    seconds = rng.uniform(0.12, 0.25) if kind == "words" else rng.uniform(0.9, 1.4)
    n = int(seconds * RATE)
    t = np.arange(n) / RATE
    contour = np.full(n, hz)
    if kind == "glide":
        end = np.clip(hz * 2 ** (rng.choice([-1, 1]) * rng.uniform(0.4, 0.9)), 70, 600)
        contour = hz * (end / hz) ** (t / seconds)
    elif kind == "vibrato":
        contour = hz * 2 ** (rng.uniform(0.3, 1.0) / 12 * np.sin(2 * np.pi * 5.5 * t))
    elif kind != "steady":
        contour = hz * 2 ** (rng.uniform(-2, 2) / 12 * (t / seconds - 0.5))
    # Each cycle's length wanders; a creaky voice wanders far more and alternates in level.
    cycles = np.cumsum(contour) / RATE
    index = cycles.astype(int)
    creak = kind == "creak"
    wander = rng.normal(0, 0.03 if creak else 0.004, index[-1] + 2)
    phase = np.cumsum(contour * (1 + wander[index])) / RATE
    level = 10 ** (rng.normal(0, 1.5 if creak else 0.3, index[-1] + 2) / 20)
    if creak:
        level[1::2] *= 0.8
    tilt = {"breathy": 1.9, "creak": 0.9}.get(kind, rng.uniform(1.1, 1.5))
    voice = np.zeros(n)
    for k in range(1, int(8000 / contour.max()) + 1):
        voice += k**-tilt * np.cos(2 * np.pi * k * phase)
    voice *= level[index]
    noise = np.diff(rng.normal(0, 1, n + 1))
    share = 0.35 if kind == "breathy" else 0.02
    voice += share * voice.std() / noise.std() * noise
    attack = {"soft": 0.25, "words": 0.02}.get(kind, 0.04)
    envelope = np.minimum(np.minimum(t / attack, (seconds - t) / 0.05), 1.0).clip(0)
    vowel = _VOWELS[rng.integers(len(_VOWELS))]
    scale = np.interp(np.log2(hz), np.log2([70, 600]), [0.95, 1.2]) * rng.uniform(0.95, 1.05)
    sound = _formants(voice, scale, vowel)
    return sound / np.sqrt(np.mean(sound**2)) * envelope, contour, envelope


def _synthetic(kind: str, index: int, rng: np.random.Generator) -> Take:
    lead, count = 1.0, 6 if kind == "words" else 3
    parts, pitch, envelopes = [], [], []
    for number in range(count):
        # Spread every kind evenly over the whole range on a log scale.
        spot = (index * count + number + rng.random()) / (TAKES_PER_KIND * count)
        low, high = (LOWEST_HZ, 130.0) if kind == "creak" else (LOWEST_HZ, HIGHEST_HZ)
        sound, contour, envelope = _phrase(kind, low * (high / low) ** spot, rng)
        gap = np.zeros(int((lead if number == 0 else rng.uniform(0.35, 0.7)) * RATE))
        parts += [gap, sound]
        pitch += [gap, contour]
        envelopes += [gap, envelope]
    tail = np.zeros(int(0.7 * RATE))
    audio, contour, envelope = (np.concatenate([*x, tail]) for x in (parts, pitch, envelopes))
    grid = (np.arange(int(len(audio) / RATE / GRID_S)) * GRID_S * RATE).astype(int)
    present = envelope[grid] >= VOICED_ENVELOPE
    edges = np.flatnonzero(np.diff(np.concatenate([[0], envelope >= VOICED_ENVELOPE, [0]])))
    phrases = tuple((a / RATE, b / RATE) for a, b in edges.reshape(-1, 2))
    audio = 0.1 * audio / np.sqrt(np.mean(audio[envelope >= VOICED_ENVELOPE] ** 2))
    truth = np.where(present, contour[grid], np.nan)
    return Take(f"{kind}-{index}", kind, audio, truth, envelope[grid] == 0, phrases)


@cache
def read_clip(path: str) -> np.ndarray:
    rate, raw = wavfile.read(REPO / path)
    x = raw.astype(float) / np.iinfo(raw.dtype).max
    x = x.mean(axis=1) if x.ndim == 2 else x
    divisor = np.gcd(rate, RATE)
    return resample_poly(x, RATE // divisor, rate // divisor)


def _clip(path: str) -> Take:
    """A public clip, scored only where autocorrelation and subharmonic summation agree."""
    import parselmouth

    x = read_clip(path)
    sound = parselmouth.Sound(x, RATE)
    grid = np.arange(int(len(x) / RATE / GRID_S)) * GRID_S
    ac = sound.to_pitch_ac(time_step=GRID_S, pitch_floor=50, pitch_ceiling=800)
    shs = sound.to_pitch_shs(time_step=GRID_S, minimum_pitch=50, ceiling=800)
    a, b = (np.array([p.get_value_at_time(t) for t in grid]) for p in (ac, shs))
    agree = np.abs(1200 * np.log2(a / b)) < 50
    window = np.ones(int(0.05 * RATE)) / int(0.05 * RATE)
    level = np.sqrt(np.convolve(x**2, window, "same"))[(grid * RATE).astype(int)]
    absent = np.isnan(a) & (level < 0.03 * level.max())
    lead = int(1.0 / GRID_S)
    x = np.concatenate([np.zeros(RATE), x, np.zeros(int(0.7 * RATE))])
    n = int(len(x) / RATE / GRID_S)
    truth = np.full(n, np.nan)
    truth[lead : lead + len(grid)] = np.where(agree, a, np.nan)
    silent = np.ones(n, bool)
    silent[lead : lead + len(grid)] = absent
    voiced = np.repeat(np.isfinite(truth), int(GRID_S * RATE))[: len(x)]
    x = 0.1 * x / np.sqrt(np.mean(x[: len(voiced)][voiced] ** 2))
    return Take(Path(path).stem, "clip", x, truth, silent, ())


def takes(half: str) -> list[Take]:
    """The takes of one half. The halves share no voice, phrase or recording."""
    base = {"tune": 1, "check": 2}[half]
    out = [
        _synthetic(kind, i, np.random.default_rng([base, k, i]))
        for k, kind in enumerate(KINDS)
        for i in range(TAKES_PER_KIND)
    ]
    return out + [_clip(path) for path in CLIPS[half]]
