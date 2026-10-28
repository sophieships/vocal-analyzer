"""The reading's transcript, rendered in jsdom.

Drives ``tests/web_golden/studio_transcript.mjs``, which renders web/app/studio/transcript.ts
in fresh windows and prints the paragraph's words and wordless stretches in order.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_web.practice_flow_harness import run_harness

WORD = "va-transcript__word"
GAP = "va-transcript__gap"


@pytest.fixture(scope="module")
def observed() -> dict[str, Any]:
    return run_harness("studio_transcript.mjs")


def test_wordless_stretches_read_in_time_order_between_the_words(observed: dict[str, Any]) -> None:
    case = observed["wordsAndGaps"]
    assert case["hidden"] is False
    assert case["pieces"] == [
        {"kind": WORD, "text": "Hello"},
        {"kind": GAP, "text": "No words, 0:30\u20130:48"},
        {"kind": GAP, "text": "No words, 1:24\u20131:39"},
        {"kind": WORD, "text": "Moon."},
        {"kind": GAP, "text": "No words, 5:30\u20135:35"},
    ]
    # Pressing a word plays from it; a wordless stretch is not a word to seek to.
    assert case["seeks"] == [1.0, 124.92]


def test_a_take_with_no_words_reads_its_wordless_stretch(observed: dict[str, Any]) -> None:
    assert observed["onlyGaps"]["pieces"] == [{"kind": GAP, "text": "No words, 0:30\u20130:48"}]


def test_a_transcript_saved_without_spans_reads_its_words(observed: dict[str, Any]) -> None:
    assert observed["storedBeforeGaps"]["pieces"] == [{"kind": WORD, "text": "Hello"}]


def test_a_transcript_with_no_words_and_no_stretch_hides_the_card(observed: dict[str, Any]) -> None:
    case = observed["emptiedAfterWords"]
    assert case["hidden"] is True
    assert case["pieces"] == []


def test_a_reading_without_a_transcript_hides_the_card(observed: dict[str, Any]) -> None:
    case = observed["noTranscript"]
    assert case["hidden"] is True
    assert case["pieces"] == []
