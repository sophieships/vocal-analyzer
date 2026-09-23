"""Tests for voiced-time gating helpers."""

from fractions import Fraction

import numpy as np
import pytest

from vocal_analyzer.engine.voicing import is_near_voiced_time, validate_voiced_times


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


@pytest.mark.parametrize("time_s", [2.5025, 2.5024999999999995, 2.4625, 2.4625000000000004])
def test_is_near_voiced_time_includes_tie_regardless_of_last_bit(time_s: float) -> None:
    # 2.5025 and 2.5024999999999995 are the same Praat frame time computed
    # with and without a fused multiply-add (native arm64 vs x86_64/WASM,
    # #595). Both are exactly 20 ms from the voiced frame and must be voiced.
    assert is_near_voiced_time(time_s, np.array([2.4825]), tolerance_s=0.02)


def test_is_near_voiced_time_rejects_one_sample_beyond_tolerance() -> None:
    one_sample_48k = 1 / 48000

    assert not is_near_voiced_time(2.5025 + one_sample_48k, np.array([2.4825]))
    assert not is_near_voiced_time(2.4625 - one_sample_48k, np.array([2.4825]))


def _voicing_mask(frame_time, formant_x1: float) -> list[bool]:
    # A 6.25 ms formant grid and a 10 ms pitch grid whose voiced block starts
    # and ends exactly 20 ms from formant frames 156 and 396.
    voiced_times = np.array([frame_time(j, 0.01, 0.0025) for j in range(102, 249)])
    return [
        is_near_voiced_time(frame_time(i, 0.00625, formant_x1), voiced_times) for i in range(600)
    ]


def _fused_multiply_add(i: int, dx: float, x1: float) -> float:
    # x1 + i * dx with a single rounding, as math.fma (Python 3.13+) computes it.
    return float(Fraction(i) * Fraction(dx) + Fraction(x1))


def test_voicing_gate_is_the_same_for_fused_and_separate_grid_arithmetic() -> None:
    # Praat computes frame times as x1 + i * dx. Native arm64 fuses that into
    # one rounding; x86_64 and WASM round the product and the sum separately,
    # and Praat's x1 itself differs in the last bits between them.
    masks = [
        _voicing_mask(frame_time, x1)
        for frame_time in (lambda i, dx, x1: x1 + i * dx, _fused_multiply_add)
        for x1 in (0.0275, 0.027499999999999677, 0.027499999999999636)
    ]

    assert all(mask == masks[0] for mask in masks)
    assert [masks[0][i] for i in (155, 156, 396, 397)] == [False, True, True, False]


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


def test_validate_voiced_times_accepts_empty_sorted_1d() -> None:
    """Empty sorted 1-D arrays are valid — they mean "no voiced frames"."""
    validate_voiced_times(np.array([], dtype=float))
    validate_voiced_times(np.array([0.1, 0.2, 0.3]))


def test_validate_voiced_times_rejects_none() -> None:
    with pytest.raises(TypeError, match="voiced_times is required"):
        validate_voiced_times(None)


def test_validate_voiced_times_rejects_2d() -> None:
    with pytest.raises(ValueError, match="must be 1-D"):
        validate_voiced_times(np.array([[0.1, 0.2], [0.3, 0.4]]))


def test_validate_voiced_times_rejects_unsorted() -> None:
    with pytest.raises(ValueError, match="sorted ascending"):
        validate_voiced_times(np.array([0.3, 0.1, 0.2]))


def test_validate_voiced_times_accepts_repeated_timestamps() -> None:
    """Equal-adjacent timestamps are valid (e.g. quantized output);
    only strict descents are rejected."""
    validate_voiced_times(np.array([0.1, 0.1, 0.2, 0.2, 0.3]))


def test_validate_voiced_times_rejects_nan() -> None:
    # NaN in voiced_times would corrupt np.searchsorted in is_near_voiced_time
    # (NaN compares as not-less-not-greater to any value), silently producing
    # wrong gating decisions. Reject at the boundary.
    with pytest.raises(ValueError, match="finite"):
        validate_voiced_times(np.array([0.1, float("nan"), 0.3]))


def test_validate_voiced_times_rejects_inf() -> None:
    with pytest.raises(ValueError, match="finite"):
        validate_voiced_times(np.array([0.1, 0.2, float("inf")]))


def test_validate_voiced_times_accepts_empty_array_without_finiteness_check() -> None:
    """Empty arrays must not trip the finiteness check (np.isfinite on empty is trivially true).

    The finiteness guard is length-gated (`len(voiced_times) > 0`) so that an
    empty sidecar representing "no voiced frames" stays valid.
    """
    validate_voiced_times(np.array([], dtype=float))
