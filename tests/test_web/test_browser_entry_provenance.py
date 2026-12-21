"""The browser worker's analysis entry writes the report's provenance block (ADR 0004)."""

from __future__ import annotations

import importlib.util
import json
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


def _analyze(sound, **extra):
    sound.scale_peak(0.5)
    request = {
        "settings": {},
        "config": CONFIG,
        "preferences": {"target_overrides": {"pitch": {"low": 170.5, "high": 240}}},
        **extra,
    }
    response = _browser_entry().analyze_json(
        json.dumps(request),
        sound.values[0],
        sound.sampling_frequency,
        lambda _: None,
        lambda: False,
    )
    return json.loads(response)["report"]


def test_the_worker_request_provenance_becomes_the_report_block(sine_200hz):
    report = _analyze(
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
    assert block["method_versions"]["spread_hz"] == "5"
    assert block["method_versions"]["formants.per_vowel.evidence.segment_count"] == "9"


def test_new_analysis_uses_the_job_goal_over_the_current_goal(sine_200hz):
    report = _analyze(
        sine_200hz,
        settings={"goal_profile": "masculine_reference"},
        preferences={},
        provenance=UNHASHED,
    )
    assert report["provenance"]["profile"]["key"] == "masculine_reference"
    assert report["targets"]["pitch"] == {"low": 90, "high": 155}
    pitch = next(metric for metric in report["metrics"] if metric["key"] == "f0")
    assert pitch["extras"]["target_state"] == "above"


def test_a_job_without_hashes_writes_null_hashes_and_no_rerun(sine_200hz):
    report = _analyze(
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


def test_a_caller_without_provenance_gets_a_report_without_the_block(sine_200hz):
    assert "provenance" not in _analyze(sine_200hz)


def test_an_edited_transcript_becomes_the_report_transcript_and_is_named_in_provenance(sine_200hz):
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


def test_the_block_records_a_fixed_formant_ceiling_and_no_preprocessing(sine_200hz):
    report = _analyze(
        sine_200hz,
        settings={"max_formant_hz": 5000, "preprocess": False},
        provenance=UNHASHED,
    )

    settings = report["provenance"]["analysis_settings"]
    assert (settings["max_formant_hz"], settings["preprocess"]) == (5000, False)
    assert report["analysis_settings"] == settings
    assert report["analysis"]["formants"]["whole_recording"]["formant_ceiling_hz"] == 5000.0


def test_the_block_records_the_default_ceiling_choice_and_preprocessing(sine_200hz):
    report = _analyze(sine_200hz, provenance=UNHASHED)
    settings = report["provenance"]["analysis_settings"]

    assert (settings["max_formant_hz"], settings["preprocess"]) == (None, True)


def test_browser_report_attaches_capture_setup_to_audio(sine_200hz):
    report = _analyze(sine_200hz, settings={"setup_fingerprint": "e" * 32})
    info = report["analysis"]["audio_info"]
    assert info["setup_fingerprint"] == "e" * 32
    assert info["spl_stability_db"] == pytest.approx(0, abs=0.1)


def test_local_reading_without_whisper_cannot_seed_baseline():
    import parselmouth

    speech = parselmouth.Sound(str(REPO_ROOT / "spikes/fixtures/cmu-slt-a0001.wav"))
    report = _analyze(speech, settings={"passage_text": "A reading."})
    assert report["reading_vowels"]["goal_profile"] == CONFIG["goal_profile"]
    assert report["reading_vowels"]["vowels"] == {}
    assert report["reading_vowels"]["token_count"] == 0
    assert report["alignment"]["requested_backend"] == "ctc_wav2vec2"
    assert report["alignment"]["vowel_status"]["state"] == "unavailable"
    assert report["analysis"]["formants"]["whole_recording"]
    assert report["analysis"]["formants"]["per_vowel"]["vowel_segments"]
    assert report["vowel_space_svg"]
