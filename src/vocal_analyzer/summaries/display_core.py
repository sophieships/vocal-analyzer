"""Inputs to the shared native and WebAssembly reading presenter."""

from __future__ import annotations

import json
import sys
from typing import Any, Final

from vocal_analyzer.engine.constants import (
    LOW_SAMPLE_RATE_SKIP_HZ,
    RECORDING_QUALITY_WARNING_OPENINGS,
)
from vocal_analyzer.models.acoustics import HIGH_F0_SUPPRESSION_HZ
from vocal_analyzer.models.profiles import VoiceGoalProfile
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.evidence_tiers import DISPLAY_METRIC_PATHS
from vocal_analyzer.summaries.short_labels import metric_short_label

REASON_DISPLAY: Final[dict[str, str]] = {
    "low_snr": "low SNR",
    "low_effective_bandwidth": "effective bandwidth at or below 4 kHz",
    "high_f0_burg_instability": "high F0 above 200 Hz",
    "source_filter_coupling": "F0 close to F1",
    "sample_rate_below_16khz": "sample rate below 16 kHz",
    "insufficient_usable_formants": "fewer than 3 usable formants",
    "high_f0_suppression": "high F0 above the suppression threshold",
    "correction_failed": "H1-H2 correction fell back",
    "voice_quality_extraction_failed": "voice-quality extraction failed",
    "harmonics_invalid_pitch": "no usable median pitch for H1-H2",
    "harmonics_above_nyquist": "pitch too high for H1-H2 at this sample rate",
    "model_not_installed": "speaker model not installed",
    "incompatible_model": "model trained on other measurement methods",
    "too_few_voiced_frames": "under 3 seconds of usable voiced speech",
    "scale_out_of_range": "outside the estimator's shift range",
    "too_little_sound_variety": "not enough speech variety (e.g. a sustained vowel)",
    "competing_scale_minimum": "ambiguous spectral match",
}


# A scalar display reads the same field as its evidence and method stamp.
# Lists retain the report order across serialized catalogs.
SCALAR_GROUPS: Final = {
    "expressiveness": [("pitch_expressiveness", "Pitch Expressiveness", "ST", 1)],
    "dynamism": [("pitch_dynamism_quotient", "Pitch Dynamism Quotient", "", 3)],
    "length": [("vtl_cm", metric_short_label("vtl_cm"), "cm", 2)],
    "voice_quality": [
        ("cpps_db", "CPPS (Vocal Clarity)", "dB", 1),
        ("alpha_ratio", "Alpha Ratio (LTAS)", "dB", 1),
        ("hammarberg_index", "Hammarberg Index", "dB", 1),
        ("spectral_slope", "Spectral Slope", "dB/oct", 1),
        ("jitter_local", "Local Jitter", "%", 3),
        ("shimmer_local", "Local Shimmer", "%", 3),
    ],
    "sibilants": [
        ("sibilant_spread", "Sibilant spectral spread", "Hz", 0),
        ("sibilant_skewness", "Sibilant spectral skewness", "", 3),
        ("sibilant_kurtosis", "Sibilant spectral kurtosis", "", 3),
    ],
    "formants": [
        ("f1_median", "F1 median", "Hz", 1),
        ("f2_median", "F2 median", "Hz", 1),
        ("f3_median", "F3 median", "Hz", 1),
        ("f4_median", "F4 median", "Hz", 1),
        ("formant_ceiling_hz", "Formant ceiling", "Hz", 0),
        ("num_voiced_frames", "Voiced frames", "", 0),
    ],
}


def display_catalog(profile: VoiceGoalProfile) -> dict[str, Any]:
    return {
        "high_f0": HIGH_F0_SUPPRESSION_HZ,
        "minimum_rate": LOW_SAMPLE_RATE_SKIP_HZ,
        "warning_openings": dict(RECORDING_QUALITY_WARNING_OPENINGS),
        "ranges": {key: vars(bands.androgynous) for key, bands in profile.metric_targets.items()},
        "reasons": REASON_DISPLAY,
        "scalars": {
            group: [
                {
                    "key": key,
                    "label": label,
                    "field": DISPLAY_METRIC_PATHS[key][0].split(".")[-1],
                    "unit": unit,
                    "digits": digits,
                }
                for key, label, unit, digits in measures
            ]
            for group, measures in SCALAR_GROUPS.items()
        },
    }


def presentation(action: str, **fields: object) -> Any:
    if sys.platform == "emscripten":
        from __main__ import _presentation_json as run
    else:
        from vocal_analyzer_core import presentation_json as run

    return json.loads(run(json.dumps({"action": action, **fields})))


def display_result(
    result: AnalysisResult,
    profile: VoiceGoalProfile,
    action: str,
    *,
    show_classification: bool = True,
) -> Any:
    return presentation(
        action,
        analysis=result.to_dict(),
        catalog=display_catalog(profile),
        profile={
            "target_bands": {key: vars(band) for key, band in profile.target_bands.items()},
            "target_directions": dict(profile.target_directions),
            "classify_metrics": sorted(profile.classify_metrics) if show_classification else [],
        },
    )
