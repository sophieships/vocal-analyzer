"""Timing the person's words against Whisper's, and reading the stored edited transcript."""

from __future__ import annotations

import pytest

from vocal_analyzer.models.edited_transcript import (
    EditedTranscript,
    EditedWord,
    PlacedWord,
    TranscriptConsumer,
    WhisperTimedWord,
    apply_transcript_edit,
    edit_transcript,
    time_edited_words,
)

WHISPER = (
    WhisperTimedWord("the", 0.0, 0.2),
    WhisperTimedWord("quick", 0.2, 1.0),
    WhisperTimedWord("fox", 1.2, 1.6),
)


def test_unchanged_words_keep_whispers_timing():
    assert time_edited_words(WHISPER, ["the", "quick", "fox"]) == (
        EditedWord("the", 0.0, 0.2, False),
        EditedWord("quick", 0.2, 1.0, False),
        EditedWord("fox", 1.2, 1.6, False),
    )


def test_whispers_surrounding_spaces_do_not_count_as_a_change():
    whisper = (WhisperTimedWord(" the", 0.0, 0.2), WhisperTimedWord(" fox,", 0.3, 0.5))

    assert time_edited_words(whisper, ["the", "fox,"]) == (
        EditedWord("the", 0.0, 0.2, False),
        EditedWord("fox,", 0.3, 0.5, False),
    )


def test_a_replaced_word_shares_its_span_by_character_count():
    # "quick" spans 0.2-1.0 s; "big" has 3 of the 8 characters: 0.2 + 0.8 * 3/8 = 0.5 s.
    assert time_edited_words(WHISPER, ["the", "big", "brown", "fox"]) == (
        EditedWord("the", 0.0, 0.2, False),
        EditedWord("big", 0.2, 0.5, True),
        EditedWord("brown", 0.5, 1.0, True),
        EditedWord("fox", 1.2, 1.6, False),
    )


def test_interior_boundaries_round_to_the_millisecond():
    whisper = (WhisperTimedWord("one", 0.0, 1.0),)

    # Thirds of a second: 0.333... and 0.666... s.
    assert time_edited_words(whisper, ["a", "b", "c"]) == (
        EditedWord("a", 0.0, 0.333, True),
        EditedWord("b", 0.333, 0.667, True),
        EditedWord("c", 0.667, 1.0, True),
    )


def test_an_inserted_word_takes_a_zero_length_span_after_the_word_before_it():
    assert time_edited_words(WHISPER, ["the", "quick", "red", "fox"])[2] == EditedWord(
        "red", 1.0, 1.0, True
    )


def test_a_word_inserted_before_the_first_takes_the_first_words_start():
    whisper = (WhisperTimedWord("the", 0.4, 0.6),)

    assert time_edited_words(whisper, ["so", "the"]) == (
        EditedWord("so", 0.4, 0.4, True),
        EditedWord("the", 0.4, 0.6, False),
    )


def test_deleted_words_leave_the_others_timed_as_whisper_timed_them():
    assert time_edited_words(WHISPER, ["the", "fox"]) == (
        EditedWord("the", 0.0, 0.2, False),
        EditedWord("fox", 1.2, 1.6, False),
    )


def test_when_every_word_changes_the_run_spans_the_whole_transcript():
    # 0.0-1.6 s over 4 characters: 0.4 s per character.
    assert time_edited_words(WHISPER, ["a", "bb", "c"]) == (
        EditedWord("a", 0.0, 0.4, True),
        EditedWord("bb", 0.4, 1.2, True),
        EditedWord("c", 1.2, 1.6, True),
    )


# Whisper heard "so" before a "No words" row from 0:30 to 0:48 and "then" after it.
AROUND_GAP = (WhisperTimedWord("so", 28.0, 30.0), WhisperTimedWord("then", 48.0, 49.0))


def test_words_typed_into_a_gap_share_the_rows_span_by_character_count():
    typed = ["so", PlacedWord("hello", 30.0, 48.0), PlacedWord("there", 30.0, 48.0), "then"]

    assert time_edited_words(AROUND_GAP, typed) == (
        EditedWord("so", 28.0, 30.0, False),
        EditedWord("hello", 30.0, 39.0, True),
        EditedWord("there", 39.0, 48.0, True),
        EditedWord("then", 48.0, 49.0, False),
    )


def test_a_hint_reaching_into_a_kept_word_is_clamped_to_the_gap():
    typed = ["so", PlacedWord("hello", 25.0, 40.0), PlacedWord("there", 25.0, 40.0), "then"]

    assert time_edited_words(AROUND_GAP, typed)[1:3] == (
        EditedWord("hello", 30.0, 35.0, True),
        EditedWord("there", 35.0, 40.0, True),
    )


def test_an_unhinted_word_opening_an_insertion_joins_the_first_hinted_words():
    typed = ["so", "oh", PlacedWord("hello", 30.0, 48.0), "then"]

    # "oh" (2) and "hello" (5) share 18 s: 30 + 18 * 2 / 7 = 35.143.
    assert time_edited_words(AROUND_GAP, typed)[1:3] == (
        EditedWord("oh", 30.0, 35.143, True),
        EditedWord("hello", 35.143, 48.0, True),
    )


def test_a_recording_without_whisper_words_takes_each_rows_span():
    typed = [PlacedWord("hi", 10.0, 12.0), PlacedWord("there", 10.0, 12.0),
             PlacedWord("again", 20.0, 25.0)]

    # "hi" (2) and "there" (5) share 2 s: 10 + 2 * 2 / 7 = 10.571.
    assert time_edited_words((), typed) == (
        EditedWord("hi", 10.0, 10.571, True),
        EditedWord("there", 10.571, 12.0, True),
        EditedWord("again", 20.0, 25.0, True),
    )


def test_matched_and_replacing_words_ignore_their_hints():
    typed = [PlacedWord("the", 5.0, 6.0), PlacedWord("big", 9.0, 9.5), "fox"]

    assert time_edited_words(WHISPER, typed) == (
        EditedWord("the", 0.0, 0.2, False),
        EditedWord("big", 0.2, 1.0, True),
        EditedWord("fox", 1.2, 1.6, False),
    )


# One phrase said three times, a row each: 0-2 s, 4-6 s and 8-10 s.
SAID_THREE_TIMES = tuple(
    WhisperTimedWord(text, start + offset, start + offset + 1.0)
    for offset in (0.0, 4.0, 8.0)
    for text, start in (("say", 0.0), ("it", 1.0))
)
ROWS = ((0.0, 2.0), (4.0, 6.0), (8.0, 10.0))


def test_a_phrase_said_several_times_keeps_each_sayings_times():
    lines = (("say", "that"), ("say", "it"), ("say", "it"))
    typed = [PlacedWord(text, *row) for row, line in zip(ROWS, lines, strict=True) for text in line]

    assert time_edited_words(SAID_THREE_TIMES, typed) == (
        EditedWord("say", 0.0, 1.0, False),
        EditedWord("that", 1.0, 2.0, True),
        EditedWord("say", 4.0, 5.0, False),
        EditedWord("it", 5.0, 6.0, False),
        EditedWord("say", 8.0, 9.0, False),
        EditedWord("it", 9.0, 10.0, False),
    )


def test_with_a_row_deleted_the_rows_left_keep_their_own_times():
    typed = [PlacedWord(text, *row) for row in (ROWS[0], ROWS[2]) for text in ("say", "it")]

    assert time_edited_words(SAID_THREE_TIMES, typed) == (
        EditedWord("say", 0.0, 1.0, False),
        EditedWord("it", 1.0, 2.0, False),
        EditedWord("say", 8.0, 9.0, False),
        EditedWord("it", 9.0, 10.0, False),
    )


@pytest.mark.parametrize(
    "word",
    [
        PlacedWord("red", 1.0, None),
        PlacedWord("red", None, 1.0),
        PlacedWord("red", 1.1, 1.0),
        PlacedWord("red", float("nan"), 1.0),
        PlacedWord("red", 1.0, float("inf")),
    ],
)
def test_a_hint_must_be_a_finite_ordered_pair(word):
    with pytest.raises(ValueError, match="start and end"):
        time_edited_words(WHISPER, ["the", "quick", word, "fox"])


@pytest.mark.parametrize("text", ["", "two words", "tab\there"])
def test_a_word_must_be_one_word(text):
    with pytest.raises(ValueError, match="without spaces"):
        time_edited_words(WHISPER, ["the", text])


def test_changed_word_count_counts_the_words_whisper_did_not_write():
    edited = edit_transcript(
        WHISPER, ["the", "big", "brown", "fox"], edited_at="2026-10-31T00:00:00Z"
    )

    assert edited.changed_word_count == 2


def test_the_edited_words_become_the_analysis_transcript():
    edited = edit_transcript(WHISPER, ["the", "red", "fox"], edited_at="2026-10-31T00:00:00Z")

    transcript = edited.transcript_result()

    assert transcript.full_text == "the red fox"
    assert [(s.text, s.start, s.end) for s in transcript.segments] == [
        ("the", 0.0, 0.2),
        ("red", 0.2, 1.0),
        ("fox", 1.2, 1.6),
    ]


#: A report whose transcript heard "hello" (0.0-0.5 s) and "world" (0.6-1.0 s).
REPORT = {
    "transcript": {
        "segments": [
            {"text": "hello", "start": 0.0, "end": 0.5},
            {"text": "world", "start": 0.6, "end": 1.0},
        ]
    }
}


def test_a_first_save_times_the_words_against_the_reports_transcript():
    edited = apply_transcript_edit(
        None, REPORT, [PlacedWord("hello"), PlacedWord("there")], edited_at="2026-11-01T10:00:00Z"
    )

    assert edited.edited_at == "2026-11-01T10:00:00Z"
    assert edited.whisper_words == (
        WhisperTimedWord("hello", 0.0, 0.5),
        WhisperTimedWord("world", 0.6, 1.0),
    )
    assert edited.words == (
        EditedWord("hello", 0.0, 0.5, False),
        EditedWord("there", 0.6, 1.0, True),
    )
    assert edited.consumed_by is None


def test_a_report_without_a_transcript_offers_its_timelines_aligned_words():
    report = {"timeline": {"word_segments": [{"text": "hi", "start": 2, "end": 2.5}]}}

    edited = apply_transcript_edit(None, report, [PlacedWord("hey")], edited_at="t")

    assert edited.whisper_words == (WhisperTimedWord("hi", 2.0, 2.5),)
    assert edited.words == (EditedWord("hey", 2.0, 2.5, True),)


def test_a_later_save_keeps_the_first_saves_whisper_words_and_consumer():
    consumer = TranscriptConsumer("1", "rerun-1", "2026-11-01T10:05:00Z")
    previous = EditedTranscript(
        edited_at="2026-11-01T10:00:00Z",
        whisper_words=(WhisperTimedWord("hello", 0.0, 0.5), WhisperTimedWord("world", 0.6, 1.0)),
        words=(EditedWord("hello", 0.0, 0.5, False), EditedWord("there", 0.6, 1.0, True)),
        consumed_by=consumer,
    )
    # The report a rerun wrote holds the person's words, not Whisper's.
    rerun_report = {"transcript": {"segments": [{"text": "there", "start": 0.6, "end": 1.0}]}}

    edited = apply_transcript_edit(
        previous,
        rerun_report,
        [PlacedWord("hello"), PlacedWord("world"), PlacedWord("again")],
        edited_at="2026-11-01T10:10:00Z",
    )

    assert edited.whisper_words == previous.whisper_words
    assert edited.words == (
        EditedWord("hello", 0.0, 0.5, False),
        EditedWord("world", 0.6, 1.0, False),
        EditedWord("again", 1.0, 1.0, True),
    )
    assert edited.consumed_by == consumer
    assert edited.edited_at == "2026-11-01T10:10:00Z"


@pytest.mark.parametrize("result", [None, {}, {"transcript": {"segments": []}}])
def test_without_whisper_words_an_unplaced_word_cannot_be_saved(result):
    with pytest.raises(ValueError, match="no transcript to edit"):
        apply_transcript_edit(
            None, result, [PlacedWord("hello", 1.0, 2.0), PlacedWord("hi")], edited_at="t"
        )


def test_without_whisper_words_words_typed_into_a_row_take_its_span():
    edited = apply_transcript_edit(None, None, [PlacedWord("hello", 1.0, 2.0)], edited_at="t")

    assert edited.whisper_words == ()
    assert edited.words == (EditedWord("hello", 1.0, 2.0, True),)


def test_the_stored_shape_reads_back():
    stored = {
        "schema": 1,
        "edited_at": "2026-10-31T09:00:00Z",
        "whisper_words": [{"text": "hi", "start": 0, "end": 0.5}],
        "words": [{"text": "hey", "start": 0, "end": 0.5, "changed": True}],
        "consumed_by": {"method_version": "1", "job_id": "abc", "at": "2026-10-31T09:01:00Z"},
    }

    edited = EditedTranscript.from_dict(stored)

    assert edited.whisper_words == (WhisperTimedWord("hi", 0.0, 0.5),)
    assert edited.words == (EditedWord("hey", 0.0, 0.5, True),)
    assert edited.consumed_by == TranscriptConsumer("1", "abc", "2026-10-31T09:01:00Z")
    assert edited.to_dict()["whisper_words"] == [{"text": "hi", "start": 0.0, "end": 0.5}]


def test_a_save_keeps_each_whisper_words_probability_beside_the_persons_words():
    report = {
        "transcript": {
            "segments": [
                {"text": "hello", "start": 0.0, "end": 0.5, "probability": 0.42},
                {"text": "world", "start": 0.6, "end": 1.0},
            ]
        }
    }

    stored = apply_transcript_edit(
        None, report, [PlacedWord("hello"), PlacedWord("word")], edited_at="t"
    ).to_dict()

    assert stored["whisper_words"] == [
        {"text": "hello", "start": 0.0, "end": 0.5, "probability": 0.42},
        {"text": "world", "start": 0.6, "end": 1.0},
    ]
    assert stored["words"] == [
        {"text": "hello", "start": 0.0, "end": 0.5, "changed": False},
        {"text": "word", "start": 0.6, "end": 1.0, "changed": True},
    ]


def test_whisper_words_probabilities_read_back_and_an_older_edit_reads_without_them():
    stored = {
        "schema": 1,
        "edited_at": "2026-11-02T09:00:00Z",
        "whisper_words": [
            {"text": "hi", "start": 0, "end": 0.5, "probability": 0.42},
            {"text": "there", "start": 0.5, "end": 1.0},
        ],
        "words": [],
        "consumed_by": None,
    }

    edited = EditedTranscript.from_dict(stored)

    assert [word.probability for word in edited.whisper_words] == [0.42, None]
    assert edited.to_dict()["whisper_words"] == [
        {"text": "hi", "start": 0.0, "end": 0.5, "probability": 0.42},
        {"text": "there", "start": 0.5, "end": 1.0},
    ]


INITIALS_REPORT = {
    "transcript": {
        "segments": [
            {"text": "dog,", "start": 0.2, "end": 0.5},
            {"text": "P", "start": 0.6, "end": 0.8},
            {"text": ".D.,", "start": 0.8, "end": 1.2, "joins_previous": True},
            {"text": "was", "start": 1.3, "end": 1.5},
        ]
    }
}


def test_a_word_typed_as_whispers_joined_words_read_keeps_those_words_unchanged():
    edited = apply_transcript_edit(
        None, INITIALS_REPORT, [PlacedWord("dog,"), PlacedWord("P.D.,"), PlacedWord("was")],
        edited_at="t",
    )

    assert edited.changed_word_count == 0
    assert edited.to_dict()["words"] == [
        {"text": "dog,", "start": 0.2, "end": 0.5, "changed": False},
        {"text": "P", "start": 0.6, "end": 0.8, "changed": False},
        {"text": ".D.,", "start": 0.8, "end": 1.2, "changed": False, "joins_previous": True},
        {"text": "was", "start": 1.3, "end": 1.5, "changed": False},
    ]
    assert edited.to_dict()["whisper_words"][2] == {
        "text": ".D.,", "start": 0.8, "end": 1.2, "joins_previous": True,
    }
    assert edited.transcript_result().full_text == "dog, P.D., was"


def test_an_edit_stored_before_joined_words_reads_and_stores_back_as_it_was():
    stored = {
        "schema": 1,
        "edited_at": "2026-11-02T09:00:00Z",
        "whisper_words": [
            {"text": "P", "start": 0.6, "end": 0.8, "probability": 0.9},
            {"text": ".D.,", "start": 0.8, "end": 1.2},
        ],
        "words": [
            {"text": "P", "start": 0.6, "end": 0.8, "changed": False},
            {"text": ".D.,", "start": 0.8, "end": 1.2, "changed": False},
        ],
        "consumed_by": None,
    }

    edited = EditedTranscript.from_dict(stored)

    assert edited.to_dict() == stored
    assert edited.transcript_result().full_text == "P .D.,"


@pytest.mark.parametrize(
    "change",
    [
        {"schema": 2},
        {"edited_at": ""},
        {"words": [{"text": "hey", "start": 0, "end": 0.5}]},
        {"words": [{"text": "hey", "start": 0.6, "end": 0.5, "changed": False}]},
        {"whisper_words": [{"text": "hi", "start": float("nan"), "end": 0.5}]},
        {"whisper_words": [{"text": "hi", "start": 0, "end": 0.5, "probability": 1.5}]},
        {"whisper_words": [{"text": "hi", "start": 0, "end": 0.5, "probability": "high"}]},
        {"whisper_words": [{"text": "hi", "start": 0, "end": 0.5, "joins_previous": 1}]},
        {"consumed_by": {"method_version": "1", "job_id": "abc"}},
    ],
)
def test_a_malformed_stored_shape_is_refused(change):
    stored = {
        "schema": 1,
        "edited_at": "2026-10-31T09:00:00Z",
        "whisper_words": [],
        "words": [],
        "consumed_by": None,
        **change,
    }

    with pytest.raises(ValueError):
        EditedTranscript.from_dict(stored)
