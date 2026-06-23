"""Regression pins for the blessed PVQD perception model and validator failures.

Two concerns live here:

* Quality pins that load the committed runtime artifact and validation report
  and assert the blessed v1 held-out macro/per-target MAE have not drifted and
  stay inside the production bless gates. These are regression floors, not new
  scientific thresholds: the blessed values are the ground truth and the
  tolerances only catch drift from a re-train or a metric-code change.
* Parametrized negative tests that corrupt the PVQD manifest provenance,
  workbook metadata, and runtime artifact invariants one field at a time and
  assert each raises ``ValueError``, hardening the validators' negative branches
  for future re-bless cycles.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path

import pytest

from benchmarks.perception.pvqd_voice_quality import (
    PVQD_PERCEPTION_MAX_MACRO_MAE,
    PVQD_PERCEPTION_MAX_TARGET_MAE,
    PVQD_PERCEPTION_MIN_FILE_COUNT,
)
from benchmarks.validation import pvqd
from vocal_analyzer.perception.pvqd_voice_quality import PVQDVoiceQualityArtifact

REPORT_PATH = Path("benchmarks/perception/pvqd_voice_quality_v1_report.json")
ARTIFACT_PATH = Path(
    "src/vocal_analyzer/perception/artifacts/pvqd_voice_quality_v1.json"
)

# Blessed v1 held-out values, transcribed from the committed report. The pins
# below assert the committed artifacts still reproduce these exactly (to a tight
# absolute tolerance) so a re-train or metric-code change that silently degrades
# the model fails CI rather than re-blessing quietly.
BLESSED_V1_HELD_OUT_MACRO_MAE = 11.515055656940756
BLESSED_V1_HELD_OUT_MACRO_R2 = 0.48263388044667643
BLESSED_V1_HELD_OUT_TARGET_MAE = {
    "cape_v_severity": 13.634481436969136,
    "cape_v_roughness": 9.157158861069815,
    "cape_v_breathiness": 12.074155944395688,
    "cape_v_strain": 11.194426385328388,
}
# A tight regression tolerance: detects drift, not a loose acceptance band.
REGRESSION_TOLERANCE = 1e-6


def _report() -> dict[str, object]:
    return json.loads(REPORT_PATH.read_text())


def _artifact_payload() -> dict[str, object]:
    return json.loads(ARTIFACT_PATH.read_text())


def test_blessed_report_held_out_macro_metrics_match_v1() -> None:
    held_out = _report()["held_out"]

    assert held_out["macro_mae"] == pytest.approx(
        BLESSED_V1_HELD_OUT_MACRO_MAE, abs=REGRESSION_TOLERANCE
    )
    assert held_out["macro_r2"] == pytest.approx(
        BLESSED_V1_HELD_OUT_MACRO_R2, abs=REGRESSION_TOLERANCE
    )


def test_blessed_report_per_target_mae_match_v1() -> None:
    metrics = {
        metric["target_name"]: metric["mae"]
        for metric in _report()["held_out"]["target_metrics"]
    }

    assert set(metrics) == set(BLESSED_V1_HELD_OUT_TARGET_MAE)
    for target_name, expected_mae in BLESSED_V1_HELD_OUT_TARGET_MAE.items():
        assert metrics[target_name] == pytest.approx(
            expected_mae, abs=REGRESSION_TOLERANCE
        )


def test_blessed_report_stays_inside_production_gates() -> None:
    # The blessed model must remain comfortably inside the bless gates, so the
    # gates documented in pvqd_voice_quality.py keep meaning what the report says.
    report = _report()
    held_out = report["held_out"]

    assert report["file_count"] >= PVQD_PERCEPTION_MIN_FILE_COUNT
    assert held_out["macro_mae"] <= PVQD_PERCEPTION_MAX_MACRO_MAE
    for metric in held_out["target_metrics"]:
        assert metric["mae"] <= PVQD_PERCEPTION_MAX_TARGET_MAE
    assert report["gates"]["passed"] is True


def test_blessed_report_carries_correction_failure_provenance() -> None:
    # #280: the shipped validation report must state how voice-quality
    # correction-failed samples were handled. The blessed v1 run had zero
    # correction failures, but the provenance block must be present and explicit
    # so a re-bless that introduces failures cannot do so silently.
    correction_failure = _report()["correction_failure"]

    assert correction_failure["policy"] == "retained_in_training_and_flagged"
    assert correction_failure["n_total"] == _report()["file_count"]
    assert correction_failure["n_correction_failed"] == len(
        correction_failure["file_ids"]
    )


def test_committed_runtime_artifact_matches_report_held_out_mae() -> None:
    # The packaged runtime artifact's uncertainty/target MAE are derived from the
    # report's held-out scores; pin that they stayed in lockstep at bless time.
    artifact = _artifact_payload()
    held_out = _report()["held_out"]

    assert artifact["uncertainty_mae"] == pytest.approx(
        held_out["macro_mae"], abs=REGRESSION_TOLERANCE
    )
    report_target_mae = {
        metric["target_name"]: metric["mae"]
        for metric in held_out["target_metrics"]
    }
    for target_name, mae in artifact["target_mae"].items():
        assert mae == pytest.approx(
            report_target_mae[target_name], abs=REGRESSION_TOLERANCE
        )


def test_committed_runtime_artifact_loads_and_is_blessable() -> None:
    artifact = PVQDVoiceQualityArtifact.from_dict(_artifact_payload())

    assert artifact.evidence_status == "externally_validated"
    assert artifact.uncertainty_mae == pytest.approx(
        BLESSED_V1_HELD_OUT_MACRO_MAE, abs=REGRESSION_TOLERANCE
    )


# --- Negative-branch tests: manifest provenance -----------------------------


def _corrupt_manifest(mutator: Callable[[dict], None]) -> dict:
    payload = json.loads(pvqd.PVQD_RATED_MANIFEST_PATH.read_text())
    mutator(payload)
    return payload


def _set_schema(payload: dict) -> None:
    payload["schema_version"] = "wrong-schema"


def _set_doi(payload: dict) -> None:
    payload["dataset_doi"] = "10.0/wrong"


def _set_dataset_version(payload: dict) -> None:
    payload["dataset_version"] = 999


def _set_rating_schema(payload: dict) -> None:
    payload["rating_schema_version"] = "wrong-rating-schema"


def _set_rated_file_count(payload: dict) -> None:
    payload["rated_file_count"] = pvqd.PVQD_RATED_FILE_COUNT + 1


def _drop_provenance(payload: dict) -> None:
    payload["provenance"] = ["not", "an", "object"]


def _set_provenance_file_count(payload: dict) -> None:
    payload["provenance"]["file_count"] = pvqd.PVQD_RATED_FILE_COUNT + 1


def _set_provenance_license(payload: dict) -> None:
    payload["provenance"]["license"] = "MIT"


def _drop_rater_aggregation(payload: dict) -> None:
    payload["provenance"]["rater_aggregation"] = 12


def _entries_not_a_list(payload: dict) -> None:
    payload["entries"] = {"not": "a list"}


def _duplicate_entry_id(payload: dict) -> None:
    payload["entries"][1] = deepcopy(payload["entries"][0])


def _entry_not_an_object(payload: dict) -> None:
    payload["entries"][0] = "not an object"


def _entry_empty_tags(payload: dict) -> None:
    payload["entries"][0]["tags"] = []


def _entry_id_mismatch(payload: dict) -> None:
    # entry_id no longer derives from rating_file_id -> consistency check fails.
    payload["entries"][0]["entry_id"] = "pvqd-not-the-rating-id-enss"


@pytest.mark.parametrize(
    "mutator, match",
    [
        (_set_schema, "Unsupported PVQD rated manifest schema"),
        (_set_doi, "dataset DOI drifted"),
        (_set_dataset_version, "dataset version drifted"),
        (_set_rating_schema, "rating schema drifted"),
        (_set_rated_file_count, "file count drifted"),
        (_drop_provenance, "requires a provenance object"),
        (_set_provenance_file_count, "provenance file count drifted"),
        (_set_provenance_license, "provenance license drifted"),
        (_drop_rater_aggregation, "requires rater aggregation"),
        (_entries_not_a_list, "entries must be a list"),
        (_duplicate_entry_id, "duplicate entry IDs"),
        (_entry_not_an_object, "entry must be an object"),
        (_entry_empty_tags, "tags must be a non-empty list"),
        (_entry_id_mismatch, "does not match rating_file_id"),
    ],
)
def test_load_rated_manifest_rejects_corrupt_provenance(
    tmp_path: Path,
    mutator: Callable[[dict], None],
    match: str,
) -> None:
    corrupted = _corrupt_manifest(mutator)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(corrupted))

    with pytest.raises(ValueError, match=match):
        pvqd.load_rated_natural_speech_anchors(manifest_path=manifest_path)


# --- Negative-branch tests: workbook metadata -------------------------------


def _valid_workbook_payload() -> dict[str, object]:
    workbook = pvqd.RATINGS_WORKBOOK
    return {
        "id": workbook.file_id,
        "status": "COMPLETED",
        "content_details": {
            "sha256_hash": workbook.sha256,
            "size": workbook.size_bytes,
        },
    }


def _bad_id(payload: dict) -> None:
    payload["id"] = "not-the-file-id"


def _bad_sha256(payload: dict) -> None:
    payload["content_details"]["sha256_hash"] = "0" * 64


def _bad_size(payload: dict) -> None:
    payload["content_details"]["size"] = 1


def _bad_status(payload: dict) -> None:
    payload["status"] = "PENDING"


@pytest.mark.parametrize(
    "mutator, match",
    [
        (_bad_id, "id mismatch"),
        (_bad_sha256, "SHA256 mismatch"),
        (_bad_size, "size mismatch"),
        (_bad_status, "is not completed"),
    ],
)
def test_validate_workbook_metadata_rejects_drift(
    mutator: Callable[[dict], None],
    match: str,
) -> None:
    payload = _valid_workbook_payload()
    mutator(payload)

    with pytest.raises(ValueError, match=match):
        pvqd._validate_workbook_metadata(pvqd.RATINGS_WORKBOOK, payload)


def test_validate_workbook_metadata_accepts_pinned_identity() -> None:
    # Control: the pinned-correct payload validates, so the negative cases above
    # fail for the corruption under test rather than an unrelated drift.
    pvqd._validate_workbook_metadata(pvqd.RATINGS_WORKBOOK, _valid_workbook_payload())


# --- Negative-branch tests: runtime artifact invariants ---------------------


def _artifact_bad_model_name(payload: dict) -> None:
    payload["model_name"] = "wrong-model"


def _artifact_bad_model_version(payload: dict) -> None:
    payload["model_version"] = "wrong-version"


def _artifact_bad_evidence_status(payload: dict) -> None:
    payload["evidence_status"] = "self_reported"


def _artifact_bad_validation_boundary(payload: dict) -> None:
    payload["validation_boundary"] = "drifted boundary text"


def _artifact_nonpositive_file_count(payload: dict) -> None:
    payload["file_count"] = 0


def _artifact_negative_uncertainty(payload: dict) -> None:
    payload["uncertainty_mae"] = -1.0


def _artifact_missing_target_mae(payload: dict) -> None:
    payload["target_mae"].pop("cape_v_strain")


def _artifact_negative_target_mae(payload: dict) -> None:
    payload["target_mae"]["cape_v_severity"] = -2.0


def _artifact_bad_feature_schema(payload: dict) -> None:
    payload["feature_schema_version"] = "perception-feature-vector-v0"


@pytest.mark.parametrize(
    "mutator, match",
    [
        (_artifact_bad_model_name, "unexpected model_name"),
        (_artifact_bad_model_version, "unexpected model_version"),
        (_artifact_bad_evidence_status, "must be externally validated"),
        (_artifact_bad_validation_boundary, "boundary text drifted"),
        (_artifact_nonpositive_file_count, "file_count must be positive"),
        (_artifact_negative_uncertainty, "uncertainty_mae must be finite"),
        (_artifact_missing_target_mae, "every PVQD CAPE-V target"),
        (_artifact_negative_target_mae, "must be non-negative"),
        (_artifact_bad_feature_schema, "Unsupported feature schema"),
    ],
)
def test_pvqd_artifact_rejects_corrupt_invariant(
    mutator: Callable[[dict], None],
    match: str,
) -> None:
    payload = _artifact_payload()
    mutator(payload)

    with pytest.raises(ValueError, match=match):
        PVQDVoiceQualityArtifact.from_dict(payload)


def test_pvqd_artifact_accepts_committed_payload() -> None:
    # Control: the committed artifact validates, so the negative cases fail for
    # the corrupted invariant rather than pre-existing drift.
    assert PVQDVoiceQualityArtifact.from_dict(_artifact_payload()) is not None
