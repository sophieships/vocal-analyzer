"""ADR 0007's two application-boundary parity cases, in the installed server and the browser build.

The inputs and the expected values are in tests/fixtures/web/runtime-parity-cases.json, which
runtime-parity-cases.test.ts reads for the browser build. The installed side runs on the real
FastAPI app with the analysis patched as in test_api.py. The browser side of the current-band case
runs in node from here, because it presents through the worker's Python (``present_json``).
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import numpy as np
import parselmouth
import pytest

from tests.helpers.web_api import (
    WEB_RUNTIME,
    _enter_analysis_patches,
    _upload,
    _upload_with_analysis,
)
from vocal_analyzer.web import analysis_runtime, session_embedding_sidecar

CASES = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures/web/runtime-parity-cases.json").read_text()
)
BAND_CASE = CASES["current_band_represent"]
SPEAKER_CASE = CASES["speaker_vector_save_failure"]
EMBEDDING = (np.array([0.6, 0.8], dtype=np.float32), "wespeaker_voxceleb_resnet34", "LM")


def _represented(client) -> tuple[dict, dict, dict]:
    """Analyse under the case's goal, set its band override and read the session again.

    Returns the stored report before the override, the stored report after the read, and the
    presented report.
    """
    goal = {"goal_profile": BAND_CASE["goal_profile"]}
    assert client.put("/api/v1/config", json=goal).status_code == 200
    job_id = _upload_with_analysis(client)
    store = analysis_runtime._get_job_store()
    analysed = copy.deepcopy(store.get(job_id).result)
    response = client.patch(
        "/api/v1/preferences", json={"target_overrides": BAND_CASE["target_overrides"]}
    )
    assert response.status_code == 200, response.text
    presented = client.get(f"/api/v1/sessions/{job_id}").json()["result"]
    return analysed, store.get(job_id).result, presented


def test_installed_a_saved_report_re_presents_under_the_current_band(client):
    expected = BAND_CASE["expected"]

    analysed, stored, presented = _represented(client)

    assert presented["targets"]["pitch"] == expected["presented_pitch_band"]
    assert presented["presented_profile"] == expected["presented_profile"]
    assert stored == analysed
    profile = stored["provenance"]["profile"]
    assert profile["key"] == expected["stored_profile"]["key"]
    assert profile["target_bands"]["pitch"] == expected["stored_profile"]["pitch_band"]
    assert profile["overrides"] == expected["stored_profile"]["overrides"]


@pytest.mark.requires_node
@pytest.mark.live_python
def test_browser_a_saved_report_re_presents_under_the_current_band(client, tmp_path):
    """The browser build stores the installed server's report and presents it as the worker does."""
    analysed, _, presented = _represented(client)
    fixture = tmp_path / "parity.json"
    fixture.write_text(json.dumps({"report": analysed, "installed": presented}))

    completed = subprocess.run(
        [
            "node_modules/.bin/tsx",
            "--test",
            "--test-reporter=tap",
            "--test-name-pattern=browser: a saved report re-presents under the current band",
            "tests/test_web/runtime-parity-cases.test.ts",
        ],
        capture_output=True,
        text=True,
        env={**os.environ, "VA_PARITY_FIXTURE": str(fixture), "VA_PYTHON": sys.executable},
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "# pass 1\n" in completed.stdout, completed.stdout


def test_installed_a_failed_speaker_vector_save_completes_the_job_and_is_recomputed(client):
    expected = SPEAKER_CASE["expected"]
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(f"{WEB_RUNTIME}.try_compute_speaker_embedding", return_value=(EMBEDDING, None))
        )
        stack.enter_context(
            patch.object(
                session_embedding_sidecar,
                "save_session_embedding",
                side_effect=OSError("disk full"),
            )
        )
        job_id = _upload(client).json()["job_id"]

    job = client.get(f"/api/v1/jobs/{job_id}").json()
    assert job["status"] == expected["status"]
    assert job["error"] == expected["error"]
    assert job["speaker_vector_error"] == {
        "code": expected["speaker_vector_error"]["code"],
        "message": expected["speaker_vector_error"]["message"].format(
            fault=SPEAKER_CASE["faults"]["installed"]
        ),
    }
    assert [item["id"] for item in client.get("/api/v1/sessions").json()["items"]] == [job_id]
    assert client.get(f"/api/v1/sessions/{job_id}/audio").status_code == 200

    sound = parselmouth.Sound(np.zeros(16_000), sampling_frequency=16_000)
    with (
        patch.object(session_embedding_sidecar, "load_audio", return_value=sound),
        patch.object(
            session_embedding_sidecar,
            "try_compute_speaker_embedding",
            return_value=(EMBEDDING, None),
        ),
    ):
        assert client.get("/api/v1/sessions/similarity-trajectory").status_code == 200

    recomputed = client.get(f"/api/v1/jobs/{job_id}").json()
    assert recomputed["speaker_vector_error"] == expected["after_recompute"]
    assert analysis_runtime._get_job_store().session_embedding_path(job_id).exists()
