"""Heuristic sibilant-like fricative detection and spectral moments.

This module deliberately avoids required phone-recognition dependencies.
The default detector is an energy/ZCR heuristic for /s/-like high-frequency
frication. Optional gated variants run the same spectral detector inside
transcript word windows or aligned /s z/ phone windows.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite
from typing import Final, Literal, NamedTuple, cast

import numpy as np
import parselmouth

from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.voicing import is_near_voiced_time
from vocal_analyzer.models.results import SibilantMethodName, SibilantResult
from vocal_analyzer.models.timeline import PhoneSegment
from vocal_analyzer.models.transcription import TranscriptSegment

# Detector thresholds. Provenance for each is stated below: a literature
# anchor where the acoustics genuinely ground it, otherwise an explicit
# "empirically tuned" note stating its test evidence (a boundary-pinning
# test where one exists, and an honest gap note where none does). The
# spectral-moments framework (center of gravity, spread, skewness, kurtosis)
# and the finding that /s/ frication concentrates its energy in a high band
# with a high center of gravity are from the fricative-acoustics literature
# (Forrest et al. 1988, JASA 84; Jongman, Wayland & Wong 2000, JASA 108),
# which this detector applies. The exact cutoff *values*, however, are this
# module's operating parameters, not quantities those papers prescribe, so
# most are marked empirical and pinned by a boundary test.

# The 8 kHz high band requires a sample rate of at least 16 kHz, so inputs
# below this rate are rejected outright. Pinned by
# test_streaming_contract::test_sibilant_frame_primitives_remain_available_for_streaming_reuse
# and exercised by test_sibilants::test_detect_candidate_frames_rejects_low_sample_rate.
MIN_SAMPLE_RATE_HZ: Final[int] = 16_000
# Standard short-time analysis grid (25 ms frame / 10 ms hop) — the same
# scale as Praat's spectral/intensity analysis: long enough for a stable
# high-band FFT, short enough to localize a frication burst. Pinned by
# test_streaming_contract::test_sibilant_frame_primitives_remain_available_for_streaming_reuse.
FRAME_DURATION_S: Final[float] = 0.025
HOP_DURATION_S: Final[float] = 0.010
# High-frequency frication band. /s/ energy concentrates in roughly the
# 4-8 kHz region (Jongman et al. 2000), and 8 kHz is the 16 kHz Nyquist, so
# this band is the widest one every supported input can compute. Pinned by
# test_streaming_contract::test_sibilant_frame_primitives_remain_available_for_streaming_reuse.
HIGH_BAND_LOW_HZ: Final[float] = 4_000.0
HIGH_BAND_HIGH_HZ: Final[float] = 8_000.0
# Fixed 1-8 kHz analysis band, excluding low-frequency voicing. Batch
# detection uses the same 16 kHz resampling as preprocessing so the filter,
# FFT grid and detector are comparable even with --no-preprocess.
MOMENT_BAND_LOW_HZ: Final[float] = 1_000.0
MOMENT_BAND_HIGH_HZ: Final[float] = 8_000.0
# Minimum share of frame power that must fall in the 4-8 kHz high band for
# the frame to read as frication rather than voicing. Empirically tuned; the
# gate is exercised by
# test_sibilants::test_detect_candidate_frames_rejects_low_band_dominant_mix
# (a low-band-dominant mix must fail this check). The finds-frication test
# also asserts each accepted frame's measured ratio exceeds 0.5, but that
# measures the fixture's frames, not this constant's boundary.
MIN_HIGH_BAND_RATIO: Final[float] = 0.5
# Maximum spectral flatness (geometric over arithmetic mean of power) in the
# 1-8 kHz moment band. The high-band ratio alone admits broadband noise: at
# 16 kHz white noise puts half its 0-8 kHz power in 4-8 kHz (#565). A
# white-noise frame on this grid measures 0.56 (SD 0.036; 0.1% of frames fall
# below 0.45), while /s/ frication, weak below 4 kHz, measures lower: 99.5% of
# the frames in sibilant segments of the 50 clean public-seed recordings are
# at or below 0.45, and the gate drops 2 of their 107 segments. Empirically
# tuned; the boundary is pinned by
# test_sibilants::test_decide_candidate_frame_accepts_flatness_just_below_threshold
# and ::test_decide_candidate_frame_rejects_flatness_just_above_threshold.
MAX_MOMENT_BAND_FLATNESS: Final[float] = 0.45
# A frame is dropped if its high-band power is more than 50 dB below the
# loudest frame's, so trailing quiet decays don't count as frication.
# Empirically tuned; exercised (not boundary-pinned — the fixture's drop is
# ~-60 dB, well past the threshold) by
# test_sibilants::test_detect_candidate_frames_drops_frames_below_peak_db.
MIN_RELATIVE_HIGH_BAND_DB: Final[float] = -50.0
# Zero-crossing rate tracks dominant spectral frequency; frication sits well
# above voiced speech. Empirically tuned; no test currently isolates this
# floor: the voiced/low-band rejection tests trip the earlier high-band-ratio
# check before the ZCR gate is consulted, and the finds-frication test's
# zero_crossing_rate > 3000 assertion measures the accepted 6.5 kHz fixture's
# frames, not this constant's boundary.
MIN_ZERO_CROSSING_RATE: Final[float] = 3_000.0
# A merged segment shorter than this is discarded as a transient, not a
# sustained /s/. Empirically tuned; the 40 ms boundary is pinned by
# test_sibilants::test_form_sibilant_segments_accepts_duration_exactly_at_threshold
# and ::test_form_sibilant_segments_rejects_duration_just_below_threshold.
MIN_SEGMENT_DURATION_S: Final[float] = 0.040
# Candidate frames within one hop of each other are merged across the gap.
# Empirically tuned (equal to HOP_DURATION_S — one missed frame bridges);
# pinned by test_sibilants::test_form_sibilant_segments_merges_gap_exactly_at_threshold
# and ::test_form_sibilant_segments_splits_gap_just_above_threshold.
MAX_SEGMENT_GAP_S: Final[float] = 0.010
# A segment's median center of gravity must clear this to count as /s/,
# separating it from lower-CoG palatals (/ʃ/) whose CoG the literature places
# lower. Empirically tuned; the 4500 Hz boundary is pinned by
# test_sibilants::test_form_sibilant_segments_accepts_median_cog_exactly_at_threshold
# and ::test_form_sibilant_segments_rejects_median_cog_just_below_threshold.
MIN_SIBILANT_COG_HZ: Final[float] = 4_500.0


@dataclass(frozen=True)
class SibilantCandidateFrame:
    """One accepted high-frequency fricative candidate frame."""

    start_time: float
    end_time: float
    center_time: float
    center_of_gravity_hz: float
    spread_hz: float
    skewness: float
    kurtosis: float
    high_band_ratio: float
    high_band_db_relative: float
    zero_crossing_rate: float


@dataclass(frozen=True)
class SibilantFrameSpectralView:
    """Reusable spectral view for one fixed-duration sibilant frame."""

    start_time: float
    end_time: float
    center_time: float
    freqs: np.ndarray
    power: np.ndarray
    high_power: float
    total_power: float
    zero_crossing_rate: float


@dataclass(frozen=True)
class SibilantSegment:
    """Merged candidate frames that form one sibilant-like segment."""

    start_time: float
    end_time: float
    frames: tuple[SibilantCandidateFrame, ...]

    @property
    def duration(self) -> float:
        return self.end_time - self.start_time


def _mono_samples(sound: parselmouth.Sound) -> np.ndarray:
    values = np.asarray(sound.values, dtype=float)
    samples = values if values.ndim == 1 else np.mean(values, axis=0)
    return cast(np.ndarray, samples[np.isfinite(samples)])


def _zero_crossing_rate(frame: np.ndarray, sample_rate_hz: float) -> float:
    if len(frame) < 2:
        return 0.0
    signs = np.signbit(frame)
    crossings = int(np.count_nonzero(signs[1:] != signs[:-1]))
    return crossings / (len(frame) / sample_rate_hz)


def sibilant_frame_frequency_view(
    frame: np.ndarray,
    sample_rate_hz: float,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Return finite frequency/power vectors for one frame."""
    windowed = frame * np.hamming(len(frame))
    power = np.square(np.abs(np.fft.rfft(windowed)))
    freqs = np.fft.rfftfreq(len(frame), d=1.0 / sample_rate_hz)
    if not np.any(power > 0) or not np.all(np.isfinite(power)):
        return None
    return freqs, power


def _band_power(freqs: np.ndarray, power: np.ndarray, low_hz: float, high_hz: float) -> float:
    mask = (freqs >= low_hz) & (freqs <= high_hz)
    if not np.any(mask):
        return 0.0
    return float(np.sum(power[mask]))


def _band_flatness(freqs: np.ndarray, power: np.ndarray) -> float:
    band = power[(freqs >= MOMENT_BAND_LOW_HZ) & (freqs <= MOMENT_BAND_HIGH_HZ)]
    if np.any(band <= 0):
        return 0.0
    return float(np.exp(np.mean(np.log(band))) / np.mean(band))


def sibilant_spectral_moments(
    freqs: np.ndarray,
    power: np.ndarray,
    low_hz: float,
    high_hz: float,
) -> tuple[float, float, float, float] | None:
    """Return CoG, spread, skewness, and kurtosis for a frequency band."""
    mask = (freqs >= low_hz) & (freqs <= high_hz)
    if not np.any(mask):
        return None
    band_power = power[mask]
    total = float(np.sum(band_power))
    if total <= 0 or not isfinite(total):
        return None
    band_freqs = freqs[mask]
    cog = float(np.sum(band_freqs * band_power) / total)
    if not isfinite(cog):
        return None
    centered = band_freqs - cog
    variance = float(np.sum(np.square(centered) * band_power) / total)
    if variance <= 0 or not isfinite(variance):
        return None
    spread = float(np.sqrt(variance))
    skewness = float(np.sum(np.power(centered / spread, 3) * band_power) / total)
    kurtosis = float(np.sum(np.power(centered / spread, 4) * band_power) / total)
    if not all(isfinite(v) for v in (spread, skewness, kurtosis)):
        return None
    return cog, spread, skewness, kurtosis


def build_sibilant_frame_view(
    frame: np.ndarray,
    sample_rate_hz: float,
    *,
    start_time_s: float,
) -> SibilantFrameSpectralView | None:
    """Build the reusable spectral view for one candidate frame."""
    nyquist_hz = sample_rate_hz / 2.0
    high_band_high_hz = min(HIGH_BAND_HIGH_HZ, nyquist_hz)
    moment_band_high_hz = min(MOMENT_BAND_HIGH_HZ, nyquist_hz)
    if high_band_high_hz <= HIGH_BAND_LOW_HZ or moment_band_high_hz <= MOMENT_BAND_LOW_HZ:
        return None

    view = sibilant_frame_frequency_view(frame, sample_rate_hz)
    if view is None:
        return None
    freqs, power = view
    # `not (x > 0)` also rejects NaN, which `x <= 0` lets through. A NaN
    # high_power would poison the streaming accumulator's monotonic peak
    # deque (`NaN <= x` is False for every x, so it could never be evicted)
    # and hold the relative-attenuation gate open until it aged out.
    high_power = _band_power(freqs, power, HIGH_BAND_LOW_HZ, high_band_high_hz)
    if not high_power > 0:
        return None
    total_power = _band_power(freqs, power, 0.0, nyquist_hz)
    if not total_power > 0:
        return None

    duration_s = len(frame) / sample_rate_hz
    return SibilantFrameSpectralView(
        start_time=start_time_s,
        end_time=start_time_s + duration_s,
        center_time=start_time_s + (duration_s / 2.0),
        freqs=freqs,
        power=power,
        high_power=high_power,
        total_power=total_power,
        zero_crossing_rate=_zero_crossing_rate(frame, sample_rate_hz),
    )


def decide_sibilant_candidate_frame(
    view: SibilantFrameSpectralView,
    *,
    peak_high_power: float,
    voiced_times: np.ndarray,
) -> SibilantCandidateFrame | None:
    """Apply the heuristic candidate decision to one frame spectral view."""
    if peak_high_power <= 0:
        return None
    if is_near_voiced_time(view.center_time, voiced_times, tolerance_s=0.015):
        return None

    high_ratio = view.high_power / view.total_power
    high_db_relative = 10.0 * np.log10(view.high_power / peak_high_power)
    moments = sibilant_spectral_moments(
        view.freqs,
        view.power,
        MOMENT_BAND_LOW_HZ,
        MOMENT_BAND_HIGH_HZ,
    )
    if moments is None:
        return None
    cog, spread, skewness, kurtosis = moments
    if high_ratio < MIN_HIGH_BAND_RATIO:
        return None
    if _band_flatness(view.freqs, view.power) > MAX_MOMENT_BAND_FLATNESS:
        return None
    if high_db_relative < MIN_RELATIVE_HIGH_BAND_DB:
        return None
    if view.zero_crossing_rate < MIN_ZERO_CROSSING_RATE:
        return None
    return SibilantCandidateFrame(
        start_time=view.start_time,
        end_time=view.end_time,
        center_time=view.center_time,
        center_of_gravity_hz=cog,
        spread_hz=spread,
        skewness=skewness,
        kurtosis=kurtosis,
        high_band_ratio=high_ratio,
        high_band_db_relative=float(high_db_relative),
        zero_crossing_rate=view.zero_crossing_rate,
    )


def detect_sibilant_candidate_frames(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
) -> list[SibilantCandidateFrame]:
    """Return candidate frames for the batch energy detector."""
    sound = preprocess_audio(sound)
    sample_rate_hz = float(sound.sampling_frequency)
    if sample_rate_hz < MIN_SAMPLE_RATE_HZ:
        return []

    samples = _mono_samples(sound)
    if len(samples) == 0:
        return []

    frame_size = max(1, round(FRAME_DURATION_S * sample_rate_hz))
    hop_size = max(1, round(HOP_DURATION_S * sample_rate_hz))
    if len(samples) < frame_size:
        return []

    frame_views: list[SibilantFrameSpectralView] = []
    for start in range(0, len(samples) - frame_size + 1, hop_size):
        frame = samples[start : start + frame_size]
        view = build_sibilant_frame_view(
            frame,
            sample_rate_hz,
            start_time_s=start / sample_rate_hz,
        )
        if view is None:
            continue
        frame_views.append(view)

    if not frame_views:
        return []
    peak_high_power = max(view.high_power for view in frame_views)
    if peak_high_power <= 0:
        return []

    candidates: list[SibilantCandidateFrame] = []
    for view in frame_views:
        candidate = decide_sibilant_candidate_frame(
            view,
            peak_high_power=peak_high_power,
            voiced_times=voiced_info.voiced_times,
        )
        if candidate is not None:
            candidates.append(candidate)

    return candidates


def merge_sibilant_candidate_frames(
    frames: list[SibilantCandidateFrame],
) -> list[tuple[SibilantCandidateFrame, ...]]:
    """Merge candidate frames across small gaps."""
    if not frames:
        return []

    ordered = sorted(frames, key=lambda frame: frame.start_time)
    groups: list[list[SibilantCandidateFrame]] = [[ordered[0]]]
    for frame in ordered[1:]:
        previous = groups[-1][-1]
        if frame.start_time - previous.end_time <= MAX_SEGMENT_GAP_S + 1e-9:
            groups[-1].append(frame)
        else:
            groups.append([frame])
    return [tuple(group) for group in groups]


def form_sibilant_segments(
    frames: list[SibilantCandidateFrame],
) -> list[SibilantSegment]:
    """Form accepted sibilant segments from candidate frames."""
    segments: list[SibilantSegment] = []
    for group in merge_sibilant_candidate_frames(frames):
        start_time = group[0].start_time
        end_time = group[-1].end_time
        duration = end_time - start_time
        if duration < MIN_SEGMENT_DURATION_S:
            continue

        median_cog = float(np.median([frame.center_of_gravity_hz for frame in group]))
        if median_cog < MIN_SIBILANT_COG_HZ:
            continue

        segments.append(
            SibilantSegment(
                start_time=start_time,
                end_time=end_time,
                frames=group,
            )
        )
    return segments


def _segment_median(segment: SibilantSegment, attr: str) -> float:
    return float(np.median([getattr(frame, attr) for frame in segment.frames]))


def aggregate_sibilant_segments(
    segments: list[SibilantSegment],
    *,
    method: SibilantMethodName,
) -> SibilantResult | None:
    """Aggregate per-segment spectral moments into a ``SibilantResult``."""
    if not segments:
        return None

    center_of_gravity_hz = float(
        np.median([_segment_median(segment, "center_of_gravity_hz") for segment in segments])
    )
    spread_hz = float(np.median([_segment_median(segment, "spread_hz") for segment in segments]))
    skewness = float(np.median([_segment_median(segment, "skewness") for segment in segments]))
    kurtosis = float(np.median([_segment_median(segment, "kurtosis") for segment in segments]))
    total_duration_s = float(sum(segment.duration for segment in segments))
    if not all(
        isfinite(v)
        for v in (
            center_of_gravity_hz,
            spread_hz,
            skewness,
            kurtosis,
            total_duration_s,
        )
    ):
        return None

    return SibilantResult(
        center_of_gravity_hz=round(center_of_gravity_hz, 1),
        spread_hz=round(spread_hz, 1),
        skewness=round(skewness, 3),
        kurtosis=round(kurtosis, 3),
        segment_count=len(segments),
        total_duration_s=round(total_duration_s, 3),
        method=method,
    )


def extract_sibilant_moments(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
) -> SibilantResult | None:
    """Return aggregate heuristic sibilant-like fricative moments."""
    segments = form_sibilant_segments(detect_sibilant_candidate_frames(sound, voiced_info))
    return aggregate_sibilant_segments(segments, method="energy")


# When a transcript is available, we raise confidence above the
# heuristic's moderate cap by running the same spectral detector only
# inside words whose orthography suggests an /s/ or /z/ phone. This is
# a cheaper stand-in for phone-level forced alignment, not a replacement.

_SIBILANT_LETTERS: Final[frozenset[str]] = frozenset("sz")
_PALATAL_DIGRAPH: Final[str] = "sh"

WordGatedReason = Literal[
    "ok",
    "no_sibilant_words",
    "no_sibilant_phones",
    "no_frames_detected",
    "no_sibilant_frames_in_phones",
    "transcript_unavailable",
]


class WordGatedSibilantOutcome(NamedTuple):
    """Result plus a reason hint so the analyzer can map to evidence codes."""

    result: SibilantResult | None
    reason: WordGatedReason


def _is_sibilant_word(text: str) -> bool:
    """Return True when *text*'s orthography suggests /s/ or /z/.

    Narrow on purpose: accepts alphabetic words containing ``s`` or ``z``
    and rejects any word containing ``sh`` (conservatively covering
    English /ʃ/, including edge cases like "mishap"). Known false
    positives include words like "measure" (/ʒ/); known false negatives
    include soft ``c`` ("city" → /s/). The word-gated pipeline tolerates
    both because the spectral detector must still agree for a frame to
    contribute.
    """
    cleaned = "".join(ch for ch in text.lower() if ch.isalpha())
    if not cleaned or _PALATAL_DIGRAPH in cleaned:
        return False
    return any(ch in _SIBILANT_LETTERS for ch in cleaned)


def extract_sibilant_moments_word_gated(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    word_intervals: Sequence[TranscriptSegment],
) -> WordGatedSibilantOutcome:
    """Return sibilant moments computed only within candidate-word windows."""
    windows = [
        (segment.start, segment.end)
        for segment in word_intervals
        if segment.end > segment.start and _is_sibilant_word(segment.text)
    ]
    if not windows:
        return WordGatedSibilantOutcome(None, "no_sibilant_words")

    candidates = detect_sibilant_candidate_frames(sound, voiced_info)
    in_window = [
        frame
        for frame in candidates
        if any(start <= frame.center_time <= end for start, end in windows)
    ]
    segments = form_sibilant_segments(in_window)
    result = aggregate_sibilant_segments(segments, method="word_gated")
    if result is None:
        return WordGatedSibilantOutcome(None, "no_frames_detected")
    return WordGatedSibilantOutcome(result, "ok")


_SIBILANT_PHONE_LABELS: Final[frozenset[str]] = frozenset({"s", "z"})


def _is_sibilant_phone(label: str) -> bool:
    normalized = "".join(ch for ch in label.lower() if ch.isalpha())
    return normalized in _SIBILANT_PHONE_LABELS


def extract_sibilant_moments_phone_gated(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    phone_intervals: Sequence[PhoneSegment],
) -> WordGatedSibilantOutcome:
    """Return sibilant moments computed only within aligned /s z/ phones."""
    windows = [
        (segment.start, segment.end)
        for segment in phone_intervals
        if segment.end > segment.start and _is_sibilant_phone(segment.label)
    ]
    if not windows:
        return WordGatedSibilantOutcome(None, "no_sibilant_phones")

    candidates = detect_sibilant_candidate_frames(sound, voiced_info)
    in_window = [
        frame
        for frame in candidates
        if any(start <= frame.center_time <= end for start, end in windows)
    ]
    segments = form_sibilant_segments(in_window)
    result = aggregate_sibilant_segments(segments, method="phone_gated")
    if result is None:
        return WordGatedSibilantOutcome(None, "no_sibilant_frames_in_phones")
    return WordGatedSibilantOutcome(result, "ok")
