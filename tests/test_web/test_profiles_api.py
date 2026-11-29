"""GET /api/v1/profiles and the targets each goal profile resolves to."""

from __future__ import annotations

import pytest


def test_profiles_endpoint_lists_all_four_built_ins(client):
    resp = client.get("/api/v1/profiles")
    assert resp.status_code == 200
    payload = resp.json()
    keys = {p["key"] for p in payload["profiles"]}
    assert keys == {
        "feminine_reference",
        "masculine_reference",
        "androgynous_reference",
        "custom_tracking_only",
    }
    assert payload["default_profile"] == "custom_tracking_only"


def test_profiles_endpoint_surfaces_target_labels_and_classify_metrics(client):
    resp = client.get("/api/v1/profiles")
    payload = resp.json()
    by_key = {p["key"]: p for p in payload["profiles"]}

    feminine = by_key["feminine_reference"]
    assert feminine["target_labels"] == {
        "pitch": "feminine",
        "resonance": "feminine",
        "expressiveness": "feminine",
    }
    assert set(feminine["classify_metrics"]) == {"pitch", "resonance"}

    tracking = by_key["custom_tracking_only"]
    assert tracking["target_labels"] == {}
    assert tracking["classify_metrics"] == []


def test_profiles_endpoint_surfaces_target_bands(client):
    resp = client.get("/api/v1/profiles")
    by_key = {p["key"]: p for p in resp.json()["profiles"]}

    # Feminine targets pitch + resonance plus the shared expressiveness band
    # (Settings prefills and resets from these {low, high} pairs).
    feminine = by_key["feminine_reference"]["target_bands"]
    assert feminine["pitch"] == {"low": 165.0, "high": 255.0}
    assert feminine["resonance"] == {"low": 1175.0, "high": 1300.0}
    assert feminine["expressiveness"] == {"low": 3.0, "high": 6.0}

    # Masculine targets the masculine band of the same metrics.
    masculine = by_key["masculine_reference"]["target_bands"]
    assert masculine["pitch"] == {"low": 90.0, "high": 155.0}
    assert masculine["resonance"] == {"low": 990.0, "high": 1100.0}
    assert masculine["expressiveness"] == {"low": 3.0, "high": 6.0}

    # Androgynous pitch targets its own 145-175 Hz reference range.
    androgynous = by_key["androgynous_reference"]["target_bands"]
    assert androgynous["pitch"] == {"low": 145.0, "high": 175.0}
    assert androgynous["resonance"] == {"low": 1100.0, "high": 1175.0}
    assert androgynous["expressiveness"] == {"low": 3.0, "high": 6.0}

    # A tracking-only profile targets nothing → no editable bands.
    assert by_key["custom_tracking_only"]["target_bands"] == {}


@pytest.mark.parametrize(
    ("override", "expected"),
    [
        ({"low": 150}, {"low": 150.0, "high": 175.0}),
        ({"high": 150}, {"low": 145.0, "high": 150.0}),
        ({"low": 150, "high": 170}, {"low": 150.0, "high": 170.0}),
    ],
    ids=["low-only", "previously-ignored-high", "explicit-band"],
)
def test_androgynous_targets_resolve_saved_overrides(client, override, expected):
    assert (
        client.put("/api/v1/config", json={"goal_profile": "androgynous_reference"}).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/v1/preferences", json={"target_overrides": {"pitch": override}}
        ).status_code
        == 200
    )

    response = client.get("/api/v1/targets")
    assert response.status_code == 200
    assert response.json()["targets"]["pitch"] == expected


def test_androgynous_anchor_only_override_keeps_default_edges(client):
    assert (
        client.put("/api/v1/config", json={"goal_profile": "androgynous_reference"}).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/v1/preferences", json={"target_overrides": {"pitch": {"anchor": 185.3}}}
        ).status_code
        == 200
    )

    response = client.get("/api/v1/targets")
    assert response.status_code == 200
    assert response.json()["targets"]["pitch"] == {"low": 145.0, "high": 175.0}
    preferences = client.get("/api/v1/preferences")
    assert preferences.status_code == 200
    assert preferences.json()["target_overrides"]["pitch"]["anchor"] == 185.3
