"""The reading's transcript rows, rendered in jsdom.

Drives ``tests/web_golden/studio_transcript.mjs``, which renders web/app/studio/transcript-rows.ts
in fresh windows and prints the rows in order, what playback marks and what pressing seeks to.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_web.practice_flow_harness import run_harness


@pytest.fixture(scope="module")
def observed() -> dict[str, Any]:
    return run_harness("studio_transcript.mjs")


def test_rows_read_the_phrases_and_wordless_stretches_in_time_order(
    observed: dict[str, Any],
) -> None:
    case = observed["rowsAndCaption"]
    assert case["hidden"] is False
    assert case["caption"] == (
        "2 phrases, plus 1 part with no words. Bold words sat mostly outside your band."
    )
    # "Hello" sat inside the band, "there," under it: the phrase is half inside, the word bold.
    assert case["rows"] == [
        {"kind": "phrase", "time": "0:01\u20130:02", "share": "50 % inside", "fill": "50%",
         "words": ["Hello", "there,*"], "text": "Hello there,"},
        {"kind": "no-words", "time": "0:30\u20130:48", "share": None, "fill": None,
         "words": [], "text": "No words"},
        {"kind": "phrase", "time": "2:05\u20132:06", "share": "100 % inside", "fill": "100%",
         "words": ["Moon."], "text": "Moon."},
    ]
    assert case["collapsed"] is False
    assert case["showAll"] is None


def test_playback_marks_the_row_and_the_word_being_spoken(observed: dict[str, Any]) -> None:
    case = observed["playback"]
    assert case["during"] == {"playing": ["0:01\u20130:02"], "current": ["there,"]}
    assert case["silent"] == {"playing": ["0:30\u20130:48"], "current": []}
    assert case["after"] == {"playing": [], "current": []}


def test_the_time_plays_from_the_phrase_and_a_word_from_itself(observed: dict[str, Any]) -> None:
    case = observed["seeks"]
    assert case["seeks"] == [30.42, 124.92]
    assert case["label"] == "Play from 0:30"


def test_without_a_band_the_rows_carry_the_words_alone(observed: dict[str, Any]) -> None:
    case = observed["withoutBand"]
    assert case["caption"] == "2 phrases, plus 1 part with no words."
    assert [row["share"] for row in case["rows"]] == [None, None, None]
    assert case["rows"][0]["words"] == ["Hello", "there,"]


def test_a_phone_shows_six_rows_until_show_all_or_playback_reaches_a_hidden_row(
    observed: dict[str, Any],
) -> None:
    case = observed["manyRows"]
    assert case["before"] == {"collapsed": True, "showAll": "Show all 9 rows", "rows": 9}
    assert case["afterPlayback"] == {"collapsed": False, "showAll": None}
    assert observed["showAllPressed"] == {"collapsed": False, "showAll": None}


def test_a_take_with_no_words_reads_its_wordless_stretch(observed: dict[str, Any]) -> None:
    case = observed["onlyGaps"]
    assert case["caption"] == "1 part with no words."
    assert [row["text"] for row in case["rows"]] == ["No words"]


def test_a_transcript_with_no_words_and_no_stretch_hides_the_section(
    observed: dict[str, Any],
) -> None:
    case = observed["emptiedAfterWords"]
    assert case["hidden"] is True
    assert case["rows"] == []


def test_a_reading_without_a_transcript_hides_the_section(observed: dict[str, Any]) -> None:
    case = observed["noTranscript"]
    assert case["hidden"] is True
    assert case["rows"] == []
