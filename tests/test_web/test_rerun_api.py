"""Re-running a saved session through POST /api/v1/sessions/{id}/jobs."""

from __future__ import annotations

from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

from tests.helpers.web_api import (
    PRESENTATION,
    WEB_EXTRACT_TIMELINE,
    WEB_RUN_WORKSPACE_ANALYSIS,
    WEB_RUNTIME,
    _corrupt_job_result,
    _enter_analysis_patches,
    _FakeAnalysisResult,
    _FakeTimeline,
    _run_inline_allow_error,
    _seed_job,
    _session_items,
    _upload_with_analysis,
)
from vocal_analyzer.web import (
    analysis_runtime,
    sessions_api,
)

RECORD_ID = "5e3a1c2d-0000-4000-8000-000000000001"


def _upload_practice_take(client) -> str:
    """Save a labelled practice take linked to RECORD_ID, return its session id."""
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        resp = client.post(
            "/api/v1/jobs",
            files={"file": ("take.wav", b"RIFF....WAVE", "audio/wav")},
            data={"record_id": RECORD_ID, "label": "Morning siren"},
        )
    assert resp.status_code == 200, resp.text
    return resp.json()["job_id"]


def _rerun(client, session_id: str, *, load_audio_side_effect=None) -> str:
    with ExitStack() as stack:
        _enter_analysis_patches(stack, load_audio_side_effect=load_audio_side_effect)
        resp = client.post(f"/api/v1/sessions/{session_id}/jobs", data={"pitch_ceiling": "800"})
    assert resp.status_code == 200, resp.text
    return resp.json()["job_id"]


def test_completed_rerun_replaces_its_source_session(client):
    original_id = _upload_practice_take(client)

    rerun_id = _rerun(client, original_id)

    assert client.get(f"/api/v1/jobs/{rerun_id}").json()["status"] == "done"
    sessions = _session_items(client)
    assert [s["id"] for s in sessions] == [rerun_id]
    assert sessions[0]["label"] == "Morning siren"
    assert client.get(f"/api/v1/sessions/{original_id}").status_code == 404
    store = analysis_runtime._get_job_store()
    assert store.analyses_by_record() == {RECORD_ID: rerun_id}
    assert store.deletion_receipt(original_id).exists()


def test_failed_rerun_leaves_its_source_session_untouched(client, monkeypatch):
    original_id = _upload_practice_take(client)
    monkeypatch.setattr(analysis_runtime._executor, "submit", _run_inline_allow_error)

    rerun_id = _rerun(client, original_id, load_audio_side_effect=RuntimeError("decoder crashed"))

    store = analysis_runtime._get_job_store()
    rerun = store.get(rerun_id)
    assert rerun is not None and rerun.status == "error"
    assert "record_id" not in rerun.input
    assert [s["id"] for s in _session_items(client)] == [original_id]
    assert store.analyses_by_record() == {RECORD_ID: original_id}


def test_retried_rerun_replaces_its_source_once_it_completes(client, monkeypatch):
    original_id = _upload_practice_take(client)
    monkeypatch.setattr(analysis_runtime._executor, "submit", _run_inline_allow_error)
    rerun_id = _rerun(client, original_id, load_audio_side_effect=RuntimeError("decoder crashed"))

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        resp = client.post(f"/api/v1/jobs/{rerun_id}/analyze")
    assert resp.status_code == 202, resp.text

    assert [s["id"] for s in _session_items(client)] == [rerun_id]
    assert analysis_runtime._get_job_store().analyses_by_record() == {RECORD_ID: rerun_id}


def test_rerun_completes_when_its_source_was_deleted_meanwhile(client, monkeypatch):
    original_id = _upload_practice_take(client)
    submitted = []
    monkeypatch.setattr(
        analysis_runtime._executor, "submit",
        lambda *args, **kwargs: submitted.append((args, kwargs)),
    )
    rerun_id = _rerun(client, original_id)
    assert client.delete(f"/api/v1/sessions/{original_id}").status_code == 204

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        args, kwargs = submitted[0]
        _run_inline_allow_error(*args, **kwargs)

    assert [s["id"] for s in _session_items(client)] == [rerun_id]
    assert analysis_runtime._get_job_store().analyses_by_record() == {}


def test_rerun_session_not_found(client):
    resp = client.post(
        "/api/v1/sessions/nonexistent-id-12345/jobs",
        data={"pitch_ceiling": "800"},
    )
    assert resp.status_code == 404


def test_rerun_session_wraps_corrupt_result(client):
    _seed_job("session-1", status="done", result={"analysis": {}})
    _corrupt_job_result("session-1")

    resp = client.post("/api/v1/sessions/session-1/jobs", data={})

    assert resp.status_code == 500
    assert resp.json()["code"] == "session_read_failed"


def test_rerun_session_copy_failure_returns_envelope(client, monkeypatch):
    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]

    def _fail_copy(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(sessions_api.shutil, "copy2", _fail_copy)

    resp = client.post(
        f"/api/v1/sessions/{session_id}/jobs",
        data={"pitch_ceiling": "800"},
    )

    assert resp.status_code == 500
    body = resp.json()
    assert body["code"] == "audio_save_failed"
    assert "prepare session audio" in body["message"]


def test_rerun_session_invalid_settings(client):
    """Invalid settings should return 422 before touching the session."""
    _upload_with_analysis(client)

    sessions = _session_items(client)
    session_id = sessions[0]["id"]

    resp = client.post(
        f"/api/v1/sessions/{session_id}/jobs",
        data={"pitch_ceiling": "50000"},
    )
    assert resp.status_code == 422


def test_rerun_with_deleted_audio(client, tmp_path):
    """Rerun should 404 when session exists but audio directory was removed."""
    _upload_with_analysis(client)

    sessions = _session_items(client)
    session_id = sessions[0]["id"]

    store = analysis_runtime._get_job_store()
    job = store.get(session_id)
    assert job is not None
    audio = store.resolve_audio_path(job.id, job.audio_path)
    assert audio is not None
    audio.unlink()

    resp = client.post(
        f"/api/v1/sessions/{session_id}/jobs",
        data={"pitch_ceiling": "800"},
    )
    assert resp.status_code == 404
    assert "audio" in resp.json()["error"].lower()


def test_rerun_session_threads_goal_profile_to_analysis_config(client):
    """End-to-end: rerun's goal_profile form value must reach the new config."""
    _upload_with_analysis(client)

    sessions = _session_items(client)
    session_id = sessions[0]["id"]

    captured: dict[str, object] = {}

    def fake_analyze_sound(
        sound, *, config, transcript_segments=None, speaker_similarity_outcome=None,
    ):
        captured["goal_profile"] = config.goal_profile
        return _FakeAnalysisResult()

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, side_effect=fake_analyze_sound))
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        resp = client.post(
            f"/api/v1/sessions/{session_id}/jobs",
            data={"goal_profile": "androgynous_reference"},
        )

    assert resp.status_code == 200
    assert captured["goal_profile"] == "androgynous_reference"


def test_rerun_session_threads_sibilant_method_to_analysis_config(client):
    """Re-run uses the same advanced sibilant setting as fresh uploads."""
    _upload_with_analysis(client)

    sessions = _session_items(client)
    session_id = sessions[0]["id"]

    captured: dict[str, object] = {}

    def fake_analyze_sound(
        sound, *, config, transcript_segments=None, speaker_similarity_outcome=None,
    ):
        captured["sibilant_method"] = config.sibilant_method
        return _FakeAnalysisResult()

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, side_effect=fake_analyze_sound))
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        resp = client.post(
            f"/api/v1/sessions/{session_id}/jobs",
            data={"sibilant_method": "off"},
        )

    assert resp.status_code == 200
    assert captured["sibilant_method"] == "off"


def test_rerun_session_threads_alignment_settings_to_worker(client):
    _upload_with_analysis(client)

    sessions = _session_items(client)
    session_id = sessions[0]["id"]
    captured: dict[str, object] = {}

    def fake_run_analysis(
        job_id,
        audio_path,
        config,
        whisper_model,
        whisper_backend,
        alignment_backend,
        alignment_language,
        *, attempt, rerun_of, input_sha256, edited_transcript, edited_taken_at,
    ):
        captured["job_id"] = job_id
        captured["audio_path"] = audio_path
        captured["whisper_backend"] = whisper_backend
        captured["alignment_backend"] = alignment_backend
        captured["alignment_language"] = alignment_language

    with patch(f"{WEB_RUNTIME}._run_analysis", side_effect=fake_run_analysis):
        resp = client.post(
            f"/api/v1/sessions/{session_id}/jobs",
            data={
                "backend": "faster-whisper",
                "alignment_backend": "mfa",
                "alignment_language": "fr",
            },
        )

    assert resp.status_code == 200
    assert captured["whisper_backend"] == "faster-whisper"
    assert captured["alignment_backend"] == "mfa"
    assert captured["alignment_language"] == "fr"


def test_rerun_session_threads_speaker_similarity_to_analysis_config(client):
    """Re-run forwards --speaker-reference / method the same way upload does."""
    _upload_with_analysis(client)

    sessions = _session_items(client)
    session_id = sessions[0]["id"]

    captured: dict[str, object] = {}

    def fake_analyze_sound(
        sound, *, config, transcript_segments=None, speaker_similarity_outcome=None,
    ):
        captured["method"] = config.speaker_similarity_method
        captured["reference"] = config.speaker_reference_name
        return _FakeAnalysisResult()

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, side_effect=fake_analyze_sound))
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        resp = client.post(
            f"/api/v1/sessions/{session_id}/jobs",
            data={"speaker_reference": "my_target"},
        )

    assert resp.status_code == 200
    # speaker_reference alone must imply cosine on rerun, mirroring upload.
    assert captured["method"] == "cosine"
    assert captured["reference"] == "my_target"


def test_rerun_session_rejects_unknown_speaker_similarity_method(client):
    _upload_with_analysis(client)

    sessions = _session_items(client)
    session_id = sessions[0]["id"]

    resp = client.post(
        f"/api/v1/sessions/{session_id}/jobs",
        data={"speaker_similarity_method": "maybe"},
    )

    # The rerun endpoint surfaces ValueError from _build_analysis_config_from_form
    # as 422, where upload uses 400 — that's a pre-existing shape difference,
    # not one this PR introduces.
    assert resp.status_code == 422
    assert "speaker_similarity_method" in resp.json()["error"]


def test_rerun_session_word_gated_transcribes_before_analyze(client):
    """Rerun inherits the Phase A/B reorder.

    A regression that short-circuits transcription on the rerun path
    would silently downgrade word_gated to transcript_unavailable, and
    the existing rerun test only checks the config field — not that
    segments actually flow into analyze_sound.
    """
    _upload_with_analysis(client)
    sessions = _session_items(client)
    session_id = sessions[0]["id"]

    captured: dict[str, object] = {}

    def fake_analyze_sound(
        sound, *, config, transcript_segments=None, speaker_similarity_outcome=None,
    ):
        captured["sibilant_method"] = config.sibilant_method
        captured["segments_text"] = [seg.text for seg in (transcript_segments or [])]
        return _FakeAnalysisResult().with_word_gated_sibilants()

    stub_transcript = SimpleNamespace(
        full_text="sass",
        segments=[SimpleNamespace(text="sass", start=0.0, end=0.3)],
        model_name="base",
        vowel_formants=[],
        to_dict=lambda: {
            "full_text": "sass",
            "segments": [{"text": "sass", "start": 0.0, "end": 0.3}],
            "model_name": "base",
            "vowel_formants": [],
        },
    )

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, side_effect=fake_analyze_sound))
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                return_value=stub_transcript,
            )
        )
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        resp = client.post(
            f"/api/v1/sessions/{session_id}/jobs",
            data={"sibilant_method": "word_gated"},
        )

    assert resp.status_code == 200
    assert captured["sibilant_method"] == "word_gated"
    assert captured["segments_text"] == ["sass"]


def test_rerun_rejects_legacy_active_content(client):
    _seed_job("legacy-rerun", status="done", filename="x.html", result={})
    response = client.post("/api/v1/sessions/legacy-rerun/jobs")
    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"


def test_rerun_reserves_full_id_before_copying_audio(client, monkeypatch):
    _seed_job("rerun-source", status="done", result={})
    seen = []

    def inspect_copy(_source, destination):
        job_id = destination.parent.name
        assert len(job_id) == 32
        assert analysis_runtime._get_job_store().get(job_id) is not None
        assert not destination.exists()
        seen.append(job_id)
        raise OSError("disk full")

    monkeypatch.setattr(sessions_api.shutil, "copy2", inspect_copy)
    response = client.post("/api/v1/sessions/rerun-source/jobs")
    assert response.status_code == 500
    assert len(seen) == 1
    assert analysis_runtime._get_job_store().get(seen[0]) is None
    assert not (analysis_runtime._get_job_store().jobs_dir / seen[0]).exists()
