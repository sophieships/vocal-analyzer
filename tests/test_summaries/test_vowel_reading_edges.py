"""Which vowels of a read passage count, and when a vowel is said to have moved.

A reading is compared with the first three earlier readings of the same goal,
passage and method. A vowel is reported as moved only when its mean log shift
over F1-F3 exceeds both 0.015 and the spread of those three readings. The take's
headline needs three times the largest whole-take deviation.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from vocal_analyzer.models.results import VowelSegment
from vocal_analyzer.models.timeline import AlignedVowelSegment
from vocal_analyzer.summaries.passage_vowels import (
    ReadingVowels,
    present_vowel_baseline,
    reading_vowels,
)

GOAL = "feminine_reference"


def _take(day: int, scale: float = 1.0, *, timestamp: str | None = None) -> dict[str, Any]:
    """A stored reading of three vowels; ``scale`` moves F1-F3 of every one of them."""
    vowels = {"AH1": (500, 1500, 2500), "EH1": (550, 1450, 2450), "IY1": (300, 2300, 3000)}
    return {
        "id": f"take-{day}",
        "timestamp": timestamp or f"2026-01-{day:02}T12:00:00+00:00",
        "reading": {
            "goal_profile": GOAL,
            "token_count": 9,
            "max_formant_hz": 5500,
            "formant_mode": "both",
            "optimize_formant_ceiling": False,
            "method_versions": {"formants": "6", "reading_vowels": "2", "ctc_wav2vec2": "2"},
            "vowels": {
                label: [value * scale for value in triple] for label, triple in vowels.items()
            },
        },
    }


def _present(take: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any]:
    return present_vowel_baseline(take["reading"], take["id"], take["timestamp"], history, GOAL, 0)


@pytest.mark.parametrize(
    ("scale", "percent"),
    [
        (0.9, -10),  # ln 0.9 = -0.105: a lowering is a change too
        (1.02, 2),  # ln 1.02 = 0.0198, just above the 0.015 floor
        (1.01, None),  # ln 1.01 = 0.00995, below the floor
        (0.99, None),
    ],
)
def test_a_shift_is_reported_in_its_own_direction_above_the_floor(scale, percent) -> None:
    result = _present(_take(8, scale), [_take(day) for day in (2, 3, 4)])

    assert result["status"] == "comparison"
    expected = percent if percent is None else pytest.approx(percent)
    assert result["shift_percent"] == expected
    assert [row["shift_percent"] for row in result["matched"]] == [expected] * 3


def test_an_earlier_reading_that_was_lower_widens_the_usual_spread() -> None:
    # The middle reading is the baseline and one lies 20% below it, so a rise of
    # 10% (0.095) stays inside the spread already seen (|ln 0.8| = 0.223).
    result = _present(_take(8, 1.1), [_take(2), _take(3), _take(4, 0.8)])

    assert [row["shift_percent"] for row in result["matched"]] == [None] * 3
    assert result["shift_percent"] is None


def test_the_baseline_counts_readings_up_to_the_third() -> None:
    history = [_take(day) for day in (2, 3, 4)]

    seen = [_present(_take(8), history[:earlier]) for earlier in range(4)]

    assert [(row["status"], row["count"]) for row in seen] == [
        ("building", 1),
        ("building", 2),
        ("baseline", 3),
        ("comparison", 3),
    ]


def test_a_reading_with_too_few_vowels_is_not_counted_itself() -> None:
    sparse = _take(8)
    sparse["reading"]["vowels"] = {"AH1": [500, 1500, 2500]}

    result = _present(sparse, [_take(2), _take(3)])

    assert (result["status"], result["count"]) == ("sparse", 2)


def test_readings_without_a_recorded_method_do_not_fill_the_baseline() -> None:
    history = [_take(day) for day in (2, 3, 4)]
    for row in history:
        del row["reading"]["method_versions"]

    result = _present(_take(8), history)

    assert (result["status"], result["count"]) == ("incompatible", 1)
    assert result["matched"] == []


def test_earlier_means_earlier_in_time_not_on_the_local_clock() -> None:
    # 23:30 at UTC-5 on the 5th is 04:30 UTC on the 6th, four hours after the
    # current reading, so only two readings came before it.
    abroad = _take(5, timestamp="2026-01-05T23:30:00-05:00")
    current = _take(6, timestamp="2026-01-06T00:30:00+00:00")

    result = _present(current, [_take(2), _take(3), abroad])

    assert (result["status"], result["count"]) == ("baseline", 3)


def _read(
    vowels: list[tuple[str, int | None, float, float, float | None]],
    *,
    backend: str = "ctc_wav2vec2",
    **settings: Any,
) -> ReadingVowels:
    """Measure ``(aligner label, stress, F1, F2, F3)`` vowels laid out one after another."""
    spans = [(index + 0.1234, index + 0.2468) for index in range(len(vowels))]
    alignment = SimpleNamespace(
        backend_name=backend,
        phone_segments=[True],
        vowel_segments=[
            AlignedVowelSegment(label, start, end, stress=stress)
            for (label, stress, *_), (start, end) in zip(vowels, spans, strict=True)
        ],
    )
    segments = [
        VowelSegment(start, end, end - start, f1, f2, f3, 1.0, "mid-central")
        for (_, _, f1, f2, f3), (start, end) in zip(vowels, spans, strict=True)
    ]
    result = SimpleNamespace(
        analysis_method_version="6", formants=SimpleNamespace(vowel_segments=segments)
    )
    return reading_vowels(
        result,  # type: ignore[arg-type]
        alignment,  # type: ignore[arg-type]
        {
            "goal_profile": GOAL,
            "formant_mode": "both",
            "optimize_formant_ceiling": False,
            **settings,
        },
    )


def test_labels_carry_one_stress_digit_and_keep_secondary_stress() -> None:
    reading = _read(
        [
            ("AH1", 1, 500, 1500, 2500),
            ("AH0", 0, 480, 1400, 2400),
            ("OW2", 2, 450, 900, 2600),
            ("IY", None, 300, 2300, 3000),  # no stress recorded: no label to compare it under
        ]
    )

    assert reading.vowels == {
        "AH1": (500, 1500, 2500),
        "AH0": (480, 1400, 2400),
        "OW2": (450, 900, 2600),
    }
    assert reading.token_count == 3


def test_vowels_with_impossible_formants_stay_out_of_the_median() -> None:
    reading = _read(
        [
            ("AH1", 1, 500, 1500, 2500),
            ("AH1", 1, 0, 1700, 2700),
            ("AH1", 1, 700, 1900, 1800),
            ("AH1", 1, 700, 1900, None),
        ]
    )

    assert reading.vowels == {"AH1": (500, 1500, 2500)}
    assert reading.token_count == 1


def test_only_the_phone_aligner_supplies_reading_vowels() -> None:
    reading = _read([("AH1", 1, 500, 1500, 2500)], backend="whisper")

    assert reading.vowels == {}
    assert reading.token_count == 0


def test_a_reading_keeps_the_passage_and_settings_it_was_measured_with() -> None:
    reading = _read(
        [("AH1", 1, 500, 1500, 2500)],
        passage_id="rainbow",
        max_formant_hz=5000.0,
        optimize_formant_ceiling=True,
    )

    assert reading.goal_profile == GOAL
    assert reading.passage_id == "rainbow"
    assert reading.max_formant_hz == 5000.0
    assert reading.optimize_formant_ceiling is True
