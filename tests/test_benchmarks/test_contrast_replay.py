"""Known changes and rejected pairs through the two live bindings."""

from dataclasses import replace
from itertools import islice

import numpy as np
import pytest

from benchmarks.contrast_replay import _tube_pairs, evaluate, score


@pytest.mark.requires_node
@pytest.mark.live_python
def test_calibrated_replay_counts_changes_repeats_and_retries():
    shorter, repeated, pitch = islice(_tube_pairs((320,)), 3)
    silent = replace(shorter, glide=np.zeros_like(shorter.glide))
    counts = evaluate(iter([shorter, repeated, pitch, silent]))
    assert counts["shorter_a"] == {
        "pairs": 2,
        "correct": 1,
        "unavailable": 1,
        "calibration": 2,
        "reported": 2,
    }
    assert counts["pitch_a"] == {"pairs": 1, "matched_retry": 1, "pitch": 2}
    assert counts["repeat_a"] == {"pairs": 1, "repeat_stable": 1, "reported": 2}


def test_correct_order_in_only_one_direction_does_not_pass():
    up = {"shiftPct": 8.0, "reason": None}
    assert score("edited", up, {"shiftPct": 0.1, "reason": None}) == "incorrect"
    assert score("edited", up, {"shiftPct": None, "reason": "unstable"}) == "unavailable"
