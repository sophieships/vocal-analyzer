import math

import pytest

from vocal_analyzer.summaries.passage_vowels import present_vowel_baseline


def _take(day, scale=1, goal="a"):
    return {
        "id": str(day),
        "timestamp": f"1970-01-{day:02}T00:00:00+00:00",
        "reading": {
            "goal_profile": goal,
            "vowels": {"AH1": [500 * scale, 1500 * scale, 2500 * scale], "AH0": [400, 1400, 2400]}
            if scale
            else {},
        },
    }


def _present(take, history, goal="a", start=86400):
    return present_vowel_baseline(
        take["reading"], take["id"], take["timestamp"], history, goal, start
    )


def test_first_three_in_take_order_ignore_other_goals_missing_and_pre_goal_readings():
    history = [
        _take(7, 2),
        _take(2),
        _take(5, 1.1),
        _take(6, 0.9),
        _take(4, goal="b"),
        _take(1, 4),
        _take(3, 0),
    ]
    assert _present(_take(1), history)["status"] == "outside_goal"
    assert _present(_take(3, 0), history)["count"] == 1
    assert _present(_take(5), history)["count"] == 2
    assert _present(_take(6), history)["status"] == "baseline"
    assert _present(_take(8), history, "b")["status"] == "outside_goal"
    assert _present(_take(8, goal="b"), history, "b")["count"] == 2
    assert _present(_take(8), history, start=6 * 86400)["count"] == 2
    assert _present(_take(8), history, start=None)["status"] == "set_goal"
    result = _present(_take(8, 1.4), history)
    assert result["count"] == 3
    weak, strong = result["matched"]
    assert weak["label"] == "AH0" and weak["shift_percent"] is None
    assert strong["label"] == "AH1"
    assert strong["baseline_hz"] == (500, 1500, 2500)
    assert strong["shift_percent"] == pytest.approx(40)
    assert result["mean_log_shift"] == pytest.approx(math.log(1.4) / 2)
    assert result["shift_percent"] == pytest.approx(100 * (math.sqrt(1.4) - 1))


def test_variation_boundary_and_unmatched_stress():
    history = [_take(2), _take(3, 1.2), _take(4)]
    for scale in (1.1, 1.2):
        result = _present(_take(5, scale), history)
        assert result["shift_percent"] is None
        assert result["matched"][1]["shift_percent"] is None
    current = _take(5)
    current["reading"]["vowels"] = {"AH2": [500, 1500, 2500]}
    assert _present(current, history)["status"] == "no_match"


def test_medians_pool_same_phoneme_and_stress_only():
    from types import SimpleNamespace

    from vocal_analyzer.models.results import VowelSegment
    from vocal_analyzer.models.timeline import AlignedVowelSegment
    from vocal_analyzer.summaries.passage_vowels import reading_vowels

    labels = [("AH", 0), ("AH", 1), ("AH", 1), ("EH", 1), ("AH", 1)]
    alignment = SimpleNamespace(
        backend_name="ctc_wav2vec2",
        phone_segments=[True],
        vowel_segments=[
            AlignedVowelSegment(label, i, i + 1, stress=stress)
            for i, (label, stress) in enumerate(labels)
        ],
    )
    measured = [
        VowelSegment(i, i + 1, 1, f, f + 1000, f + 2000 if i < 4 else None, 1, "mid-central")
        for i, f in enumerate([400, 500, 700, 650, 900])
    ]
    result = SimpleNamespace(formants=SimpleNamespace(vowel_segments=measured))
    assert reading_vowels(result, alignment, "a").vowels == {
        "AH0": (400, 1400, 2400),
        "AH1": (600, 1600, 2600),
        "EH1": (650, 1650, 2650),
    }
