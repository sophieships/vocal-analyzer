"""PVQD CAPE-V voice-quality perception model training helpers."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import numpy as np
import numpy.typing as npt

from benchmarks.validation import pvqd
from benchmarks.validation.pvqd import PVQDVoiceQualityTargets
from vocal_analyzer.benchmark_reader.models import BenchmarkResultRow
from vocal_analyzer.engine.analyzer import AnalysisConfig
from vocal_analyzer.engine.audio import load_audio, preprocess_audio, validate_audio
from vocal_analyzer.engine.harmonicity import extract_hnr
from vocal_analyzer.engine.intensity import extract_intensity
from vocal_analyzer.engine.method_versions import analysis_method_versions, method_version
from vocal_analyzer.engine.pitch import extract_pitch_frame_track, summarize_pitch_frame_track
from vocal_analyzer.engine.voice_quality_complements import add_complement_measures
from vocal_analyzer.models.results import AnalysisResult, FormantResult
from vocal_analyzer.perception.features import (
    FEATURE_METHOD_FIELDS,
    FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    export_feature_vector,
)
from vocal_analyzer.perception.models import RidgeModel
from vocal_analyzer.perception.pvqd_voice_quality import (
    PVQD_VALIDATION_BOUNDARY,
    PVQD_VOICE_QUALITY_ARTIFACT_SCHEMA_VERSION,
    PVQD_VOICE_QUALITY_MODEL_NAME,
    PVQD_VOICE_QUALITY_MODEL_VERSION,
)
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
PVQD_PERCEPTION_MODEL_SCHEMA_VERSION = "pvqd-voice-quality-perception-v4"
PVQD_PERCEPTION_MIN_FILE_COUNT = 296
# Absolute held-out errors on the 0-100 CAPE-V scale. Regression tests
# separately pin the achieved errors of the released artifact.
PVQD_PERCEPTION_MAX_MACRO_MAE = 25.0
PVQD_PERCEPTION_MAX_TARGET_MAE = 35.0
DEFAULT_RUNTIME_ARTIFACT_PATH = Path(
    "src/vocal_analyzer/perception/artifacts/pvqd_voice_quality_v4.json"
)
DEFAULT_REPORT_PATH = Path("benchmarks/perception/pvqd_voice_quality_v4_report.json")


@dataclass(frozen=True)
class PVQDFeatureTargetTable:
    """Aligned acoustic features and CAPE-V voice-quality targets.

    ``correction_failed`` carries the per-sample H1*-H2*/H1*-A3* correction
    provenance from each ``VoiceQualityResult`` so training/reporting can audit
    whether a corrected voice-quality feature came from a successful correction
    or a failed/fallback path. It is sample metadata, not a model feature: the
    flag stays out of the feature vector and ``correction_failure_summary``
    lists the flagged files, so a corrected-but-fallback value is still
    modeled while remaining visible as a caveat.
    """

    file_ids: tuple[str, ...]
    feature_names: tuple[str, ...]
    target_names: tuple[str, ...]
    features: npt.NDArray[np.float64]
    targets: npt.NDArray[np.float64]
    correction_failed: tuple[bool, ...]
    method_versions: dict[str, str]
    reduced_order_retry_file_ids: tuple[str, ...] = ()
    f4_refit_file_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.features.shape != (len(self.file_ids), len(self.feature_names)):
            raise ValueError("features shape must match file_ids and feature_names")
        if self.targets.shape != (len(self.file_ids), len(self.target_names)):
            raise ValueError("targets shape must match file_ids and target_names")
        if len(self.correction_failed) != len(self.file_ids):
            raise ValueError("correction_failed length must match file_ids")


@dataclass(frozen=True)
class PVQDVoiceQualityModelReport:
    """Training artifact summary for the PVQD voice-quality model."""

    schema_version: str
    model: RidgeModel
    cross_validation: CrossValidationReport
    held_out: RegressionScore
    file_count: int
    target_names: tuple[str, ...]
    method_versions: dict[str, str]
    correction_failed_file_ids: tuple[str, ...] = ()
    reduced_order_retry_file_ids: tuple[str, ...] = ()
    f4_refit_file_ids: tuple[str, ...] = ()
    model_name: str = PVQD_VOICE_QUALITY_MODEL_NAME
    model_version: str = PVQD_VOICE_QUALITY_MODEL_VERSION
    feature_schema_version: str = FEATURE_SCHEMA_VERSION
    evidence_status: str = "externally_validated"
    validation_boundary: str = PVQD_VALIDATION_BOUNDARY

    def correction_failure_summary(self) -> dict[str, object]:
        """Report how voice-quality correction-failed samples were handled.

        The corrected H1*-H2*/H1*-A3* features for these files came from a
        failed or fallback correction path. They are kept in the training set
        (not dropped or down-weighted) but are surfaced here so a re-bless
        review can audit whether failed-correction provenance is biasing the
        blessed model. See ``PVQDFeatureTargetTable.correction_failed``.
        """
        return {
            "policy": "retained_in_training_and_flagged",
            "n_correction_failed": len(self.correction_failed_file_ids),
            "n_total": self.file_count,
            "file_ids": list(self.correction_failed_file_ids),
        }

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "feature_schema_version": self.feature_schema_version,
            "evidence_status": self.evidence_status,
            "validation_boundary": self.validation_boundary,
            "file_count": self.file_count,
            "target_names": list(self.target_names),
            "method_versions": dict(self.method_versions),
            "correction_failure": self.correction_failure_summary(),
            "reduced_order_retry_file_ids": list(self.reduced_order_retry_file_ids),
            "f4_refit_file_ids": list(self.f4_refit_file_ids),
            "model": self.model.to_dict(),
            "cross_validation": self.cross_validation.to_dict(),
            "held_out": self.held_out.to_dict(),
            "artifact": self.to_artifact_dict(),
            "gates": perception_gate_summary(self),
        }

    def to_artifact_dict(self) -> dict[str, object]:
        """Return the packageable runtime artifact payload for this report."""
        return {
            "schema_version": PVQD_VOICE_QUALITY_ARTIFACT_SCHEMA_VERSION,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "feature_schema_version": self.feature_schema_version,
            "evidence_status": self.evidence_status,
            "validation_boundary": self.validation_boundary,
            "file_count": self.file_count,
            "method_versions": dict(self.method_versions),
            "uncertainty_mae": self.held_out.macro_mae,
            "target_mae": {
                metric.target_name: metric.mae for metric in self.held_out.target_metrics
            },
            "model": self.model.to_dict(),
        }


def unvoiced_analysis(path: Path, config: AnalysisConfig) -> AnalysisResult:
    """Keep rated recordings without F0 in the cohort with only measurable features."""
    sound = preprocess_audio(load_audio(path))
    info = validate_audio(sound, path)
    track = extract_pitch_frame_track(sound)
    pitch, voiced = summarize_pitch_frame_track(track)
    assert not voiced.voiced_times.size
    return AnalysisResult(
        audio_info=info,
        pitch=pitch,
        formants=FormantResult(),
        harmonicity=extract_hnr(sound, track.effective_floor_hz),
        intensity=extract_intensity(sound, min_pitch=track.effective_floor_hz),
        voice_quality=add_complement_measures(sound, None, audio_info=info, track=track),
        analysis_method_version=analysis_method_versions(
            ceiling_search=config.optimize_formant_ceiling, per_vowel_only=False
        ),
        measurement_warnings=["No voiced frames. Pitch-dependent measurements are unavailable."],
    )


def build_feature_target_table(
    rows: tuple[BenchmarkResultRow, ...],
    targets: tuple[PVQDVoiceQualityTargets, ...],
) -> PVQDFeatureTargetTable:
    """Align benchmark analysis rows to PVQD CAPE-V target rows."""
    targets_by_file_id = {target.file_id: target for target in targets}
    features: list[npt.NDArray[np.float64]] = []
    target_values: list[tuple[float, float, float, float]] = []
    file_ids: list[str] = []
    correction_failed: list[bool] = []
    row_method_versions: list[tuple[tuple[str, str], ...]] = []
    retry_file_ids: list[str] = []
    refit_file_ids: list[str] = []
    missing_targets: list[str] = []
    for row in rows:
        file_id = _pvqd_file_id_from_row(row)
        target = targets_by_file_id.get(file_id)
        if target is None:
            missing_targets.append(file_id)
            continue
        analysis = AnalysisResult.from_dict(cast(dict, row["result"]))
        features.append(export_feature_vector(analysis).as_array())
        target_values.append(
            (
                target.severity,
                target.roughness,
                target.breathiness,
                target.strain,
            )
        )
        file_ids.append(file_id)
        correction_failed.append(
            analysis.voice_quality is not None and analysis.voice_quality.correction_failed
        )
        row_method_versions.append(
            tuple(
                (field, method_version(analysis.analysis_method_version, field))
                for field in FEATURE_METHOD_FIELDS
            )
        )
        if analysis.formants.reduced_order_search_ran:
            retry_file_ids.append(file_id)
        if analysis.formants.f4_refit_adopted:
            refit_file_ids.append(file_id)
    if missing_targets:
        raise ValueError(
            "Missing PVQD CAPE-V targets for benchmark row(s): "
            + ", ".join(sorted(set(missing_targets)))
        )
    if not file_ids:
        raise ValueError("No PVQD benchmark rows were aligned to rating targets")
    version_sets = set(row_method_versions)
    if len(version_sets) != 1:
        raise ValueError(
            "PVQD benchmark rows mix measurement method versions; re-run the suite "
            "on one pipeline commit before training"
        )
    return PVQDFeatureTargetTable(
        file_ids=tuple(file_ids),
        feature_names=FEATURE_NAMES,
        target_names=PVQD_VOICE_QUALITY_TARGET_NAMES,
        features=np.vstack(features).astype(np.float64),
        targets=np.asarray(target_values, dtype=np.float64),
        correction_failed=tuple(correction_failed),
        method_versions=dict(version_sets.pop()),
        reduced_order_retry_file_ids=tuple(retry_file_ids),
        f4_refit_file_ids=tuple(refit_file_ids),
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
    correction_failed_file_ids = tuple(
        file_id
        for file_id, failed in zip(table.file_ids, table.correction_failed, strict=True)
        if failed
    )
    return PVQDVoiceQualityModelReport(
        schema_version=PVQD_PERCEPTION_MODEL_SCHEMA_VERSION,
        model=model,
        cross_validation=cross_validation,
        held_out=held_out,
        file_count=len(table.file_ids),
        target_names=table.target_names,
        method_versions=table.method_versions,
        correction_failed_file_ids=correction_failed_file_ids,
        reduced_order_retry_file_ids=table.reduced_order_retry_file_ids,
        f4_refit_file_ids=table.f4_refit_file_ids,
    )


def perception_gate_summary(
    report: PVQDVoiceQualityModelReport,
    *,
    min_file_count: int = PVQD_PERCEPTION_MIN_FILE_COUNT,
    max_macro_mae: float = PVQD_PERCEPTION_MAX_MACRO_MAE,
    max_target_mae: float = PVQD_PERCEPTION_MAX_TARGET_MAE,
) -> dict[str, object]:
    """Return pass/fail gates for blessing the PVQD perception artifact."""
    target_failures = {
        metric.target_name: metric.mae
        for metric in report.held_out.target_metrics
        if metric.mae > max_target_mae
    }
    failures: list[str] = []
    if report.file_count < min_file_count:
        failures.append("file_count")
    if report.held_out.macro_mae > max_macro_mae:
        failures.append("macro_mae")
    if target_failures:
        failures.append("target_mae")
    return {
        "passed": not failures,
        "failures": failures,
        "min_file_count": min_file_count,
        "file_count": report.file_count,
        "max_macro_mae": max_macro_mae,
        "macro_mae": report.held_out.macro_mae,
        "max_target_mae": max_target_mae,
        "target_mae": {metric.target_name: metric.mae for metric in report.held_out.target_metrics},
        "target_failures": target_failures,
    }


def assert_perception_gates_pass(report: PVQDVoiceQualityModelReport) -> None:
    """Raise when a PVQD perception report is not eligible for blessing."""
    gates = perception_gate_summary(report)
    if not gates["passed"]:
        raise ValueError(f"PVQD perception model gates failed: {gates}")


def write_pvqd_voice_quality_artifacts(
    report: PVQDVoiceQualityModelReport,
    *,
    runtime_artifact_path: Path = DEFAULT_RUNTIME_ARTIFACT_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
) -> tuple[Path, Path]:
    """Write the runtime model artifact and full validation report."""
    assert_perception_gates_pass(report)
    runtime_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    # The default model ships both as a Python resource and embedded in the core.
    model = json.dumps(report.to_artifact_dict(), separators=(",", ":"), sort_keys=True) + "\n"
    runtime_artifact_path.write_text(model)
    if runtime_artifact_path == DEFAULT_RUNTIME_ARTIFACT_PATH:
        core_path = Path("rust/crates/vocal-core/assets") / runtime_artifact_path.name
        core_path.parent.mkdir(parents=True, exist_ok=True)
        core_path.write_text(model)
    report_path.write_text(
        json.dumps(report.to_dict(), separators=(",", ":"), sort_keys=True) + "\n"
    )
    return runtime_artifact_path, report_path


def train_report_from_run_dir(
    run_dir: Path,
    *,
    cache_dir: Path,
    alpha: float = 1.0,
    n_splits: int = 5,
    bootstrap_iterations: int = 1000,
    random_seed: int = 0,
) -> PVQDVoiceQualityModelReport:
    """Train the PVQD voice-quality model from a benchmark run directory."""
    rows = cast(
        tuple[BenchmarkResultRow, ...],
        tuple(json.loads((run_dir / "results.json").read_text())),
    )
    ratings_path = pvqd.materialize_workbook(pvqd.RATINGS_WORKBOOK, cache_dir=cache_dir)
    targets = pvqd.voice_quality_targets(pvqd.parse_ratings_workbook(ratings_path))
    return train_pvqd_voice_quality_model(
        rows,
        targets,
        alpha=alpha,
        n_splits=n_splits,
        bootstrap_iterations=bootstrap_iterations,
        random_seed=random_seed,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Train and bless the PVQD CAPE-V voice-quality perception model."
    )
    parser.add_argument("run_dir", type=Path, help="PVQD rated-cohort benchmark run directory")
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("benchmarks/.cache"),
        help="Benchmark cache directory containing or receiving PVQD workbooks",
    )
    parser.add_argument(
        "--runtime-artifact",
        type=Path,
        default=DEFAULT_RUNTIME_ARTIFACT_PATH,
        help="Output path for the package runtime model artifact",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help="Output path for the full model validation report",
    )
    parser.add_argument("--alpha", type=float, default=1.0)
    parser.add_argument("--n-splits", type=int, default=5)
    parser.add_argument("--bootstrap-iterations", type=int, default=1000)
    parser.add_argument("--random-seed", type=int, default=0)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    report = train_report_from_run_dir(
        args.run_dir,
        cache_dir=args.cache_dir,
        alpha=args.alpha,
        n_splits=args.n_splits,
        bootstrap_iterations=args.bootstrap_iterations,
        random_seed=args.random_seed,
    )
    runtime_artifact_path, report_path = write_pvqd_voice_quality_artifacts(
        report,
        runtime_artifact_path=args.runtime_artifact,
        report_path=args.report,
    )
    print(f"runtime_artifact={runtime_artifact_path}")
    print(f"report={report_path}")
    print(f"macro_mae={report.held_out.macro_mae:.6f}")
    print(f"macro_r2={report.held_out.macro_r2:.6f}")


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


if __name__ == "__main__":
    main()
