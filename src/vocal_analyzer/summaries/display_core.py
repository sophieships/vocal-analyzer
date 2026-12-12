"""Inputs to the shared native and WebAssembly reading presenter."""

from __future__ import annotations

import json
import re
import sys
from typing import Any, Final

import numpy as np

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


# Shared with the browser so raw audio metadata and vowel detail never enter the core.
DISPLAY_FIELDS = {
    "audio_info": "duration_seconds sample_rate",
    "pitch": """median range percentage_voiced p5_hz p95_hz iqr_hz
        std_dev_semitones pitch_dynamism_quotient""",
    "harmonicity": "mean_hnr_db",
    "f0_tilt_coherence": "score classification",
    "sibilants": """center_of_gravity_hz spread_hz skewness kurtosis method
        segment_count total_duration_s""",
    "resonance_scale": "scale interval_low interval_high voiced_s fit_rms_db template_variety",
    "speaker_similarity": """cosine_similarity reference_name embedding_model_name
        embedding_model_version reference_model_name
        reference_model_version""",
    "voice_quality_perception": """severity roughness breathiness strain uncertainty_mae
        model_name model_version evidence_status""",
    "voice_quality": """preferred_metric raw_h1_h2_suppressed_at_high_f0
        correction_failed raw_h1_h2_db corrected_h1_h2_db h1_a3_db
        cpps_db alpha_ratio_db hammarberg_index_db
        spectral_slope_db_per_oct jitter_local_percent
        shimmer_local_percent""",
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

    payload = json.dumps(dict(action=action, **fields), ensure_ascii=False, default=np.generic.item)
    return json.loads(run(re.sub(r"[\ud800-\udfff]", "\ufffd", payload)))


def display_result(
    result: AnalysisResult,
    profile: VoiceGoalProfile,
    action: str,
    *,
    show_classification: bool = True,
) -> Any:
    per = result.formants.per_vowel
    whole = result.formants.whole_recording
    analysis: dict[str, object] = {
        key: {name: getattr(block, name) for name in names.split()}
        for key, names in DISPLAY_FIELDS.items()
        if (block := getattr(result, key)) is not None
    }
    if per:
        analysis["per_vowel"] = (
            vars(per.evidence)
            if per.evidence
            else dict(
                segment_count=len(per.vowel_segments),
                vowel_class_count=len(per.vowel_summaries),
                legacy=True,
            )
        )
    analysis.update(
        whole_recording=vars(whole) if whole else None,
        analysis_method_version=result.analysis_method_version,
        measurement_warnings=result.measurement_warnings,
        metric_evidence={k: vars(v) for k, v in result.metric_evidence.items()},
    )
    return presentation(
        action,
        analysis=analysis,
        catalog=display_catalog(profile),
        profile={
            "target_bands": {key: vars(band) for key, band in profile.target_bands.items()},
            "target_directions": dict(profile.target_directions),
            "classify_metrics": sorted(profile.classify_metrics) if show_classification else [],
        },
    )
