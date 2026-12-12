"""GET /api/v1/exercises: the adaptive exercise library built from history, goal and anchor."""

from __future__ import annotations

from tests.helpers.web_api import _corrupt_job_result, _FakeAnalysisResult, _seed_job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime


def test_exercises_endpoint_returns_default_adaptive_library(client):
    resp = client.get("/api/v1/exercises")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["schema_version"] == "exercise-library-v1"
    assert payload["profile"]["history_count"] == 0
    assert payload["profile"]["pitch_anchor_hz"] == 180.0
    assert [item["id"] for item in payload["items"]] == [
        "sovte-warmup",
        "constant-pitch",
        "pitch-glide",
        "pitch-stair",
        "chant",
        "intonation-arc",
        "resonance-target",
        "resonance-contrast",
        "phrase-read",
        "carryover-prompt",
    ]
    # Every item now carries an external-focus cue and a ladder stage_kind.
    assert all(item["cue"] for item in payload["items"])
    assert {item["stage_kind"] for item in payload["items"]} == {
        "warmup",
        "drill",
        "phrase",
        "carryover",
    }
    # A deterministic guided session plan (warmup → drill → carryover).
    plan = payload["session_plan"]
    assert plan["schema_version"] == "session-plan-v1"
    assert plan["plan_id"]
    assert [stage["stage_kind"] for stage in plan["stages"]] == ["warmup", "drill", "carryover"]
    assert sum(stage["duration_s"] for stage in plan["stages"]) == 420.0
    item_ids = {item["id"] for item in payload["items"]}
    assert all(stage["exercise_id"] in item_ids for stage in plan["stages"])


def test_reading_exercise_supplies_the_recording_guide_passage(client):
    library = client.get("/api/v1/exercises").json()
    reading = next(item for item in library["items"] if item["id"] == "phrase-read")
    (passage,) = reading["sequences"]
    assert [segment["text"] for segment in passage["segments"]] == [
        "On Saturday morning I walked to the market by the river.",
        "The air was cool and fresh, and boats were tied up near the shore.",
        "I bought some bread, a bag of green apples and a small pot of honey.",
        "Then I sat down on a bench in the sunshine and watched the shoppers pass.",
        "Should we go back next week?",
        "I think so; it was an easy, pleasant start to the day.",
    ]


def test_exercises_endpoint_follows_the_saved_goal_profile(client):
    feminine = client.get("/api/v1/exercises").json()
    saved = client.put("/api/v1/config", json={"goal_profile": "masculine_reference"})
    assert saved.status_code == 200
    masculine = client.get("/api/v1/exercises").json()

    def glide(payload):
        return next(item for item in payload["items"] if item["id"] == "pitch-glide")

    assert masculine["session_plan"]["rationale"] != feminine["session_plan"]["rationale"]
    assert "lowering pitch" in masculine["session_plan"]["rationale"]
    assert glide(masculine)["cue"] != glide(feminine)["cue"]
    assert glide(masculine)["targets"][0]["value"] > glide(masculine)["targets"][-1]["value"]


def test_exercises_endpoint_derives_targets_from_completed_analysis_history(client, caplog):
    older = _FakeAnalysisResult().to_dict()
    older["pitch"].pop("std_dev_semitones")
    _seed_job("done-analysis", status="done", result={"analysis": older})
    _seed_job("missing-analysis", status="done", result={})
    _seed_job(
        "broken-analysis",
        status="done",
        result={"analysis": {"not": "a valid result"}},
    )
    _seed_job(
        "queued-analysis",
        status="queued",
        result={"analysis": _FakeAnalysisResult().to_dict()},
    )

    resp = client.get("/api/v1/exercises")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["profile"]["history_count"] == 1
    assert payload["profile"]["pitch_anchor_hz"] == 205.0
    assert payload["profile"]["pitch_low_hz"] == 180.0
    assert payload["profile"]["pitch_high_hz"] == 230.0
    assert "Skipping malformed analysis broken-analysis" in caplog.text
    by_id = {item["id"]: item for item in payload["items"]}
    assert by_id["constant-pitch"]["targets"][0]["value"] == 205.0
    assert by_id["resonance-target"]["targets"] == []


def test_exercises_endpoint_skips_unreadable_history_job(client):
    _seed_job(
        "broken-analysis",
        status="done",
        result={"analysis": _FakeAnalysisResult().to_dict()},
    )
    _corrupt_job_result("broken-analysis")
    _seed_job(
        "good-analysis",
        status="done",
        result={"analysis": _FakeAnalysisResult().to_dict()},
    )

    resp = client.get("/api/v1/exercises")

    assert resp.status_code == 200
    assert resp.json()["profile"]["history_count"] == 1


def test_exercises_endpoint_builds_again_only_after_the_history_or_the_anchor_changes(
    client, monkeypatch
):
    _seed_job("first", status="done", result={"analysis": _FakeAnalysisResult().to_dict()})
    reads: list[str] = []
    read = JobStore.get

    def counted(self, job_id):
        reads.append(job_id)
        return read(self, job_id)

    monkeypatch.setattr(JobStore, "get", counted)

    first = client.get("/api/v1/exercises").json()
    assert client.get("/api/v1/exercises").json() == first
    assert reads == ["first"]

    _seed_job("second", status="done", result={"analysis": _FakeAnalysisResult().to_dict()})
    assert client.get("/api/v1/exercises").json()["profile"]["history_count"] == 2

    analysis_runtime._get_job_store().delete("second")
    assert client.get("/api/v1/exercises").json()["profile"]["history_count"] == 1

    client.patch("/api/v1/preferences", json={"target_overrides": {"pitch": {"anchor": 185.3}}})
    profile = client.get("/api/v1/exercises").json()["profile"]
    assert (profile["pitch_anchor_hz"], profile["pitch_anchor_source"]) == (185.3, "saved")


def test_centered_plan_uses_history_and_the_saved_anchor_against_the_current_band(client):
    client.put("/api/v1/config", json={"goal_profile": "androgynous_reference"})

    def plan():
        return client.get("/api/v1/exercises").json()["session_plan"]["plan_id"]

    assert plan() == "guided-balanced"
    _seed_job("take", status="done", result={"analysis": _FakeAnalysisResult().to_dict()})
    assert plan() == "guided-settle"
    client.patch("/api/v1/preferences", json={"target_overrides": {"pitch": {"anchor": 160}}})
    assert plan() == "guided-balanced"
    client.patch(
        "/api/v1/preferences", json={"target_overrides": {"pitch": {"anchor": 160, "low": 165}}}
    )
    assert plan() == "guided-lift"
