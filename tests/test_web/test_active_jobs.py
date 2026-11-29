"""Active job discovery restores only submitted, unfinished analyses."""

import pytest

from tests.helpers.web_api import _seed_job
from tests.test_web.test_studio_app_dom import HARNESS, run_studio_case
from vocal_analyzer.web import analysis_runtime


def test_active_jobs_list_running_and_queued_until_they_finish(client):
    _seed_job("running", status="analyzing", filename="realtime-session.wav")
    _seed_job("queued", status="queued", filename="next.wav")
    _seed_job("held", status="held")
    _seed_job("failed", status="error", error="Analysis failed")
    store = analysis_runtime._get_job_store()
    store.update("running", label="Free practice")

    response = client.get("/api/v1/jobs?status=active")

    assert response.status_code == 200
    assert sorted(response.json()["items"], key=lambda job: job["id"]) == [
        {
            "id": "queued",
            "name": "next.wav",
            "phase": "queued",
            "fraction": 0,
            "session_id": "queued",
        },
        {
            "id": "running",
            "name": "Free practice",
            "phase": "analyzing",
            "fraction": 0.7,
            "session_id": "running",
        },
    ]
    store.advance("running", expect=("analyzing", 0), to="done")
    store.advance("queued", expect=("queued", 0), to="error")

    assert client.get("/api/v1/jobs?status=active").json() == {"items": []}


@pytest.mark.requires_node
@pytest.mark.parametrize("case", ["list", "panel", "unlisted"])
def test_boot_restores_the_active_row_and_its_panel(case):
    run_studio_case(HARNESS.with_name("recordings_active_jobs.mjs"), case)
