"""Resonance as a speaker scale factor from harmonic envelopes.

Evidence per voiced frame: the levels in dB at the harmonics k*F0 between 150 and
5,500 Hz, the only frequencies where a voiced frame shows its envelope. Model: envelope
templates on a log-frequency grid of 48 bins per octave, trained on many speakers with
each speaker's own shift removed (``artifacts/resonance_scale_templates_v1.json``). A
speaker whose resonances are s times the reference presents every template shifted by
log s. Each frame has a free gain and a free tilt in dB per log-Hz, projected out of the
data and the templates, so source tilt and channel slope do not move the estimate. The
scale is the shift, within a factor of 2**0.5 either way, that minimizes the summed
best-template residual over frames; its interval comes from resampling blocks of frames.

Every harmonic of a frame sits at log F0 + log k, so the template values a frame needs at
a shift depend on one number, the frame's pitch in grid bins minus the shift. Pitch is
rounded to 1/``PITCH_STEPS_PER_BIN`` of a bin (0.36 %), and frames of equal rounded pitch
and equal harmonic range share their template samples, gain and tilt vectors and template
energies. The per-frame work is one small product, which keeps the fit under a second in
the browser runtime, where NumPy has no fast matrix product.

Frames are 10 ms apart. A recording with more than ``MAX_FRAMES`` usable frames is fitted
on that many of them, evenly spaced in time, which bounds the cost of long recordings.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from typing import Any

import numpy as np
import parselmouth

from vocal_analyzer.engine.audio import PREPROCESS_TARGET_HZ, preprocess_audio
from vocal_analyzer.engine.pitch import PitchFrameTrack, extract_pitch_frame_track
from vocal_analyzer.engine.resonance_scale_curve import curve_shape
from vocal_analyzer.engine.saved import core, pcm
from vocal_analyzer.models.resonance_scale import ResonanceScaleResult
from vocal_analyzer.models.results import AnalysisResult, MetricEvidence

TEMPLATES_RESOURCE = "artifacts/resonance_scale_templates_v1.json"
TEMPLATES_SCHEMA_VERSION = "resonance-scale-templates-v1"

F_LO_HZ = 150.0
F_HI_HZ = 5500.0
BINS_PER_OCTAVE = 48
ORIGIN_HZ = 80.0
U0 = float(np.log(ORIGIN_HZ))
DU = float(np.log(2.0)) / BINS_PER_OCTAVE
N_BINS = int(np.ceil((np.log(9000.0) - U0) / DU)) + 2
MAX_SHIFT = 24
SHIFTS = np.arange(-MAX_SHIFT, MAX_SHIFT + 1)
N_FFT = 2048
FLOOR_DB = -70.0
MIN_HARMONICS = 6
MAX_HARMONICS = 64
HOP_S = 0.01
PITCH_STEPS_PER_BIN = 4
HARMONIC_BINS = BINS_PER_OCTAVE * np.log2(np.arange(1, MAX_HARMONICS + 1))

MIN_FRAMES = 300
# Halfway between the highest template variety at which a known change read wrong (5.2,
# sequences of six static synthetic vowels) and the lowest at which known tract ratios read
# within 5 % (8.0, synthetic tube sentences). Read speech has 16.6 or more; one sustained vowel
# has 1.0 and an interval of zero width (benchmarks/RESONANCE_SCALE.md).
MIN_TEMPLATE_VARIETY = 6.5
# Under this margin of the summed cost curve (``resonance_scale_curve.curve_shape``) a second
# minimum 8 bins or more away is close enough to take the arg-min's place. On 40 held-out
# speakers it withheld 1 of 236 readings of a known formant change, a wrong one; on 23
# recordings of one speaker it withheld 7 of 14 wrong readings and 7 of 61 good ones
# (benchmarks/RESONANCE_SCALE_CHECKS.md). Provisional: 0.1 to 0.4 gave the same
# result on the held-out speakers.
MIN_MARGIN = 0.3
MAX_FRAMES = 6000
BLOCK_FRAMES = 50
RESAMPLES = 200
RESAMPLE_SEED = 0


def grid_description() -> dict[str, object]:
    """The analysis grid a template set must have been trained on."""
    return {
        "sample_rate_hz": PREPROCESS_TARGET_HZ,
        "fft_size": N_FFT,
        "band_hz": [F_LO_HZ, F_HI_HZ],
        "max_harmonics": MAX_HARMONICS,
        "floor_db": FLOOR_DB,
        "origin_hz": ORIGIN_HZ,
        "bins_per_octave": BINS_PER_OCTAVE,
        "bin_count": N_BINS,
    }


def templates_from_artifact(data: dict[str, Any]) -> np.ndarray:
    """The templates [K, N_BINS] in dB of a template artifact; ``ValueError`` if it does
    not match this module's grid."""
    if data.get("schema_version") != TEMPLATES_SCHEMA_VERSION:
        raise ValueError(f"Unsupported resonance scale templates {data.get('schema_version')!r}")
    if data.get("grid") != grid_description():
        raise ValueError("Resonance scale templates were trained on a different grid")
    templates = np.asarray(data["templates_db"], dtype=np.float32)
    if templates.ndim != 2 or templates.shape[1] != N_BINS or not np.isfinite(templates).all():
        raise ValueError(f"Resonance scale templates must be finite [K, {N_BINS}]")
    return templates


@lru_cache(maxsize=1)
def packaged_templates() -> np.ndarray:
    text = files("vocal_analyzer.engine").joinpath(TEMPLATES_RESOURCE).read_text()
    return templates_from_artifact(json.loads(text))


@dataclass(frozen=True)
class HarmonicFrames:
    """Per frame: F0 in Hz [T], and per harmonic k = slot + 1 [T, MAX_HARMONICS] its level
    in dB relative to the frame's loudest harmonic and whether it lies in the band. The
    harmonics in the band are consecutive."""

    f0_hz: np.ndarray
    level_db: np.ndarray
    mask: np.ndarray

    def __len__(self) -> int:
        return len(self.mask)


def _usable_frames(
    samples: np.ndarray, rate: float, f0_hz: np.ndarray, times_s: np.ndarray
) -> np.ndarray:
    """Indices of voiced frames whose window fits the sound and that have at least
    ``MIN_HARMONICS`` harmonics in the band."""
    f0 = np.where(np.isfinite(f0_hz) & (f0_hz > 0), f0_hz, 0.0)
    safe = np.where(f0 > 0, f0, 1.0)
    half = np.round(np.clip(2.0 / safe, 0.0125, 0.025) * rate)
    center = np.round(times_s * rate)
    fk = np.arange(1, MAX_HARMONICS + 1)[None, :] * f0[:, None]
    in_band = (fk >= F_LO_HZ) & (fk <= np.minimum(F_HI_HZ, rate / 2 - f0)[:, None])
    usable = (
        (f0 > 0)
        & (center - half >= 0)
        & (center + half <= len(samples))
        & (in_band.sum(1) >= MIN_HARMONICS)
    )
    return np.flatnonzero(usable)


def harmonic_frames(
    samples: np.ndarray, rate: float, f0_hz: np.ndarray, times_s: np.ndarray, index: np.ndarray
) -> HarmonicFrames:
    """Harmonic levels of the frames ``index``, from a Hann window of four periods
    (clamped to 25-50 ms), each harmonic's peak within 0.2 F0 of k*F0."""
    step = rate / N_FFT
    k = np.arange(1, MAX_HARMONICS + 1)
    level_db = np.zeros((len(index), MAX_HARMONICS), dtype=np.float32)
    mask = np.zeros((len(index), MAX_HARMONICS), dtype=bool)
    windows: dict[int, np.ndarray] = {}
    for row, frame in enumerate(index):
        f0 = float(f0_hz[frame])
        half = round(min(max(2.0 / f0, 0.0125), 0.025) * rate)
        center = round(float(times_s[frame]) * rate)
        window = windows.setdefault(half, np.hanning(2 * half))
        spectrum = np.abs(np.fft.rfft(samples[center - half : center + half] * window, N_FFT))
        fk = k * f0
        keep = (fk >= F_LO_HZ) & (fk <= min(F_HI_HZ, rate / 2 - f0))
        width = max(1, round(0.2 * f0 / step))
        bins = np.round(fk[keep] / step).astype(int)[:, None] + np.arange(-width, width + 1)
        db = 20.0 * np.log10(np.maximum(spectrum[bins].max(1), 1e-12))
        level_db[row, keep] = np.maximum(db - db.max(), FLOOR_DB)
        mask[row] = keep
    return HarmonicFrames(f0_hz[index].astype(np.float64), level_db, mask)


def _sampled_templates(templates: np.ndarray, first: int, last: int) -> np.ndarray:
    """Templates read by linear interpolation at the harmonics of every rounded pitch
    from ``first`` to ``last`` (in 1/``PITCH_STEPS_PER_BIN`` bins): [K, last - first + 1,
    MAX_HARMONICS]."""
    position = np.arange(first, last + 1)[:, None] / PITCH_STEPS_PER_BIN + HARMONIC_BINS
    base = np.clip(np.floor(position).astype(int), 0, N_BINS - 2)
    frac = np.clip(position - base, 0.0, 1.0).astype(np.float32)
    sampled: np.ndarray = templates[:, base] * (1.0 - frac) + templates[:, base + 1] * frac
    return sampled


def frame_costs(
    frames: HarmonicFrames, templates: np.ndarray, shifts: np.ndarray = SHIFTS
) -> tuple[np.ndarray, np.ndarray]:
    """Best-template residual per harmonic, in dB squared, for each frame and whole-bin
    shift [T, S], and the winning template [T, S].

    A template shifted by s is read at a frame's harmonics from its rounded pitch minus s;
    the least-squares gain and tilt are removed from the levels and from the template.
    """
    templates = templates.astype(np.float32)
    shifts = np.asarray(shifts, dtype=int)
    cost = np.empty((len(frames), len(shifts)), dtype=np.float32)
    best = np.empty((len(frames), len(shifts)), dtype=np.int16)
    pitch = np.rint(PITCH_STEPS_PER_BIN * (np.log(frames.f0_hz) - U0) / DU).astype(int)
    first_harmonic = frames.mask.argmax(1)
    harmonics = frames.mask.sum(1)
    origin = int(pitch.min() - PITCH_STEPS_PER_BIN * shifts.max())
    table = _sampled_templates(
        templates, origin, int(pitch.max() - PITCH_STEPS_PER_BIN * shifts.min())
    )
    key = (pitch - pitch.min()) * (MAX_HARMONICS + 1) ** 2
    key += first_harmonic * (MAX_HARMONICS + 1) + harmonics
    order = np.argsort(key, kind="stable")
    for group in np.split(order, np.flatnonzero(np.diff(key[order])) + 1):
        lo, n = int(first_harmonic[group[0]]), int(harmonics[group[0]])
        gain = np.full(n, 1.0 / np.sqrt(n), dtype=np.float32)
        log_k = np.log(np.arange(lo + 1, lo + n + 1))
        tilt = (log_k - log_k.mean()).astype(np.float32)
        tilt /= np.sqrt((tilt * tilt).sum())
        level = frames.level_db[group, lo : lo + n]
        level = level - np.outer(level @ gain, gain) - np.outer(level @ tilt, tilt)
        column = pitch[group[0]] - PITCH_STEPS_PER_BIN * shifts - origin
        sampled = table[:, column, lo : lo + n]  # [K, S, n]
        sampled = sampled - (sampled @ gain)[..., None] * gain - (sampled @ tilt)[..., None] * tilt
        residual = (
            (level * level).sum(1)[:, None, None]
            - 2.0 * (level @ sampled.reshape(-1, n).T).reshape(len(group), *sampled.shape[:2])
            + (sampled * sampled).sum(-1)[None]
        )
        best[group] = residual.argmin(1)
        # The expanded form can round a perfect fit to just below zero.
        cost[group] = np.maximum(residual.min(1), 0.0) / n
    return cost, best


def estimate_shift(total: np.ndarray, shifts: np.ndarray = SHIFTS) -> float:
    """Arg-min of a summed cost curve with parabolic refinement, in bins."""
    i = int(np.argmin(total))
    offset = 0.0
    if 0 < i < len(total) - 1:
        y0, y1, y2 = total[i - 1], total[i], total[i + 1]
        denominator = y0 - 2 * y1 + y2
        if denominator > 0:
            offset = 0.5 * (y0 - y2) / denominator
    return float(shifts[i] + offset)


def scale_of(shift_bins: float) -> float:
    return float(np.exp(shift_bins * DU))


def shift_interval(cost: np.ndarray, shifts: np.ndarray = SHIFTS) -> tuple[float, float]:
    """95 % interval of the shift in bins, resampling blocks of ``BLOCK_FRAMES`` frames
    with replacement ``RESAMPLES`` times."""
    rng = np.random.default_rng(RESAMPLE_SEED)
    blocks = np.add.reduceat(cost, np.arange(0, len(cost), BLOCK_FRAMES), axis=0)
    estimates = [
        estimate_shift(blocks[rng.integers(0, len(blocks), len(blocks))].sum(0), shifts)
        for _ in range(RESAMPLES)
    ]
    low, high = np.percentile(estimates, [2.5, 97.5])
    return float(low), float(high)


def fit_resonance_scale(
    frames: HarmonicFrames,
    templates: np.ndarray,
    *,
    voiced_s: float,
    min_variety: float = MIN_TEMPLATE_VARIETY,
    min_margin: float = MIN_MARGIN,
) -> ResonanceScaleResult | str:
    """The scale estimate of ``frames``, or the reason code when there is none."""
    if len(frames) < MIN_FRAMES:
        return "too_few_voiced_frames"
    cost, best = frame_costs(frames, templates)
    return scale_from_costs(
        cost,
        best,
        templates.shape[0],
        voiced_s=voiced_s,
        min_variety=min_variety,
        min_margin=min_margin,
    )


def scale_from_costs(
    cost: np.ndarray,
    best: np.ndarray,
    template_count: int,
    *,
    voiced_s: float,
    min_variety: float = MIN_TEMPLATE_VARIETY,
    min_margin: float = MIN_MARGIN,
) -> ResonanceScaleResult | str:
    """The scale estimate from the per-frame costs and winning templates of ``frame_costs``,
    or the first reason that applies: the arg-min at an end of the range, a template variety
    under ``min_variety``, a margin of the summed curve under ``min_margin``."""
    total = cost.sum(0)
    if int(np.argmin(total)) in (0, len(SHIFTS) - 1):
        return "scale_out_of_range"
    shift = estimate_shift(total)
    column = round(shift) + MAX_SHIFT
    usage = np.bincount(best[:, column], minlength=template_count) / len(cost)
    usage = usage[usage > 0]
    variety = round(float(np.exp(-(usage * np.log(usage)).sum())), 2)
    if variety < min_variety:
        return "too_little_sound_variety"
    if curve_shape(total).margin < min_margin:
        return "competing_scale_minimum"
    low, high = shift_interval(cost)
    return ResonanceScaleResult(
        scale=round(scale_of(shift), 4),
        interval_low=round(scale_of(low), 4),
        interval_high=round(scale_of(high), 4),
        voiced_s=round(voiced_s, 2),
        fit_rms_db=round(float(np.sqrt(cost[:, column].mean())), 2),
        template_variety=variety,
    )


def _regular_track(sound: parselmouth.Sound, track: PitchFrameTrack) -> PitchFrameTrack:
    if len(track.times_s) < 2 or not np.isclose(np.diff(track.times_s[:2])[0], HOP_S):
        return extract_pitch_frame_track(
            sound,
            pitch_floor=track.effective_floor_hz,
            pitch_ceiling=track.effective_ceiling_hz,
            adaptive=False,
            time_step=HOP_S,
        )
    return track


def voiced_harmonic_frames(
    sound: parselmouth.Sound, track: PitchFrameTrack, *, max_frames: int | None = MAX_FRAMES
) -> tuple[HarmonicFrames, float]:
    """The usable voiced frames of a sound at 16 kHz or above and their duration in
    seconds. Above ``max_frames`` usable frames, that many evenly spaced ones are read;
    the duration still counts them all.

    ``track`` is reused when its frames are 10 ms apart; otherwise a 10 ms track is
    extracted with the same pitch bounds.
    """
    sound = preprocess_audio(sound)
    track = _regular_track(sound, track)
    rate = float(sound.sampling_frequency)
    samples = np.asarray(sound.values, dtype=float).mean(axis=0)
    f0_hz = np.asarray(track.frequencies_hz, dtype=float)
    times_s = np.asarray(track.times_s, dtype=float)
    usable = _usable_frames(samples, rate, f0_hz, times_s)
    voiced_s = len(usable) * HOP_S
    if max_frames is not None and len(usable) > max_frames:
        usable = usable[np.round(np.linspace(0, len(usable) - 1, max_frames)).astype(int)]
    return harmonic_frames(samples, rate, f0_hz, times_s, usable), voiced_s


def measure_resonance_scale(
    sound: parselmouth.Sound, track: PitchFrameTrack
) -> ResonanceScaleResult | str:
    """Scale estimate of a sound, or the reason code when there is none."""
    track = _regular_track(sound, track)
    measured = core.resonance_scale_batch(
        *pcm(sound), track.times_s - sound.xmin, track.frequencies_hz
    )
    return measured if isinstance(measured, str) else ResonanceScaleResult(**measured)


def attach_resonance_scale(
    result: AnalysisResult, sound: parselmouth.Sound, track: PitchFrameTrack
) -> None:
    """Set ``result.resonance_scale``, or record why it is missing under
    ``metric_evidence["resonance_scale"]``. A measured value may later receive a channel caveat."""
    measured = measure_resonance_scale(sound, track)
    if isinstance(measured, str):
        result.metric_evidence["resonance_scale"] = MetricEvidence(
            confidence="unavailable", reasons=(measured,)
        )
    else:
        result.resonance_scale = measured
