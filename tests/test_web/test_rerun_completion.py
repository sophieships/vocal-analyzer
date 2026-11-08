"""A finished re-run replaces its source, and a boot finishes a replacement a crash left owed.

Sessions come from the mocked analysis in ``tests/helpers/web_api.py``, whose Whisper words
are "hello" and "world". A crash between the re-run's ``done`` write and the replacement is
simulated by patching ``analysis_runtime.replace_rerun_source`` to do nothing; a fresh
``TestClient(create_app())`` then runs the boot sweeps against the same store.
"""

from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import patch

from fastapi.testclient import TestClient

from tests.helpers.web_api import _enter_analysis_patches, _session_items, _upload_with_analysis
from vocal_analyzer.storage import deleted_jobs
from vocal_analyzer.storage.edited_transcripts import edited_transcript_path
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.app import create_app

RECORD_ID = "4ec0e4ed-0000-4000-8000-000000001396"


def _edit(client: TestClient, session_id: str, words: list[str]) -> dict:
    response = client.put(
        f"/api/v1/sessions/{session_id}/transcript",
        json={"words": [{"text": word} for word in words]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _crashed_rerun(client: TestClient) -> tuple[str, str]:
    """A practice take with edited words, re-run with them; the server stops before the
    replacement. Returns the source and re-run ids."""
    source = _upload_with_analysis(client)
    analysis_runtime._get_job_store().link_record(source, RECORD_ID)
    _edit(client, source, ["hello", "there"])
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(patch.object(analysis_runtime, "replace_rerun_source"))
        response = client.post(
            f"/api/v1/sessions/{source}/jobs", data={"transcript_source": "edited"}
        )
    assert response.status_code == 200, response.text
    rerun = response.json()["job_id"]
    assert {source, rerun} <= {s["id"] for s in _session_items(client)}
    return source, rerun


def _boot() -> None:
    with TestClient(create_app()):
        pass


def _deleted() -> list[str]:
    store = analysis_runtime._get_job_store()
    return sorted(job_id for job_id, _at in deleted_jobs.read_rows(store.db_path))


def test_a_boot_finishes_the_replacement_a_crash_left_owed(client):
    source, rerun = _crashed_rerun(client)

    _boot()

    assert [s["id"] for s in _session_items(client)] == [rerun]
    job = analysis_runtime._get_job_store().get(rerun)
    assert job is not None
    assert job.input["record_id"] == RECORD_ID
    carried = client.get(f"/api/v1/sessions/{rerun}").json()["edited_transcript"]
    assert [w["text"] for w in carried["words"]] == ["hello", "there"]
    assert carried["consumed_by"]["job_id"] == rerun
    assert carried["consumed_by"]["at"] == job.input["transcript_taken_at"]
    assert carried["consumed_by"]["at"] >= carried["edited_at"]
    assert _deleted() == [source]


def test_a_second_boot_changes_nothing(client):
    source, rerun = _crashed_rerun(client)
    _boot()
    store = analysis_runtime._get_job_store()
    sidecar = edited_transcript_path(store, rerun).read_text()
    job = store.get(rerun)

    _boot()

    assert [s["id"] for s in _session_items(client)] == [rerun]
    assert edited_transcript_path(store, rerun).read_text() == sidecar
    assert store.get(rerun) == job
    assert _deleted() == [source]


def test_the_sweep_keeps_words_edited_on_the_rerun(client):
    source, rerun = _crashed_rerun(client)
    _edit(client, rerun, ["hi", "there"])

    _boot()

    assert [s["id"] for s in _session_items(client)] == [rerun]
    kept = client.get(f"/api/v1/sessions/{rerun}").json()["edited_transcript"]
    assert [w["text"] for w in kept["words"]] == ["hi", "there"]
    assert _deleted() == [source]


def test_a_rerun_saved_before_the_taken_time_was_stored_is_dated_by_its_last_update(client):
    source, rerun = _crashed_rerun(client)
    store = analysis_runtime._get_job_store()
    job = store.get(rerun)
    assert job is not None
    legacy = store.update(
        rerun, input={k: v for k, v in job.input.items() if k != "transcript_taken_at"}
    )
    assert legacy is not None

    _boot()

    carried = client.get(f"/api/v1/sessions/{rerun}").json()["edited_transcript"]
    assert carried["consumed_by"]["at"] == legacy.updated_at
    assert _deleted() == [source]


def test_an_unreadable_rerun_does_not_stop_the_boot_or_the_other_replacements(client):
    first_source, first_rerun = _crashed_rerun(client)
    second_source, _second_rerun = _crashed_rerun(client)
    store = analysis_runtime._get_job_store()
    (store.root / "jobs" / first_rerun / "job.json").write_text("{", encoding="utf-8")

    _boot()

    assert _deleted() == [second_source]
    assert store.get(first_source) is not None
