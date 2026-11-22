from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import cast

import pytest

from benchmarks.models import BenchmarkResultRow
from benchmarks.perception.pvqd_voice_quality import (
    PVQD_PERCEPTION_MODEL_SCHEMA_VERSION,
    PVQD_VOICE_QUALITY_TARGET_NAMES,
    assert_perception_gates_pass,
    build_feature_target_table,
    perception_gate_summary,
    train_pvqd_voice_quality_model,
)
from benchmarks.validation.pvqd import PVQDVoiceQualityTargets
from vocal_analyzer.perception.features import FEATURE_NAMES

FIXTURE = Path("tests/fixtures/perception_analysis_result.json")


def _analysis_payload(
    file_id: str,
    *,
    correction_failed: bool = False,
    analysis_method_version: dict[str, str] | None = None,
) -> dict[str, object]:
    payload = deepcopy(json.loads(FIXTURE.read_text()))
    if analysis_method_version is not None:
        payload["analysis_method_version"] = analysis_method_version
    offset = int("".join(character for character in file_id if character.isdigit()))
    pitch = cast(dict[str, object], payload["pitch"])
    pitch["mean"] = 170.0 + offset
    pitch["median"] = 168.0 + offset
    pitch["min"] = 130.0 + offset
    pitch["max"] = 210.0 + offset
    if correction_failed:
        voice_quality = cast(dict[str, object], payload["voice_quality"])
        voice_quality["correction_failed"] = True
    return payload


def _row(
    file_id: str,
    *,
    wav_file_id: str | None = None,
    correction_failed: bool = False,
    analysis_method_version: dict[str, str] | None = None,
) -> BenchmarkResultRow:
    source_file_id = wav_file_id or file_id
    return cast(
        BenchmarkResultRow,
        {
            "entry_id": f"pvqd-{file_id.lower()}-enss",
            "dataset": "pvqd",
            "bucket": "pvqd_rated_natural_speech",
            "speaker_id": file_id,
            "source_kind": "public",
            "analysis_path": f"/tmp/{file_id}.wav",
            "analysis_modes": ["whole_recording"],
            "metadata": {
                "entry_id": f"pvqd-{file_id.lower()}-enss",
                "dataset": "pvqd",
                "archive_key": "pvqd_v4",
                "source_name": f"{source_file_id} ENSS.wav",
                "speaker_id": file_id,
                "language": "en",
                "bucket": "pvqd_rated_natural_speech",
                "expected_stressor": "rated connected speech",
                "tags": ["pvqd", "human_rated"],
                "relation_group": None,
                "relation_role": None,
                "license_note": "PVQD CC-BY-4.0; attribution required",
                "reference_source": {
                    "kind": "mendeley_public_file",
                    "filename": f"{source_file_id} ENSS.wav",
                    "rating_file_id": file_id,
                },
            },
            "result": _analysis_payload(
                file_id,
                correction_failed=correction_failed,
                analysis_method_version=analysis_method_version,
            ),
            "classifications": {},
            "summary": "summary",
            "insight_count": 1,
        },
    )


def _target(file_id: str, base: float) -> PVQDVoiceQualityTargets:
    return PVQDVoiceQualityTargets(
        file_id=file_id,
        severity=base,
        roughness=base + 1.0,
        breathiness=base + 2.0,
        strain=base + 3.0,
    )


def test_build_feature_target_table_aligns_rows_to_pvqd_targets() -> None:
    rows = (_row("BL01"), _row("BL02"))
    targets = (_target("BL01", 10.0), _target("BL02", 20.0))

    table = build_feature_target_table(rows, targets)

    assert table.file_ids == ("BL01", "BL02")
    assert table.feature_names == FEATURE_NAMES
    assert table.target_names == PVQD_VOICE_QUALITY_TARGET_NAMES
    assert table.features.shape == (2, len(FEATURE_NAMES))
    assert table.targets.tolist() == [
        [10.0, 11.0, 12.0, 13.0],
        [20.0, 21.0, 22.0, 23.0],
    ]


def test_build_feature_target_table_rejects_missing_targets() -> None:
    with pytest.raises(ValueError, match="Missing PVQD CAPE-V targets"):
        build_feature_target_table((_row("BL01"),), (_target("BL02", 20.0),))


def test_build_feature_target_table_prefers_rating_file_id_alias() -> None:
    table = build_feature_target_table(
        (_row("ST1001", wav_file_id="SJ1001"),),
        (_target("ST1001", 10.0),),
    )

    assert table.file_ids == ("ST1001",)


def test_build_feature_target_table_carries_correction_failed_provenance() -> None:
    rows = (
        _row("BL01", correction_failed=True),
        _row("BL02", correction_failed=False),
    )
    targets = (_target("BL01", 10.0), _target("BL02", 20.0))

    table = build_feature_target_table(rows, targets)

    assert table.file_ids == ("BL01", "BL02")
    assert table.correction_failed == (True, False)


def test_train_pvqd_voice_quality_model_surfaces_correction_failed_samples() -> None:
    file_ids = tuple(f"BL{index:02d}" for index in range(1, 7))
    rows = tuple(
        # Mark the first two files as having failed voice-quality correction.
        _row(file_id, correction_failed=index < 2)
        for index, file_id in enumerate(file_ids)
    )
    targets = tuple(_target(file_id, float(index * 5)) for index, file_id in enumerate(file_ids))

    report = train_pvqd_voice_quality_model(
        rows,
        targets,
        n_splits=3,
        bootstrap_iterations=5,
        random_seed=7,
    )
    summary = report.correction_failure_summary()
    payload = report.to_dict()

    assert report.correction_failed_file_ids == ("BL01", "BL02")
    assert summary == {
        "policy": "retained_in_training_and_flagged",
        "n_correction_failed": 2,
        "n_total": 6,
        "file_ids": ["BL01", "BL02"],
    }
    # The validation report (the committed JSON) must mention how
    # correction-failed samples were handled.
    assert payload["correction_failure"] == summary


def test_train_pvqd_voice_quality_model_reports_no_correction_failures_when_clean() -> None:
    file_ids = tuple(f"BL{index:02d}" for index in range(1, 7))
    rows = tuple(_row(file_id) for file_id in file_ids)
    targets = tuple(_target(file_id, float(index * 5)) for index, file_id in enumerate(file_ids))

    report = train_pvqd_voice_quality_model(
        rows,
        targets,
        n_splits=3,
        bootstrap_iterations=5,
        random_seed=7,
    )

    assert report.correction_failed_file_ids == ()
    assert report.correction_failure_summary()["n_correction_failed"] == 0


def test_train_pvqd_voice_quality_model_reports_validation_boundary() -> None:
    file_ids = tuple(f"BL{index:02d}" for index in range(1, 7))
    rows = tuple(_row(file_id) for file_id in file_ids)
    targets = tuple(_target(file_id, float(index * 5)) for index, file_id in enumerate(file_ids))

    report = train_pvqd_voice_quality_model(
        rows,
        targets,
        n_splits=3,
        bootstrap_iterations=5,
        random_seed=7,
    )
    payload = report.to_dict()

    assert report.schema_version == PVQD_PERCEPTION_MODEL_SCHEMA_VERSION
    assert report.evidence_status == "externally_validated"
    assert report.file_count == 6
    assert "not perceived gender" in report.validation_boundary
    assert payload["schema_version"] == PVQD_PERCEPTION_MODEL_SCHEMA_VERSION
    assert payload["model_name"] == "pvqd-voice-quality"
    assert payload["model_version"] == "pvqd-perception-v3"
    assert payload["target_names"] == list(PVQD_VOICE_QUALITY_TARGET_NAMES)
    assert payload["cross_validation"]["n_splits"] == 3
    assert payload["held_out"]["n_samples"] >= 1
    assert payload["artifact"]["schema_version"] == "pvqd-voice-quality-artifact-v2"
    assert payload["artifact"]["uncertainty_mae"] == report.held_out.macro_mae
    assert payload["artifact"]["target_mae"] == {
        metric.target_name: metric.mae for metric in report.held_out.target_metrics
    }
    assert payload["gates"]["passed"] is False


def test_pvqd_voice_quality_gate_summary_passes_with_overridden_small_fixture() -> None:
    file_ids = tuple(f"BL{index:02d}" for index in range(1, 7))
    rows = tuple(_row(file_id) for file_id in file_ids)
    targets = tuple(_target(file_id, float(index * 5)) for index, file_id in enumerate(file_ids))
    report = train_pvqd_voice_quality_model(
        rows,
        targets,
        n_splits=3,
        bootstrap_iterations=5,
        random_seed=7,
    )

    gates = perception_gate_summary(
        report,
        min_file_count=6,
        max_macro_mae=100.0,
        max_target_mae=100.0,
    )

    assert gates["passed"] is True


def test_pvqd_voice_quality_gate_raises_for_unblessable_fixture() -> None:
    file_ids = tuple(f"BL{index:02d}" for index in range(1, 7))
    rows = tuple(_row(file_id) for file_id in file_ids)
    targets = tuple(_target(file_id, float(index * 5)) for index, file_id in enumerate(file_ids))
    report = train_pvqd_voice_quality_model(
        rows,
        targets,
        n_splits=3,
        bootstrap_iterations=5,
        random_seed=7,
    )

    with pytest.raises(ValueError, match="PVQD perception model gates failed"):
        assert_perception_gates_pass(report)


# What a production analysis (formant ceiling search on) records.
CURRENT_PIPELINE_METHODS = {
    "formants.formant_dispersion_hz": "2",
    "formants.vtl_cm": "2",
    "formants.f1_median": "3",
    "formants.f2_median": "3",
    "formants.f3_median": "3",
    "center_of_gravity_hz": "4",
    "corrected_h1_h2_db": "2",
    "h1_a3_db": "2",
    "residual_h1_db": "2",
    "formants.per_vowel.aggregate.f1_median": "4",
    "formants.per_vowel.aggregate.f2_median": "4",
    "formants.per_vowel.aggregate.f3_median": "4",
    "formants.per_vowel.evidence.segment_count": "3",
    "formants.per_vowel.evidence.vowel_class_count": "3",
    "formants.per_vowel.evidence.mean_stability": "3",
}


def test_trained_artifact_declares_the_feature_method_versions_it_saw() -> None:
    file_ids = tuple(f"BL{index:02d}" for index in range(1, 7))
    rows = tuple(
        _row(file_id, analysis_method_version=CURRENT_PIPELINE_METHODS) for file_id in file_ids
    )
    targets = tuple(_target(file_id, float(index * 5)) for index, file_id in enumerate(file_ids))

    report = train_pvqd_voice_quality_model(
        rows, targets, n_splits=3, bootstrap_iterations=5, random_seed=7
    )

    assert report.to_artifact_dict()["method_versions"] == {
        "corrected_h1_h2_db": "2",
        "h1_a3_db": "2",
        "formants.formant_dispersion_hz": "2",
        "formants.vtl_cm": "2",
        "formants.per_vowel.aggregate.f1_median": "4",
        "formants.per_vowel.aggregate.f2_median": "4",
        "formants.per_vowel.aggregate.f3_median": "4",
        "formants.per_vowel.evidence.segment_count": "3",
        "formants.per_vowel.evidence.vowel_class_count": "3",
        "formants.per_vowel.evidence.mean_stability": "3",
    }
    assert report.to_artifact_dict()["experimental_method_versions"] == {
        "corrected_h1_h2_db": ["3"],
        "h1_a3_db": ["3"],
        "formants.formant_dispersion_hz": ["3", "4"],
        "formants.vtl_cm": ["3", "4"],
        "formants.per_vowel.aggregate.f1_median": ["6"],
        "formants.per_vowel.aggregate.f2_median": ["6"],
        "formants.per_vowel.aggregate.f3_median": ["6"],
        "formants.per_vowel.evidence.segment_count": ["4"],
        "formants.per_vowel.evidence.vowel_class_count": ["4"],
        "formants.per_vowel.evidence.mean_stability": ["4"],
    }


def test_training_refuses_rows_measured_with_different_methods() -> None:
    rows = (
        _row("BL01", analysis_method_version=CURRENT_PIPELINE_METHODS),
        _row("BL02", analysis_method_version={**CURRENT_PIPELINE_METHODS, "h1_a3_db": "1"}),
    )
    targets = (_target("BL01", 10.0), _target("BL02", 20.0))

    with pytest.raises(ValueError, match="mix measurement method versions"):
        build_feature_target_table(rows, targets)


# What the reduced-order formant retry stamps on the pinned measurements.
RETRY_PIPELINE_METHODS = {
    **CURRENT_PIPELINE_METHODS,
    "corrected_h1_h2_db": "3",
    "h1_a3_db": "3",
    "formants.formant_dispersion_hz": "3",
    "formants.vtl_cm": "3",
    "formants.per_vowel.aggregate.f1_median": "6",
    "formants.per_vowel.aggregate.f2_median": "6",
    "formants.per_vowel.aggregate.f3_median": "6",
    "formants.per_vowel.evidence.segment_count": "4",
    "formants.per_vowel.evidence.vowel_class_count": "4",
    "formants.per_vowel.evidence.mean_stability": "4",
}


def test_training_keeps_retry_rows_and_lists_them() -> None:
    file_ids = tuple(f"BL{index:02d}" for index in range(1, 7))
    rows = tuple(
        _row(
            file_id,
            analysis_method_version={
                "BL03": RETRY_PIPELINE_METHODS,
                # An adopted F4 refit (#1351) without the reduced-order retry.
                "BL05": {
                    **CURRENT_PIPELINE_METHODS,
                    "formants.formant_dispersion_hz": "4",
                    "formants.vtl_cm": "4",
                },
            }.get(file_id, CURRENT_PIPELINE_METHODS),
        )
        for file_id in file_ids
    )
    targets = tuple(_target(file_id, float(index * 5)) for index, file_id in enumerate(file_ids))

    report = train_pvqd_voice_quality_model(
        rows, targets, n_splits=3, bootstrap_iterations=5, random_seed=7
    )

    assert report.file_count == 6
    assert report.method_versions["h1_a3_db"] == "2"
    assert report.method_versions["formants.per_vowel.evidence.segment_count"] == "3"
    assert report.to_dict()["reduced_order_retry_file_ids"] == ["BL03", "BL05"]
