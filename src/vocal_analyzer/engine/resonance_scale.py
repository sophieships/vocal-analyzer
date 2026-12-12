"""Saved harmonic-envelope scale on the regular pitch grid."""

import parselmouth

from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.pitch import PitchFrameTrack, extract_pitch_frame_track
from vocal_analyzer.engine.saved import core, pcm
from vocal_analyzer.engine.saved_stage2 import stage2
from vocal_analyzer.models.resonance_scale import ResonanceScaleResult
from vocal_analyzer.models.results import AnalysisResult, MetricEvidence

HOP_S = 0.01


def _regular_track(sound: parselmouth.Sound, track: PitchFrameTrack) -> PitchFrameTrack:
    times = track.times_s
    hop = float(times[1] - times[0]) if len(times) > 1 else None
    if not stage2("scale_grid", hop=hop):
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
    skip: str | None = stage2("scale_skip", rate=sound.sampling_frequency)
    if skip:
        return skip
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
