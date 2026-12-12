"""Corrected harmonic differences from the saved Burg fit and mono spectrum."""

from __future__ import annotations

from typing import Literal

import numpy as np
import parselmouth

from vocal_analyzer.engine.saved import BurgTrack, pcm
from vocal_analyzer.engine.saved_stage2 import stage2
from vocal_analyzer.models.results import VoiceQualityResult

HarmonicSkipReason = Literal["harmonics_invalid_pitch", "harmonics_above_nyquist"]


def harmonic_skip_reason(
    pitch_median_hz: float, sample_rate_hz: float
) -> HarmonicSkipReason | None:
    """Return why H1 and H2 cannot be measured at this median pitch, or None when they can.

    ``sample_rate_hz`` is the rate of the sound the spectrum is taken from,
    which after preprocessing can be lower than the file's own rate.
    """
    reason: HarmonicSkipReason | None = stage2("skip", pitch=pitch_median_hz, rate=sample_rate_hz)
    return reason


def extract_corrected_voice_quality(
    sound: parselmouth.Sound,
    *,
    pitch_median_hz: float,
    formant: BurgTrack | None,
    voiced_times: np.ndarray,
) -> VoiceQualityResult | None:
    if harmonic_skip_reason(pitch_median_hz, sound.sampling_frequency):
        return None

    def columns(bandwidth: bool) -> list[list[float]]:
        if formant is None:
            return []
        read = formant.get_bandwidth_at_time if bandwidth else formant.get_value_at_time
        return [[read(i, float(t)) for t in voiced_times] for i in (1, 2, 3)]

    samples, rate = pcm(sound)
    result = stage2(
        "harmonics",
        samples,
        rate=rate,
        pitch=pitch_median_hz,
        formants=columns(False),
        bandwidths=columns(True),
    )
    return VoiceQualityResult(**result) if result else None
