"""GET /api/v1/sessions/{id} presents a saved report against the profile it was analysed with."""

from __future__ import annotations

from tests.helpers.web_api import _session_items, _upload_with_analysis
from vocal_analyzer.web import analysis_runtime

FEMININE_SNAPSHOT_WITH_PITCH_OVERRIDE = {
    "key": "feminine_reference",
    "target_bands": {
        "pitch": {"low": 180.0, "high": 240.0},
        "resonance": {"low": 1175.0, "high": 1300.0},
        "expressiveness": {"low": 3.0, "high": 6.0},
    },
    "target_directions": {"pitch": "up", "resonance": "up", "expressiveness": "center"},
    "overrides": {"pitch": {"low": 180.0, "high": 240.0}},
}


def _saved_session(
    client, *, profile_snapshot: dict | None = None, without_provenance: bool = False
) -> str:
    """Analyse a recording under the chosen (feminine_goal) profile and return its session id.

    ``profile_snapshot`` replaces the recorded profile; ``without_provenance``
    removes the provenance block, as on a report saved before it existed.
    """
    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]
    store = analysis_runtime._get_job_store()
    result = dict(store.get(session_id).result)
    if profile_snapshot is not None:
        result["provenance"] = {**result["provenance"], "profile": profile_snapshot}
    if without_provenance:
        del result["provenance"]
    store.update(session_id, result=result)
    return session_id


def _report(client, session_id: str, query: str = "") -> dict:
    response = client.get(f"/api/v1/sessions/{session_id}{query}")
    assert response.status_code == 200
    return response.json()["result"]


def _switch_goal(client, key: str) -> None:
    assert client.put("/api/v1/config", json={"goal_profile": key}).status_code == 200


def _override_pitch(client, low: float, high: float) -> None:
    response = client.patch(
        "/api/v1/preferences", json={"target_overrides": {"pitch": {"low": low, "high": high}}}
    )
    assert response.status_code == 200


def test_a_saved_report_keeps_the_profile_it_was_analysed_with(client, feminine_goal):
    session_id = _saved_session(client)
    _switch_goal(client, "androgynous_reference")

    report = _report(client, session_id)

    assert report["targets"] == {
        "pitch": {"low": 165.0, "high": 255.0},
        "resonance": {"low": 1175.0, "high": 1300.0},
        "expressiveness": {"low": 3.0, "high": 6.0},
    }
    assert report["presented_profile"] == {
        "key": "feminine_reference",
        "display_name": "Feminine reference",
        "basis": "analysis",
        "matches_current": False,
        "current_key": "androgynous_reference",
        "current_display_name": "Androgynous reference",
    }


def test_profile_current_re_presents_a_saved_report_against_the_current_profile(client):
    session_id = _saved_session(client)
    _switch_goal(client, "androgynous_reference")

    report = _report(client, session_id, "?profile=current")

    assert report["targets"]["pitch"] == {"low": 145.0, "high": 175.0}
    assert report["targets"]["resonance"] == {"low": 1100.0, "high": 1175.0}
    assert report["presented_profile"] == {
        "key": "androgynous_reference",
        "display_name": "Androgynous reference",
        "basis": "current",
        "matches_current": True,
        "current_key": "androgynous_reference",
        "current_display_name": "Androgynous reference",
    }


def test_another_goal_with_an_override_leaves_the_stored_bands_until_re_presented(
    client, feminine_goal
):
    session_id = _saved_session(client)
    stored_before = analysis_runtime._get_job_store().get(session_id).result
    _switch_goal(client, "androgynous_reference")
    _override_pitch(client, 150, 170)

    stored = _report(client, session_id)
    current = _report(client, session_id, "?profile=current")

    assert stored["targets"]["pitch"] == {"low": 165.0, "high": 255.0}
    assert stored["targets"]["resonance"] == {"low": 1175.0, "high": 1300.0}
    assert current["targets"]["pitch"] == {"low": 150.0, "high": 170.0}
    assert current["targets"]["resonance"] == {"low": 1100.0, "high": 1175.0}
    # Re-presenting is presentation only: the saved report is not rewritten.
    assert analysis_runtime._get_job_store().get(session_id).result == stored_before


def test_a_report_with_a_profile_snapshot_keeps_its_analysis_time_bands(client, feminine_goal):
    session_id = _saved_session(client, profile_snapshot=FEMININE_SNAPSHOT_WITH_PITCH_OVERRIDE)
    _override_pitch(client, 220, 280)

    report = _report(client, session_id)
    current = _report(client, session_id, "?profile=current")

    assert report["targets"]["pitch"] == {"low": 180.0, "high": 240.0}
    assert report["presented_profile"]["matches_current"] is False
    assert current["targets"]["pitch"] == {"low": 220.0, "high": 280.0}


def test_a_report_without_a_snapshot_takes_its_stored_profile_with_current_overrides(
    client, feminine_goal
):
    session_id = _saved_session(client, without_provenance=True)
    _override_pitch(client, 220, 280)

    report = _report(client, session_id)

    assert report["targets"]["pitch"] == {"low": 220.0, "high": 280.0}
    assert report["presented_profile"]["key"] == "feminine_reference"
    assert report["presented_profile"]["matches_current"] is True


def test_a_pitch_override_moves_the_current_target_without_reclassifying_the_report(
    client, feminine_goal
):
    session_id = _saved_session(client)
    _override_pitch(client, 220, 280)

    report = _report(client, session_id, "?profile=current")

    # The fixture's median F0 is 205 Hz: below the personal target, inside the
    # feminine reference band (165-255 Hz), so the reference class stays feminine.
    assert report["targets"]["pitch"] == {"low": 220.0, "high": 280.0}
    f0 = next(metric for metric in report["metrics"] if metric["key"] == "f0")
    assert f0["classification"] == "feminine"
    assert "feminine-labeled reference band" in report["summary"]


def test_an_unknown_profile_basis_is_rejected(client):
    session_id = _saved_session(client)

    assert client.get(f"/api/v1/sessions/{session_id}?profile=newest").status_code == 422
