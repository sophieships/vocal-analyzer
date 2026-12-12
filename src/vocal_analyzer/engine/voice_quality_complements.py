"""The complement voice-quality measures an analysis adds after H1-H2.

CPPS, the LTAS measures and jitter/shimmer validate their own inputs, so each
fills its field even when the harmonic extraction was skipped or failed.
"""

from __future__ import annotations

import parselmouth

from vocal_analyzer.engine.pitch import PitchFrameTrack
from vocal_analyzer.engine.saved_stage2 import stage2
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
    track: PitchFrameTrack,
) -> VoiceQualityResult | None:
    """Return ``harmonic`` with the complement measures filled in.

    Returns ``None`` when there is no harmonic result and every complement
    measure is missing too.
    """
    cpps_db = extract_cpps(sound)
    ltas = extract_ltas_measures(sound)
    if ltas is not None:
        audio_info.effective_bandwidth_hz = ltas.effective_bandwidth_hz
    data = stage2(
        "complements",
        harmonic=harmonic,
        cpps={"cpps_db": cpps_db},
        ltas=ltas,
        perturbation=extract_perturbation_measures(sound, track),
    )
    return VoiceQualityResult(**data) if data is not None else None
