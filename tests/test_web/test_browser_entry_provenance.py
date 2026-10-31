"""The browser worker's analysis entry writes the report's provenance block (ADR 0004)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = {"goal_profile": "feminine_reference", "whisper_model": "base", "whisper_backend": "auto"}
RUNTIME = {
    "kind": "browser",
    "runtime_id": "pyodide-0.29.5-test",
    "runtime_manifest_sha256": "b" * 64,
    "application_sha256": "c" * 64,
}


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
    report = _analyze(tmp_path, sine_200hz, provenance={
        "input_sha256": "a" * 64,
        "stored_sha256": "d" * 64,
        "rerun_of": "session-1",
        "runtime": RUNTIME,
    })
    block = report["provenance"]
    assert set(block) == {
        "method_versions", "analysis_settings", "input_sha256", "stored_sha256", "runtime",
        "profile", "rerun_of",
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
    assert block["method_versions"]["formants.per_vowel.evidence.segment_count"] == "3"


def test_a_job_without_hashes_writes_null_hashes_and_no_rerun(tmp_path, sine_200hz):
    report = _analyze(tmp_path, sine_200hz, provenance={
        "input_sha256": None, "stored_sha256": None, "rerun_of": None, "runtime": RUNTIME,
    })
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
    report = _analyze(tmp_path, sine_200hz, editedTranscript=edited, provenance={
        "input_sha256": None, "stored_sha256": None, "rerun_of": "session-1", "runtime": RUNTIME,
    })
    segments = report["transcript"]["segments"]
    assert [(s["text"], s["start"], s["end"]) for s in segments] == [
        ("hi", 0.0, 0.229), ("there", 0.229, 0.8),
    ]
    assert report["transcript"]["model_name"] == "edited"
    assert report["transcript_status"] == {"state": "available", "source": "edited"}
    block = report["provenance"]
    assert block["transcript_source"] == "edited"
    assert block["edited_word_count"] == 2
    assert block["method_versions"]["transcript_edit"] == "1"
