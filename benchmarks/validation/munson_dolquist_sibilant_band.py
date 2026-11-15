"""Sibilant moments of one Munson-Dolquist source at 16 kHz, 1-11 kHz and full band.

The 16 kHz values come through our analysis path. The wide-band values are the
engine's 1-11 kHz moments of the same accepted frames from the 44.1 kHz source, and
the full-band values measure those frames again from 1 kHz to Nyquist.
"""

from __future__ import annotations

import parselmouth

from benchmarks.run import analysis_config_for_corridor
from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.pitch import extract_pitch_frame_track, summarize_pitch_frame_track
from vocal_analyzer.engine.sibilants import (
    aggregate_sibilant_segments,
    detect_sibilant_candidate_frames,
    form_sibilant_segments,
    remeasure_sibilant_segments,
    wide_band_sibilant_moments,
)


def sibilant_band_moments(source: parselmouth.Sound) -> dict[str, object] | None:
    """Moments at 16 kHz through our path, and on the same frames at 1-11 kHz and full band."""
    config = analysis_config_for_corridor("off")
    sound = preprocess_audio(source)
    track = extract_pitch_frame_track(
        sound,
        pitch_floor=config.pitch_floor,
        pitch_ceiling=config.pitch_ceiling,
        adaptive=config.adaptive_pitch,
    )
    _, voiced_info = summarize_pitch_frame_track(track)
    segments = form_sibilant_segments(detect_sibilant_candidate_frames(sound, voiced_info))
    at_16k = aggregate_sibilant_segments(segments, method="energy")
    if at_16k is None:
        return None
    rate = float(source.sampling_frequency)
    wide = wide_band_sibilant_moments(segments, source)
    full = aggregate_sibilant_segments(
        remeasure_sibilant_segments(segments, source, high_hz=rate / 2.0), method="energy"
    )
    return {
        "segments": at_16k.segment_count,
        "cog_16k_hz": at_16k.center_of_gravity_hz,
        "spread_16k_hz": at_16k.spread_hz,
        "cog_wide_hz": None if wide is None else wide.center_of_gravity_hz,
        "spread_wide_hz": None if wide is None else wide.spread_hz,
        "cog_full_hz": None if full is None else full.center_of_gravity_hz,
        "spread_full_hz": None if full is None else full.spread_hz,
        "source_rate_hz": rate,
    }
