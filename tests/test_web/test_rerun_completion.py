"""A finished re-run replaces its source, and a boot finishes a replacement a crash left owed.

Sessions come from the mocked analysis in ``tests/helpers/web_api.py``, whose Whisper words
are "hello" and "world". A crash between the re-run's ``done`` write and the replacement is
simulated by patching ``analysis_runtime.replace_rerun_source`` to do nothing; a fresh
``TestClient(create_app())`` then runs the boot sweeps against the same store.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack
from functools import partial
from unittest.mock import patch

from fastapi.testclient import TestClient

from tests.helpers.web_api import _enter_analysis_patches, _session_items, _upload_with_analysis
from tests.test_web.conftest import AnalysisExecutor
from vocal_analyzer.engine.audio import AudioLoadError
from vocal_analyzer.storage import deleted_jobs
from vocal_analyzer.storage.edited_transcripts import edited_transcript_path
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.rerun_completion import replace_rerun_source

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


def _boot(store: JobStore) -> None:
    with TestClient(create_app(job_store=store)):
        pass


def _deleted() -> list[str]:
    store = analysis_runtime._get_job_store()
    return sorted(job_id for job_id, _at in deleted_jobs.read_rows(store.db_path))


def test_a_boot_finishes_the_replacement_a_crash_left_owed(client):
    source, rerun = _crashed_rerun(client)
    route = "/api/v1/preferences"
    client.patch(route, json={"reference_recordings": {"custom_tracking_only": source}})

    _boot(analysis_runtime._get_job_store())

    assert client.get(route).json()["reference_recordings"] == {"custom_tracking_only": rerun}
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


def test_a_failed_reference_write_leaves_the_source_for_the_next_boot(client):
    source, rerun = _crashed_rerun(client)
    route = "/api/v1/preferences"
    link = {"custom_tracking_only": source}
    assert client.patch(route, json={"reference_recordings": link}).status_code == 200
    store = analysis_runtime._get_job_store()
    with patch("vocal_analyzer.web.preferences_patch.save_preferences", side_effect=OSError):
        replace_rerun_source(store, rerun)

    assert {s["id"] for s in _session_items(client)} == {source, rerun}
    assert client.get(route).json()["reference_recordings"] == link
    _edit(client, source, ["newer", "words"])
    _boot(store)
    assert [s["id"] for s in _session_items(client)] == [rerun]
    assert client.get(route).json()["reference_recordings"] == {"custom_tracking_only": rerun}
    assert _words(client, rerun) == ["newer", "words"]


def test_a_second_boot_changes_nothing(client):
    source, rerun = _crashed_rerun(client)
    _boot(analysis_runtime._get_job_store())
    store = analysis_runtime._get_job_store()
    sidecar = edited_transcript_path(store, rerun).read_text()
    job = store.get(rerun)

    _boot(analysis_runtime._get_job_store())

    assert [s["id"] for s in _session_items(client)] == [rerun]
    assert edited_transcript_path(store, rerun).read_text() == sidecar
    assert store.get(rerun) == job
    assert _deleted() == [source]


def test_the_sweep_keeps_words_edited_on_the_rerun(client):
    source, rerun = _crashed_rerun(client)
    _edit(client, rerun, ["hi", "there"])

    _boot(analysis_runtime._get_job_store())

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

    _boot(analysis_runtime._get_job_store())

    carried = client.get(f"/api/v1/sessions/{rerun}").json()["edited_transcript"]
    assert carried["consumed_by"]["at"] == legacy.updated_at
    assert _deleted() == [source]


def test_an_unreadable_rerun_does_not_stop_the_boot_or_the_other_replacements(client):
    first_source, first_rerun = _crashed_rerun(client)
    second_source, _second_rerun = _crashed_rerun(client)
    store = analysis_runtime._get_job_store()
    (store.root / "jobs" / first_rerun / "job.json").write_text("{", encoding="utf-8")

    _boot(analysis_runtime._get_job_store())

    assert _deleted() == [second_source]
    assert store.get(first_source) is not None


def _practice_take(client: TestClient) -> str:
    """A practice take whose words the person edited to "hello there"."""
    source = _upload_with_analysis(client)
    analysis_runtime._get_job_store().link_record(source, RECORD_ID)
    _edit(client, source, ["hello", "there"])
    return source


def _request_rerun(
    client: TestClient, source: str, executor: AnalysisExecutor
) -> tuple[str, Callable[[], None]]:
    """Request a re-run of ``source`` with its edited words and hold it in the queue. Returns
    its id and the analysis, which finishes it when called."""
    held: list[Callable[[], None]] = []

    def hold(fn, *args, **kwargs):
        held.append(partial(fn, *args, **kwargs))

    with patch.object(executor, "run", hold):
        response = client.post(
            f"/api/v1/sessions/{source}/jobs", data={"transcript_source": "edited"}
        )
    assert response.status_code == 200, response.text
    return response.json()["job_id"], held[0]


def _finish(analysis: Callable[[], None], **patches) -> None:
    with ExitStack() as stack:
        _enter_analysis_patches(stack, **patches)
        analysis()


def _words(client: TestClient, session_id: str) -> list[str]:
    edited = client.get(f"/api/v1/sessions/{session_id}").json()["edited_transcript"]
    return [w["text"] for w in edited["words"]]


def test_boot_preserves_unmarked_legacy_siblings_of_a_missing_source(client, analysis_executor):
    source = _practice_take(client)
    first, finish_first = _request_rerun(client, source, analysis_executor)
    second, finish_second = _request_rerun(client, source, analysis_executor)
    store = analysis_runtime._get_job_store()
    with patch.object(analysis_runtime, "replace_rerun_source"):
        _finish(finish_first)
        _finish(finish_second)
    for sibling in (first, second):
        store.update(sibling, input={"rerun_of": source})
    store.delete(source, remember=True)

    for _ in range(2):
        _boot(store)
        assert {s["id"] for s in _session_items(client)} == {first, second}
        for sibling in (first, second):
            assert client.get(f"/api/v1/sessions/{sibling}/audio").status_code == 200
        assert _deleted() == [source]


def test_user_deletion_after_done_cancels_the_pending_replacement(client):
    source, rerun = _crashed_rerun(client)
    store = analysis_runtime._get_job_store()
    with patch(
        "vocal_analyzer.storage.job_storage.mark_delete_intent", side_effect=[None, OSError]
    ):
        assert client.delete(f"/api/v1/sessions/{source}").status_code == 500
    assert {s["id"] for s in _session_items(client)} == {source, rerun}
    assert _deleted() == []
    assert not store.deletion_receipt(source).exists()

    assert client.delete(f"/api/v1/sessions/{source}").status_code == 204
    for _ in range(2):
        _boot(store)
        assert _session_items(client) == []
        assert _deleted() == sorted([source, rerun])


def test_a_restored_request_cannot_retire_a_source_that_changed_before_completion(client):
    source, rerun = _crashed_rerun(client)
    store = analysis_runtime._get_job_store()
    pending = store.get(rerun)
    owner = store.get(source)
    digest = store.audio_sha256(pending)
    assert digest is not None
    store.update(rerun, input={**pending.input, "rerun_sha256": digest})
    store.resolve_audio_path(source, owner.audio_path).write_bytes(b"different audio")

    _boot(store)
    _boot(store)

    assert {s["id"] for s in _session_items(client)} == {source, rerun}
    assert store.analyses_by_record() == {RECORD_ID: source}
    assert client.get(f"/api/v1/sessions/{source}/audio").content == b"different audio"
    assert _words(client, source) == ["hello", "there"]
    assert _deleted() == []


def test_deleting_a_successor_cancels_an_outstanding_sibling(client, analysis_executor):
    source = _practice_take(client)
    first, finish_first = _request_rerun(client, source, analysis_executor)
    second, finish_second = _request_rerun(client, source, analysis_executor)
    _finish(finish_first)
    assert client.delete(f"/api/v1/sessions/{first}").status_code == 204
    _finish(finish_second)
    _boot(analysis_runtime._get_job_store())
    assert _session_items(client) == []
    assert _deleted() == sorted([source, first, second])


def test_boot_recovers_from_the_last_intact_owner_after_a_failed_link(client, analysis_executor):
    source = _practice_take(client)
    original = client.get(f"/api/v1/sessions/{source}/audio")
    assert original.status_code == 200
    route = "/api/v1/preferences"
    link = {"custom_tracking_only": source}
    assert client.patch(route, json={"reference_recordings": link}).status_code == 200
    first, finish_first = _request_rerun(client, source, analysis_executor)
    second, finish_second = _request_rerun(client, source, analysis_executor)
    third, finish_third = _request_rerun(client, source, analysis_executor)
    store = analysis_runtime._get_job_store()
    _finish(finish_first)
    with patch.object(store, "link_record", side_effect=OSError):
        _finish(finish_second)
    assert _words(client, first) == ["hello", "there"]
    with patch.object(analysis_runtime, "replace_rerun_source"):
        _finish(finish_third)

    for _ in range(2):
        _boot(store)
        assert [s["id"] for s in _session_items(client)] == [third]
        assert _deleted() == sorted([source, first, second])
        assert store.analyses_by_record() == {RECORD_ID: third}
        assert _words(client, third) == ["hello", "there"]
        assert client.get(f"/api/v1/sessions/{third}/audio").content == original.content
        assert client.get(route).json()["reference_recordings"] == {"custom_tracking_only": third}


def test_two_reruns_finishing_in_request_order_leave_the_later_request(client, analysis_executor):
    source = _practice_take(client)
    first, first_analysis = _request_rerun(client, source, analysis_executor)
    second, second_analysis = _request_rerun(client, source, analysis_executor)

    _finish(first_analysis)
    _finish(second_analysis)

    assert [s["id"] for s in _session_items(client)] == [second]
    job = analysis_runtime._get_job_store().get(second)
    assert job is not None
    assert job.input["record_id"] == RECORD_ID
    assert _words(client, second) == ["hello", "there"]
    assert _deleted() == sorted([source, first])


def test_boot_retries_a_failed_reference_move_after_an_earlier_rerun_replaced_the_source(
    client, analysis_executor
):
    source = _practice_take(client)
    route = "/api/v1/preferences"
    link = {"custom_tracking_only": source}
    assert client.patch(route, json={"reference_recordings": link}).status_code == 200
    first, finish_first = _request_rerun(client, source, analysis_executor)
    second, finish_second = _request_rerun(client, source, analysis_executor)
    store = analysis_runtime._get_job_store()
    _finish(finish_first)
    assert [s["id"] for s in _session_items(client)] == [first]
    with patch("vocal_analyzer.web.preferences_patch.save_preferences", side_effect=OSError):
        _finish(finish_second)
        _boot(store)

    assert {s["id"] for s in _session_items(client)} == {first, second}
    assert client.get(route).json()["reference_recordings"] == {"custom_tracking_only": first}
    _boot(store)
    assert [s["id"] for s in _session_items(client)] == [second]
    assert client.get(route).json()["reference_recordings"] == {"custom_tracking_only": second}
    assert store.get(second).input["record_id"] == RECORD_ID
    assert _words(client, second) == ["hello", "there"]
    assert _deleted() == sorted([source, first])


def test_two_reruns_finishing_newest_request_first_leave_the_newer_request(
    client, analysis_executor
):
    source = _practice_take(client)
    first, first_analysis = _request_rerun(client, source, analysis_executor)
    second, second_analysis = _request_rerun(client, source, analysis_executor)

    _finish(second_analysis)
    _finish(first_analysis)

    assert [s["id"] for s in _session_items(client)] == [second]
    job = analysis_runtime._get_job_store().get(second)
    assert job is not None
    assert job.input["record_id"] == RECORD_ID
    assert _words(client, second) == ["hello", "there"]
    assert _deleted() == sorted([source, first])


def test_a_rerun_of_a_recording_deleted_while_it_was_queued_is_discarded(client, analysis_executor):
    source = _practice_take(client)
    rerun, analysis = _request_rerun(client, source, analysis_executor)
    assert client.delete(f"/api/v1/sessions/{source}").status_code == 204

    _finish(analysis)

    assert _session_items(client) == []
    assert _deleted() == sorted([source, rerun])


def test_completing_a_handled_rerun_again_changes_nothing(client, analysis_executor):
    source = _practice_take(client)
    first, first_analysis = _request_rerun(client, source, analysis_executor)
    second, second_analysis = _request_rerun(client, source, analysis_executor)
    _finish(first_analysis)
    _finish(second_analysis)
    store = analysis_runtime._get_job_store()
    job = store.get(second)
    sidecar = edited_transcript_path(store, second).read_text()

    replace_rerun_source(store, second)
    replace_rerun_source(store, first)

    assert [s["id"] for s in _session_items(client)] == [second]
    assert store.get(second) == job
    assert edited_transcript_path(store, second).read_text() == sidecar
    assert _deleted() == sorted([source, first])


def test_a_rerun_requested_before_the_request_time_was_stored_counts_as_older(
    client, analysis_executor
):
    source = _practice_take(client)
    first, first_analysis = _request_rerun(client, source, analysis_executor)
    second, second_analysis = _request_rerun(client, source, analysis_executor)
    store = analysis_runtime._get_job_store()
    legacy = store.get(second)
    assert legacy is not None
    store.update(second, input={k: v for k, v in legacy.input.items() if k != "requested_at"})

    _finish(first_analysis)
    _finish(second_analysis)

    assert [s["id"] for s in _session_items(client)] == [first]
    assert _deleted() == sorted([source, second])


def test_a_retried_rerun_keeps_its_request_time(client, analysis_executor):
    source = _practice_take(client)
    rerun, analysis = _request_rerun(client, source, analysis_executor)
    _finish(analysis, load_audio_side_effect=AudioLoadError("bad audio"))
    store = analysis_runtime._get_job_store()
    failed = store.get(rerun)
    assert failed is not None and failed.status == "error"

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = client.post(f"/api/v1/jobs/{rerun}/analyze")

    assert response.status_code == 202, response.text
    retried = store.get(rerun)
    assert retried is not None and retried.status == "done"
    assert retried.input["requested_at"] == failed.input["requested_at"]
    assert [s["id"] for s in _session_items(client)] == [rerun]
