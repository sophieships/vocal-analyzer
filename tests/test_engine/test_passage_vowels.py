import math
import random

import pytest

from vocal_analyzer.summaries.passage_vowels import present_vowel_baseline


def _take(day, scale=1, goal="a"):
    return {
        "id": str(day),
        "timestamp": f"1970-01-{day:02}T00:00:00+00:00",
        "reading": {
            "goal_profile": goal,
            "token_count": 6 if scale else 0,
            "max_formant_hz": 4500,
            "formant_mode": "both",
            "optimize_formant_ceiling": False,
            "method_versions": {"formants": "4", "reading_vowels": "2", "ctc_wav2vec2": "2"},
            "vowels": {
                "AH1": [500 * scale, 1500 * scale, 2500 * scale],
                "AH0": [400, 1400, 2400],
                "EH1": [550, 1450, 2450],
            }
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
    weak, strong, _ = result["matched"]
    assert weak["label"] == "AH0" and weak["shift_percent"] is None
    assert strong["label"] == "AH1"
    assert strong["baseline_hz"] == (500, 1500, 2500)
    assert strong["shift_percent"] == pytest.approx(40)
    assert result["mean_log_shift"] == pytest.approx(math.log(1.4) / 3)
    assert result["shift_percent"] == pytest.approx(100 * (1.4 ** (1 / 3) - 1))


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
    result = SimpleNamespace(
        analysis_method_version="4", formants=SimpleNamespace(vowel_segments=measured)
    )
    reading = reading_vowels(
        result,
        alignment,
        {"goal_profile": "a", "formant_mode": "both", "optimize_formant_ceiling": False},
    )
    assert reading.token_count == 4
    assert reading.vowels == {
        "AH0": (400, 1400, 2400),
        "AH1": (600, 1600, 2600),
        "EH1": (650, 1650, 2650),
    }


def test_sparse_readings_and_other_passages_do_not_claim_slots():
    sparse = _take(2)
    sparse["reading"]["vowels"] = {"AH0": [400, 1400, 2400]}
    few = _take(3)
    few["reading"]["token_count"] = 4
    other = _take(4)
    other["reading"]["passage_id"] = "another"
    history = [None, "bad", {}, sparse, few, other, _take(5), _take(6)]
    assert _present(sparse, history)["status"] == "sparse"
    assert _present(_take(7), history)["status"] == "baseline"
    for invalid in (None, {}, {"vowels": None}, {"goal_profile": "a", "vowels": {"x": [None]}}):
        assert _present({**_take(8), "reading": invalid}, history)["status"] == "unavailable"


@pytest.mark.parametrize(
    "key",
    ["max_formant_hz", "optimize_formant_ceiling", "formant_mode", "formants", "reading_vowels"],
)
def test_different_formant_methods_are_excluded(key):
    history = [_take(i) for i in (2, 3, 4)]
    take = _take(5)
    reading = take["reading"]
    if key in reading["method_versions"]:
        reading["method_versions"][key] = "other"
    else:
        reading[key] = {
            "max_formant_hz": 6500,
            "optimize_formant_ceiling": True,
            "formant_mode": "per_vowel",
        }[key]
    result = _present(take, history)
    assert result["status"] == "incompatible" and result["count"] == 1
    assert _present(_take(6), [take, *history])["status"] == "comparison"


def test_identical_baseline_suppresses_sub_hertz_drift():
    take = _take(5)
    for triple in take["reading"]["vowels"].values():
        triple[0] += 0.1
    result = _present(take, [_take(day) for day in (2, 3, 4)])
    assert result["mean_log_shift"] > 0 and result["shift_percent"] is None
    assert all(row["shift_percent"] is None for row in result["matched"])


def test_correlated_whole_take_noise_rarely_triggers_a_headline():
    rng = random.Random(179)

    def noisy(day):
        take = _take(day)
        scale = math.exp(rng.gauss(0, 0.025))
        for label, values in take["reading"]["vowels"].items():
            take["reading"]["vowels"][label] = [v * scale for v in values]
        return take

    hits = sum(
        _present(noisy(5), [noisy(d) for d in (2, 3, 4)])["shift_percent"] is not None
        for _ in range(2000)
    )
    assert hits < 200
