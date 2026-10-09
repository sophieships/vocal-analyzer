"""F0/spectral-tilt position coherence.

Descriptive cue: how closely does the speaker's median F0 position within
the active profile's pitch bands match their spectral-tilt position within
the spectral_tilt bands? Each position is linear, from 0 at the bottom of
the masculine band to 1 at the top of the feminine band, clamped to 0-1
(``MetricRanges.position``).

Works under every built-in profile today, including tracking-only:
the positions need only the bands already attached to each profile.
A profile that omits the ``spectral_tilt`` band short-circuits to
``None`` instead of raising.

The classification ladder is intentionally narrow (matched / neutral /
divergent) and corresponds to a fixed score range so consumers don't
have to interpret raw percentages.
"""

from __future__ import annotations

from vocal_analyzer.models.profiles import (
    PITCH_METRIC,
    SPECTRAL_TILT_METRIC,
    VoiceGoalProfile,
)
from vocal_analyzer.models.results import (
    F0TiltCoherence,
    F0TiltCoherenceClass,
    PitchResult,
    VoiceQualityResult,
)

_MATCHED_THRESHOLD = 0.7
_DIVERGENT_THRESHOLD = 0.3


def _select_tilt_value(voice_quality: VoiceQualityResult) -> float | None:
    """Prefer corrected H1*-H2*; fall back to raw H1-H2 only when usable.

    Skip the raw fallback when ``raw_h1_h2_suppressed_at_high_f0`` is set
    — the extractor has already flagged that raw value as unreliable at
    high F0, and feeding it into coherence would silently contradict the
    suppression contract honoured elsewhere (e.g. ``preferred_h1_h2_db``).
    """
    if voice_quality.corrected_h1_h2_db is not None:
        return voice_quality.corrected_h1_h2_db
    if voice_quality.raw_h1_h2_suppressed_at_high_f0:
        return None
    return voice_quality.raw_h1_h2_db


def compute_f0_tilt_coherence(
    pitch: PitchResult,
    voice_quality: VoiceQualityResult | None,
    profile: VoiceGoalProfile,
) -> F0TiltCoherence | None:
    """Return the F0/spectral-tilt coherence record, or None if input is missing.

    Returns ``None`` when:
      - ``voice_quality`` is None;
      - both ``corrected_h1_h2_db`` and ``raw_h1_h2_db`` are None;
      - the profile lacks ``"pitch"`` or ``"spectral_tilt"`` band data
        (defensive — every built-in profile carries both today).

    Score = ``1 - abs(pitch_pos - tilt_pos)`` where ``*_pos`` is the
    band's ``MetricRanges.position()`` (clamped to 0-1). Classification
    follows the ladder ``matched`` (>= 0.7), ``divergent`` (<= 0.3),
    ``neutral`` otherwise.
    """
    if voice_quality is None:
        return None
    tilt_value = _select_tilt_value(voice_quality)
    if tilt_value is None:
        return None
    pitch_band = profile.metric_targets.get(PITCH_METRIC)
    tilt_band = profile.metric_targets.get(SPECTRAL_TILT_METRIC)
    if pitch_band is None or tilt_band is None:
        return None

    pitch_pos = pitch_band.position(pitch.median)
    tilt_pos = tilt_band.position(tilt_value)
    score = 1.0 - abs(pitch_pos - tilt_pos)
    classification: F0TiltCoherenceClass
    if score >= _MATCHED_THRESHOLD:
        classification = "matched"
    elif score <= _DIVERGENT_THRESHOLD:
        classification = "divergent"
    else:
        classification = "neutral"
    return F0TiltCoherence(score=score, classification=classification)
