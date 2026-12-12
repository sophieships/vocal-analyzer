"""The complement voice-quality measures an analysis adds after H1-H2.

CPPS, the LTAS measures and jitter/shimmer validate their own inputs, so each
fills its field even when the harmonic extraction was skipped or failed.
"""

from __future__ import annotations

from dataclasses import replace

import parselmouth

from vocal_analyzer.engine.voice_quality import (
    extract_cpps,
    extract_ltas_measures,
    extract_perturbation_measures,
)
from vocal_analyzer.models.results import AudioInfo, VoiceQualityResult


def add_complement_measures(
    sound: parselmouth.Sound,
    harmonic: VoiceQualityResult | None,
    *,
    audio_info: AudioInfo,
    pitch_floor_hz: float,
    pitch_ceiling_hz: float,
) -> VoiceQualityResult | None:
    """Return ``harmonic`` with the complement measures filled in.

    Returns ``None`` when there is no harmonic result and every complement
    measure is missing too.
    """
    voice_quality = harmonic or VoiceQualityResult()
    cpps_db = extract_cpps(sound)
    if cpps_db is not None:
        voice_quality = replace(voice_quality, cpps_db=cpps_db)
    ltas_measures = extract_ltas_measures(sound)
    if ltas_measures is not None:
        audio_info.effective_bandwidth_hz = ltas_measures.effective_bandwidth_hz
        voice_quality = replace(
            voice_quality,
            alpha_ratio_db=ltas_measures.alpha_ratio_db,
            hammarberg_index_db=ltas_measures.hammarberg_index_db,
            spectral_slope_db_per_oct=ltas_measures.spectral_slope_db_per_oct,
        )
    perturbation_measures = extract_perturbation_measures(
        sound,
        pitch_floor_hz=pitch_floor_hz,
        pitch_ceiling_hz=pitch_ceiling_hz,
    )
    if perturbation_measures is not None:
        voice_quality = replace(
            voice_quality,
            jitter_local_percent=perturbation_measures.jitter_local_percent,
            shimmer_local_percent=perturbation_measures.shimmer_local_percent,
        )
    if harmonic is None and all(
        value is None
        for value in (
            voice_quality.cpps_db,
            voice_quality.alpha_ratio_db,
            voice_quality.hammarberg_index_db,
            voice_quality.spectral_slope_db_per_oct,
            voice_quality.jitter_local_percent,
            voice_quality.shimmer_local_percent,
        )
    ):
        return None
    return voice_quality
