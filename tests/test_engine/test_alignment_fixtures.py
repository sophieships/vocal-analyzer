"""Deterministic fixture coverage for aligned segment consumers."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import numpy as np

from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.sibilants import _is_sibilant_phone
from vocal_analyzer.engine.vowel_segments import measure_aligned_vowel_segments
from vocal_analyzer.models.timeline import AlignmentData

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "aligned_layers.fixture"


class _TimedSegment(Protocol):
    start: float


class _FixtureFormant:
    def get_value_at_time(self, formant_index: int, time: float) -> float:
        if formant_index == 1:
            return 320.0 if time > 0.9 else 360.0
        if formant_index == 2:
            return 2400.0 if time > 0.9 else 2100.0
        return 2800.0


def _fixture_alignment() -> AlignmentData:
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return AlignmentData.from_dict(payload["alignment"])


def test_aligned_layers_fixture_round_trips() -> None:
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    alignment = AlignmentData.from_dict(payload["alignment"])

    assert alignment.to_dict() == payload["alignment"]
    assert alignment.backend_name == "mfa"
    assert alignment.language == "en"
    assert alignment.word_status.reason == "forced_alignment"
    assert alignment.phone_status.reason == "forced_alignment"
    assert alignment.vowel_status.reason == "forced_alignment"


def test_aligned_layers_fixture_intervals_are_ordered_and_nested() -> None:
    alignment = _fixture_alignment()
    words_by_text = {word.text: word for word in alignment.word_segments}

    assert _ordered(alignment.word_segments)
    assert _ordered(alignment.phone_segments)
    assert _ordered(alignment.vowel_segments)

    for segment in (*alignment.phone_segments, *alignment.vowel_segments):
        assert segment.end > segment.start
        assert segment.word_text is not None
        word = words_by_text[segment.word_text]
        assert word.start <= segment.start
        assert segment.end <= word.end


def test_aligned_layers_fixture_marks_only_s_z_as_sibilant_phones() -> None:
    alignment = _fixture_alignment()

    sibilant_labels = [
        segment.label
        for segment in alignment.phone_segments
        if _is_sibilant_phone(segment.label)
    ]

    assert sibilant_labels == ["S", "Z"]


def test_aligned_layers_fixture_drives_vowel_consumer() -> None:
    alignment = _fixture_alignment()
    voiced_times = np.array(
        [
            0.20,
            0.22,
            0.24,
            0.26,
            0.28,
            0.64,
            0.66,
            0.68,
            0.70,
            0.72,
            1.04,
            1.06,
            1.08,
            1.10,
            1.12,
        ]
    )
    voiced_info = VoicedFrameInfo(
        voiced_times=voiced_times,
        voiced_mask=np.array([True] * len(voiced_times)),
        total_frames=len(voiced_times),
    )

    segments = measure_aligned_vowel_segments(
        alignment.vowel_segments,
        voiced_info,
        _FixtureFormant(),  # type: ignore[arg-type]
        sound_duration=1.4,
    )

    assert [segment.start_time for segment in segments] == [0.19, 0.62, 1.02]
    assert [segment.vowel_class for segment in segments] == [
        "close-front",
        "close-back",
        "close-front",
    ]


def _ordered(segments: Sequence[_TimedSegment]) -> bool:
    starts = [segment.start for segment in segments]
    return starts == sorted(starts)
