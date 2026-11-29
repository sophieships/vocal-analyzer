"""Correcting the reading's words in place, rendered in jsdom.

Drives ``tests/web_golden/studio_transcript_edit.mjs``: the transcript rows
(web/app/studio/transcript-rows.ts, transcript-editing.ts) under transcriptEdits
(web/app/studio/transcript-edits.ts), with a fake store that answers every PUT with "Hi" changed
to "Hello", a fake re-analysis and a fake answer to the analysis runtime's download question.
The question itself is web/app/runtime-consent.ts, covered by
tests/test_web/test_studio_runtime_consent_dom.py. The real timing rule is covered by
tests/test_models/test_edited_transcript.py and the PUT route by
tests/test_web/test_transcript_api.py.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_web.practice_flow_harness import run_harness

COUNT = "2 phrases, plus 1 part with no words."
HINT = " Click a word to play from it or correct it."


@pytest.fixture(scope="module")
def observed() -> dict[str, Any]:
    return run_harness("studio_transcript_edit.mjs")


def _texts(case: dict[str, Any]) -> list[str | None]:
    return [row["text"] for row in case["rows"]]


def test_at_rest_every_row_s_words_take_the_caret_and_the_caption_says_how(
    observed: dict[str, Any],
) -> None:
    case = observed["atRest"]
    assert case["caption"] == COUNT + HINT
    # Nothing is edited: no header controls.
    assert case["controls"] == []
    assert [row["tabindex"] for row in case["rows"]] == ["0", "0", "0"]


def test_words_whisper_was_unsure_of_are_marked_until_the_person_changes_them(
    observed: dict[str, Any],
) -> None:
    case = observed["unsureWords"]
    wavy = " Wavy underlines mark words Whisper was unsure of."
    assert case["whisper"] == {"words": ["Hi", "there"], "caption": COUNT + wavy + HINT}
    # "Hello" replaced "Hi"; "there" is still Whisper's.
    assert case["edited"] == {"words": ["there"], "caption": COUNT + " You edited 1." + wavy + HINT}


def test_a_click_on_a_word_plays_from_it_and_opens_the_row_at_the_clicked_letter(
    observed: dict[str, Any],
) -> None:
    case = observed["clickPlacesCaret"]
    # "there" starts at 1.5 s and the press does not start playback.
    assert case["seeks"] == [[1.5, False]]
    assert case["rows"][0]["input"] == "Hi there"
    # Two letters into "there": "Hi " is 3 characters.
    assert case["caret"] == 5
    assert case["focused"] == "va-trow__input"
    # No prompt: the one question is the runtime's, answered at once where it is installed.
    assert case["asks"] == 1


def test_enter_saves_the_whole_transcript_and_moves_to_the_start_of_the_next_row(
    observed: dict[str, Any],
) -> None:
    case = observed["enterSavesAndMovesOn"]
    assert case["puts"] == [
        {
            "id": "s1",
            "words": [
                {"text": "Hello", "start": 1, "end": 1.9},
                {"text": "there", "start": 1, "end": 1.9},
                {"text": "Moon.", "start": 124.9, "end": 126.3},
            ],
        }
    ]
    moved = case["moved"]
    assert moved["rows"][0]["text"] == "Hello there"
    assert moved["rows"][1]["input"] == ""
    assert moved["caret"] == 0
    # The save landing while the next row is open leaves the rows as they are.
    assert case["landed"]["rows"][1]["input"] == ""
    assert case["landed"]["controls"] == []


def test_once_nothing_is_open_the_rows_read_the_stored_words_with_the_change_underlined(
    observed: dict[str, Any],
) -> None:
    left = observed["enterSavesAndMovesOn"]["left"]
    assert _texts(left) == ["Hello there", "No words", "Moon."]
    assert left["rows"][0]["changed"] == ["Hello"]
    assert left["caption"] == COUNT + " You edited 1." + HINT
    assert left["controls"] == ["Show Whisper's words", "Re-analyze with your words"]
    # Escape left the "No words" row and its time keeps the focus after the rows draw again.
    assert left["focused"] == "va-trow__time@30.42"
    assert observed["enterSavesAndMovesOn"]["lanes"] == ["Hi there Moon.", "Hello there Moon."]


def test_words_typed_into_a_no_words_row_carry_its_span(observed: dict[str, Any]) -> None:
    case = observed["noWordsRowTyped"]
    assert case["opened"] == ""
    assert case["words"][2:4] == [
        {"text": "la", "start": 30.42, "end": 47.98},
        {"text": "la", "start": 30.42, "end": 47.98},
    ]
    assert case["next"] == "Moon."


def test_escape_saves_the_row_and_leaves_focus_on_its_time(observed: dict[str, Any]) -> None:
    case = observed["escapeSaves"]
    assert case["puts"] == [["Hi", "there", "Noon."]]
    assert case["focused"] == "va-trow__time@124.9"
    assert case["input"] is None


def test_leaving_a_row_whose_words_did_not_change_saves_nothing(observed: dict[str, Any]) -> None:
    case = observed["unchangedSavesNothing"]
    assert case["puts"] == 0
    assert _texts(case) == ["Hi there", "No words", "Moon."]


def test_not_now_on_the_runtime_download_leaves_the_words_and_asks_again_next_time(
    observed: dict[str, Any],
) -> None:
    case = observed["runtimeDeclined"]
    assert case["declined"] is None
    assert case["opened"] == "Hi there"
    # Once agreed, the next row opens without asking.
    assert case["asks"] == 2
    assert case["puts"] == 0


def test_a_failed_save_reports_keeps_the_typed_words_and_the_next_save_carries_them(
    observed: dict[str, Any],
) -> None:
    case = observed["failedSave"]
    assert case["problems"] == ["Couldn't save your words", "Couldn't save your words"]
    assert _texts(case["after"]) == ["Hello there", "No words", "Moon."]
    assert case["puts"] == [["Hello", "there", "Moon."], ["Hello", "there", "Noon."]]


def test_show_whisper_s_words_swaps_every_row_and_back(observed: dict[str, Any]) -> None:
    case = observed["storedEdit"]
    assert case["before"]["rows"][0]["changed"] == ["Hello"]
    whisper = case["whisper"]
    assert _texts(whisper) == ["Hi there", "No words", "Moon."]
    assert whisper["controls"] == ["Show your words", "Re-analyze with your words"]
    assert whisper["caption"] == COUNT + " You edited 1. Showing Whisper's words."
    # Whisper's words play from a click and do not open.
    assert [row["tabindex"] for row in whisper["rows"]] == [None, None, None]
    assert case["clicked"] == {"seeks": [[1, False]], "input": None}
    assert _texts(case["back"]) == ["Hello there", "No words", "Moon."]


def test_a_changed_word_shows_what_whisper_heard_and_restores_the_phrase(
    observed: dict[str, Any],
) -> None:
    case = observed["heardPopover"]
    shown = {"text": "Whisper heard: Hi there", "restore": True}
    # Pointing waits a moment, then shows; pointing away closes it.
    assert case["soon"] is None
    assert case["hovered"] == shown
    assert case["away"] is None
    assert case["focusedWord"] == shown
    assert case["escaped"] == {"heard": None, "focused": "va-trow__word is-changed@1"}
    assert case["restored"] == [["Hi", "there", "Moon."]]
    assert case["focused"] == "va-trow__time@1"


def test_a_word_whisper_continued_reads_joined_in_the_row_the_open_row_and_whisper_heard(
    observed: dict[str, Any],
) -> None:
    case = observed["joinedWords"]
    assert case["rows"] == ["My P.D.,", "No words", "Moon."]
    assert case["opened"] == "My P.D.,"
    # Leaving the row as it opened saves nothing.
    assert case["unchangedPuts"] == 0
    assert case["editedRows"] == ["Your P.D.,", "No words", "Moon."]
    assert case["heard"] == "Whisper heard: My P.D.,"
    assert case["restored"] == [["My", "P.D.,", "Moon."]]


def test_re_analyze_with_your_words_shows_while_the_analysis_used_other_words(
    observed: dict[str, Any],
) -> None:
    case = observed["rerunButton"]
    assert case["consumed"] == ["Show Whisper's words"]
    assert case["since"] == ["Show Whisper's words", "Re-analyze with your words"]
    assert case["reanalyses"] == 1


def test_a_re_analysis_saves_the_open_row_and_leaves_the_words_read_only(
    observed: dict[str, Any],
) -> None:
    case = observed["settleForReanalysis"]
    assert case["source"] == "edited"
    assert case["puts"] == 1
    assert case["caption"] == COUNT + " You edited 1."
    assert case["controls"] == ["Show Whisper's words"]
    assert [row["tabindex"] for row in case["rows"]] == [None, None, None]


def test_a_re_analysis_waits_when_the_open_row_could_not_be_saved(observed: dict[str, Any]) -> None:
    case = observed["settleFailed"]
    assert case["source"] is None
    # The row stays open with the typed words, as TRANSCRIPT-EDITING.md says.
    assert case["rows"][0]["input"] == "Hello there"
    assert _texts(case) == [None, "No words", "Moon."]


def test_re_analyze_after_a_failed_save_sends_the_typed_words_again(
    observed: dict[str, Any],
) -> None:
    case = observed["failedSaveThenReanalyze"]
    typed = ["Hello", "there", "Moon."]
    # The second PUT lands, so the re-analysis runs.
    assert case["lands"] == {
        "puts": [typed, typed],
        "reanalyses": 1,
        "problems": ["Couldn't save your words"],
        "tabindex": [None, None, None],
    }
    # It fails again: the problem shows again, nothing runs and the words stay editable.
    assert case["failsAgain"] == {
        "puts": [typed, typed],
        "reanalyses": 0,
        "problems": ["Couldn't save your words", "Couldn't save your words"],
        "tabindex": ["0", "0", "0"],
    }


def test_a_re_analysis_that_never_runs_leaves_the_words_editable_again(
    observed: dict[str, Any],
) -> None:
    case = observed["rerunNotRun"]
    assert case["source"] == "edited"
    assert case["settled"] == [None, None, None]
    assert case["tabindex"] == ["0", "0", "0"]
    assert case["controls"] == ["Show Whisper's words", "Re-analyze with your words"]
    assert case["opened"] == "Moon."


def test_an_edit_equal_to_whisper_s_words_shows_no_controls_and_re_analyzes_with_whisper(
    observed: dict[str, Any],
) -> None:
    assert observed["unchangedEdit"] == {"controls": [], "source": "whisper"}


def test_a_deleted_word_counts_as_an_edit(observed: dict[str, Any]) -> None:
    case = observed["deletedWord"]
    assert _texts(case["before"]) == ["Hi", "No words", "Moon."]
    assert case["before"]["caption"] == COUNT + " You edited 1." + HINT
    assert _texts(case["whisper"]) == ["Hi there", "No words", "Moon."]


def test_leaving_the_reading_saves_the_open_row_and_never_re_analyzes(
    observed: dict[str, Any],
) -> None:
    assert observed["leavingSaves"] == {"puts": [["Hello", "there", "Moon."]], "reanalyses": 0}


def test_on_a_touch_screen_a_tap_plays_until_edit_and_done_ends_editing(
    observed: dict[str, Any],
) -> None:
    case = observed["touch"]
    assert case["before"]["controls"] == ["Edit"]
    assert case["before"]["caption"] == COUNT
    assert case["tapped"] == {"seeks": [[1, False]], "input": None}
    editing = case["editing"]
    assert editing["editing"] is True
    assert editing["controls"] == ["Done"]
    assert editing["caption"] == COUNT + " Tap the words to correct them."
    # While editing a tap places the caret and plays nothing: "Hi " and one letter of "there".
    assert case["opened"] == {"input": "Hi there", "caret": 4, "seeks": 1}
    assert case["puts"] == [["Hi", "where", "Moon."]]
    assert case["done"]["editing"] is False
    assert case["done"]["controls"] == [
        "Show Whisper's words",
        "Re-analyze with your words",
        "Edit",
    ]
    # Outside editing, a tap on a changed word plays from it and shows what Whisper heard.
    assert case["heard"] == "Whisper heard: Hi there"
    assert case["seeks"] == [[1, False], [1, False]]
