"""The browser worker's analysis entry writes the report's provenance block (ADR 0004)."""

from __future__ import annotations

import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = {"goal_profile": "feminine_reference", "whisper_model": "base", "whisper_backend": "auto"}
RUNTIME = {
    "kind": "browser",
    "runtime_id": "pyodide-0.29.5-test",
    "runtime_manifest_sha256": "b" * 64,
    "application_sha256": "c" * 64,
}

UNHASHED = {"input_sha256": None, "stored_sha256": None, "rerun_of": None, "runtime": RUNTIME}


def _browser_entry():
    spec = importlib.util.spec_from_file_location(
        "browser_entry", REPO_ROOT / "web" / "browser-runtime" / "browser_entry.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _analyze(tmp_path, sound, **extra):
    audio = tmp_path / "take.wav"
    sound.scale_peak(0.5)
    sound.save(str(audio), "WAV")
    request = {
        "path": str(audio),
        "settings": {},
        "config": CONFIG,
        "preferences": {"target_overrides": {"pitch": {"low": 170.5, "high": 240}}},
        **extra,
    }
    response = _browser_entry().analyze_json(json.dumps(request), lambda _: None, lambda: False)
    return json.loads(response)["report"]


def test_the_worker_request_provenance_becomes_the_report_block(tmp_path, sine_200hz):
    report = _analyze(
        tmp_path,
        sine_200hz,
        provenance={
            "input_sha256": "a" * 64,
            "stored_sha256": "d" * 64,
            "rerun_of": "session-1",
            "runtime": RUNTIME,
        },
    )
    block = report["provenance"]
    assert set(block) == {
        "method_versions",
        "analysis_settings",
        "input_sha256",
        "stored_sha256",
        "runtime",
        "profile",
        "rerun_of",
    }
    assert block["input_sha256"] == "a" * 64
    assert block["stored_sha256"] == "d" * 64
    assert block["rerun_of"] == "session-1"
    assert block["runtime"] == RUNTIME
    assert block["profile"]["key"] == "feminine_reference"
    assert block["profile"]["overrides"] == {"pitch": {"low": 170.5, "high": 240}}
    assert block["profile"]["target_bands"]["pitch"] == {"low": 170.5, "high": 240}
    assert block["analysis_settings"]["goal_profile"] == "feminine_reference"
    # A versioned field the engine leaves at its default reads "1" instead of being absent.
    assert block["method_versions"]["spread_hz"] == "4"
    assert block["method_versions"]["formants.per_vowel.evidence.segment_count"] == "5"


def test_new_analysis_uses_the_job_goal_over_the_current_goal(tmp_path, sine_200hz):
    report = _analyze(
        tmp_path,
        sine_200hz,
        settings={"goal_profile": "masculine_reference"},
        preferences={},
        provenance=UNHASHED,
    )
    assert report["provenance"]["profile"]["key"] == "masculine_reference"
    assert report["targets"]["pitch"] == {"low": 90, "high": 155}
    pitch = next(metric for metric in report["metrics"] if metric["key"] == "f0")
    assert pitch["extras"]["target_state"] == "above"


def test_a_job_without_hashes_writes_null_hashes_and_no_rerun(tmp_path, sine_200hz):
    report = _analyze(
        tmp_path,
        sine_200hz,
        provenance={
            "input_sha256": None,
            "stored_sha256": None,
            "rerun_of": None,
            "runtime": RUNTIME,
        },
    )
    block = report["provenance"]
    assert (block["input_sha256"], block["stored_sha256"]) == (None, None)
    assert "rerun_of" not in block


def test_a_caller_without_provenance_gets_a_report_without_the_block(tmp_path, sine_200hz):
    assert "provenance" not in _analyze(tmp_path, sine_200hz)


def test_an_edited_transcript_becomes_the_report_transcript_and_is_named_in_provenance(
    tmp_path, sine_200hz
):
    edited = {
        "schema": 1,
        "edited_at": "2026-10-31T09:00:00+00:00",
        "whisper_words": [{"text": "hello", "start": 0.0, "end": 0.8}],
        "words": [
            {"text": "hi", "start": 0.0, "end": 0.229, "changed": True},
            {"text": "there", "start": 0.229, "end": 0.8, "changed": True},
        ],
        "consumed_by": None,
    }
    report = _analyze(
        tmp_path,
        sine_200hz,
        editedTranscript=edited,
        provenance={
            "input_sha256": None,
            "stored_sha256": None,
            "rerun_of": "session-1",
            "runtime": RUNTIME,
        },
    )
    segments = report["transcript"]["segments"]
    assert [(s["text"], s["start"], s["end"]) for s in segments] == [
        ("hi", 0.0, 0.229),
        ("there", 0.229, 0.8),
    ]
    assert report["transcript"]["model_name"] == "edited"
    assert report["transcript_status"] == {"state": "available", "source": "edited"}
    block = report["provenance"]
    assert block["transcript_source"] == "edited"
    assert block["edited_word_count"] == 2
    assert block["method_versions"]["transcript_edit"] == "1"


def _edit(**request):
    return json.loads(_browser_entry().edit_transcript_json(json.dumps(request)))


#: A report whose transcript heard "hello" (0.0-0.5 s) and "world" (0.6-1.0 s).
HELLO_WORLD = {
    "transcript": {
        "segments": [
            {"text": "hello", "start": 0.0, "end": 0.5},
            {"text": "world", "start": 0.6, "end": 1.0},
        ]
    }
}


def test_the_edit_entry_times_the_words_and_stamps_the_save():
    before = datetime.now(UTC)

    edited = _edit(
        previous=None,
        result=HELLO_WORLD,
        words=[
            {"text": "hello"},
            {"text": "there", "start": 0.6, "end": 1.0},
            {"text": "friend"},
        ],
    )

    assert edited["schema"] == 1
    assert edited["consumed_by"] is None
    assert edited["whisper_words"] == [
        {"text": "hello", "start": 0.0, "end": 0.5},
        {"text": "world", "start": 0.6, "end": 1.0},
    ]
    # "world" (0.6-1.0 s) becomes "there friend": 5 of 11 characters, 0.6 + 0.4 * 5/11 = 0.782.
    assert edited["words"] == [
        {"text": "hello", "start": 0.0, "end": 0.5, "changed": False},
        {"text": "there", "start": 0.6, "end": 0.782, "changed": True},
        {"text": "friend", "start": 0.782, "end": 1.0, "changed": True},
    ]
    assert before <= datetime.fromisoformat(edited["edited_at"]) <= datetime.now(UTC)


def test_the_edit_entry_diffs_against_the_previous_edits_whisper_words():
    previous = {
        "schema": 1,
        "edited_at": "2026-11-01T10:00:00+00:00",
        "whisper_words": [{"text": "hello", "start": 0.0, "end": 0.5}],
        "words": [{"text": "goodbye", "start": 0.0, "end": 0.5, "changed": True}],
        "consumed_by": {
            "method_version": "1",
            "job_id": "rerun",
            "at": "2026-11-01T10:01:00+00:00",
        },
    }

    edited = _edit(previous=previous, result=HELLO_WORLD, words=[{"text": "hello"}])

    assert edited["whisper_words"] == [{"text": "hello", "start": 0.0, "end": 0.5}]
    assert edited["words"] == [{"text": "hello", "start": 0.0, "end": 0.5, "changed": False}]
    assert edited["consumed_by"] == previous["consumed_by"]


def test_the_edit_entry_keeps_a_word_that_joins_the_word_before_it():
    report = {
        "transcript": {
            "segments": [
                {"text": "P", "start": 0.6, "end": 0.8},
                {"text": ".D.,", "start": 0.8, "end": 1.2, "joins_previous": True},
            ]
        }
    }

    edited = _edit(previous=None, result=report, words=[{"text": "P.D.,"}])

    assert edited["whisper_words"][1] == {
        "text": ".D.,",
        "start": 0.8,
        "end": 1.2,
        "joins_previous": True,
    }
    assert edited["words"] == [
        {"text": "P", "start": 0.6, "end": 0.8, "changed": False},
        {"text": ".D.,", "start": 0.8, "end": 1.2, "changed": False, "joins_previous": True},
    ]


def test_the_edit_entry_keeps_whispers_probabilities():
    report = {
        "transcript": {
            "segments": [
                {"text": "hello", "start": 0.0, "end": 0.5, "probability": 0.42},
                {"text": "world", "start": 0.6, "end": 1.0},
            ]
        }
    }

    edited = _edit(previous=None, result=report, words=[{"text": "hello"}, {"text": "word"}])

    assert edited["whisper_words"] == [
        {"text": "hello", "start": 0.0, "end": 0.5, "probability": 0.42},
        {"text": "world", "start": 0.6, "end": 1.0},
    ]
    assert all("probability" not in word for word in edited["words"])


@pytest.mark.parametrize(
    ("result", "words", "message"),
    [
        (None, [{"text": "hello"}], "This recording has no transcript to edit."),
        (HELLO_WORLD, [{"text": "two words"}], "each word must be non-empty text without spaces"),
    ],
)
def test_a_refused_edit_answers_with_the_routes_validation_error(result, words, message):
    assert _edit(previous=None, result=result, words=words) == {
        "error": {"code": "validation_failed", "message": message}
    }


def test_the_block_records_a_fixed_formant_ceiling_and_no_preprocessing(tmp_path, sine_200hz):
    report = _analyze(
        tmp_path,
        sine_200hz,
        settings={"max_formant_hz": 5000, "preprocess": False},
        provenance=UNHASHED,
    )

    settings = report["provenance"]["analysis_settings"]
    assert (settings["max_formant_hz"], settings["preprocess"]) == (5000, False)
    assert report["analysis_settings"] == settings
    assert report["analysis"]["formants"]["whole_recording"]["formant_ceiling_hz"] == 5000.0


def test_the_block_records_the_default_ceiling_choice_and_preprocessing(tmp_path, sine_200hz):
    report = _analyze(tmp_path, sine_200hz, provenance=UNHASHED)
    settings = report["provenance"]["analysis_settings"]

    assert (settings["max_formant_hz"], settings["preprocess"]) == (None, True)


def test_browser_report_attaches_capture_setup_to_audio(tmp_path, sine_200hz):
    report = _analyze(tmp_path, sine_200hz, settings={"setup_fingerprint": "e" * 32})
    info = report["analysis"]["audio_info"]
    assert info["setup_fingerprint"] == "e" * 32
    assert info["spl_stability_db"] == pytest.approx(0, abs=0.1)
