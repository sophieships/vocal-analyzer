"""Reliability metrics for human perceptual rating tables."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from math import isfinite
from typing import Final

import numpy as np
import numpy.typing as npt

RELIABILITY_SCHEMA_VERSION: Final = "perception-reliability-v1"

FloatArray = npt.NDArray[np.float64]


@dataclass(frozen=True)
class ReliabilityScore:
    """Inter- and intra-rater reliability for one perceptual target."""

    target_name: str
    n_items: int
    n_raters: int
    n_ratings: int
    icc_2_1: float
    icc_complete_item_count: int
    krippendorff_alpha: float
    intra_rater_mean_abs_diff: float
    intra_rater_pair_count: int
    schema_version: str = RELIABILITY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != RELIABILITY_SCHEMA_VERSION:
            raise ValueError(f"Unsupported reliability schema {self.schema_version!r}")
        if self.n_items < 1:
            raise ValueError("n_items must be positive")
        if self.n_raters < 1:
            raise ValueError("n_raters must be positive")
        if self.n_ratings < 1:
            raise ValueError("n_ratings must be positive")
        if self.icc_complete_item_count < 0:
            raise ValueError("icc_complete_item_count must be non-negative")
        if self.icc_complete_item_count > self.n_items:
            raise ValueError("icc_complete_item_count must not exceed n_items")
        if self.intra_rater_pair_count < 0:
            raise ValueError("intra_rater_pair_count must be non-negative")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "target_name": self.target_name,
            "n_items": self.n_items,
            "n_raters": self.n_raters,
            "n_ratings": self.n_ratings,
            "icc_2_1": self.icc_2_1,
            "icc_complete_item_count": self.icc_complete_item_count,
            "krippendorff_alpha": self.krippendorff_alpha,
            "intra_rater_mean_abs_diff": self.intra_rater_mean_abs_diff,
            "intra_rater_pair_count": self.intra_rater_pair_count,
        }


def score_reliability(
    item_ids: npt.ArrayLike,
    rater_ids: npt.ArrayLike,
    values: npt.ArrayLike,
    *,
    target_name: str,
) -> ReliabilityScore:
    """Score inter- and intra-rater reliability for interval ratings.

    Repeated ratings by the same rater for the same item are averaged for the
    inter-rater matrix and are used directly for the intra-rater repeat score.
    ICC(2,1) is computed over complete item rows; Krippendorff alpha tolerates
    missing item/rater cells.
    """
    item_array = _as_string_array(item_ids, "item_ids")
    rater_array = _as_string_array(rater_ids, "rater_ids")
    value_array = _as_value_array(values)
    if not target_name:
        raise ValueError("target_name must be non-empty")
    if item_array.shape[0] != rater_array.shape[0] or item_array.shape[0] != value_array.shape[0]:
        raise ValueError("item_ids, rater_ids, and values must have the same length")

    matrix = _rating_matrix(item_array, rater_array, value_array)
    intra_mean_abs_diff, intra_pair_count = _intra_rater_repeat_mae(
        item_array,
        rater_array,
        value_array,
    )
    return ReliabilityScore(
        target_name=target_name,
        n_items=matrix.shape[0],
        n_raters=matrix.shape[1],
        n_ratings=int(value_array.shape[0]),
        icc_2_1=_icc_2_1(matrix),
        icc_complete_item_count=_icc_complete_item_count(matrix),
        krippendorff_alpha=_krippendorff_alpha_interval(matrix),
        intra_rater_mean_abs_diff=intra_mean_abs_diff,
        intra_rater_pair_count=intra_pair_count,
    )


def _as_string_array(values: npt.ArrayLike, field_name: str) -> npt.NDArray[np.str_]:
    array = np.asarray(values, dtype=object)
    if array.ndim != 1:
        raise ValueError(f"{field_name} must be a 1D array")
    if array.size == 0:
        raise ValueError(f"{field_name} must not be empty")
    normalized: list[str] = []
    for value in array:
        if not isinstance(value, str):
            raise ValueError(f"{field_name} must contain non-empty strings")
        stripped = value.strip()
        if not stripped:
            raise ValueError(f"{field_name} must contain non-empty strings")
        normalized.append(stripped)
    return np.asarray(normalized, dtype=str)


def _as_value_array(values: npt.ArrayLike) -> FloatArray:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1:
        raise ValueError("values must be a 1D array")
    if array.size == 0:
        raise ValueError("values must not be empty")
    if not np.isfinite(array).all():
        raise ValueError("values must be finite")
    return array


def _rating_matrix(
    item_ids: npt.NDArray[np.str_],
    rater_ids: npt.NDArray[np.str_],
    values: FloatArray,
) -> FloatArray:
    item_names = tuple(sorted(set(item_ids.tolist())))
    rater_names = tuple(sorted(set(rater_ids.tolist())))
    item_index = {item_id: idx for idx, item_id in enumerate(item_names)}
    rater_index = {rater_id: idx for idx, rater_id in enumerate(rater_names)}
    cells: dict[tuple[int, int], list[float]] = defaultdict(list)
    for item_id, rater_id, value in zip(item_ids, rater_ids, values, strict=True):
        cells[(item_index[str(item_id)], rater_index[str(rater_id)])].append(float(value))

    matrix = np.full((len(item_names), len(rater_names)), np.nan, dtype=np.float64)
    for (item_pos, rater_pos), cell_values in cells.items():
        matrix[item_pos, rater_pos] = float(np.mean(cell_values))
    return matrix


def _icc_2_1(matrix: FloatArray) -> float:
    complete = matrix[~np.isnan(matrix).any(axis=1)]
    n_items, n_raters = complete.shape
    if n_items < 2 or n_raters < 2:
        return float("nan")
    grand_mean = float(np.mean(complete))
    item_means = np.mean(complete, axis=1)
    rater_means = np.mean(complete, axis=0)
    ms_items = float(n_raters * np.sum((item_means - grand_mean) ** 2) / (n_items - 1))
    ms_raters = float(n_items * np.sum((rater_means - grand_mean) ** 2) / (n_raters - 1))
    residuals = complete - item_means[:, None] - rater_means[None, :] + grand_mean
    ms_error = float(np.sum(residuals ** 2) / ((n_items - 1) * (n_raters - 1)))
    denominator = ms_items + (n_raters - 1) * ms_error
    denominator += n_raters * (ms_raters - ms_error) / n_items
    if denominator == 0.0:
        return float("nan")
    return float((ms_items - ms_error) / denominator)


def _icc_complete_item_count(matrix: FloatArray) -> int:
    return int(np.count_nonzero(~np.isnan(matrix).any(axis=1)))


def _krippendorff_alpha_interval(matrix: FloatArray) -> float:
    observed = 0.0
    for row in matrix:
        row_values = row[np.isfinite(row)]
        if row_values.size < 2:
            continue
        diffs = row_values[:, None] - row_values[None, :]
        observed += float(np.sum(diffs ** 2) / (row_values.size - 1))

    all_values = matrix[np.isfinite(matrix)]
    if all_values.size < 2:
        return float("nan")
    all_diffs = all_values[:, None] - all_values[None, :]
    expected = float(np.sum(all_diffs ** 2) / (all_values.size - 1))
    if expected == 0.0:
        return float("nan")
    return float(1.0 - (observed / expected))


def _intra_rater_repeat_mae(
    item_ids: npt.NDArray[np.str_],
    rater_ids: npt.NDArray[np.str_],
    values: FloatArray,
) -> tuple[float, int]:
    cells: dict[tuple[str, str], list[float]] = defaultdict(list)
    for item_id, rater_id, value in zip(item_ids, rater_ids, values, strict=True):
        cells[(str(item_id), str(rater_id))].append(float(value))

    cell_mean_diffs: list[float] = []
    pair_count = 0
    for cell_values in cells.values():
        if len(cell_values) < 2:
            continue
        diffs: list[float] = []
        for left, right in combinations(cell_values, 2):
            diffs.append(abs(left - right))
        pair_count += len(diffs)
        cell_mean_diffs.append(float(np.mean(np.asarray(diffs, dtype=np.float64))))
    if not cell_mean_diffs:
        return float("nan"), 0
    mean_abs_diff = float(np.mean(np.asarray(cell_mean_diffs, dtype=np.float64)))
    if not isfinite(mean_abs_diff):
        return float("nan"), 0
    return mean_abs_diff, pair_count


__all__ = [
    "RELIABILITY_SCHEMA_VERSION",
    "ReliabilityScore",
    "score_reliability",
]
