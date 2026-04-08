"""Tests for voiced-time gating helpers."""

import numpy as np

from vocal_analyzer.engine.voicing import is_near_voiced_time


def testis_near_voiced_time_matches_exact_timestamp() -> None:
    voiced_times = np.array([0.1, 0.2, 0.3])

    assert is_near_voiced_time(0.2, voiced_times)


def testis_near_voiced_time_accepts_nearby_timestamp_within_tolerance() -> None:
    voiced_times = np.array([0.1, 0.2, 0.3])

    assert is_near_voiced_time(0.218, voiced_times, tolerance_s=0.02)


def testis_near_voiced_time_rejects_timestamp_outside_tolerance() -> None:
    voiced_times = np.array([0.1, 0.2, 0.3])

    assert not is_near_voiced_time(0.225, voiced_times, tolerance_s=0.02)


def testis_near_voiced_time_rejects_empty_voicing() -> None:
    assert not is_near_voiced_time(0.2, np.array([]))
