"""Order-level coverage and deadline handling for the research cue."""

import json
from collections import Counter, defaultdict

import pytest

from benchmarks.paired_browser import delivered
from benchmarks.paired_vowels import _native_delays, confirmation, score_pair


def reading(ms, shift=0.05):
    return {"ms": ms, "log_shift": shift, "fresh": True, "delay_us": 20_000}


@pytest.mark.parametrize("order", ["forward", "reverse"])
def test_one_false_direction_counts_even_if_the_other_order_is_missing(order):
    voiced = {"updates": [reading(600), reading(700)], "final": reading(None)}
    silent = {"updates": [], "final": reading(None, None)}
    groups = defaultdict(Counter)
    trials = (voiced, silent) if order == "forward" else (silent, voiced)
    score_pair(groups, *trials, changed=False)
    for stage in ("600ms", "confirmed", "final"):
        counts = groups[stage]
        assert counts["pairs"] == 1
        assert counts["pairs_missing_either"] == 1
        assert counts["pairs_false_cue"] == 1
        assert counts[f"{order}_false_cue"] == 1
        assert counts["reverse_missing" if order == "forward" else "forward_missing"] == 1


def test_confirmation_resets_on_stale_missing_or_reversed_evidence():
    rows = [reading(600), reading(700), reading(800), reading(1000), reading(1100, -0.06)]
    rows[1]["fresh"] = False
    assert confirmation(rows) is None
    assert confirmation([*rows, reading(1200, -0.06)])["ms"] == 1200


def test_a_fast_update_can_miss_its_deadline_behind_a_slow_packet():
    updates = [reading(600), reading(700), reading(800)]
    trial = {"updates": updates, "hop_us": [1] * 70, "finish_us": [1, 1]}
    trial["hop_us"][58:60] = [39_001, 1_000]
    _native_delays(trial, 30)
    assert updates[0]["delay_us"] == 20_001
    assert confirmation(updates)["ms"] == 800


def test_separate_performances_report_movement_and_loss_of_a_live_direction():
    forward = {"updates": [reading(600), reading(700)], "final": reading(None, 0.01)}
    reverse = {
        "updates": [reading(600, -0.05), reading(700, -0.05)],
        "final": reading(None, 0.04),
    }
    groups = defaultdict(Counter)
    score_pair(groups, forward, reverse, changed=None)
    assert groups["confirmed"]["pairs_movement"] == 1
    assert groups["confirmed"]["forward_lost_at_end"] == 1
    assert groups["confirmed"]["reverse_reversed_at_end"] == 1
    assert groups["final"]["forward_movement"] == 0
    assert groups["final"]["reverse_movement"] == 1


def test_worker_receipt_delay_can_break_a_native_confirmation():
    rows = [reading(600), reading(700), reading(800), reading(None)]
    for row in rows:
        del row["delay_us"]
    trial = {
        "updates": [
            {"reading": json.dumps(row), "latency": delay}
            for row, delay in zip(rows[:-1], (20.001, 20, 1), strict=True)
        ],
        "flush": [{"reading": None}, {"reading": json.dumps(rows[-1])}],
    }
    assert confirmation(delivered(trial, rows)["updates"])["ms"] == 800
    trial["updates"][0]["reading"] = json.dumps({**rows[0], "fresh": False})
    with pytest.raises(ValueError, match="differ from native"):
        delivered(trial, rows)
