"""Synthetic perceived-gender rating dry run for the rater-aware pipeline."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from vocal_analyzer.perception.reliability import ReliabilityScore, score_reliability
from vocal_analyzer.perception.validation import (
    RATER_GROUP_CIS,
    RATER_GROUP_TRANS_NONBINARY,
    RaterGroupValidationReport,
    cross_validate_ridge_by_rater_group,
)

SIMULATED_GENDER_RATING_SCHEMA_VERSION: Final = "simulated-gender-rating-dry-run-v1"
SIMULATED_GENDER_TARGET_NAMES: Final = ("perceived_femininity_0_100",)
SIMULATED_GENDER_FEATURE_NAMES: Final = (
    "pitch_median_hz",
    "formant_dispersion_hz",
    "voice_cpps_db",
    "pitch_std_semitones",
)


@dataclass(frozen=True)
class SimulatedGenderRatingTable:
    """Synthetic acoustic features and perceived-gender rater targets."""

    speaker_ids: tuple[str, ...]
    rater_ids: tuple[str, ...]
    rater_groups: tuple[str, ...]
    feature_names: tuple[str, ...]
    target_names: tuple[str, ...]
    features: npt.NDArray[np.float64]
    targets: npt.NDArray[np.float64]

    def __post_init__(self) -> None:
        row_count = len(self.speaker_ids)
        if len(self.rater_ids) != row_count or len(self.rater_groups) != row_count:
            raise ValueError("speaker_ids, rater_ids, and rater_groups must align")
        if self.features.shape != (row_count, len(self.feature_names)):
            raise ValueError("features shape must match rows and feature_names")
        if self.targets.shape != (row_count, len(self.target_names)):
            raise ValueError("targets shape must match rows and target_names")


@dataclass(frozen=True)
class SimulatedGenderRatingDryRunReport:
    """End-to-end report for the synthetic perceived-gender dry run."""

    table: SimulatedGenderRatingTable
    validation: RaterGroupValidationReport
    reliability: ReliabilityScore
    schema_version: str = SIMULATED_GENDER_RATING_SCHEMA_VERSION
    evidence_status: str = "synthetic_dry_run_only"
    synthetic: bool = True

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "synthetic": self.synthetic,
            "evidence_status": self.evidence_status,
            "row_count": len(self.table.speaker_ids),
            "speaker_count": len(set(self.table.speaker_ids)),
            "rater_count": len(set(self.table.rater_ids)),
            "rater_groups": sorted(set(self.table.rater_groups)),
            "feature_names": list(self.table.feature_names),
            "target_names": list(self.table.target_names),
            "validation": self.validation.to_dict(),
            "reliability": self.reliability.to_dict(),
        }


def generate_simulated_gender_rating_table(
    *,
    n_speakers: int = 24,
    raters_per_group: int = 4,
    random_seed: int = 0,
) -> SimulatedGenderRatingTable:
    """Generate deterministic synthetic ratings with cis and trans/NB cohorts."""
    if n_speakers < 6:
        raise ValueError("n_speakers must be at least 6")
    if raters_per_group < 2:
        raise ValueError("raters_per_group must be at least 2")

    rng = np.random.default_rng(random_seed)
    speaker_ids: list[str] = []
    rater_ids: list[str] = []
    rater_groups: list[str] = []
    features: list[tuple[float, float, float, float]] = []
    targets: list[tuple[float]] = []

    speaker_feature_rows = _speaker_feature_rows(n_speakers, rng)
    for speaker_index, feature_row in enumerate(speaker_feature_rows):
        latent = _latent_femininity(feature_row)
        speaker_id = f"speaker-{speaker_index:03d}"
        for group_name, group_bias in [
            (RATER_GROUP_CIS, 0.0),
            (RATER_GROUP_TRANS_NONBINARY, 3.0),
        ]:
            for rater_index in range(raters_per_group):
                rater_id = f"{group_name}-rater-{rater_index:02d}"
                rater_bias = rng.normal(0.0, 1.0)
                value = _clip_rating(latent + group_bias + rater_bias + rng.normal(0.0, 2.0))
                _append_rating_row(
                    speaker_ids,
                    rater_ids,
                    rater_groups,
                    features,
                    targets,
                    speaker_id=speaker_id,
                    rater_id=rater_id,
                    rater_group=group_name,
                    feature_row=feature_row,
                    target_value=value,
                )
                if speaker_index % 6 == 0:
                    repeat_value = _clip_rating(value + rng.normal(0.0, 0.8))
                    _append_rating_row(
                        speaker_ids,
                        rater_ids,
                        rater_groups,
                        features,
                        targets,
                        speaker_id=speaker_id,
                        rater_id=rater_id,
                        rater_group=group_name,
                        feature_row=feature_row,
                        target_value=repeat_value,
                    )

    return SimulatedGenderRatingTable(
        speaker_ids=tuple(speaker_ids),
        rater_ids=tuple(rater_ids),
        rater_groups=tuple(rater_groups),
        feature_names=SIMULATED_GENDER_FEATURE_NAMES,
        target_names=SIMULATED_GENDER_TARGET_NAMES,
        features=np.asarray(features, dtype=np.float64),
        targets=np.asarray(targets, dtype=np.float64),
    )


def run_simulated_gender_rating_dry_run(
    *,
    n_speakers: int = 24,
    raters_per_group: int = 4,
    n_splits: int = 4,
    alpha: float = 0.5,
    bootstrap_iterations: int = 100,
    random_seed: int = 0,
) -> SimulatedGenderRatingDryRunReport:
    """Run synthetic rater-aware validation and reliability end to end."""
    table = generate_simulated_gender_rating_table(
        n_speakers=n_speakers,
        raters_per_group=raters_per_group,
        random_seed=random_seed,
    )
    validation = cross_validate_ridge_by_rater_group(
        table.features,
        table.targets,
        speaker_groups=table.speaker_ids,
        rater_groups=table.rater_groups,
        feature_names=table.feature_names,
        target_names=table.target_names,
        n_splits=n_splits,
        alpha=alpha,
        bootstrap_iterations=bootstrap_iterations,
        random_seed=random_seed,
    )
    reliability = score_reliability(
        table.speaker_ids,
        table.rater_ids,
        table.targets[:, 0],
        target_name=table.target_names[0],
    )
    return SimulatedGenderRatingDryRunReport(
        table=table,
        validation=validation,
        reliability=reliability,
    )


def _speaker_feature_rows(
    n_speakers: int,
    rng: np.random.Generator,
) -> list[tuple[float, float, float, float]]:
    pitch = np.linspace(115.0, 235.0, n_speakers) + rng.normal(0.0, 5.0, n_speakers)
    dispersion = np.linspace(930.0, 1350.0, n_speakers) + rng.normal(0.0, 20.0, n_speakers)
    cpps = rng.normal(13.0, 1.5, n_speakers)
    pitch_std = rng.normal(3.8, 0.6, n_speakers)
    return [
        (float(pitch[idx]), float(dispersion[idx]), float(cpps[idx]), float(pitch_std[idx]))
        for idx in range(n_speakers)
    ]


def _latent_femininity(feature_row: tuple[float, float, float, float]) -> float:
    pitch, dispersion, cpps, pitch_std = feature_row
    value = -46.0
    value += 0.34 * pitch
    value += 0.032 * (dispersion - 930.0)
    value += 0.4 * (cpps - 13.0)
    value += 0.8 * (pitch_std - 3.8)
    return _clip_rating(value)


def _clip_rating(value: float) -> float:
    return float(np.clip(value, 0.0, 100.0))


def _append_rating_row(
    speaker_ids: list[str],
    rater_ids: list[str],
    rater_groups: list[str],
    features: list[tuple[float, float, float, float]],
    targets: list[tuple[float]],
    *,
    speaker_id: str,
    rater_id: str,
    rater_group: str,
    feature_row: tuple[float, float, float, float],
    target_value: float,
) -> None:
    speaker_ids.append(speaker_id)
    rater_ids.append(rater_id)
    rater_groups.append(rater_group)
    features.append(feature_row)
    targets.append((target_value,))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a synthetic rater-aware perceived-gender dry run."
    )
    parser.add_argument("--n-speakers", type=int, default=24)
    parser.add_argument("--raters-per-group", type=int, default=4)
    parser.add_argument("--n-splits", type=int, default=4)
    parser.add_argument("--alpha", type=float, default=0.5)
    parser.add_argument("--bootstrap-iterations", type=int, default=100)
    parser.add_argument("--random-seed", type=int, default=0)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    report = run_simulated_gender_rating_dry_run(
        n_speakers=args.n_speakers,
        raters_per_group=args.raters_per_group,
        n_splits=args.n_splits,
        alpha=args.alpha,
        bootstrap_iterations=args.bootstrap_iterations,
        random_seed=args.random_seed,
    )
    print(json.dumps(report.to_dict(), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
