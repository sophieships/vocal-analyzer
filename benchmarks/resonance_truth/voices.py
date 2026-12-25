"""Three independent ways to make a voice whose tract is known.

``tube`` filters a glottal source through an acoustic tube, so its resonances follow from
section lengths and areas. ``klatt`` drives a cascade of five formant filters from
published vowel tables. ``world`` takes a public recording apart into pitch, envelope and
noise, moves the envelope along the frequency axis, and puts it back together. They share
no source, no filter and no vowel targets. Only the size of a lip, larynx or tongue
movement is common: it comes from the tube model as a ratio of resonances.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import parselmouth
import parselmouth.praat
from scipy.signal import lfilter, resample  # type: ignore[import-untyped]

from benchmarks.resonance_truth.changes import (
    BASE,
    Change,
    articulated,
    dispersion_hz,
    pole_ratios,
    vowel_poles,
)
from benchmarks.tube.corpus import SENTENCES
from benchmarks.tube.shapes import SHAPES, Shape, blend
from benchmarks.tube.source import SourceSpec, render_source
from benchmarks.tube.tract import resonances, transfer_function

REPO_ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_RATE_HZ = 24_000
OVERSAMPLE = 4
FRAME_S = 0.005
VOWEL_S = 0.25
MOVE_S = 0.11
BLEND_STEPS = 6
PEAK = 0.5
SEQUENCE = SENTENCES[0] + SENTENCES[1] + SENTENCES[2]
MIX = (0.0, 0.25, 0.5)
"""How far each successive sound leans toward another vowel, so few sounds repeat exactly."""
MIX_PARTNER = 5
CONTENT = {
    "": {},
    "front": {"a": "e", "o": "schwa", "u": "i"},
    "back": {"i": "u", "e": "o", "schwa": "a"},
}
KLATT_WIDTHS = (0.8, 1.3, 1.0, 1.7)
KLATT_TILTS_DB = (4.0, 12.0, 8.0)
"""Bandwidth and source tilt vary from sound to sound, as they do in speech."""
KLATT_VOWELS = {"schwa": "uh", "i": "i", "e": "e", "a": "a", "o": "o", "u": "u"}


Sound = tuple[str, str, float]
"""A vowel, the vowel it leans toward, and how far."""


@dataclass(frozen=True)
class Voice:
    """One unchanged voice; ``length_cm`` sizes the tube and picks the Klatt vowel table."""

    name: str
    method: str
    length_cm: float
    f0_hz: float
    clip: str = ""


VOICES = (
    Voice("tube, 17.5 cm", "tube", 17.5, 110.0),
    Voice("tube, 14.5 cm", "tube", 14.5, 200.0),
    Voice("klatt, low", "klatt", 17.5, 110.0),
    Voice("klatt, high", "klatt", 14.5, 200.0),
    Voice("recording, man", "world", 17.5, 0.0, "web/browser-speech/fixtures/jfk.wav"),
    Voice("recording, woman", "world", 14.5, 0.0, "web/app/sample/sample.wav"),
)


def _timeline(change: Change) -> tuple[list[Sound], np.ndarray, float]:
    """The sounds, their pitch offsets in semitones, and seconds per sound."""
    swap = CONTENT[change.content]
    names = [swap.get(name, name) for name, _ in SEQUENCE]
    sounds = [
        (name, names[(index + MIX_PARTNER) % len(names)], MIX[index % len(MIX)])
        for index, name in enumerate(names)
    ]
    return sounds, np.array([offset for _, offset in SEQUENCE]), VOWEL_S / change.rate


def _pitch(offsets: np.ndarray, step_s: float, f0_hz: float, time_s: np.ndarray) -> np.ndarray:
    centers = (np.arange(len(offsets)) + 0.5) * step_s
    return np.asarray(f0_hz * 2.0 ** (np.interp(time_s, centers, offsets) / 12.0))


def _place(time_s: float, step_s: float, count: int) -> tuple[int, int, float]:
    """Vowel index, neighbor index and the neighbor's weight, in a few discrete steps."""
    index = min(int(time_s / step_s), count - 1)
    offset = time_s - (index + 0.5) * step_s
    neighbor = min(max(index + (1 if offset > 0 else -1), 0), count - 1)
    move_s = MOVE_S * step_s / VOWEL_S
    travel = np.clip((abs(offset) - (step_s - move_s) / 2.0) / move_s, 0.0, 0.5)
    return index, neighbor, round(travel * BLEND_STEPS) / BLEND_STEPS


def _pole_pair(center_hz: float, bandwidth_hz: float, rate: int) -> np.ndarray:
    """Second-order polynomial with roots at one frequency and bandwidth."""
    radius = math.exp(-math.pi * bandwidth_hz / rate)
    return np.array([1.0, -2.0 * radius * math.cos(2.0 * math.pi * center_hz / rate), radius**2])


def _tube(voice: Voice, change: Change) -> np.ndarray:
    sounds, offsets, step_s = _timeline(change)
    shapes = [blend(SHAPES[name], SHAPES[other], mix) for name, other, mix in sounds]
    duration_s = len(sounds) * step_s
    rate = SYNTHETIC_RATE_HZ * OVERSAMPLE
    f0_hz = change.f0_hz or voice.f0_hz
    rd, aspiration_db = {"soft": (2.2, -30.0), "pressed": (0.5, -30.0), "breathy": (1.0, -8.0)}.get(
        change.source, (1.0, -30.0)
    )
    source = render_source(
        SourceSpec(rd, 0.5, 2.0, aspiration_db, seed=7),
        lambda time_s: float(_pitch(offsets, step_s, f0_hz, np.array([time_s]))[0]),
        duration_s,
        rate,
    )
    hop = round(FRAME_S * rate)
    size = 8192
    bins = size // (2 * OVERSAMPLE) + 1
    frequencies = np.arange(bins) * rate / size
    edge = np.clip((frequencies / (SYNTHETIC_RATE_HZ / 2.0) - 0.9) / 0.1, 0.0, 1.0)
    window = np.hanning(2 * hop + 1)[:-1]
    padded = np.concatenate([np.zeros(hop), source, np.zeros(2 * hop)])
    frames = len(source) // hop + 1
    out_hop, out_size = hop // OVERSAMPLE, size // OVERSAMPLE
    output = np.zeros(frames * out_hop + out_size)
    responses: dict[tuple[Shape, Shape, float], np.ndarray] = {}
    for frame in range(frames):
        index, neighbor, weight = _place(frame * FRAME_S, step_s, len(sounds))
        key = (shapes[index], shapes[neighbor], weight)
        if key not in responses:
            tract = articulated(blend(*key), voice.length_cm, change.part).scaled(change.length)
            responses[key] = transfer_function(tract, frequencies) * (1.0 - edge)
        spectrum = np.fft.rfft(padded[frame * hop : (frame + 2) * hop] * window, size)[:bins]
        start = frame * out_hop
        output[start : start + out_size] += np.fft.irfft(spectrum * responses[key], out_size)
    return output[out_hop : out_hop + round(duration_s * SYNTHETIC_RATE_HZ)]


def _klatt_formants(voice: Voice, change: Change) -> np.ndarray:
    """F1 to F5 of every sound, in Hz."""
    import klattwerk

    sounds, _, _ = _timeline(change)
    size = "masc" if voice.length_cm > 16.0 else "fem"
    ratios = pole_ratios(change, voice.length_cm)
    upper = klattwerk.PROFILES[size].formants[3:]
    vowels = {
        name: np.array([*klattwerk.VOWELS[size][KLATT_VOWELS[name]], *upper]) * ratios[name]
        for name in SHAPES
    }
    return np.array(
        [(1.0 - mix) * vowels[name] + mix * vowels[other] for name, other, mix in sounds]
    )


def _klatt(voice: Voice, change: Change) -> np.ndarray:
    import klattwerk

    sounds, offsets, step_s = _timeline(change)
    profile = klattwerk.PROFILES["masc" if voice.length_cm > 16.0 else "fem"]
    duration_s = len(sounds) * step_s
    source = {
        "soft": {"tl": 14.0, "oq": 0.75},
        "pressed": {"tl": -4.0, "oq": 0.4},
        "breathy": {"ah": 44.0},
    }.get(change.source, {})
    tilt_db = source.pop("tl", 0.0)
    track = klattwerk.ParamTrack.steady(
        duration_s,
        **({"oq": 0.6, "ah": 0.0, "flutter": 0.1, "jitter": 0.5, "shimmer": 2.0} | source),
    )
    times = np.arange(0.0, duration_s, FRAME_S)
    pitch = _pitch(offsets, step_s, change.f0_hz or voice.f0_hz, times)
    track.set("f0", list(zip(times, pitch, strict=True)))
    targets = _klatt_formants(voice, change)
    hold = (step_s - MOVE_S * step_s / VOWEL_S) / 2.0
    centers = (np.arange(len(sounds)) + 0.5) * step_s

    def follow(values: np.ndarray) -> list[tuple[float, float]]:
        return [
            (center + side, value)
            for center, value in zip(centers, values, strict=True)
            for side in (-hold, hold)
        ]

    widths = np.resize(KLATT_WIDTHS, len(sounds))
    track.set("tl", follow(np.resize(KLATT_TILTS_DB, len(sounds)) + tilt_db))
    for column in range(targets.shape[1]):
        track.set(f"f{column + 1}", follow(targets[:, column]))
        track.set(f"b{column + 1}", follow(profile.bandwidths[column] * widths))
    samples = klattwerk.synthesize(
        track, klattwerk.SynthConfig(sample_rate=SYNTHETIC_RATE_HZ), seed=7
    )
    # Five resonators alone fall off too steeply above F5; fixed higher ones restore the level.
    spacing = profile.formants[4] / 4.5 / change.length
    for number in range(6, int(0.45 * SYNTHETIC_RATE_HZ / spacing)):
        pole = _pole_pair((number - 0.5) * spacing, 60.0 * number, SYNTHETIC_RATE_HZ)
        samples = lfilter([pole.sum()], pole, samples)
    return np.asarray(samples)


@lru_cache(maxsize=4)
def _world_parts(clip: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    import pyworld

    sound = parselmouth.Sound(str(REPO_ROOT / clip))
    rate = int(sound.sampling_frequency)
    samples = np.ascontiguousarray(sound.values[0])
    f0, times = pyworld.harvest(samples, rate, f0_floor=60.0, f0_ceil=600.0)
    envelope = pyworld.cheaptrick(samples, f0, times, rate)
    return f0, envelope, pyworld.d4c(samples, f0, times, rate), rate


def _warp(envelope: np.ndarray, voice: Voice, change: Change, rate: int) -> np.ndarray:
    """Move the envelope so that a resonance at f lands at f times its ratio."""
    ratio = np.mean(list(pole_ratios(change, voice.length_cm).values()), axis=0)
    nodes = np.mean(list(vowel_poles(voice.length_cm, "").values()), axis=0)
    bins = np.arange(envelope.shape[1]) * rate / 2.0 / (envelope.shape[1] - 1)
    known = np.concatenate([[0.0], nodes, [2.0 * rate]])
    moved = known * np.concatenate([[ratio[0]], ratio, [ratio[-1]]])
    source_bins = np.interp(bins, moved, known)
    return np.array([np.exp(np.interp(source_bins, bins, row)) for row in np.log(envelope)])


def _world(voice: Voice, change: Change) -> tuple[np.ndarray, int]:
    import pyworld

    f0, envelope, noise, rate = _world_parts(voice.clip)
    if change.content:
        half = len(f0) // 2
        part = slice(None, half) if change.content == "front" else slice(half, None)
        f0, envelope, noise = f0[part], envelope[part], noise[part]
    if change.f0_hz:
        f0 = np.where(f0 > 0, np.minimum(f0 * change.f0_hz / np.median(f0[f0 > 0]), 640.0), 0.0)
    if change.part or change.length != 1.0:
        envelope = _warp(envelope, voice, change, rate)
    if change.source in ("soft", "pressed"):
        slope_db = -3.0 if change.source == "soft" else 2.0
        bins = np.arange(envelope.shape[1]) * rate / 2.0 / (envelope.shape[1] - 1)
        octaves = np.log2(np.maximum(bins, 200.0) / 200.0)
        envelope = envelope * 10.0 ** (slope_db * octaves / 10.0)
    if change.source == "breathy":
        noise = np.minimum(noise * 10.0, 1.0)
    samples = pyworld.synthesize(
        f0.copy(order="C"), envelope.copy(order="C"), noise.copy(order="C"), rate, 5.0 / change.rate
    )
    return samples, rate


def true_formants(voice: Voice, change: Change) -> np.ndarray:
    """F1 to F4 of every sound a voice makes, from the model that made it."""
    if voice.method == "klatt":
        return _klatt_formants(voice, change)[:, :4]
    if voice.method == "world":
        nodes = np.mean(list(vowel_poles(voice.length_cm, "").values()), axis=0)
        ratio = np.mean(list(pole_ratios(change, voice.length_cm).values()), axis=0)
        return np.asarray((nodes * ratio)[None, :4])
    sounds, _, _ = _timeline(change)
    tracts = [
        articulated(blend(SHAPES[name], SHAPES[other], mix), voice.length_cm, change.part)
        for name, other, mix in sounds
    ]
    return np.array(
        [[pole.frequency_hz for pole in resonances(item, grid_step_hz=8.0)][:4] for item in tracts]
    )


def average_spacing(formants: np.ndarray) -> float:
    """Mean of each formant over its number minus one half: a uniform tube's spacing.

    Unlike the slope the app uses, it falls when every formant falls by a similar amount in
    Hz, or when only the first one does.
    """
    return float(np.mean(formants / (np.arange(len(formants)) + 0.5)))


def expected_movement(voice: Voice, change: Change) -> dict[str, float]:
    """What a perfect reading would do, in 100 x natural log."""
    before, after = true_formants(voice, BASE), true_formants(voice, change)
    middle = np.median(before, axis=0), np.median(after, axis=0)
    return {
        "f1_f4": 100.0 * math.log(dispersion_hz(middle[1]) / dispersion_hz(middle[0])),
        "f1_f3": 100.0 * math.log(dispersion_hz(middle[1][:3]) / dispersion_hz(middle[0][:3])),
        "average": 100.0 * math.log(average_spacing(middle[1]) / average_spacing(middle[0])),
    }


CONTROL_BAND_HZ = 7_000.0
CONTROLS = ("played faster or slower", "Praat formant shift")


def render_control(kind: str, clip: str, length: float) -> tuple[np.ndarray, int]:
    """A public clip with every resonance scaled without WORLD.

    Playing it faster scales the whole spectrum exactly, pitch included. Praat's shift keeps
    pitch by overlapping pulses. All versions end at the same band edge, below the clip's own.
    """
    sound = parselmouth.Sound(str(REPO_ROOT / clip))
    rate = int(sound.sampling_frequency)
    samples = sound.values[0]
    if kind == CONTROLS[0]:
        samples = resample(samples, round(len(samples) * length))
    else:
        # A ratio of exactly 1 returns the clip untouched, so the baseline is shifted by 0.01%.
        ratio = 1.0 / length if length != 1.0 else 1.0001
        # Praat places pulses at random where there is no voicing, so each render is seeded.
        parselmouth.praat.run("random_initializeWithSeedUnsafelyButPredictably: 1")
        shifted = parselmouth.praat.call(
            sound, "Change gender...", 75.0, 600.0, ratio, 0.0, 1.0, 1.0
        )
        samples = shifted.values[0]
    hz = np.fft.rfftfreq(len(samples), 1.0 / rate)
    samples = np.fft.irfft(np.fft.rfft(samples) * (hz < CONTROL_BAND_HZ), len(samples))
    return samples * (PEAK / float(np.max(np.abs(samples)))), rate


def _gain_curve(samples: np.ndarray, rate: int, decibels: np.ndarray) -> np.ndarray:
    return np.asarray(np.fft.irfft(np.fft.rfft(samples) * 10.0 ** (decibels / 20.0), len(samples)))


def _after(samples: np.ndarray, rate: int, kind: str) -> np.ndarray:
    """Changes made to finished audio, the same for every method."""
    hz = np.maximum(np.fft.rfftfreq(len(samples), 1.0 / rate), 1.0)
    if kind == "nasal":
        # Klatt's nasal pair: the pole stays at 270 Hz while the zero opens to 450 Hz.
        return np.asarray(
            lfilter(_pole_pair(450.0, 100.0, rate), _pole_pair(270.0, 100.0, rate), samples)
        )
    if kind in ("treble_up", "treble_down"):
        shelf = 10.0 / (1.0 + (2000.0 / hz) ** 4)
        return _gain_curve(samples, rate, shelf if kind == "treble_up" else -shelf)
    if kind == "small_mic":
        low = -20.0 * np.log10(1.0 + (250.0 / hz) ** 2)
        return _gain_curve(samples, rate, low + 6.0 * np.exp(-(np.log2(hz / 3500.0) ** 2) / 0.25))
    if kind == "phone":
        return _gain_curve(
            samples, rate, -10.0 * np.log10(1.0 + (300.0 / hz) ** 12 + (hz / 3400.0) ** 24)
        )
    if kind.startswith("noise"):
        level = float(np.sqrt(np.mean(samples**2))) * 10.0 ** (-float(kind[6:]) / 20.0)
        return samples + level * np.random.default_rng(11).standard_normal(len(samples))
    return samples


def render(voice: Voice, change: Change = BASE) -> tuple[np.ndarray, int]:
    """Samples and rate of ``voice`` after ``change``; the peak is 0.5 unless loudness changed."""
    if voice.method == "world":
        samples, rate = _world(voice, change)
    else:
        samples, rate = (
            {"tube": _tube, "klatt": _klatt}[voice.method](voice, change),
            SYNTHETIC_RATE_HZ,
        )
    samples = _after(samples, rate, change.after)
    level = PEAK * (0.1 if change.after == "quiet" else 1.0)
    return samples * (level / float(np.max(np.abs(samples)))), rate
