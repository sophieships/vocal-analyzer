"""The reading's transcript rows, rendered in jsdom.

Drives ``tests/web_golden/studio_transcript.mjs``, which renders web/app/studio/transcript-rows.ts
in fresh windows and prints the rows in order, what playback marks, what pressing seeks to and
how following scrolls, with the sizes and positions jsdom does not lay out given by the harness.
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
        {
            "kind": "phrase",
            "time": "0:01\u20130:02",
            "share": "50% inside",
            "fill": "50%",
            "words": ["Hello", "there,*"],
            "text": "Hello there,",
        },
        {
            "kind": "no-words",
            "time": "0:30\u20130:48",
            "share": None,
            "fill": None,
            "words": [],
            "text": "No words",
        },
        {
            "kind": "phrase",
            "time": "2:05\u20132:06",
            "share": "100% inside",
            "fill": "100%",
            "words": ["Moon."],
            "text": "Moon.",
        },
    ]
    assert case["collapsed"] is False
    assert case["showAll"] is None


def test_playback_marks_the_row_and_the_word_being_spoken(observed: dict[str, Any]) -> None:
    case = observed["playback"]
    assert case["during"] == {"playing": ["0:01\u20130:02"], "current": ["there,"]}
    assert case["between"] == {"playing": ["0:01\u20130:02"], "current": ["Hello"]}
    assert case["silent"] == {"playing": ["0:30\u20130:48"], "current": []}
    assert case["after"] == {"playing": [], "current": []}


def test_the_time_plays_the_phrase_and_a_word_seeks_to_itself(observed: dict[str, Any]) -> None:
    case = observed["seeks"]
    assert case["seeks"] == [[30.42, True], [124.92, False]]
    assert case["label"] == "Play 0:30\u20130:48"


def test_up_and_down_in_the_list_move_to_the_phrase_before_or_after(
    observed: dict[str, Any],
) -> None:
    case = observed["steps"]
    assert case["afterDown"] == {"seeks": [[30.42, False]], "focused": "0:30\u20130:48"}
    assert case["afterUp"] == {
        "seeks": [[30.42, False], [1, False]],
        "focused": "0:01\u20130:02",
    }
    # Past the last row nothing moves, and in a text box the arrows move the caret.
    assert case["pastLast"] == 2
    assert case["inText"] == 2


def test_the_window_follows_the_spoken_line_until_the_person_scrolls(
    observed: dict[str, Any],
) -> None:
    case = observed["following"]
    # The line 600 px down a 300 px window over 1000 px of rows: 600 - 300/3.
    assert case["first"] == {"top": 500, "behavior": "smooth"}
    # A second word on the same line does not scroll again.
    assert case["onOneLine"] == 1
    # After a wheel the window stays put and the pill shows the playing row's time.
    assert case["detached"] == {
        "scrolls": 1,
        "pill": {
            "hidden": False,
            "text": "Follow playback0:01",
            "label": "Follow playback, 0:01",
        },
    }
    assert case["paused"] is True
    # The pill follows again at once: the new line 640 px down scrolls to 640 - 100.
    assert case["pressed"] == {"scrolls": [{"top": 540, "behavior": "smooth"}], "pill": True}
    # Page Down stops following again; a seek follows again.
    assert case["byKey"] == 2
    assert case["sought"] == [{"top": 500, "behavior": "smooth"}]
    assert case["pillAfterSeek"] is True


def test_a_press_on_a_word_keeps_the_window_and_the_next_line_follows(
    observed: dict[str, Any],
) -> None:
    case = observed["pressHolds"]
    # "Hello" 600 px down is on screen where it was pressed: no scroll, then or as it plays on.
    assert case["pressed"] == 0
    # "there," 640 px down is the next line: 640 - 300/3.
    assert case["next"] == [{"top": 540, "behavior": "smooth"}]


def test_the_window_holds_still_while_the_caret_is_in_the_transcript(
    observed: dict[str, Any],
) -> None:
    case = observed["caret"]
    assert case["typing"] == 0
    assert case["after"] == [{"top": 500, "behavior": "smooth"}]


def test_reduced_motion_jumps_to_the_line(observed: dict[str, Any]) -> None:
    assert observed["reducedMotion"] == [{"top": 500, "behavior": "auto"}]


def test_a_phone_page_follows_in_the_band_above_the_docked_timeline(
    observed: dict[str, Any],
) -> None:
    case = observed["phonePage"]
    # Band 56-500 px: the line at 700 px moves to 56 + 444/3 = 204 px.
    assert case["followed"] == [{"top": 496, "behavior": "smooth"}]
    # A touch drag stops following; with the timeline undocked the page does not move.
    assert case["afterTouch"] == 1
    assert case["undocked"] == 1


def test_without_a_band_the_rows_carry_the_words_alone(observed: dict[str, Any]) -> None:
    case = observed["withoutBand"]
    assert case["caption"] == "2 phrases, plus 1 part with no words."
    assert [row["share"] for row in case["rows"]] == [None, None, None]
    assert case["rows"][0]["words"] == ["Hello", "there,"]


def test_a_take_mostly_outside_the_band_has_no_bold_word_and_says_so(
    observed: dict[str, Any],
) -> None:
    case = observed["mostlyOutside"]
    # All three words sat outside the band: none is bold, and the shares still read 0 %.
    assert case["caption"] == (
        "2 phrases, plus 1 part with no words. Most words sat outside your band."
    )
    assert [row["words"] for row in case["rows"]] == [["Hello", "there,"], [], ["Moon."]]
    assert [row["share"] for row in case["rows"]] == ["0% inside", None, "0% inside"]


def test_a_phone_shows_six_rows_until_show_all_or_playback_reaches_a_hidden_row(
    observed: dict[str, Any],
) -> None:
    case = observed["manyRows"]
    assert case["before"] == {"collapsed": True, "showAll": "Show all 9 rows", "rows": 9}
    assert case["afterPlayback"] == {"collapsed": False, "showAll": None}
    assert observed["showAllPressed"] == {"collapsed": False, "showAll": None}


def test_a_phone_counts_a_no_words_row_as_half_a_row(observed: dict[str, Any]) -> None:
    case = observed["halfRows"]
    # 3 x 0.5 + 4 = 5.5; a fifth phrase would make 6.5.
    assert case["before"] == {
        "collapsed": True,
        "showAll": "Show all 9 rows",
        "shown": ["No words", "No words", "No words", "w0", "w1", "w2", "w3"],
    }
    assert case["atFourth"] is True
    assert case["atFifth"] is False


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
