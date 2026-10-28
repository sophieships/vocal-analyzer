"""GET /api/v1/sessions/{id} presents a saved report under the current goal profile (ADR 0010)."""

from __future__ import annotations

from tests.helpers.web_api import _session_items, _upload_with_analysis
from vocal_analyzer.web import analysis_runtime

FEMININE_SNAPSHOT = {
    "key": "feminine_reference",
    "overrides": {},
    "target_bands": {
        "expressiveness": {"high": 6.0, "low": 3.0},
        "pitch": {"high": 255, "low": 165},
        "resonance": {"high": 1300, "low": 1175},
    },
    "target_directions": {"expressiveness": "center", "pitch": "up", "resonance": "up"},
}


def _saved_session(client, *, without_provenance: bool = False) -> str:
    """Analyse a recording under the chosen profile and return its session id.

    ``without_provenance`` removes the provenance block, as on a report saved
    before it existed.
    """
    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]
    if without_provenance:
        store = analysis_runtime._get_job_store()
        result = dict(store.get(session_id).result)
        del result["provenance"]
        store.update(session_id, result=result)
    return session_id


def _report(client, session_id: str) -> dict:
    response = client.get(f"/api/v1/sessions/{session_id}")
    assert response.status_code == 200
    return response.json()["result"]


def _target_states(report: dict) -> dict[str, str]:
    return {
        metric["key"]: metric["extras"]["target_state"]
        for metric in report["metrics"]
        if metric["key"] in {"f0", "formant_dispersion"}
    }


def _switch_goal(client, key: str) -> None:
    assert client.put("/api/v1/config", json={"goal_profile": key}).status_code == 200


def _override_pitch(client, low: float, high: float) -> None:
    response = client.patch(
        "/api/v1/preferences", json={"target_overrides": {"pitch": {"low": low, "high": high}}}
    )
    assert response.status_code == 200


def test_a_saved_report_presents_the_current_profile_and_bands(client, feminine_goal):
    session_id = _saved_session(client)
    analysed = _report(client, session_id)
    _switch_goal(client, "androgynous_reference")
    _override_pitch(client, 150, 170)

    report = _report(client, session_id)

    # The fixture's median F0 is 205 Hz and its formant dispersion sits between
    # 1100 and 1175 Hz: inside the feminine pitch band and under its resonance
    # band, above the 150-170 Hz pitch override and inside the androgynous
    # resonance band.
    assert _target_states(analysed) == {"f0": "in", "formant_dispersion": "below"}
    assert report["targets"] == {
        "pitch": {"low": 150.0, "high": 170.0},
        "resonance": {"low": 1100.0, "high": 1175.0},
        "expressiveness": {"low": 3.0, "high": 6.0},
    }
    assert _target_states(report) == {"f0": "above", "formant_dispersion": "in"}
    assert report["presented_profile"] == {
        "key": "androgynous_reference",
        "display_name": "Androgynous reference",
    }


def test_the_stored_report_keeps_its_analysis_time_profile_snapshot(client, feminine_goal):
    session_id = _saved_session(client)
    _switch_goal(client, "androgynous_reference")
    _override_pitch(client, 150, 170)

    report = _report(client, session_id)

    assert report["provenance"]["profile"] == FEMININE_SNAPSHOT
    stored = analysis_runtime._get_job_store().get(session_id).result
    assert stored["provenance"]["profile"] == FEMININE_SNAPSHOT
    assert stored["targets"]["pitch"] == {"low": 165, "high": 255}


def test_a_report_without_a_provenance_block_presents_the_current_profile(client, feminine_goal):
    session_id = _saved_session(client, without_provenance=True)
    _switch_goal(client, "androgynous_reference")

    report = _report(client, session_id)

    assert report["targets"]["pitch"] == {"low": 145.0, "high": 175.0}
    assert report["presented_profile"]["key"] == "androgynous_reference"


def test_a_pitch_override_moves_the_target_without_reclassifying_the_report(
    client, feminine_goal
):
    session_id = _saved_session(client)
    _override_pitch(client, 220, 280)

    report = _report(client, session_id)

    # The fixture's median F0 is 205 Hz: below the personal target, inside the
    # feminine reference band (165-255 Hz), so the reference class stays feminine.
    assert report["targets"]["pitch"] == {"low": 220.0, "high": 280.0}
    f0 = next(metric for metric in report["metrics"] if metric["key"] == "f0")
    assert f0["classification"] == "feminine"
    assert f0["extras"]["target_state"] == "below"
    assert "feminine-labeled reference band" in report["summary"]
