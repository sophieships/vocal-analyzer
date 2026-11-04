"""Tests for transcription data models."""

from vocal_analyzer.models.transcription import (
    TranscriptResult,
    TranscriptSegment,
    VowelFormant,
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
