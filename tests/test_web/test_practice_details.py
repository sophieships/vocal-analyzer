"""The bounds a practice record's score details must meet, for native writes and the API."""

from __future__ import annotations

import pytest

from vocal_analyzer.web.practice_record import check_practice_details


def _row(**changes: object) -> dict[str, object]:
    row: dict[str, object] = {
        "segment_id": "phrase-1",
        "percent_within": 62.5,
        "median_offset": -12.0,
        "offset_iqr": 30.0,
        "scored_seconds": 4.2,
        "goal_dwell_s": 1.5,
        "error_unit": "cents",
        "eligible": True,
        "reason": None,
    }
    return {**row, **changes}


def test_complete_details_with_segment_rows_and_a_chain_are_accepted() -> None:
    check_practice_details(
        {
            **_row(),
            "segment_scores": [_row(), _row(segment_id="phrase-2", eligible=False, reason="short")],
            "phrase_text": "Hello there",
            "chain_vowel": "ee",
            "chain_index": 2,
            "chain_step": 5,
        }
    )


@pytest.mark.parametrize(
    ("details", "message"),
    [
        ({"error_unit": "semitones"}, "error_unit"),
        ({"percent_within": True}, "percent_within.*numeric"),
        ({"scored_seconds": "4"}, "scored_seconds.*numeric"),
        ({"goal_dwell_s": -0.5}, "goal_dwell_s"),
        ({"median_offset": 3.0}, "median_offset"),
        ({"offset_iqr": 3.0}, "offset_iqr"),
        ({"percent_within": 100.5}, "between 0 and 100"),
        ({"segment_id": ""}, "segment_id"),
        ({"segment_id": "x" * 33}, "segment_id"),
        ({"segment_scores": [_row()] * 9}, "8 rows"),
        ({"segment_scores": "rows"}, "8 rows"),
        (
            {"segment_scores": [{"segment_id": "a"}]},
            "complete score rows",
        ),
        (
            {"segment_scores": [_row(scored_seconds=None)]},
            "scored_seconds and error_unit",
        ),
        (
            {"segment_scores": [_row(eligible=1)]},
            "eligible",
        ),
        (
            {"segment_scores": [_row(reason=3)]},
            "reason",
        ),
        (
            {"segment_scores": [_row(percent_within=-1)]},
            "between 0 and 100",
        ),
        ({"phrase_text": "a" * 1001}, "phrase_text"),
        ({"phrase_text": 5}, "phrase_text"),
        (
            {"chain_vowel": "ee", "chain_index": 1},
            "set together",
        ),
        (
            {"chain_vowel": "", "chain_index": 1, "chain_step": 1},
            "chain_vowel",
        ),
        (
            {"chain_vowel": "ee", "chain_index": True, "chain_step": 1},
            "chain_index",
        ),
        (
            {"chain_vowel": "ee", "chain_index": 0, "chain_step": 1},
            "chain_index",
        ),
        (
            {"chain_vowel": "ee", "chain_index": 1, "chain_step": 6},
            "chain_step",
        ),
    ],
)
def test_details_outside_their_bounds_are_refused(details: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        check_practice_details(details)
