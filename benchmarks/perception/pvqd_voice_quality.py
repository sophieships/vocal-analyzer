"""PVQD CAPE-V voice-quality perception model training helpers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import cast

import numpy as np
import numpy.typing as npt

from benchmarks.models import BenchmarkResultRow
from benchmarks.validation.pvqd import PVQDVoiceQualityTargets
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.perception.features import FEATURE_NAMES, export_feature_vector
from vocal_analyzer.perception.models import RidgeModel
from vocal_analyzer.perception.validation import (
    CrossValidationReport,
    RegressionScore,
    cross_validate_ridge,
    held_out_ridge_score,
)

PVQD_VOICE_QUALITY_TARGET_NAMES = (
    "cape_v_severity",
    "cape_v_roughness",
    "cape_v_breathiness",
    "cape_v_strain",
)
PVQD_PERCEPTION_MODEL_SCHEMA_VERSION = "pvqd-voice-quality-perception-v1"


@dataclass(frozen=True)
class PVQDFeatureTargetTable:
    """Aligned acoustic features and CAPE-V voice-quality targets."""

    file_ids: tuple[str, ...]
    feature_names: tuple[str, ...]
    target_names: tuple[str, ...]
    features: npt.NDArray[np.float64]
    targets: npt.NDArray[np.float64]

    def __post_init__(self) -> None:
        if self.features.shape != (len(self.file_ids), len(self.feature_names)):
            raise ValueError("features shape must match file_ids and feature_names")
        if self.targets.shape != (len(self.file_ids), len(self.target_names)):
            raise ValueError("targets shape must match file_ids and target_names")


@dataclass(frozen=True)
class PVQDVoiceQualityModelReport:
    """Training artifact summary for the PVQD voice-quality model."""

    schema_version: str
    model: RidgeModel
    cross_validation: CrossValidationReport
    held_out: RegressionScore
    file_count: int
    target_names: tuple[str, ...]
    evidence_status: str = "externally_validated"
    validation_boundary: str = (
        "PVQD CAPE-V voice-quality ratings only; not perceived gender, clinical "
        "diagnosis, or treatment outcome validation."
    )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "evidence_status": self.evidence_status,
            "validation_boundary": self.validation_boundary,
            "file_count": self.file_count,
            "target_names": list(self.target_names),
            "model": self.model.to_dict(),
            "cross_validation": self.cross_validation.to_dict(),
            "held_out": self.held_out.to_dict(),
        }


def build_feature_target_table(
    rows: tuple[BenchmarkResultRow, ...],
    targets: tuple[PVQDVoiceQualityTargets, ...],
) -> PVQDFeatureTargetTable:
    """Align benchmark analysis rows to PVQD CAPE-V target rows."""
    targets_by_file_id = {target.file_id: target for target in targets}
    features: list[npt.NDArray[np.float64]] = []
    target_values: list[tuple[float, float, float, float]] = []
    file_ids: list[str] = []
    missing_targets: list[str] = []
    for row in rows:
        file_id = _pvqd_file_id_from_row(row)
        target = targets_by_file_id.get(file_id)
        if target is None:
            missing_targets.append(file_id)
            continue
        analysis = AnalysisResult.from_dict(cast(dict, row["result"]))
        features.append(export_feature_vector(analysis).as_array())
        target_values.append((
            target.severity,
            target.roughness,
            target.breathiness,
            target.strain,
        ))
        file_ids.append(file_id)
    if missing_targets:
        raise ValueError(
            "Missing PVQD CAPE-V targets for benchmark row(s): "
            + ", ".join(sorted(set(missing_targets)))
        )
    if not file_ids:
        raise ValueError("No PVQD benchmark rows were aligned to rating targets")
    return PVQDFeatureTargetTable(
        file_ids=tuple(file_ids),
        feature_names=FEATURE_NAMES,
        target_names=PVQD_VOICE_QUALITY_TARGET_NAMES,
        features=np.vstack(features).astype(np.float64),
        targets=np.asarray(target_values, dtype=np.float64),
    )


def train_pvqd_voice_quality_model(
    rows: tuple[BenchmarkResultRow, ...],
    targets: tuple[PVQDVoiceQualityTargets, ...],
    *,
    alpha: float = 1.0,
    n_splits: int = 5,
    bootstrap_iterations: int = 1000,
    random_seed: int = 0,
) -> PVQDVoiceQualityModelReport:
    """Train and validate the PVQD CAPE-V voice-quality ridge baseline."""
    table = build_feature_target_table(rows, targets)
    if len(table.file_ids) < 2:
        raise ValueError("At least two PVQD files are required for held-out validation")
    effective_splits = min(n_splits, len(table.file_ids))
    if effective_splits < 2:
        raise ValueError("At least two PVQD groups are required for cross-validation")
    model = RidgeModel.train(
        table.features,
        table.targets,
        feature_names=table.feature_names,
        target_names=table.target_names,
        alpha=alpha,
    )
    cross_validation = cross_validate_ridge(
        table.features,
        table.targets,
        groups=table.file_ids,
        feature_names=table.feature_names,
        target_names=table.target_names,
        n_splits=effective_splits,
        alpha=alpha,
        bootstrap_iterations=bootstrap_iterations,
        random_seed=random_seed,
    )
    held_out = held_out_ridge_score(
        table.features,
        table.targets,
        groups=table.file_ids,
        feature_names=table.feature_names,
        target_names=table.target_names,
        test_fraction=0.2,
        alpha=alpha,
        bootstrap_iterations=bootstrap_iterations,
        random_seed=random_seed,
    )
    return PVQDVoiceQualityModelReport(
        schema_version=PVQD_PERCEPTION_MODEL_SCHEMA_VERSION,
        model=model,
        cross_validation=cross_validation,
        held_out=held_out,
        file_count=len(table.file_ids),
        target_names=table.target_names,
    )


def _pvqd_file_id_from_row(row: BenchmarkResultRow) -> str:
    metadata = row["metadata"]
    reference_source = metadata.get("reference_source")
    if isinstance(reference_source, dict):
        rating_file_id = reference_source.get("rating_file_id")
        if isinstance(rating_file_id, str) and rating_file_id.strip():
            return rating_file_id.strip()
        filename = reference_source.get("filename")
        if isinstance(filename, str) and filename.strip():
            return Path(filename).stem.split()[0]
    source_name = row.get("metadata", {}).get("source_name")
    if isinstance(source_name, str) and source_name.strip():
        return Path(source_name).stem.split()[0]
    entry_id = row["entry_id"]
    if entry_id.startswith("pvqd-") and entry_id.endswith("-enss"):
        return entry_id.removeprefix("pvqd-").removesuffix("-enss").upper()
    raise ValueError(f"Cannot derive PVQD file id from benchmark row {entry_id!r}")
