"""Canonical schema freshness and HTTP adapter compatibility with FastAPI payloads."""

from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.helpers.web_api import _seed_job
from tests.test_web import test_api
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.dto.practice import PracticeRecordCreate


@pytest.mark.parametrize(
    "script,export,artifact",
    [
        ("dump_application_contracts", "build_schema", "schema.json"),
        ("dump_browser_catalog", "browser_catalog", "catalog.json"),
    ],
)
def test_application_schema_matches_python_models(script, export, artifact):
    spec = importlib.util.spec_from_file_location("contracts", f"scripts/{script}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert (
        json.loads(Path(f"web/app/application/{artifact}").read_text()) == getattr(module, export)()
    )


@pytest.mark.requires_node
@pytest.mark.live_python
def test_http_operations_accept_actual_api_payloads(client, tmp_path, monkeypatch):
    job_id = test_api._upload_with_analysis(client)
    paths = [
        "/config",
        "/profiles",
        "/preferences",
        "/targets",
        "/exercises",
        "/practice-records",
        "/references",
        "/docs-links",
        "/evidence-status",
        "/sessions?limit=50",
        f"/jobs/{job_id}",
        f"/sessions/{job_id}",
        f"/jobs/{job_id}/events",
    ]
    responses = {}
    for path in paths:
        response = client.get("/api/v1" + path)
        assert response.status_code == 200, response.text
        responses["/api/v1" + path] = response.text
    audio = client.head(f"/api/v1/sessions/{job_id}/audio")
    assert audio.status_code == 200
    with client.websocket_connect("/api/v1/realtime/ws") as socket:
        socket.send_json({"type": "start", "config": {"sample_rate_hz": 16000}})
        started = socket.receive_json()
        assert started["type"] == "started"
        socket.send_json({"type": "discard"})
        discarded = socket.receive_json()
        assert discarded["type"] == "discarded"
    fixture = tmp_path / "http.json"
    fixture.write_text(
        json.dumps({"jobId": job_id, "responses": responses, "liveMessages": [started, discarded]})
    )
    monkeypatch.setenv("VA_HTTP_FIXTURE", str(fixture))
    # `make web-test` runs the rest of this file; only the fixture-driven test runs here.
    completed = subprocess.run(
        [
            "node_modules/.bin/tsx",
            "--test",
            "--test-name-pattern=HTTP adapter consumes actual FastAPI Studio payloads",
            "tests/test_web/application-contracts.test.ts",
        ],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


CONTRACT_ERRORS = """
const v = await import(process.argv[1]);
let text = '';
for await (const chunk of process.stdin) text += chunk;
const errors = {};
for (const [name, value] of JSON.parse(text)) {
  if (!v[name](value)) errors[name] = v[name].errors.map(e => `${e.instancePath} ${e.message}`);
}
console.log(JSON.stringify(errors));
"""


def _contract_errors(*payloads: tuple[str, object]) -> dict[str, list[str]]:
    """The client validator's complaints about each (contract name, payload), keyed by name."""
    validators = Path("web/app/application/validators.js").resolve().as_uri()
    completed = subprocess.run(
        ["node", "--input-type=module", "-e", CONTRACT_ERRORS, validators],
        input=json.dumps(payloads),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(completed.stdout)


@pytest.mark.requires_node
@pytest.mark.live_python
def test_a_result_saved_with_residual_h1_opens_in_the_client_contract(client):
    job_id = test_api._upload_with_analysis(client)
    legacy = copy.deepcopy(analysis_runtime._get_job_store().get(job_id).result)
    # Saved before 19 Sep 2026, when residual H1* could be the preferred metric.
    legacy["analysis"]["voice_quality"] = {
        "raw_h1_h2_db": 4.2,
        "corrected_h1_h2_db": 3.1,
        "residual_h1_db": 1.3,
        "preferred_metric": "residual_h1",
    }
    _seed_job("legacy", status="done", filename="legacy.wav", result=legacy)

    session = client.get("/api/v1/sessions/legacy").json()

    assert session["result"]["analysis"]["voice_quality"] == {
        "raw_h1_h2_db": 4.2,
        "corrected_h1_h2_db": 3.1,
    }
    assert _contract_errors(("Session", session)) == {}


@pytest.mark.requires_node
@pytest.mark.live_python
def test_an_entry_saved_without_an_analysis_opens_in_the_client_contract(client):
    job_id = test_api._upload_with_analysis(client)
    _seed_job("unanalyzed", status="done", filename="april.wav", result=None)
    analysis_runtime._get_job_store().artifact_path("unanalyzed", "april.wav").unlink()

    session = client.get("/api/v1/sessions/unanalyzed").json()
    listing = client.get("/api/v1/sessions").json()

    assert session["result"] is None
    assert session["has_audio"] is False
    assert {item["id"]: item["has_analysis"] for item in listing["items"]} == {
        job_id: True,
        "unanalyzed": False,
    }
    assert _contract_errors(("Session", session), ("SessionList", listing)) == {}


SAMPLE_READING = Path("web/app/sample/reading.json")
SAMPLE_STALE = "the sample recording's reading is stale: run make sample-recording"


@pytest.mark.requires_node
@pytest.mark.live_python
def test_the_sample_recording_opens_in_the_client_contract():
    session = {
        "id": "sample",
        "label": "Sample recording",
        "filename": "sample.wav",
        "timestamp": "2026-11-16T12:00:00.000Z",
        "has_audio": True,
        "result": json.loads(SAMPLE_READING.read_text()),
        "edited_transcript": None,
    }
    assert _contract_errors(("Session", session)) == {}, SAMPLE_STALE


def test_the_sample_reading_is_presented_as_the_engine_presents_it_today():
    from vocal_analyzer.models.profiles import (
        profile_for,
        resolve_goal_profile,
    )
    from vocal_analyzer.summaries.presentation import present_report

    stored = json.loads(SAMPLE_READING.read_text())
    profile = resolve_goal_profile(profile_for("feminine_reference"), {}, show_classification=True)
    presented = present_report(stored, profile=profile, show_classification=True)
    assert json.loads(json.dumps(presented)) == stored, SAMPLE_STALE


RULE_CASES = json.loads(Path("tests/fixtures/web/contract_rule_cases.json").read_text())


@pytest.mark.parametrize("case", RULE_CASES["preferences_patch"], ids=lambda case: case["name"])
def test_preferences_patch_rules_match_shared_cases(client, tmp_path, monkeypatch, case):
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path",
        lambda: tmp_path / "preferences.json",
    )
    response = client.patch("/api/v1/preferences", json=case["patch"])
    assert response.status_code == (200 if case["valid"] else 422), response.text


@pytest.mark.parametrize(
    "case", RULE_CASES["practice_record_create"], ids=lambda case: case["name"]
)
def test_practice_record_rules_match_shared_cases(case):
    if case["valid"]:
        PracticeRecordCreate.model_validate(case["record"])
    else:
        with pytest.raises(ValidationError):
            PracticeRecordCreate.model_validate(case["record"])


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("extra",), 1),
        (("feedback", "extra"), {"start_s": float("nan")}),
        (("feedback", "saved_mode"), "bogus"),
        (("feedback", "excluded_frames"), "1"),
        (("target", "anchor_source"), "bogus"),
        (("score_method", "error_unit"), "semitones"),
        (("score_method", "tolerance_unit"), "semitones"),
        (("sequence_outcome",), "bogus"),
        (("started_at",), "yesterday"),
        (("started_at",), "2026-10-19T10:00:00"),
        (("started_at",), "2026-10-19 10:00:00+07:00"),
        (("started_at",), "20261019T100000+0700"),
        (("started_at",), "2026-10-19T10:00:00+07"),
        (("started_at",), "2026-10-19T10:00+07:00"),
        (("started_at",), "2026-13-19T10:00:00+07:00"),
        (("target", "anchor_hz"), float("inf")),
        (("target", "anchor_hz"), 10**400),
        (("target", "anchor_hz"), 0),
        (("record_id",), ""),
        (("record_id",), "r" * 65),
        (("exercise", "definition_digest"), "xyz"),
        (("score_method", "tolerance"), -12),
        (("supplied", "chain_vowel"), ""),
        (("supplied", "chain_index"), 0),
        (("supplied", "chain_step"), 6),
        (("supplied", "text_ids"), [""]),
        (("feedback", "excluded_frames"), -5),
        (("feedback", "intervals", 0, "segment_id"), "s" * 33),
        (("feedback", "intervals", 0, "end_s"), -3),
        (("feedback", "intervals", 0, "start_s"), 3),
    ],
)
def test_take_context_domain_and_dto_reject_invalid_fields(path, value):
    from vocal_analyzer.exercises.take_context import TakeContext
    from vocal_analyzer.web.dto.take_context import TakeContextView

    context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())
    target = context
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValueError, match=path[-1]):
        TakeContext.from_dict(context)
    with pytest.raises(ValidationError, match=path[-1]):
        TakeContextView.model_validate(context)


def test_free_practice_context_accepts_null_exercise_and_score_method():
    from vocal_analyzer.exercises.take_context import TakeContext
    from vocal_analyzer.web.dto.take_context import TakeContextView

    context = json.loads(Path("tests/fixtures/web/take_context_free.json").read_text())
    TakeContext.from_dict(context)
    TakeContextView.model_validate(context)
