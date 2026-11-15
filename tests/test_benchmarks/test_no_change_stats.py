from __future__ import annotations

import pytest

from benchmarks.no_change_stats import GroupValues, metric_statistics, pooled_within_variance


def test_two_pairs_give_the_hand_worked_sem_and_mdc() -> None:
    groups = [
        GroupValues("a", "s1", (10.0, 12.0)),
        GroupValues("b", "s2", (20.0, 22.0)),
    ]

    stats = metric_statistics(groups, ordered=True, resamples=200)

    assert stats["msw"] == pytest.approx(2.0)
    assert stats["sem"] == pytest.approx(1.4142, abs=1e-4)
    assert stats["mdc95"] == pytest.approx(3.92)
    assert stats["abs_difference"]["median"] == pytest.approx(2.0)
    assert stats["abs_difference"]["p95"] == pytest.approx(2.0)
    assert stats["mean_signed_difference"] == pytest.approx(2.0)
    # Speaker means 11 and 21: SD sqrt(50), five SEMs apart.
    assert stats["between_speaker_sd"] == pytest.approx(7.0711, abs=1e-4)
    assert stats["between_speaker_sd_over_sem"] == pytest.approx(5.0)
    assert (stats["groups"], stats["speakers"], stats["recordings"]) == (2, 2, 4)


def test_missing_values_are_dropped_and_single_member_groups_contribute_nothing() -> None:
    groups = [
        GroupValues("a", "s1", (10.0, None)),
        GroupValues("b", "s2", (20.0, 22.0)),
        GroupValues("c", "s2", (30.0, 34.0)),
        GroupValues("d", "s3", (40.0,)),
    ]

    stats = metric_statistics(groups, ordered=False, resamples=200)

    # (2 + 8) / 2 degrees of freedom; groups a and d leave.
    assert stats["msw"] == pytest.approx(5.0)
    assert stats["sem"] == pytest.approx(2.2361, abs=1e-4)
    assert stats["dropped_missing"] == 1
    assert (stats["groups"], stats["speakers"], stats["recordings"]) == (2, 1, 4)
    assert stats["mean_signed_difference"] is None
    assert stats["between_speaker_sd"] is None
    assert stats["sem_ci95"] is None


def test_three_member_group_pools_two_degrees_of_freedom() -> None:
    assert pooled_within_variance([[1.0, 2.0, 3.0]]) == pytest.approx(1.0)
    assert pooled_within_variance([[1.0], [5.0]]) is None


def test_speaker_bootstrap_of_equal_speakers_collapses_on_the_point_estimate() -> None:
    groups = [
        GroupValues("a", "s1", (10.0, 12.0)),
        GroupValues("b", "s2", (20.0, 22.0)),
        GroupValues("c", "s3", (5.0, 7.0)),
    ]

    stats = metric_statistics(groups, ordered=False, seed=3, resamples=500)

    assert stats["sem_ci95"] == pytest.approx([1.4142, 1.4142], abs=1e-4)
    assert stats["mdc95_ci95"] == pytest.approx([3.92, 3.92])


def test_speaker_bootstrap_interval_spans_unequal_speakers() -> None:
    groups = [
        GroupValues("a", "s1", (10.0, 12.0)),
        GroupValues("b", "s2", (20.0, 26.0)),
    ]

    low, high = metric_statistics(groups, ordered=False, seed=0, resamples=2000)["sem_ci95"]

    # Resamples are s1 twice (SEM sqrt 2), s2 twice (sqrt 18) or one of each (sqrt 10).
    assert low == pytest.approx(1.4142, abs=1e-4)
    assert high == pytest.approx(4.2426, abs=1e-4)
