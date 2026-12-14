"""Direction labels come from the tube's transfer poles, independently of the app."""

from itertools import islice

import numpy as np
import pytest

from benchmarks.contrast_controls import _shorten_front, control_pairs
from benchmarks.tube.shapes import SHAPES, tract
from benchmarks.tube.tract import resonances


@pytest.mark.parametrize("vowel", "aiu")
@pytest.mark.parametrize("cm", [15.5, 17.0])
def test_shortening_the_front_raises_all_three_resonances_unequally(vowel, cm):
    original = tract(SHAPES[vowel], cm)
    before = resonances(original)[:3]
    after = resonances(_shorten_front(original))[:3]
    assert len(before) == len(after) == 3
    ratios = [y.frequency_hz / x.frequency_hz for x, y in zip(before, after, strict=True)]
    assert min(ratios) > 1
    assert max(ratios) - min(ratios) > 0.08


def test_timing_and_aspiration_controls_share_the_first_take():
    changed, repeat, breathy, breathy_repeat = islice(control_pairs((320,)), 4)
    assert changed.condition == "asymmetric_320hz"
    assert repeat.condition == "repeat_timed_320hz"
    assert breathy.condition == "asymmetric_breathy_320hz"
    assert breathy_repeat.condition == "repeat_breathy_320hz"
    assert np.any(changed.first[:4800])
    for pair in (changed, repeat, breathy, breathy_repeat):
        np.testing.assert_array_equal(pair.first, changed.first)
        assert not np.any(pair.second[:4800])
        assert np.any(pair.second[4800:9600])
        assert len(pair.second) - len(pair.first) == 11520
    assert not np.array_equal(repeat.second, changed.second)
    assert not np.array_equal(repeat.second, breathy_repeat.second)
    assert not np.array_equal(breathy.second, breathy_repeat.second)


def test_high_oo_pulse_and_contour_edits_keep_the_original_transfer_poles():
    from benchmarks.paired_vowel_challenge import hold
    from benchmarks.tube.corpus import QUALITIES, _source

    tube = tract(SHAPES["u"], 15.5)
    original, poles = hold(tube, _source("a", QUALITIES["modal"]), 320, 0, 0, "same")
    edited, after = hold(tube, _source("b", QUALITIES["breathy"]), 320, 0.6, 1, "alternate")
    assert original.shape == edited.shape == (53_760,)
    assert not original[:7680].any()
    assert edited[960:7680].any()
    assert len(poles) == 3
    np.testing.assert_array_equal(after, poles)
