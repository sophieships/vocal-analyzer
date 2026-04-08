"""Tests for voiced-time gating helpers."""

import numpy as np
import pytest

from vocal_analyzer.engine.voicing import is_near_voiced_time


def test_is_near_voiced_time_matches_exact_timestamp() -> None:
    voiced_times = np.array([0.1, 0.2, 0.3])

    assert is_near_voiced_time(0.2, voiced_times)


def test_is_near_voiced_time_accepts_nearby_timestamp_within_tolerance() -> None:
    voiced_times = np.array([0.1, 0.2, 0.3])

    assert is_near_voiced_time(0.218, voiced_times, tolerance_s=0.02)


def test_is_near_voiced_time_rejects_timestamp_outside_tolerance() -> None:
    voiced_times = np.array([0.1, 0.2, 0.3])

    assert not is_near_voiced_time(0.225, voiced_times, tolerance_s=0.02)


def test_is_near_voiced_time_includes_exact_tolerance_boundary() -> None:
    voiced_times = np.array([0.1, 0.2, 0.3])

    # Tolerance check is inclusive (<=); a sample exactly tolerance_s
    # away from a voiced frame is considered voiced. Guards against a
    # silent off-by-one if someone flips <= to <.
    assert is_near_voiced_time(0.22, voiced_times, tolerance_s=0.02)


def test_is_near_voiced_time_accepts_timestamp_before_first_voiced_frame() -> None:
    voiced_times = np.array([0.1, 0.2, 0.3])

    # searchsorted returns insertion_index=0 here; exercises the
    # right-neighbour branch so a regression in the index arithmetic
    # (e.g. removing the < len(voiced_times) guard) is caught.
    assert is_near_voiced_time(0.085, voiced_times, tolerance_s=0.02)


def test_is_near_voiced_time_rejects_before_first_voiced_frame_outside_tolerance() -> None:
    voiced_times = np.array([0.1, 0.2, 0.3])

    assert not is_near_voiced_time(0.05, voiced_times, tolerance_s=0.02)


def test_is_near_voiced_time_rejects_empty_voicing() -> None:
    assert not is_near_voiced_time(0.2, np.array([]))


def test_is_near_voiced_time_raises_on_none_voiced_times() -> None:
    # None is a programmer error (missing sidecar), not a legitimate
    # "nothing voiced" state. Callers that want to skip gating should
    # skip the call entirely.
    with pytest.raises(TypeError, match="voiced_times"):
        is_near_voiced_time(0.2, None)
