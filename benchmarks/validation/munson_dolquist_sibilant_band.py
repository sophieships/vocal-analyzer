"""Sibilant moments of one Munson-Dolquist source at 16 kHz and at the source's full band.

The 16 kHz values come through our analysis path; the full-band values are computed
again on the same accepted frames from the 44.1 kHz source, from 1 kHz to Nyquist.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import parselmouth

from benchmarks.run import analysis_config_for_corridor
from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.pitch import extract_pitch_frame_track, summarize_pitch_frame_track
from vocal_analyzer.engine.sibilants import (
    FRAME_DURATION_S,
    MOMENT_BAND_LOW_HZ,
    SibilantSegment,
    aggregate_sibilant_segments,
    detect_sibilant_candidate_frames,
    form_sibilant_segments,
    sibilant_frame_frequency_view,
    sibilant_spectral_moments,
)


def sibilant_band_moments(source: parselmouth.Sound) -> dict[str, object] | None:
    """Moments at 16 kHz through our path, and on the same frames at the source's full band."""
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
    samples = np.asarray(source.values, dtype=float).mean(axis=0)
    frame_size = round(FRAME_DURATION_S * rate)
    full_segments: list[SibilantSegment] = []
    for segment in segments:
        frames = []
        for frame in segment.frames:
            start = round(frame.start_time * rate)
            view = sibilant_frame_frequency_view(samples[start : start + frame_size], rate)
            moments = (
                None
                if view is None
                else sibilant_spectral_moments(*view, MOMENT_BAND_LOW_HZ, rate / 2.0)
            )
            if moments is not None:
                cog, spread_hz, skewness, kurtosis = moments
                frames.append(
                    replace(
                        frame,
                        center_of_gravity_hz=cog,
                        spread_hz=spread_hz,
                        skewness=skewness,
                        kurtosis=kurtosis,
                    )
                )
        if frames:
            full_segments.append(replace(segment, frames=tuple(frames)))
    full = aggregate_sibilant_segments(full_segments, method="energy")
    return {
        "segments": at_16k.segment_count,
        "cog_16k_hz": at_16k.center_of_gravity_hz,
        "spread_16k_hz": at_16k.spread_hz,
        "cog_full_hz": None if full is None else full.center_of_gravity_hz,
        "spread_full_hz": None if full is None else full.spread_hz,
        "source_rate_hz": rate,
    }
