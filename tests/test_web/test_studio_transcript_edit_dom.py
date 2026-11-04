"""Editing the reading's words, rendered in jsdom.

Drives ``tests/web_golden/studio_transcript_edit.mjs``: the transcript rows
(web/app/studio/transcript-rows.ts) under transcriptEdits (web/app/studio/transcript-edits.ts),
with a fake store that answers every PUT with "Hi" changed to "Hello", a fake re-analysis and a
fake answer to the analysis runtime's download question. The question itself is
web/app/runtime-consent.ts, covered by tests/test_web/test_runtime_consent_dom.py.
The real timing rule is covered by tests/test_models/test_edited_transcript.py and the PUT
route by tests/test_web/test_transcript_api.py.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_web.practice_flow_harness import run_harness

PROMPT = "Use your words for the analysis?"
EDITING = "Editing. Change any word; it keeps its place in the recording."


@pytest.fixture(scope="module")
def observed() -> dict[str, Any]:
    return run_harness("studio_transcript_edit.mjs")


def _texts(case: dict[str, Any]) -> list[str | None]:
    return [row["text"] for row in case["rows"]]


def test_every_row_has_the_pencil_at_rest_no_words_rows_included(
    observed: dict[str, Any],
) -> None:
    rows = observed["atRest"]["rows"]
    assert [row["pencil"] for row in rows] == [
        "Edit words, 0:01\u20130:02",
        "Edit words, 0:30\u20130:48",
        "Edit words, 2:05\u20132:06",
    ]
    assert [row["chip"] for row in rows] == [None, None, None]


def test_the_runtime_is_asked_for_before_the_prompt_and_not_now_leaves_the_row_closed(
    observed: dict[str, Any],
) -> None:
    case = observed["runtimeDeclined"]
    assert case["declined"] is None
    assert case["closed"] == {"input": None, "pencils": 3}
    assert case["prompt"] == PROMPT
    # Both taps asked with no sheet open: the prompt follows the download's yes.
    assert case["asks"] == [None, None]
    assert case["puts"] == 0
    assert case["input"] == "Hi there"


def test_the_pencil_opens_the_row_s_words_in_a_box(observed: dict[str, Any]) -> None:
    case = observed["editOpens"]
    assert case["prompt"] == PROMPT
    assert case["caption"] == EDITING
    assert case["rows"][0]["input"] == "Hi there"
    assert case["rows"][0]["pencil"] is None
    assert case["focused"] == "va-trow__input"


def test_enter_puts_the_whole_transcript_and_the_rows_read_the_stored_words(
    observed: dict[str, Any],
) -> None:
    case = observed["enterCommits"]
    assert case["puts"] == [
        {
            "id": "s1",
            "words": [
                {"text": "Hello", "start": 1.0, "end": 1.9},
                {"text": "there", "start": 1.0, "end": 1.9},
                {"text": "Moon.", "start": 124.9, "end": 126.3},
            ],
        }
    ]
    assert case["reruns"] == []
    assert _texts(case) == ["Hello there", "No words", "Moon."]
    assert case["rows"][0]["chip"] == "Edited"
    assert case["rows"][0]["swap"] == "Show original"
    assert case["caption"] == "2 phrases, plus 1 part with no words. You edited 1."
    # The timeline's words lane gets the stored words as soon as they are stored.
    assert case["lanes"] == ["Hi there Moon.", "Hello there Moon."]


def test_words_typed_into_a_no_words_row_carry_its_span(observed: dict[str, Any]) -> None:
    words = observed["noWordsRowCommits"]["words"]
    assert words[2:4] == [
        {"text": "la", "start": 30.42, "end": 47.98},
        {"text": "la", "start": 30.42, "end": 47.98},
    ]


def test_escape_restores_the_row_without_storing(observed: dict[str, Any]) -> None:
    case = observed["escapeRestores"]
    assert case["puts"] == 0
    assert _texts(case) == ["Hi there", "No words", "Moon."]
    assert case["caption"] == "2 phrases, plus 1 part with no words."


def test_the_prompt_shows_on_the_first_pencil_tap_only(observed: dict[str, Any]) -> None:
    assert observed["promptOnce"] == {"first": PROMPT, "second": None}


def test_accepting_re_analyzes_once_when_the_reading_closes_after_an_edit(
    observed: dict[str, Any],
) -> None:
    # Two rows stored, each with Done: one re-analysis, when the reading closes.
    assert observed["acceptedRerunsWhenLeaving"] == {
        "afterDone": [],
        "afterSecondDone": [],
        "puts": 2,
        "reruns": ["s1"],
    }
    assert observed["acceptedThenCancelled"] == {"reruns": []}
    assert observed["leavingMidEdit"] == {"puts": 1, "reruns": ["s1"]}


def test_re_analyze_stores_the_open_row_and_leaves_the_rows_read_only(
    observed: dict[str, Any],
) -> None:
    case = observed["reanalyzeSettles"]
    assert case["source"] == "edited"
    assert case["puts"] == 1
    # The re-analysis Re-analyze started is the batch's one: closing the reading adds none.
    assert case["reruns"] == []
    assert case["pencils"] == 0
    assert _texts(case) == ["Hello there", "No words", "Moon."]
    assert observed["reanalyzeFailedSave"] == {"source": None, "input": "Hello there"}


def test_a_deleted_word_marks_its_row_edited(observed: dict[str, Any]) -> None:
    case = observed["deletedWord"]
    assert _texts(case["before"]) == ["Hi", "No words", "Moon."]
    assert case["before"]["rows"][0]["chip"] == "Edited"
    assert case["before"]["caption"] == "2 phrases, plus 1 part with no words. You edited 1."
    assert _texts(case["original"]) == ["Hi there", "No words", "Moon."]


def test_a_failed_save_reports_and_keeps_the_row_open(observed: dict[str, Any]) -> None:
    case = observed["failedSaveKeepsRowOpen"]
    assert case["problems"] == ["Couldn't save your words"]
    assert case["rows"][0]["input"] == "Hello there"
    assert case["caption"] == EDITING


def test_show_original_swaps_an_edited_row_to_whisper_s_words_and_back(
    observed: dict[str, Any],
) -> None:
    case = observed["storedEdit"]
    assert _texts(case["before"]) == ["Hello there", "No words", "Moon."]
    assert _texts(case["original"]) == ["Hi there", "No words", "Moon."]
    assert case["original"]["rows"][0]["swap"] == "Show your words"
    assert _texts(case["back"]) == ["Hello there", "No words", "Moon."]
    assert case["editing"]["rows"][0]["was"] == "Was: Hi there"
    assert case["restored"] == "Hi there"


def test_an_edit_equal_to_whisper_s_words_has_no_chip_and_re_analyzes_with_whisper(
    observed: dict[str, Any],
) -> None:
    assert observed["unchangedEdit"] == {"chips": 0, "source": "whisper"}
