"""Saved harmonic-envelope scale on the regular pitch grid."""

import numpy as np
import parselmouth

from vocal_analyzer.engine.audio import PREPROCESS_TARGET_HZ, preprocess_audio
from vocal_analyzer.engine.pitch import PitchFrameTrack, extract_pitch_frame_track
from vocal_analyzer.engine.saved import core, pcm
from vocal_analyzer.models.resonance_scale import ResonanceScaleResult
from vocal_analyzer.models.results import AnalysisResult, MetricEvidence

HOP_S = 0.01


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


def measure_resonance_scale(
    sound: parselmouth.Sound, track: PitchFrameTrack
) -> ResonanceScaleResult | str:
    """Scale estimate of a sound, or the reason code when there is none."""
    if sound.sampling_frequency < PREPROCESS_TARGET_HZ:
        return "sample_rate_below_16khz"
    sound = preprocess_audio(sound)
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
