"""Tests for transcription data models."""

import math

import pytest

from vocal_analyzer.models.transcription import (
    TranscriptResult,
    TranscriptSegment,
    VowelFormant,
    check_word_intervals,
)


def test_segment_round_trip():
    seg = TranscriptSegment(text="hello", start=0.5, end=1.2)
    restored = TranscriptSegment.from_dict(seg.to_dict())
    assert restored.text == seg.text
    assert restored.start == seg.start
    assert restored.end == seg.end


def test_a_segments_probability_survives_a_round_trip():
    stored = TranscriptSegment(text="hello", start=0.5, end=1.2, probability=0.42).to_dict()

    assert stored == {"text": "hello", "start": 0.5, "end": 1.2, "probability": 0.42}
    assert TranscriptSegment.from_dict(stored).probability == 0.42


def test_a_segment_without_a_probability_stores_none_and_reads_back_none():
    stored = TranscriptSegment(text="hello", start=0.5, end=1.2).to_dict()

    assert "probability" not in stored
    # A transcript stored before probabilities were kept reads the same way.
    assert TranscriptSegment.from_dict({"text": "hi", "start": 0, "end": 1}).probability is None


def test_a_result_keeps_each_words_probability_through_storage():
    result = TranscriptResult(
        full_text="hello world",
        segments=[
            TranscriptSegment(text="hello", start=0.5, end=1.2, probability=0.9),
            TranscriptSegment(text="world", start=1.3, end=1.8),
        ],
        model_name="base",
        vowel_formants=[],
    )

    restored = TranscriptResult.from_dict(result.to_dict())

    assert [segment.probability for segment in restored.segments] == [0.9, None]


def test_a_continuing_word_is_stored_with_its_flag_and_an_older_word_reads_unchanged():
    stored = TranscriptSegment(text=".D.,", start=0.8, end=1.2, joins_previous=True).to_dict()
    older = {"text": "P", "start": 0.6, "end": 0.8, "probability": 0.9}

    assert stored == {"text": ".D.,", "start": 0.8, "end": 1.2, "joins_previous": True}
    assert TranscriptSegment.from_dict(stored).joins_previous is True
    # A word stored before the flag existed starts a new word and stores back as it was.
    assert TranscriptSegment.from_dict(older).joins_previous is False
    assert TranscriptSegment.from_dict(older).to_dict() == older


def test_vowel_formant_round_trip():
    vf = VowelFormant(
        segment=TranscriptSegment(text="world", start=1.3, end=1.8),
        f1_median=520.3,
        f2_median=1750.1,
        f3_median=2900.0,
        num_frames=12,
    )
    restored = VowelFormant.from_dict(vf.to_dict())
    assert restored.segment.text == "world"
    assert restored.f1_median == 520.3
    assert restored.f2_median == 1750.1
    assert restored.f3_median == 2900.0
    assert restored.num_frames == 12


def test_transcript_result_round_trip():
    result = TranscriptResult(
        full_text="hello world",
        segments=[
            TranscriptSegment(text="hello", start=0.5, end=1.2),
            TranscriptSegment(text="world", start=1.3, end=1.8),
        ],
        model_name="base",
        vowel_formants=[
            VowelFormant(
                segment=TranscriptSegment(text="hello", start=0.5, end=1.2),
                f1_median=500.0,
                f2_median=1600.0,
                f3_median=2800.0,
                num_frames=7,
            ),
        ],
    )
    data = result.to_dict()
    restored = TranscriptResult.from_dict(data)

    assert restored.full_text == "hello world"
    assert len(restored.segments) == 2
    assert restored.model_name == "base"
    assert len(restored.vowel_formants) == 1
    assert restored.vowel_formants[0].segment.text == "hello"


def test_transcript_result_empty_vowel_formants():
    result = TranscriptResult(
        full_text="test",
        segments=[TranscriptSegment(text="test", start=0.0, end=0.5)],
        model_name="tiny",
        vowel_formants=[],
    )
    data = result.to_dict()
    assert data["vowel_formants"] == []
    restored = TranscriptResult.from_dict(data)
    assert restored.vowel_formants == []


def test_vowel_formant_round_trip_with_missing_values():
    vf = VowelFormant(
        segment=TranscriptSegment(text="rest", start=0.0, end=0.4),
        f1_median=520.3,
        f2_median=None,
        f3_median=None,
        num_frames=4,
    )

    restored = VowelFormant.from_dict(vf.to_dict())

    assert restored.f1_median == 520.3
    assert restored.f2_median is None
    assert restored.f3_median is None


def test_a_transcript_stored_before_language_and_method_version_loads_without_them():
    stored = {
        "full_text": "hi",
        "segments": [{"text": "hi", "start": 0.1, "end": 0.4}],
        "model_name": "small",
        "backend_name": "faster-whisper",
        "vowel_formants": [],
        "non_speech_spans": [],
    }
    restored = TranscriptResult.from_dict(stored)

    assert restored.language is None
    assert restored.method_version is None
    assert restored.to_dict() == stored


def test_a_transcripts_language_and_method_version_survive_storage():
    result = TranscriptResult(
        full_text="hi",
        segments=[TranscriptSegment(text="hi", start=0.1, end=0.4)],
        model_name="small",
        vowel_formants=[],
        backend_name="mlx",
        language="en",
        method_version="1",
    )
    data = result.to_dict()

    assert (data["language"], data["method_version"]) == ("en", "1")
    restored = TranscriptResult.from_dict(data)
    assert (restored.backend_name, restored.language, restored.method_version) == (
        "mlx", "en", "1",
    )


def _words(*spans: tuple[float, float]) -> list[TranscriptSegment]:
    return [TranscriptSegment(text=f"w{i}", start=a, end=b) for i, (a, b) in enumerate(spans)]


def test_ordered_recording_relative_words_pass_including_a_zero_length_word():
    check_word_intervals(_words((0.0, 0.3), (0.3, 0.3), (0.5, 0.9)))
    check_word_intervals([])


@pytest.mark.parametrize(
    "spans",
    [
        [(-0.1, 0.2)],  # before the recording starts
        [(0.5, 0.4)],  # ends before it starts
        [(0.5, 0.9), (0.4, 1.0)],  # starts before the word before it
        [(math.nan, 0.4)],
        [(0.1, math.inf)],
    ],
)
def test_words_out_of_order_or_outside_the_recording_are_refused(spans):
    with pytest.raises(ValueError):
        check_word_intervals(_words(*spans))
