"""The current target bands and near margins the session list and
``GET /api/v1/targets`` serve: the resolved profile, saved overrides layered
on top, and the tracking-only profile's null bands."""

from __future__ import annotations

from vocal_analyzer.config import UserConfig
from vocal_analyzer.models.profiles import PITCH_METRIC
from vocal_analyzer.web import results_view
from vocal_analyzer.web.preferences import Preferences, TargetOverride


def test_sessions_targets_none_for_custom_tracking_only(client, monkeypatch):
    """The no-target profile must emit null bands, not a guessed feminine band."""

    monkeypatch.setattr(
        results_view,
        "load_config",
        lambda: UserConfig(goal_profile="custom_tracking_only"),
    )
    payload = client.get("/api/v1/sessions").json()
    assert payload["targets"] == {
        "pitch": None,
        "resonance": None,
        "expressiveness": None,
    }


def test_sessions_targets_reflect_saved_override(client, monkeypatch):
    """A saved target override is layered into the bands the strip/chart shade."""

    monkeypatch.setattr(
        results_view, "load_config", lambda: UserConfig(goal_profile="feminine_reference")
    )
    monkeypatch.setattr(
        results_view,
        "load_preferences",
        lambda: Preferences(target_overrides={PITCH_METRIC: TargetOverride(low=150.0, high=190.0)}),
    )
    payload = client.get("/api/v1/sessions").json()
    assert payload["targets"]["pitch"] == {"low": 150.0, "high": 190.0}
    # Resonance has no override → the profile's default feminine band.
    assert payload["targets"]["resonance"] == {"low": 1175.0, "high": 1300.0}
    # Expressiveness has no override → the profile-agnostic default span.
    assert payload["targets"]["expressiveness"] == {"low": 3.0, "high": 6.0}
    # Every page words its captions with the same near margins (#905).
    assert payload["near_margins"] == {"pitch": 1.0, "resonance": 0.5, "expressiveness": 0.5}


def test_sessions_expressiveness_band_reflects_saved_override(client, monkeypatch):
    """The expressiveness band (no gendered reference range) is the typical
    default reshaped by target_overrides["expressiveness"], like the other
    bands."""

    monkeypatch.setattr(
        results_view, "load_config", lambda: UserConfig(goal_profile="feminine_reference")
    )
    monkeypatch.setattr(
        results_view,
        "load_preferences",
        lambda: Preferences(target_overrides={"expressiveness": TargetOverride(low=2.5, high=5.0)}),
    )
    payload = client.get("/api/v1/sessions").json()
    assert payload["targets"]["expressiveness"] == {"low": 2.5, "high": 5.0}


def test_targets_endpoint_does_not_read_sessions(
    client, feminine_goal, analysis_store, monkeypatch
):
    def fail(*args, **kwargs):
        raise AssertionError("target fetch must not access session store")

    with monkeypatch.context() as guard:
        guard.setattr(analysis_store, "_connect", fail)
        guard.setattr(analysis_store, "read_job_blob", fail)
        response = client.get("/api/v1/targets")
    assert response.status_code == 200
    assert set(response.json()["targets"]) == {"pitch", "resonance", "expressiveness"}
    assert response.json()["target_directions"]["pitch"] == "up"
    assert response.json()["near_margins"] == {
        "pitch": 1.0,
        "resonance": 0.5,
        "expressiveness": 0.5,
    }
