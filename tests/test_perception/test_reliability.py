from __future__ import annotations

import math

import numpy as np
import pytest

from vocal_analyzer.perception.reliability import (
    RELIABILITY_SCHEMA_VERSION,
    score_reliability,
)


def test_reliability_scores_high_agreement_synthetic_ratings() -> None:
    item_ids: list[str] = []
    rater_ids: list[str] = []
    values: list[float] = []
    base = np.asarray([10.0, 30.0, 50.0, 70.0, 90.0])
    offsets = np.asarray([0.0, 0.2, -0.2])
    for item_index, base_value in enumerate(base):
        for rater_index, offset in enumerate(offsets):
            item_ids.append(f"speaker-{item_index}")
            rater_ids.append(f"rater-{rater_index}")
            values.append(float(base_value + offset))

    score = score_reliability(
        item_ids,
        rater_ids,
        values,
        target_name="perceived_femininity",
    )

    assert score.schema_version == RELIABILITY_SCHEMA_VERSION
    assert score.n_items == 5
    assert score.n_raters == 3
    assert score.icc_complete_item_count == 5
    assert score.to_dict()["icc_complete_item_count"] == 5
    assert score.icc_2_1 > 0.99
    assert score.krippendorff_alpha > 0.99
    assert math.isnan(score.intra_rater_mean_abs_diff)
    assert score.intra_rater_pair_count == 0


def test_reliability_scores_intra_rater_repeat_consistency() -> None:
    score = score_reliability(
        item_ids=[
            "speaker-a",
            "speaker-a",
            "speaker-b",
            "speaker-b",
            "speaker-a",
            "speaker-b",
        ],
        rater_ids=[
            "rater-1",
            "rater-1",
            "rater-1",
            "rater-1",
            "rater-2",
            "rater-2",
        ],
        values=[20.0, 21.0, 60.0, 59.5, 19.8, 60.2],
        target_name="perceived_femininity",
    )

    assert score.intra_rater_pair_count == 2
    assert score.intra_rater_mean_abs_diff == pytest.approx(0.75)
    assert score.krippendorff_alpha > 0.95


def test_reliability_reports_complete_case_items_for_icc() -> None:
    score = score_reliability(
        item_ids=["speaker-a", "speaker-a", "speaker-b"],
        rater_ids=["rater-1", "rater-2", "rater-1"],
        values=[20.0, 21.0, 60.0],
        target_name="perceived_femininity",
    )

    assert score.n_items == 2
    assert score.n_raters == 2
    assert score.icc_complete_item_count == 1
    assert math.isnan(score.icc_2_1)


def test_intra_rater_repeat_mae_weights_repeat_cells_equally() -> None:
    score = score_reliability(
        item_ids=[
            "speaker-a",
            "speaker-a",
            "speaker-a",
            "speaker-b",
            "speaker-b",
        ],
        rater_ids=[
            "rater-1",
            "rater-1",
            "rater-1",
            "rater-1",
            "rater-1",
        ],
        values=[0.0, 10.0, 20.0, 100.0, 102.0],
        target_name="perceived_femininity",
    )

    assert score.intra_rater_pair_count == 4
    assert score.intra_rater_mean_abs_diff == pytest.approx(23.0 / 3.0)


def test_reliability_scores_low_agreement_lower_than_high_agreement() -> None:
    item_ids: list[str] = []
    rater_ids: list[str] = []
    good_values: list[float] = []
    bad_values: list[float] = []
    for item_index, base_value in enumerate([15.0, 35.0, 55.0, 75.0, 95.0]):
        for rater_index in range(4):
            item_ids.append(f"speaker-{item_index}")
            rater_ids.append(f"rater-{rater_index}")
            good_values.append(base_value + (0.1 * rater_index))
            bad_values.append(float((item_index * 17 + rater_index * 31) % 100))

    good = score_reliability(
        item_ids,
        rater_ids,
        good_values,
        target_name="perceived_femininity",
    )
    bad = score_reliability(
        item_ids,
        rater_ids,
        bad_values,
        target_name="perceived_femininity",
    )

    assert good.icc_2_1 > bad.icc_2_1
    assert good.krippendorff_alpha > bad.krippendorff_alpha


def test_reliability_rejects_invalid_observation_shapes() -> None:
    with pytest.raises(ValueError, match="same length"):
        score_reliability(
            ["speaker-a"],
            ["rater-1", "rater-2"],
            [10.0],
            target_name="perceived_femininity",
        )
