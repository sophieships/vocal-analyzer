"""The saved practice anchor: bounded on write, read within 60-700 Hz, honoured by both ports."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from vocal_analyzer.exercises.targets import derive_exercise_target_profile

REPO_ROOT = Path(__file__).resolve().parents[2]


def _items(library: dict) -> dict:
    return {item["id"]: item for item in library["items"]}


def test_saved_anchor_replaces_the_default_and_carries_its_source():
    profile = derive_exercise_target_profile([], saved_pitch_anchor_hz=185.3)

    assert profile.pitch_anchor_hz == 185.3
    assert profile.pitch_anchor_source == "saved"
    assert (profile.pitch_low_hz, profile.pitch_high_hz) == (165.3, 205.3)


@pytest.mark.parametrize(("stored", "read"), [(58.3, 60.0), (720.5, 700.0)])
def test_a_stored_anchor_outside_the_range_keeps_its_bounded_read(stored, read):
    assert derive_exercise_target_profile([], saved_pitch_anchor_hz=stored).pitch_anchor_hz == read


@pytest.mark.parametrize("anchor", [58.3, 720.5])
def test_a_new_pitch_anchor_outside_60_to_700_hz_is_rejected_before_it_is_stored(client, anchor):
    response = client.patch(
        "/api/v1/preferences", json={"target_overrides": {"pitch": {"anchor": anchor}}}
    )

    assert response.status_code == 422
    assert "pitch" not in client.get("/api/v1/preferences").json()["target_overrides"]


@pytest.mark.parametrize(("anchor", "materialized"), [(60.0, 60), (700.0, 700)])
def test_the_range_edges_are_accepted_and_materialize_in_the_exercise_list(
    client, anchor, materialized
):
    response = client.patch(
        "/api/v1/preferences", json={"target_overrides": {"pitch": {"anchor": anchor}}}
    )

    assert response.status_code == 200
    library = client.get("/api/v1/exercises").json()
    assert (library["profile"]["pitch_anchor_hz"], library["profile"]["pitch_anchor_source"]) == (
        materialized,
        "saved",
    )
    items = _items(library)
    for exercise in ("chant", "constant-pitch"):
        assert [point["value"] for point in items[exercise]["targets"]] == [
            materialized,
            materialized,
        ]


def test_the_exercise_list_materializes_the_saved_anchor(client):
    client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 200, "high": 260, "anchor": 185.3}}},
    )

    library = client.get("/api/v1/exercises").json()

    assert library["profile"]["pitch_anchor_source"] == "saved"
    chant = _items(library)["chant"]
    assert [point["value"] for point in chant["targets"]] == [185.3, 185.3]
    assert (chant["tolerance"], chant["tolerance_unit"]) == (95.0, "cents")


@pytest.mark.parametrize(("anchor", "materialized"), [(120.0, 120), (60.0, 60), (700.0, 700)])
def test_the_browser_runtime_materializes_the_saved_anchor(anchor, materialized):
    spec = importlib.util.spec_from_file_location(
        "browser_entry", REPO_ROOT / "web" / "browser-runtime" / "browser_entry.py"
    )
    assert spec is not None and spec.loader is not None
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    request = {
        "reports": [],
        "config": {"goal_profile": "feminine_reference"},
        "preferences": {"target_overrides": {"pitch": {"anchor": anchor}}},
    }

    library = json.loads(entry.exercises_json(json.dumps(request)))

    assert library["profile"]["pitch_anchor_source"] == "saved"
    assert [point["value"] for point in _items(library)["constant-pitch"]["targets"]] == [
        materialized,
        materialized,
    ]
