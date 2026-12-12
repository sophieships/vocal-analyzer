"""Corrected harmonic differences from the saved Burg fit and mono spectrum."""

from __future__ import annotations

from math import isfinite
from typing import Literal

import numpy as np
import parselmouth

from vocal_analyzer.engine.saved import BurgTrack, core, pcm
from vocal_analyzer.models.results import PreferredMetricName, VoiceQualityResult

HarmonicSkipReason = Literal["harmonics_invalid_pitch", "harmonics_above_nyquist"]


def harmonic_skip_reason(
    pitch_median_hz: float, sample_rate_hz: float
) -> HarmonicSkipReason | None:
    """Return why H1 and H2 cannot be measured at this median pitch, or None when they can.

    ``sample_rate_hz`` is the rate of the sound the spectrum is taken from,
    which after preprocessing can be lower than the file's own rate.
    """
    if not isfinite(pitch_median_hz) or pitch_median_hz <= 0:
        return "harmonics_invalid_pitch"
    if pitch_median_hz * 2.0 >= sample_rate_hz / 2.0:
        return "harmonics_above_nyquist"
    return None


def extract_corrected_voice_quality(
    sound: parselmouth.Sound,
    *,
    pitch_median_hz: float,
    formant: BurgTrack | None,
    voiced_times: np.ndarray,
) -> VoiceQualityResult | None:
    if harmonic_skip_reason(pitch_median_hz, sound.sampling_frequency):
        return None

    def medians(bandwidth: bool) -> list[float]:
        if formant is None:
            return []
        read = formant.get_bandwidth_at_time if bandwidth else formant.get_value_at_time
        values = []
        for i in (1, 2, 3):
            samples = [v for t in voiced_times if isfinite(v := read(i, float(t))) and v > 0]
            values.append(round(float(np.median(samples)), 1) if samples else np.nan)
        return values

    result = core.harmonics(*pcm(sound), pitch_median_hz, medians(False), medians(True))
    raw = result["raw_h1_h2_db"]
    corrected = result["corrected_h1_h2_db"]
    a3 = result["h1_a3_db"]
    suppressed = bool(result["raw_h1_h2_suppressed_at_high_f0"])
    preferred: PreferredMetricName | None = None
    if a3 is not None:
        preferred = "h1_a3"
    elif corrected is not None:
        preferred = "corrected_h1_h2"
    elif raw is None:
        return None
    elif not suppressed:
        preferred = "raw_h1_h2"
    return VoiceQualityResult(
        raw_h1_h2_db=raw,
        corrected_h1_h2_db=corrected,
        h1_a3_db=a3,
        preferred_metric=preferred,
        raw_h1_h2_suppressed_at_high_f0=suppressed,
    )
