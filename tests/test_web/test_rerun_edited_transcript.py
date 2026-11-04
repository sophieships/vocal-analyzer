"""Re-running a saved session with its edited transcript (``transcript_source=edited``).

Sessions come from the mocked analysis in ``tests/helpers/web_api.py``, whose Whisper words
are "hello" (0.0-0.5 s) and "world" (0.6-1.0 s).
"""

from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import MagicMock, patch

from tests.helpers.web_api import (
    WEB_RUN_WORKSPACE_ANALYSIS,
    _enter_analysis_patches,
    _FakeAnalysisResult,
    _run_inline_allow_error,
    _session_items,
    _upload_with_analysis,
)
from vocal_analyzer.web import analysis_runtime

TRANSCRIBE = "vocal_analyzer.engine.transcription.transcribe_audio"


def _edit(client, session_id: str, words: list[str]) -> dict:
    response = client.put(
        f"/api/v1/sessions/{session_id}/transcript",
        json={"words": [{"text": word} for word in words]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _rerun(client, session_id: str, **data: str) -> tuple[object, MagicMock, list]:
    """POST the rerun; return the response, the Whisper mock and the analysis's transcripts."""
    analysed: list = []

    def analyze(workspace, *, transcript_segments=None, **kwargs):
        analysed.append([(s.text, s.start, s.end) for s in transcript_segments or []])
        return _FakeAnalysisResult()

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        transcriber = stack.enter_context(patch(TRANSCRIBE))
        transcriber.side_effect = AssertionError("Whisper ran")
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, side_effect=analyze))
        response = client.post(f"/api/v1/sessions/{session_id}/jobs", data=data)
    return response, transcriber, analysed


def _stored(job_id: str):
    job = analysis_runtime._get_job_store().get(job_id)
    assert job is not None
    return job


def test_an_edited_rerun_analyses_the_edited_words_without_whisper(client):
    source = _upload_with_analysis(client)
    edited = _edit(client, source, ["hello", "there"])

    response, transcriber, analysed = _rerun(client, source, transcript_source="edited")

    assert response.status_code == 200, response.text
    rerun = response.json()["job_id"]
    assert transcriber.call_count == 0
    assert analysed == [[("hello", 0.0, 0.5), ("there", 0.6, 1.0)]]
    job = _stored(rerun)
    assert job.status == "done"
    assert job.input["transcript_source"] == "edited"
    assert job.result["transcript_status"] == {"state": "available", "source": "edited"}
    assert [s["text"] for s in job.result["transcript"]["segments"]] == ["hello", "there"]
    provenance = job.result["provenance"]
    assert provenance["transcript_source"] == "edited"
    assert provenance["edited_word_count"] == 1
    assert provenance["method_versions"]["transcript_edit"] == "1"
    # The rerun replaced the source and took its edited transcript, marked as used by it.
    assert [s["id"] for s in _session_items(client)] == [rerun]
    carried = client.get(f"/api/v1/sessions/{rerun}").json()["edited_transcript"]
    assert carried["words"] == edited["words"]
    assert carried["whisper_words"] == edited["whisper_words"]
    assert carried["consumed_by"]["job_id"] == rerun
    assert carried["consumed_by"]["method_version"] == "1"
    assert carried["consumed_by"]["at"] >= carried["edited_at"]


def test_editing_after_the_rerun_keeps_the_analysis_that_used_the_earlier_words(client):
    source = _upload_with_analysis(client)
    _edit(client, source, ["hello", "there"])
    rerun = _rerun(client, source, transcript_source="edited")[0].json()["job_id"]

    later = _edit(client, rerun, ["hi", "there"])

    assert later["consumed_by"]["job_id"] == rerun
    assert later["edited_at"] > later["consumed_by"]["at"]
    # Whisper's words stay the original ones, not the edited words the rerun analysed.
    assert [w["text"] for w in later["whisper_words"]] == ["hello", "world"]


def test_an_edited_rerun_of_a_session_without_edits_is_422(client):
    source = _upload_with_analysis(client)

    response, _, analysed = _rerun(client, source, transcript_source="edited")

    assert response.status_code == 422
    assert "no edited transcript" in response.json()["message"]
    assert analysed == []
    assert [s["id"] for s in _session_items(client)] == [source]


def test_an_unknown_transcript_source_is_422(client):
    source = _upload_with_analysis(client)

    response, _, analysed = _rerun(client, source, transcript_source="mine")

    assert response.status_code == 422
    assert analysed == []


def test_a_whisper_rerun_runs_whisper_and_carries_the_edit_unused(client):
    source = _upload_with_analysis(client)
    _edit(client, source, ["hello", "there"])

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = client.post(f"/api/v1/sessions/{source}/jobs", data={})

    rerun = response.json()["job_id"]
    job = _stored(rerun)
    assert job.input["transcript_source"] == "whisper"
    # A report analysed with Whisper's words has no transcript_source or edited word count.
    assert "transcript_source" not in job.result["provenance"]
    assert "edited_word_count" not in job.result["provenance"]
    assert [s["text"] for s in job.result["transcript"]["segments"]] == ["hello", "world"]
    carried = client.get(f"/api/v1/sessions/{rerun}").json()["edited_transcript"]
    assert [w["text"] for w in carried["words"]] == ["hello", "there"]
    assert carried["consumed_by"] is None


def test_a_retried_edited_rerun_runs_with_the_edited_words_again(client, monkeypatch):
    source = _upload_with_analysis(client)
    _edit(client, source, ["goodbye", "world"])
    monkeypatch.setattr(analysis_runtime._executor, "submit", _run_inline_allow_error)
    with ExitStack() as stack:
        _enter_analysis_patches(stack, load_audio_side_effect=RuntimeError("decoder crashed"))
        response = client.post(
            f"/api/v1/sessions/{source}/jobs", data={"transcript_source": "edited"}
        )
    rerun = response.json()["job_id"]
    assert _stored(rerun).status == "error"
    analysed: list = []

    def analyze(workspace, *, transcript_segments=None, **kwargs):
        analysed.append([s.text for s in transcript_segments or []])
        return _FakeAnalysisResult()

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        transcriber = stack.enter_context(patch(TRANSCRIBE))
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, side_effect=analyze))
        retried = client.post(f"/api/v1/jobs/{rerun}/analyze")

    assert retried.status_code == 202, retried.text
    assert transcriber.call_count == 0
    assert analysed == [["goodbye", "world"]]
    assert client.get(f"/api/v1/sessions/{rerun}").json()["edited_transcript"]["consumed_by"][
        "job_id"
    ] == rerun
