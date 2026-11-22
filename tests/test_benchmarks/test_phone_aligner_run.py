"""Scoring a phone-aligner run: candidate JSONL against the reference alignment."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import parselmouth
import pytest

from benchmarks.phone_aligner import lexicon
from benchmarks.phone_aligner import run as aligner_run
from benchmarks.phone_aligner.corpus import ReferencePhone, Utterance
from tests.helpers.streaming_audio import harmonic_complex
from vocal_analyzer.models.transcription import TranscriptSegment

SAMPLE_RATE = 16_000
REFERENCE = (
    ReferencePhone("DH", 0.10, 0.15, 0),
    ReferencePhone("AH0", 0.15, 0.30, 0),
    ReferencePhone("K", 0.30, 0.38, 1),
    ReferencePhone("AE1", 0.38, 0.70, 1),
    ReferencePhone("T", 0.70, 0.80, 1),
)


def _utterance(tmp_path: Path) -> Utterance:
    voice = harmonic_complex(
        frequency_hz=200.0,
        sample_rate_hz=SAMPLE_RATE,
        duration_s=1.0,
        amplitudes=[0.2 / k for k in range(1, 20)],
    ).samples
    audio = tmp_path / "u1.wav"
    parselmouth.Sound(voice, sampling_frequency=SAMPLE_RATE).save(str(audio), "WAV")
    words = (TranscriptSegment("the", 0.10, 0.30), TranscriptSegment("cat", 0.30, 0.80))
    return Utterance("u1", "s1", audio, 1.0, ("the", "cat"), words, REFERENCE)


def _write_candidate(out_dir: Path, name: str, record: dict) -> None:
    (out_dir / f"{name}.jsonl").write_text(json.dumps(record) + "\n")
    (out_dir / f"{name}.resources.json").write_text(json.dumps({"model_bytes": 1}))


def test_the_score_measures_each_candidate_against_the_reference_and_counts_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lexicon, "load", lambda: {"the": ("DH", "AH0"), "cat": ("K", "AE1", "T")})
    late = [[p.label, p.start + 0.02, p.end + 0.02, p.word_index, 0.9] for p in REFERENCE]
    _write_candidate(
        tmp_path,
        "ctc",
        {"utterance": "u1", "kind": "clean", "phones": late, "seconds": 0.5, "audio_s": 1.0},
    )
    _write_candidate(
        tmp_path,
        "whisper",
        {"utterance": "u1", "kind": "clean", "error": "ValueError: no words", "seconds": 0.1},
    )
    args = argparse.Namespace(
        candidates=["ctc", "whisper"],
        workers=1,
        min_tokens=2,
        per_speaker=0,
        limit=0,
        ctc_variant="int8",
    )

    result = aligner_run.score(tmp_path, [_utterance(tmp_path)], args)

    assert (result["utterances"], result["speakers"], result["audio_s"]) == (1, 1, 1.0)
    assert set(result["boundaries"]) == {
        "floor-reference-words-equal-share",
        "ctc",
        "whisper",
        "ctc-cells-from-0ms",
    }
    ctc = result["boundaries"]["ctc"]["clean"]["all"]
    assert ctc["vowels"] == 2
    assert ctc["onset"]["median_abs_ms"] == pytest.approx(20.0)
    assert ctc["offset"]["median_abs_ms"] == pytest.approx(20.0)
    assert result["failures"]["whisper"]["clean"] == 1
    assert result["failures"]["ctc"]["clean"] == 0
    assert result["resources"]["ctc"]["median_s_per_audio_s"] == 0.5
    assert result["resources"]["whisper"]["median_s_per_audio_s"] is None
