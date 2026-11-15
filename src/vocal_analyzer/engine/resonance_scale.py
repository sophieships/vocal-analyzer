"""Resonance as a speaker scale factor from harmonic envelopes (#1477).

Evidence per voiced frame: the levels in dB at the harmonics k*F0 between 150 and
5,500 Hz, the only frequencies where a voiced frame shows its envelope. Model: envelope
templates on a log-frequency grid of 48 bins per octave, trained on many speakers with
each speaker's own shift removed (``artifacts/resonance_scale_templates_v1.json``). A
speaker whose resonances are s times the reference presents every template shifted by
log s. Each frame has a free gain and a free tilt in dB per log-Hz, projected out of the
data and the templates, so source tilt and channel slope do not move the estimate. The
scale is the shift, within a factor of 2**0.5 either way, that minimises the summed
best-template residual over frames; its interval comes from resampling blocks of frames.

Frames are 10 ms apart. A recording with more than ``MAX_FRAMES`` usable frames is fitted
on that many of them, evenly spaced in time, which bounds the cost of long recordings.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files

import numpy as np
import parselmouth

from vocal_analyzer.engine.audio import PREPROCESS_TARGET_HZ, preprocess_audio
from vocal_analyzer.engine.pitch import PitchFrameTrack, extract_pitch_frame_track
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

MIN_FRAMES = 300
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


def templates_from_artifact(data: dict) -> np.ndarray:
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
    """Per frame [T, MAX_HARMONICS]: the log frequency of each harmonic, its level in dB
    relative to the frame's loudest harmonic, and which slots hold a harmonic."""

    log_hz: np.ndarray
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
    centre = np.round(times_s * rate)
    fk = np.arange(1, MAX_HARMONICS + 1)[None, :] * f0[:, None]
    in_band = (fk >= F_LO_HZ) & (fk <= np.minimum(F_HI_HZ, rate / 2 - f0)[:, None])
    usable = (
        (f0 > 0)
        & (centre - half >= 0)
        & (centre + half <= len(samples))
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
    log_hz = np.zeros((len(index), MAX_HARMONICS), dtype=np.float32)
    level_db = np.zeros((len(index), MAX_HARMONICS), dtype=np.float32)
    mask = np.zeros((len(index), MAX_HARMONICS), dtype=bool)
    windows: dict[int, np.ndarray] = {}
    for row, frame in enumerate(index):
        f0 = float(f0_hz[frame])
        half = round(min(max(2.0 / f0, 0.0125), 0.025) * rate)
        centre = round(float(times_s[frame]) * rate)
        window = windows.setdefault(half, np.hanning(2 * half))
        spectrum = np.abs(np.fft.rfft(samples[centre - half : centre + half] * window, N_FFT))
        fk = k * f0
        keep = (fk >= F_LO_HZ) & (fk <= min(F_HI_HZ, rate / 2 - f0))
        width = max(1, round(0.2 * f0 / step))
        bins = np.round(fk[keep] / step).astype(int)[:, None] + np.arange(-width, width + 1)
        db = 20.0 * np.log10(np.maximum(spectrum[bins].max(1), 1e-12))
        log_hz[row, keep] = np.log(fk[keep])
        level_db[row, keep] = np.maximum(db - db.max(), FLOOR_DB)
        mask[row] = keep
    return HarmonicFrames(log_hz, level_db, mask)


def _basis(log_hz: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Orthonormal per-frame gain and tilt vectors over each frame's harmonics."""
    m = mask.astype(np.float32)
    n = m.sum(1, keepdims=True)
    q1 = m / np.sqrt(n)
    centred = (log_hz - (log_hz * m).sum(1, keepdims=True) / n) * m
    q2 = centred / np.sqrt((centred**2).sum(1, keepdims=True))
    return q1, q2


def _project(v: np.ndarray, q1: np.ndarray, q2: np.ndarray) -> np.ndarray:
    projected: np.ndarray = (
        v - q1 * (v * q1).sum(-1, keepdims=True) - q2 * (v * q2).sum(-1, keepdims=True)
    )
    return projected


def _combs(frames: HarmonicFrames) -> tuple[np.ndarray, ...]:
    """Grid-side vectors that turn template inner products into matrix products."""
    log_hz, mask = frames.log_hz, frames.mask
    q1, q2 = _basis(log_hz, mask)
    projected = _project(frames.level_db * mask, q1, q2)
    count = log_hz.shape[0]
    pos = (log_hz - U0) / DU
    base = np.floor(pos).astype(np.int64)
    frac = (pos - base).astype(np.float64)
    lo = (np.arange(count)[:, None] * N_BINS + base)[mask]
    f = frac[mask]

    def scatter(w_lo: np.ndarray, w_hi: np.ndarray | None) -> np.ndarray:
        out = np.bincount(lo, weights=w_lo, minlength=count * N_BINS)
        if w_hi is not None:
            out += np.bincount(lo + 1, weights=w_hi, minlength=count * N_BINS)
        return out.reshape(count, N_BINS).astype(np.float32)

    def comb(v: np.ndarray) -> np.ndarray:
        y = v[mask].astype(np.float64)
        return scatter((1 - f) * y, f * y)

    square = scatter((1 - f) ** 2, f**2)
    cross = scatter(2 * f * (1 - f), None)
    return (
        comb(projected),
        comb(q1),
        comb(q2),
        square,
        cross,
        (projected**2).sum(1),
        mask.sum(1),
    )


def frame_costs(
    frames: HarmonicFrames, templates: np.ndarray, shifts: np.ndarray = SHIFTS
) -> tuple[np.ndarray, np.ndarray]:
    """Best-template residual per harmonic, in dB squared, for each frame and integer
    shift [T, S], and the winning template [T, S].

    A template is read at a frame's harmonics by linear interpolation on the grid, then
    its projection onto the frame's gain and tilt is removed. With whole-bin shifts that
    reading is a product of the frame's grid vectors with the shifted template, exactly.
    """
    cost = np.empty((len(frames), len(shifts)), dtype=np.float32)
    best = np.empty((len(frames), len(shifts)), dtype=np.int16)
    mu = templates.astype(np.float32)
    data, gain, tilt, square, cross, energy, count = _combs(frames)
    for column, shift in enumerate(int(s) for s in shifts):
        m = np.roll(mu, shift, axis=1)
        if shift > 0:
            m[:, :shift] = 0.0
        elif shift < 0:
            m[:, shift:] = 0.0
        m_next = np.concatenate([m[:, 1:], np.zeros((m.shape[0], 1), np.float32)], axis=1)
        template_energy = square @ (m * m).T + cross @ (m * m_next).T
        residual = (
            energy[:, None]
            - 2.0 * (data @ m.T)
            + template_energy
            - (gain @ m.T) ** 2
            - (tilt @ m.T) ** 2
        )
        best[:, column] = residual.argmin(1)
        # The expanded form can round a perfect fit to just below zero.
        cost[:, column] = np.maximum(residual.min(1), 0.0) / count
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
    frames: HarmonicFrames, templates: np.ndarray, *, voiced_s: float
) -> ResonanceScaleResult | str:
    """The scale estimate of ``frames``, or the reason code when there is none."""
    if len(frames) < MIN_FRAMES:
        return "too_few_voiced_frames"
    cost, best = frame_costs(frames, templates)
    total = cost.sum(0)
    if int(np.argmin(total)) in (0, len(SHIFTS) - 1):
        return "scale_out_of_range"
    shift = estimate_shift(total)
    low, high = shift_interval(cost)
    column = round(shift) + MAX_SHIFT
    usage = np.bincount(best[:, column], minlength=templates.shape[0]) / len(frames)
    usage = usage[usage > 0]
    return ResonanceScaleResult(
        scale=round(scale_of(shift), 4),
        interval_low=round(scale_of(low), 4),
        interval_high=round(scale_of(high), 4),
        voiced_s=round(voiced_s, 2),
        fit_rms_db=round(float(np.sqrt(cost[:, column].mean())), 2),
        template_variety=round(float(np.exp(-(usage * np.log(usage)).sum())), 2),
    )


def measure_resonance_scale(
    sound: parselmouth.Sound, track: PitchFrameTrack
) -> ResonanceScaleResult | str:
    """Scale estimate of a sound, or the reason code when there is none.

    ``track`` is reused when its frames are 10 ms apart; otherwise a 10 ms track is
    extracted with the same pitch bounds.
    """
    if sound.sampling_frequency < PREPROCESS_TARGET_HZ:
        return "sample_rate_below_16khz"
    sound = preprocess_audio(sound)
    if len(track.times_s) < 2 or not np.isclose(np.diff(track.times_s[:2])[0], HOP_S):
        track = extract_pitch_frame_track(
            sound,
            pitch_floor=track.effective_floor_hz,
            pitch_ceiling=track.effective_ceiling_hz,
            adaptive=False,
            time_step=HOP_S,
        )
    rate = float(sound.sampling_frequency)
    samples = np.asarray(sound.values, dtype=float).mean(axis=0)
    f0_hz = np.asarray(track.frequencies_hz, dtype=float)
    times_s = np.asarray(track.times_s, dtype=float)
    usable = _usable_frames(samples, rate, f0_hz, times_s)
    voiced_s = len(usable) * HOP_S
    if len(usable) > MAX_FRAMES:
        usable = usable[np.round(np.linspace(0, len(usable) - 1, MAX_FRAMES)).astype(int)]
    frames = harmonic_frames(samples, rate, f0_hz, times_s, usable)
    return fit_resonance_scale(frames, packaged_templates(), voiced_s=voiced_s)


def attach_resonance_scale(
    result: AnalysisResult, sound: parselmouth.Sound, track: PitchFrameTrack
) -> None:
    """Set ``result.resonance_scale``, or record why it is missing under
    ``metric_evidence["resonance_scale"]``. An absent entry means available."""
    measured = measure_resonance_scale(sound, track)
    if isinstance(measured, str):
        result.metric_evidence["resonance_scale"] = MetricEvidence(
            confidence="unavailable", reasons=(measured,)
        )
    else:
        result.resonance_scale = measured
