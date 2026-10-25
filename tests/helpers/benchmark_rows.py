"""Benchmark result rows and run files for comparison tests."""

from __future__ import annotations

import json
from pathlib import Path


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def benchmark_row(
    entry_id: str,
    *,
    analysis_path: str | None = None,
    audio_path: str | None = None,
    timestamp: str = "2026-03-30T23:10:25.817812+00:00",
    pitch_mean: float = 120.0,
    pitch_median: float = 118.0,
    pitch_min: float = 90.0,
    pitch_max: float = 180.0,
    pitch_std: float = 20.0,
    pitch_std_semitones: float | None = 3.2,
    pitch_range: float = 90.0,
    percentage_voiced: float = 0.8,
    f1: float = 600.0,
    f2: float = 1500.0,
    f3: float = 2500.0,
    f4: float | None = 3500.0,
    formant_ceiling_hz: float | None = 5250.0,
    formant_dispersion_hz: float | None = 1125.0,
    vtl_cm: float | None = 15.56,
    hnr: float = 15.0,
    intensity_mean_db: float | None = 70.0,
    spectral_tilt: float | None = 2.5,
    include_sibilants: bool = False,
    pitch_label: str = "androgynous",
    formant_dispersion_label: str = "androgynous",
    include_per_vowel: bool = False,
    per_vowel_f1: float | None = None,
    per_vowel_f2: float | None = None,
    per_vowel_f3: float | None = None,
    tags: tuple[str, ...] = (),
    relation_group: str | None = None,
    relation_role: str | None = None,
) -> dict[str, object]:
    formants: dict[str, object] = {
        "f1_median": f1,
        "f2_median": f2,
        "f3_median": f3,
        "num_voiced_frames": 100,
        "available_modes": ["whole_recording"],
        "whole_recording": {
            "f1_median": f1,
            "f2_median": f2,
            "f3_median": f3,
            "num_voiced_frames": 100,
        },
    }
    classifications = {
        "pitch": pitch_label,
    }
    if f4 is not None:
        formants["f4_median"] = f4
        formants["whole_recording"]["f4_median"] = f4
    if formant_ceiling_hz is not None:
        formants["formant_ceiling_hz"] = formant_ceiling_hz
        formants["whole_recording"]["formant_ceiling_hz"] = formant_ceiling_hz
    if formant_dispersion_hz is not None:
        formants["formant_dispersion_hz"] = formant_dispersion_hz
        formants["whole_recording"]["formant_dispersion_hz"] = formant_dispersion_hz
        classifications["formant_dispersion"] = formant_dispersion_label
    if vtl_cm is not None:
        formants["vtl_cm"] = vtl_cm
        formants["whole_recording"]["vtl_cm"] = vtl_cm
    if include_per_vowel:
        formants["available_modes"] = ["whole_recording", "per_vowel"]
        formants["per_vowel"] = {
            "aggregate": {
                "f1_median": per_vowel_f1 if per_vowel_f1 is not None else f1,
                "f2_median": per_vowel_f2 if per_vowel_f2 is not None else f2,
                "f3_median": per_vowel_f3 if per_vowel_f3 is not None else f3,
            },
        }

    pitch_payload = {
        "mean": pitch_mean,
        "median": pitch_median,
        "min": pitch_min,
        "max": pitch_max,
        "std_dev": pitch_std,
        "range": pitch_range,
        "percentage_voiced": percentage_voiced,
    }
    if pitch_std_semitones is not None:
        pitch_payload["std_dev_semitones"] = pitch_std_semitones
    return {
        "entry_id": entry_id,
        "dataset": "public_seed",
        "bucket": "regression_baseline",
        "speaker_id": "speaker-1",
        "source_kind": "public",
        "analysis_path": analysis_path or f"/tmp/{entry_id}.wav",
        "analysis_modes": formants["available_modes"],
        "metadata": {
            "tags": list(tags),
            "relation_group": relation_group,
            "relation_role": relation_role,
        },
        "result": {
            "audio_info": {
                "duration_seconds": 1.0,
                "file_path": audio_path or f"/tmp/{entry_id}.wav",
                "num_channels": 1,
                "sample_rate": 44_100,
            },
            "formants": formants,
            "harmonicity": {
                "mean_hnr_db": hnr,
            },
            **(
                {"intensity": {"mean_db": intensity_mean_db}}
                if intensity_mean_db is not None
                else {}
            ),
            "pitch": pitch_payload,
            **(
                {
                    "voice_quality": {
                        "raw_h1_h2_db": spectral_tilt,
                        "corrected_h1_h2_db": round(spectral_tilt - 0.5, 2),
                        "h1_a3_db": round(spectral_tilt - 1.0, 2),
                        "preferred_metric": "h1_a3",
                    }
                }
                if spectral_tilt is not None
                else {}
            ),
            **({"spectral_tilt": spectral_tilt} if spectral_tilt is not None else {}),
            **(
                {
                    "sibilants": {
                        "center_of_gravity_hz": 7200.0,
                        "spread_hz": 900.0,
                        "skewness": 0.3,
                        "kurtosis": 2.8,
                        "segment_count": 4,
                        "total_duration_s": 0.32,
                        "method": "energy",
                    }
                }
                if include_sibilants
                else {}
            ),
            "timestamp": timestamp,
        },
        "classifications": classifications,
        "summary": "summary",
        "insight_count": 1,
    }
