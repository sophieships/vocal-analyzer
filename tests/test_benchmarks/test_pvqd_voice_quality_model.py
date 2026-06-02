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
    build_feature_target_table,
    train_pvqd_voice_quality_model,
)
from benchmarks.validation.pvqd import PVQDVoiceQualityTargets
from vocal_analyzer.perception.features import FEATURE_NAMES

FIXTURE = Path("tests/fixtures/perception_analysis_result.json")


def _analysis_payload(file_id: str) -> dict[str, object]:
    payload = deepcopy(json.loads(FIXTURE.read_text()))
    offset = int("".join(character for character in file_id if character.isdigit()))
    pitch = cast(dict[str, object], payload["pitch"])
    pitch["mean"] = 170.0 + offset
    pitch["median"] = 168.0 + offset
    pitch["min"] = 130.0 + offset
    pitch["max"] = 210.0 + offset
    return payload


def _row(file_id: str, *, wav_file_id: str | None = None) -> BenchmarkResultRow:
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
            "result": _analysis_payload(file_id),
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
    assert payload["target_names"] == list(PVQD_VOICE_QUALITY_TARGET_NAMES)
    assert payload["cross_validation"]["n_splits"] == 3
    assert payload["held_out"]["n_samples"] >= 1
