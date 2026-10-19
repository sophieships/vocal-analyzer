"""Tests for the FastAPI web API."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
import wave
from contextlib import ExitStack
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import parselmouth
import pytest
from fastapi.testclient import TestClient
from starlette.responses import Response

import vocal_analyzer.storage.enrollments as enrollments_module
from vocal_analyzer import pipeline
from vocal_analyzer.cli import enrollment_cmd
from vocal_analyzer.cli.config import UserConfig, load_config
from vocal_analyzer.engine.alignment import AlignmentBackendError
from vocal_analyzer.engine.audio import AudioLoadError
from vocal_analyzer.engine.neural.speaker_embedding import AudioTooShortError, InferenceFailedError
from vocal_analyzer.engine.transcription import WhisperNotAvailableError
from vocal_analyzer.models.profiles import PITCH_METRIC, RESONANCE_METRIC, get_profile
from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    F0TiltCoherence,
    FormantAggregate,
    FormantResult,
    HarmonicityResult,
    MetricEvidence,
    PerVowelFormantAnalysis,
    PitchResult,
    SibilantResult,
    VoiceQualityResult,
    VowelClassSummary,
    VowelSegment,
    WholeRecordingFormantAnalysis,
)
from vocal_analyzer.models.timeline import (
    AlignedVowelSegment,
    AlignmentData,
    PhoneSegment,
    SegmentLayerStatus,
    WordSegment,
)
from vocal_analyzer.storage.enrollments import Enrollment, save_enrollment
from vocal_analyzer.storage.jobs import Job, JobStore, _extract_headline_values, encode_cursor
from vocal_analyzer.storage.session_embeddings import (
    SessionEmbedding,
    load_session_embedding,
    save_session_embedding,
)
from vocal_analyzer.summaries import presentation
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.web import (
    analysis_runtime,
    api,
    references_api,
    results_view,
    sessions_api,
)
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.errors import RaisedApiError
from vocal_analyzer.web.preferences import (
    DisplayPrefs,
    Preferences,
    TargetOverride,
    load_preferences,
    save_preferences,
)
from vocal_analyzer.web.realtime_api import _config_from_start_message, _settings_from_start_message

WEB_RUNTIME = "vocal_analyzer.web.analysis_runtime"
PRESENTATION = "vocal_analyzer.summaries.presentation"

WEB_RUN_WORKSPACE_ANALYSIS = "vocal_analyzer.pipeline.analyze_workspace"
WEB_EXTRACT_TIMELINE = "vocal_analyzer.pipeline.extract_timeline_from_workspace"
_WESPEAKER_ARTIFACT_SHA256 = "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"
_WESPEAKER_PREPROCESSING_ID = "114537c08f23d34dbf0df7b208717449af19ed6b9690fc54ff1a998312dce3d5"


class _FakeAnalysisResult:
    def __init__(self) -> None:
        self._result = AnalysisResult(
            audio_info=AudioInfo(
                duration_seconds=1.5,
                sample_rate=44_100,
                num_channels=1,
                file_path="synthetic.wav",
            ),
            pitch=PitchResult(
                mean=205.0,
                median=205.0,
                min=180.0,
                max=230.0,
                std_dev=32.0,
                range=50.0,
                percentage_voiced=0.95,
                std_dev_semitones=2.1,
            ),
            formants=FormantResult(
                whole_recording=WholeRecordingFormantAnalysis(
                    f1_median=620.0,
                    f2_median=1820.0,
                    f3_median=3010.0,
                    num_voiced_frames=120,
                    f4_median=3900.0,
                    formant_ceiling_hz=5250.0,
                    formant_dispersion_hz=1125.0,
                    vtl_cm=15.56,
                ),
            ),
            harmonicity=HarmonicityResult(mean_hnr_db=27.0),
            spectral_tilt=4.8,
            metric_evidence={
                "pitch": MetricEvidence(confidence="high"),
                "resonance": MetricEvidence(
                    confidence="low",
                    reasons=["high_f0_burg_instability"],
                ),
                "voice_quality": MetricEvidence(confidence="high"),
            },
        )
        self._result.voiced_times = np.array([0.1, 0.2, 0.3])

    def __getattr__(self, name: str):
        # Delegate any unknown attribute (audio_info, harmonicity,
        # measurement_warnings, voice_quality, ...) to the underlying real
        # AnalysisResult so build_metric_displays can read everything it
        # needs without us re-listing every field here.
        return getattr(self._result, name)

    def with_voice_quality_and_ltas(self) -> _FakeAnalysisResult:
        """Return self after attaching a VoiceQualityResult with LTAS fields."""

        self._result.voice_quality = VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
            cpps_db=15.2,
            alpha_ratio_db=-12.4,
            hammarberg_index_db=18.7,
            spectral_slope_db_per_oct=-7.3,
        )
        return self

    def with_voice_quality_and_perturbation(self) -> _FakeAnalysisResult:
        """Return self after attaching VoiceQualityResult perturbation fields."""

        self._result.voice_quality = VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
            jitter_local_percent=0.42,
            shimmer_local_percent=3.25,
        )
        return self

    def with_voice_quality_no_ltas(self) -> _FakeAnalysisResult:
        """Return self with voice_quality populated but LTAS fields all None.

        Mirrors the analyzer's wiring: voice_quality evidence carries the
        ``ltas_unavailable`` reason and f0_tilt_coherence evidence
        inherits it through the same union path
        ``_build_metric_evidence`` uses in production.
        """

        self._result.voice_quality = VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
            cpps_db=15.2,
        )
        self._result.metric_evidence["voice_quality"] = MetricEvidence(
            confidence="high", reasons=["ltas_unavailable"]
        )
        self._result.metric_evidence["f0_tilt_coherence"] = MetricEvidence(
            confidence="high", reasons=["ltas_unavailable"]
        )
        return self

    def with_sibilants(self) -> _FakeAnalysisResult:
        self._result.sibilants = SibilantResult(
            center_of_gravity_hz=7234.5,
            spread_hz=918.2,
            skewness=0.31,
            kurtosis=2.84,
            segment_count=4,
            total_duration_s=0.32,
        )
        self._result.metric_evidence["sibilants"] = MetricEvidence(
            confidence="moderate", reasons=["heuristic_detector"]
        )
        return self

    def with_word_gated_sibilants(self) -> _FakeAnalysisResult:
        """Attach a word_gated SibilantResult + high-confidence evidence."""
        self._result.sibilants = SibilantResult(
            center_of_gravity_hz=7234.5,
            spread_hz=918.2,
            skewness=0.31,
            kurtosis=2.84,
            segment_count=4,
            total_duration_s=0.32,
            method="word_gated",
        )
        self._result.metric_evidence["sibilants"] = MetricEvidence(
            confidence="high", reasons=["word_gated"]
        )
        return self

    def with_per_vowel_data(self) -> _FakeAnalysisResult:
        """Return self after attaching synthetic per-vowel segments + summaries."""
        self._result.formants.per_vowel = PerVowelFormantAnalysis(
            aggregate=FormantAggregate(
                f1_median=515.0,
                f2_median=1675.0,
                f3_median=2825.0,
            ),
            vowel_segments=[
                VowelSegment(
                    start_time=0.1,
                    end_time=0.2,
                    duration=0.1,
                    f1=515.0,
                    f2=1675.0,
                    f3=2825.0,
                    stability_score=0.9,
                    vowel_class="open",
                ),
                VowelSegment(
                    start_time=0.3,
                    end_time=0.4,
                    duration=0.1,
                    f1=330.0,
                    f2=2100.0,
                    f3=2800.0,
                    stability_score=0.8,
                    vowel_class="close-front",
                ),
            ],
            vowel_summaries=[
                VowelClassSummary(
                    vowel_class="open",
                    count=1,
                    f1_median=515.0,
                    f2_median=1675.0,
                    f3_median=2825.0,
                    f1_std=0.0,
                    f2_std=0.0,
                ),
                VowelClassSummary(
                    vowel_class="close-front",
                    count=1,
                    f1_median=330.0,
                    f2_median=2100.0,
                    f3_median=2800.0,
                    f1_std=0.0,
                    f2_std=0.0,
                ),
            ],
        )
        return self

    @property
    def pitch(self) -> PitchResult:
        return self._result.pitch

    @property
    def formants(self) -> FormantResult:
        return self._result.formants

    def to_dict(self) -> dict:
        return self._result.to_dict()


class _FakeTimeline:
    def __init__(
        self,
        duration: float = 1.5,
        formant_tracks: list[list[float | None]] | None = None,
    ) -> None:
        self.duration = duration
        self.word_segments = []
        self.phone_segments = []
        self.vowel_segments = []
        self.formant_tracks = formant_tracks or [[0.1, 620.0, 1820.0, 3010.0]]

    def to_dict(self) -> dict:
        return {
            "duration": self.duration,
            "pitch_contour": [[0.1, 205.0]],
            "formant_tracks": self.formant_tracks,
            "intensity_contour": [[0.1, 70.0]],
            "waveform_samples": [0.1, 0.3, 0.2],
            "waveform_sample_rate": 100.0,
            "word_segments": [segment.to_dict() for segment in self.word_segments],
            "phone_segments": [segment.to_dict() for segment in self.phone_segments],
            "vowel_segments": [segment.to_dict() for segment in self.vowel_segments],
        }


def _run_inline_allow_error(fn, *args, **kwargs):
    """Execute a submitted job inline without post-run assertions."""
    fn(*args, **kwargs)
    return SimpleNamespace(result=lambda: None)


@pytest.fixture
def client(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    store = JobStore(tmp_path / "jobstore")

    monkeypatch.setattr(analysis_runtime, "_upload_dir", upload_dir)
    monkeypatch.setattr(analysis_runtime, "_job_store", store)
    # Disable the request-triggered sweep throttle so every route call runs the
    # watchdog deterministically (production floors it at 30s; tests that seed a
    # stale job and hit a route rely on the sweep firing immediately).
    monkeypatch.setattr(analysis_runtime, "WATCHDOG_MIN_SWEEP_INTERVAL_SECONDS", 0.0)
    monkeypatch.setattr(analysis_runtime, "_last_watchdog_sweep_monotonic", None)
    # Hermetic config + prefs: the analysis/read paths resolve the effective
    # profile via load_config()/load_preferences(), so without these the suite
    # reads the developer's real files — toggling gender coding in the app
    # broke three upload tests. Tests that need their own path re-monkeypatch.
    monkeypatch.setattr(
        "vocal_analyzer.cli.config.get_config_path",
        lambda: tmp_path / "config.toml",
    )
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path",
        lambda: tmp_path / "preferences.json",
    )
    workspace = SimpleNamespace(
        sound=object(),
        audio_info=SimpleNamespace(sample_rate=44_100),
        selected_formant_ceiling_hz=5250.0,
        formant_analysis=SimpleNamespace(formant=object()),
    )
    monkeypatch.setattr(
        pipeline,
        "prepare_analysis_workspace",
        lambda *_args, **_kwargs: workspace,
    )
    monkeypatch.setattr(
        analysis_runtime,
        "try_compute_speaker_embedding",
        lambda *_args, **_kwargs: (None, "model_not_downloaded"),
    )

    def _run_inline_strict(fn, *args, **kwargs):
        fn(*args, **kwargs)
        job_id = args[0] if args else None
        if job_id is not None:
            job = analysis_runtime._get_job_store().get(job_id)
            if job and job.status == "error":
                message = (job.error or {}).get("message")
                raise AssertionError(f"Inline analysis failed during test: {message}")
        return SimpleNamespace(result=lambda: None)

    monkeypatch.setattr(analysis_runtime._executor, "submit", _run_inline_strict)

    with TestClient(create_app()) as test_client:
        yield test_client


def _upload(
    client: TestClient,
    *,
    filename: str = "voice.wav",
    content: bytes = b"RIFF....WAVE",
    content_type: str = "audio/wav",
    sibilant_method: str | None = None,
    alignment_backend: str | None = None,
    alignment_language: str | None = None,
    backend: str | None = None,
    goal_profile: str | None = None,
):
    data: dict[str, str] = {}
    if sibilant_method is not None:
        data["sibilant_method"] = sibilant_method
    if alignment_backend is not None:
        data["alignment_backend"] = alignment_backend
    if alignment_language is not None:
        data["alignment_language"] = alignment_language
    if backend is not None:
        data["backend"] = backend
    if goal_profile is not None:
        data["goal_profile"] = goal_profile
    return client.post(
        "/api/v1/jobs",
        files={"file": (filename, BytesIO(content), content_type)},
        data=data or None,
    )


def _analysis_patches(
    *,
    include_transcript: bool = True,
    load_audio_side_effect: Exception | None = None,
):
    transcript = SimpleNamespace(
        full_text="hello world",
        segments=[
            SimpleNamespace(text="hello", start=0.0, end=0.5),
            SimpleNamespace(text="world", start=0.6, end=1.0),
        ],
        model_name="base",
        backend_name="faster-whisper",
        vowel_formants=[],
        to_dict=lambda: {
            "full_text": "hello world",
            "segments": [
                {"text": "hello", "start": 0.0, "end": 0.5},
                {"text": "world", "start": 0.6, "end": 1.0},
            ],
            "model_name": "base",
            "backend_name": "faster-whisper",
            "vowel_formants": [],
        },
    )

    load_audio_patch = patch(
        f"{WEB_RUNTIME}.load_audio",
        side_effect=load_audio_side_effect,
    )
    if load_audio_side_effect is None:
        load_audio_patch = patch(f"{WEB_RUNTIME}.load_audio", return_value=object())

    timeline = _FakeTimeline()
    workspace = SimpleNamespace(
        sound=object(),
        audio_info=SimpleNamespace(sample_rate=44_100),
        selected_formant_ceiling_hz=5250.0,
        formant_analysis=SimpleNamespace(formant=object()),
    )
    patches = [
        load_audio_patch,
        patch(
            "vocal_analyzer.pipeline.prepare_analysis_workspace",
            return_value=workspace,
        ),
        patch(WEB_RUN_WORKSPACE_ANALYSIS, return_value=_FakeAnalysisResult()),
        patch(WEB_EXTRACT_TIMELINE, return_value=timeline),
        patch(
            f"{WEB_RUNTIME}.try_compute_speaker_embedding",
            return_value=(None, "model_not_downloaded"),
        ),
        patch(f"{PRESENTATION}.generate_summary", return_value="Looks good."),
    ]
    if include_transcript:
        patches.extend(
            [
                patch(
                    "vocal_analyzer.engine.transcription.transcribe_audio",
                    return_value=transcript,
                ),
                patch(
                    "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                    return_value=[],
                ),
            ]
        )
    return patches


def _enter_analysis_patches(
    stack: ExitStack,
    *,
    include_transcript: bool = True,
    load_audio_side_effect: Exception | None = None,
) -> None:
    for patcher in _analysis_patches(
        include_transcript=include_transcript,
        load_audio_side_effect=load_audio_side_effect,
    ):
        stack.enter_context(patcher)


def _seed_job(
    job_id: str,
    *,
    status: str = "queued",
    filename: str = "voice.wav",
    audio_path: Path | None = None,
    result: dict | None = None,
    error: str | None = None,
    completed_at: float | None = None,
    last_heartbeat: float | None = None,
) -> None:
    path = audio_path or analysis_runtime._get_job_store().artifact_path(job_id, filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(b"RIFF")
    created_at = datetime.fromtimestamp(
        last_heartbeat if last_heartbeat is not None else time.time(),
        tz=UTC,
    ).isoformat()
    job = Job.new(id=job_id, input={}, audio_path=str(path), filename=filename)
    job = job.with_updates(
        status=status,
        phase=status,
        message=status.capitalize(),
        result=result,
        error=({"code": "job_not_complete", "message": error} if error is not None else None),
        label=filename if status == "done" else None,
        created_at=created_at,
        updated_at=created_at,
    )
    analysis_runtime._get_job_store().create(job)


def _corrupt_job_result(job_id: str) -> None:
    result_path = analysis_runtime._get_job_store().jobs_dir / job_id / "result.json"
    result_path.write_text("{not-json}\n")


def _session_items(client: TestClient) -> list[dict]:
    payload = client.get("/api/v1/sessions").json()
    return payload["items"]


def test_upload_accepts_settings_form_fields_and_threads_them_to_analysis(client):
    """Settings overrides reach AnalysisConfig via the upload route."""
    captured: dict[str, object] = {}

    def fake_analyze_sound(
        sound, *, config, transcript_segments=None, speaker_similarity_outcome=None,
    ):
        captured["pitch_floor"] = config.pitch_floor
        captured["pitch_ceiling"] = config.pitch_ceiling
        captured["formant_mode"] = config.formant_mode
        captured["adaptive_pitch"] = config.adaptive_pitch
        captured["optimize_formant_ceiling"] = config.optimize_formant_ceiling
        captured["sibilant_method"] = config.sibilant_method
        return _FakeAnalysisResult()

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, side_effect=fake_analyze_sound))
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(
            patch(
                f"{WEB_RUNTIME}.try_compute_speaker_embedding",
                return_value=(None, "model_not_downloaded"),
            )
        )
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=WhisperNotAvailableError("not installed"),
            )
        )
        resp = client.post(
            "/api/v1/jobs",
            files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
            data={
                "pitch_floor": "60",
                "pitch_ceiling": "550",
                "formant_mode": "per_vowel",
                "adaptive_pitch": "0",
                "optimize_formant_ceiling": "1",
                "sibilant_method": "off",
                "model": "medium",
                "backend": "faster-whisper",
            },
        )

    assert resp.status_code == 200
    assert captured["pitch_floor"] == 60.0
    assert captured["pitch_ceiling"] == 550.0
    assert captured["formant_mode"] == "per_vowel"
    assert captured["adaptive_pitch"] is False
    assert captured["optimize_formant_ceiling"] is True
    assert captured["sibilant_method"] == "off"
    stored = analysis_runtime._get_job_store().get(resp.json()["job_id"])
    assert stored is not None and stored.result is not None
    settings = stored.result["analysis_settings"]
    for key, value in captured.items():
        assert settings[key] == value
    assert settings["alignment_backend"] == "transcript"
    assert settings["model"] == "medium"
    assert settings["backend"] == "faster-whisper"


def test_upload_persists_private_session_embedding(client):
    vector = np.array([0.6, 0.8], dtype=np.float32)
    captured: dict[str, object] = {}

    def fake_analysis(workspace, *, config, transcript_segments=None, speaker_embedding=None,
                      speaker_similarity_outcome=None):
        captured["speaker_embedding"] = speaker_embedding
        return _FakeAnalysisResult()

    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, side_effect=fake_analysis))
        stack.enter_context(
            patch(
                f"{WEB_RUNTIME}.try_compute_speaker_embedding",
                return_value=((vector, "wespeaker_voxceleb_resnet34", "LM"), None),
            )
        )
        resp = _upload(client)

    job_id = resp.json()["job_id"]
    sidecar = analysis_runtime._get_job_store().session_embedding_path(job_id)
    stored = load_session_embedding(sidecar)

    assert resp.status_code == 200
    assert stored.embedding == pytest.approx((0.6, 0.8))
    assert stored.model_name == "wespeaker_voxceleb_resnet34"
    assert stored.artifact_sha256 == _WESPEAKER_ARTIFACT_SHA256
    assert stored.preprocessing_id == _WESPEAKER_PREPROCESSING_ID
    assert captured["speaker_embedding"] is not None
    # Sensitive vectors stay out of both public payloads.
    assert "speaker_embedding" not in client.get(f"/api/v1/jobs/{job_id}").text
    assert "speaker_embedding" not in client.get(f"/api/v1/sessions/{job_id}").text


def test_session_embedding_write_failure_does_not_fail_analysis(client):
    vector = np.array([0.6, 0.8], dtype=np.float32)
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                f"{WEB_RUNTIME}.try_compute_speaker_embedding",
                return_value=((vector, "wespeaker_voxceleb_resnet34", "LM"), None),
            )
        )
        stack.enter_context(
            patch(f"{WEB_RUNTIME}.save_session_embedding", side_effect=OSError("disk full"))
        )
        resp = _upload(client)

    job = analysis_runtime._get_job_store().get(resp.json()["job_id"])
    assert resp.status_code == 200
    assert job is not None
    assert job.status == "done"


def test_session_embedding_attempt_check_failure_does_not_fail_analysis(client):
    vector = np.array([0.6, 0.8], dtype=np.float32)
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                f"{WEB_RUNTIME}.try_compute_speaker_embedding",
                return_value=((vector, "wespeaker_voxceleb_resnet34", "LM"), None),
            )
        )
        stack.enter_context(
            patch.object(
                JobStore,
                "attempt_is_current",
                side_effect=sqlite3.OperationalError("database is locked"),
            )
        )
        resp = _upload(client)

    job = analysis_runtime._get_job_store().get(resp.json()["job_id"])
    assert resp.status_code == 200
    assert job is not None
    assert job.status == "done"


def test_upload_forwards_explicit_model_to_transcription(client):
    """A `model` form field should reach `transcribe_audio` as `model_name`."""
    captured: dict[str, object] = {}

    transcript = SimpleNamespace(
        full_text="hello",
        segments=[SimpleNamespace(text="hello", start=0.0, end=0.5)],
        model_name="tiny",
        backend_name="faster-whisper",
        vowel_formants=[],
        to_dict=lambda: {
            "full_text": "hello",
            "segments": [{"text": "hello", "start": 0.0, "end": 0.5}],
            "model_name": "tiny",
            "backend_name": "faster-whisper",
            "vowel_formants": [],
        },
    )

    def fake_transcribe_audio(path, model_name="base", backend="auto"):
        captured["model_name"] = model_name
        captured["backend"] = backend
        return transcript

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(
            patch(
                WEB_RUN_WORKSPACE_ANALYSIS,
                return_value=_FakeAnalysisResult(),
            )
        )
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=fake_transcribe_audio,
            )
        )
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        resp = client.post(
            "/api/v1/jobs",
            files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
            data={"model": "tiny"},
        )

    assert resp.status_code == 200
    assert captured["model_name"] == "tiny"
    assert captured["backend"] == "auto"


def test_upload_uses_configured_default_when_model_omitted(client):
    """Without a model field, the upload route should fall back to user config."""
    captured: dict[str, object] = {}

    transcript = SimpleNamespace(
        full_text="hi",
        segments=[SimpleNamespace(text="hi", start=0.0, end=0.2)],
        model_name="small",
        backend_name="mlx",
        vowel_formants=[],
        to_dict=lambda: {
            "full_text": "hi",
            "segments": [{"text": "hi", "start": 0.0, "end": 0.2}],
            "model_name": "small",
            "backend_name": "mlx",
            "vowel_formants": [],
        },
    )

    def fake_transcribe_audio(path, model_name="base", backend="auto"):
        captured["model_name"] = model_name
        captured["backend"] = backend
        return transcript


    with ExitStack() as stack:
        stack.enter_context(
            patch(
                f"{WEB_RUNTIME}.load_config",
                return_value=UserConfig(whisper_model="small", whisper_backend="mlx"),
            )
        )
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(
            patch(
                WEB_RUN_WORKSPACE_ANALYSIS,
                return_value=_FakeAnalysisResult(),
            )
        )
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=fake_transcribe_audio,
            )
        )
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        resp = client.post(
            "/api/v1/jobs",
            files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        )

    assert resp.status_code == 200
    assert captured["model_name"] == "small"
    assert captured["backend"] == "mlx"


def test_upload_rejects_unsupported_backend(client):
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"backend": "banana"},
    )
    assert resp.status_code == 422
    assert "banana" in resp.json()["error"] or "Unsupported" in resp.json()["error"]


def test_upload_refuses_m4a_naming_ffmpeg_when_it_is_missing(client, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _name: None)

    resp = _upload(client, filename="memo.m4a", content=b"audio", content_type="audio/mp4")

    assert resp.status_code == 422
    assert "needs ffmpeg" in resp.json()["error"]
    assert client.get("/api/v1/sessions").json()["errored"] == []


@pytest.mark.parametrize("filename", ["memo.m4a", "take.flac"])
def test_upload_accepts_m4a_and_flac(client, monkeypatch, filename):
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        resp = _upload(client, filename=filename, content=b"audio", content_type="audio/mp4")

    assert resp.status_code == 200
    assert [item["filename"] for item in _session_items(client)] == [filename]


def test_evidence_status_endpoint_returns_catalog(client):
    resp = client.get("/api/v1/evidence-status")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["schema_version"] == "metric-evidence-status-v1"
    assert "do not claim perceived gender" in payload["validation_boundary"]
    assert set(payload["tiers"]) == {
        "externally anchored",
        "externally validated perception",
        "continuity-tested",
        "descriptive only",
        "experimental",
    }
    by_key = {row["key"]: row for row in payload["metrics"]}
    assert by_key["f0"]["tier"] == "externally anchored"
    assert by_key["voice_quality_perception"]["tier"] == ("externally validated perception")
    assert by_key["speaker_similarity"]["tier"] == "experimental"


def test_exercises_endpoint_returns_default_adaptive_library(client):
    resp = client.get("/api/v1/exercises")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["schema_version"] == "exercise-library-v1"
    assert payload["profile"]["history_count"] == 0
    assert payload["profile"]["pitch_anchor_hz"] == 180.0
    assert [item["id"] for item in payload["items"]] == [
        "sovte-warmup",
        "constant-pitch",
        "pitch-glide",
        "pitch-stair",
        "chant",
        "intonation-arc",
        "resonance-target",
        "phrase-read",
        "carryover-prompt",
    ]
    # Every item now carries an external-focus cue and a ladder stage_kind.
    assert all(item["cue"] for item in payload["items"])
    assert {item["stage_kind"] for item in payload["items"]} >= {
        "warmup",
        "drill",
        "phrase",
        "carryover",
    }
    # A deterministic guided session plan (warmup → drill → phrase → carryover).
    plan = payload["session_plan"]
    assert plan["schema_version"] == "session-plan-v1"
    assert plan["plan_id"]
    assert [stage["stage_kind"] for stage in plan["stages"]] == [
        "warmup",
        "drill",
        "phrase",
        "carryover",
    ]
    item_ids = {item["id"] for item in payload["items"]}
    assert all(stage["exercise_id"] in item_ids for stage in plan["stages"])


def test_exercises_endpoint_follows_the_saved_goal_profile(client):
    feminine = client.get("/api/v1/exercises").json()
    saved = client.put("/api/v1/config", json={"goal_profile": "masculine_reference"})
    assert saved.status_code == 200
    masculine = client.get("/api/v1/exercises").json()

    def glide(payload):
        return next(item for item in payload["items"] if item["id"] == "pitch-glide")

    assert masculine["session_plan"]["rationale"] != feminine["session_plan"]["rationale"]
    assert "masculine" in masculine["session_plan"]["rationale"]
    assert glide(masculine)["cue"] != glide(feminine)["cue"]
    assert glide(masculine)["targets"][0]["value"] > glide(masculine)["targets"][-1]["value"]


def test_exercises_endpoint_derives_targets_from_completed_analysis_history(client, caplog):
    _seed_job(
        "done-analysis",
        status="done",
        result={"analysis": _FakeAnalysisResult().to_dict()},
    )
    _seed_job(
        "broken-analysis",
        status="done",
        result={"analysis": {"not": "a valid result"}},
    )
    _seed_job(
        "queued-analysis",
        status="queued",
        result={"analysis": _FakeAnalysisResult().to_dict()},
    )

    resp = client.get("/api/v1/exercises")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["profile"]["history_count"] == 1
    assert payload["profile"]["pitch_anchor_hz"] == 205.0
    assert payload["profile"]["pitch_low_hz"] == 180.0
    assert payload["profile"]["pitch_high_hz"] == 230.0
    assert payload["profile"]["resonance_anchor_hz"] == 1125.0
    assert "Skipping malformed analysis broken-analysis" in caplog.text
    by_id = {item["id"]: item for item in payload["items"]}
    assert by_id["constant-pitch"]["targets"][0]["value"] == 205.0
    assert by_id["resonance-target"]["targets"][0]["value"] == 1125.0


def test_config_endpoint_returns_user_preferences(client):
    """`GET /api/v1/config` should expose the persisted whisper model and full list."""

    with patch(
        "vocal_analyzer.web.api.load_config",
        return_value=UserConfig(whisper_model="small", whisper_backend="mlx"),
    ):
        resp = client.get("/api/v1/config")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["whisper_model"] == "small"
    assert payload["whisper_backend"] == "mlx"
    assert "supported_models" in payload
    assert "small" in payload["supported_models"]
    assert "supported_backends" in payload
    assert "auto" in payload["supported_backends"]


def test_config_endpoint_reports_capabilities(client):
    """`GET /api/v1/config` includes a per-capability availability report."""
    resp = client.get("/api/v1/config")

    assert resp.status_code == 200
    caps = resp.json()["capabilities"]
    assert set(caps["transcription"]) == {"faster_whisper", "mlx"}
    assert set(caps["speaker_similarity"]) == {"onnxruntime", "model_present"}
    assert set(caps["synthesis"]) == {"klattwerk"}
    # Every capability value is a plain boolean (find_spec-derived).
    for group in caps.values():
        assert all(isinstance(v, bool) for v in group.values())


def test_update_config_persists_partial_update(client, tmp_path, monkeypatch):
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.cli.config.get_config_path",
        lambda: config_path,
    )

    resp = client.put("/api/v1/config", json={"goal_profile": "masculine_reference"})

    assert resp.status_code == 200
    assert resp.json()["goal_profile"] == "masculine_reference"
    assert load_config(config_path).goal_profile == "masculine_reference"


def test_goal_profile_stays_unchosen_until_a_save_names_one(client, tmp_path, monkeypatch):
    """Saving other settings must not record the default profile as the
    user's choice; only a save that names a profile does."""
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.cli.config.get_config_path",
        lambda: config_path,
    )

    assert client.get("/api/v1/config").json()["goal_profile_chosen"] is False
    client.put("/api/v1/config", json={"show_classification": False})
    assert client.get("/api/v1/config").json()["goal_profile_chosen"] is False

    resp = client.put("/api/v1/config", json={"goal_profile": "feminine_reference"})

    assert resp.json()["goal_profile_chosen"] is True
    assert client.get("/api/v1/config").json()["goal_profile_chosen"] is True


def test_update_config_toggles_show_classification(client, tmp_path, monkeypatch):
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.cli.config.get_config_path",
        lambda: config_path,
    )

    resp = client.put("/api/v1/config", json={"show_classification": False})

    assert resp.status_code == 200
    assert resp.json()["show_classification"] is False
    assert load_config(config_path).show_classification is False


def test_saved_analysis_defaults_reach_the_config_analysis_settings(
    client, tmp_path, monkeypatch
):
    """Analysis defaults saved through PUT /config are what uploads submit."""
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.cli.config.get_config_path",
        lambda: config_path,
    )

    resp = client.put(
        "/api/v1/config",
        json={
            "pitch_floor": 90,
            "pitch_ceiling": 450,
            "formant_mode": "whole",
            "sibilant_method": "off",
        },
    )

    assert resp.status_code == 200
    settings = client.get("/api/v1/config").json()["analysis_settings"]
    assert settings["pitch_floor"] == 90
    assert settings["pitch_ceiling"] == 450
    assert settings["formant_mode"] == "whole"
    assert settings["sibilant_method"] == "off"


def test_update_config_rejects_a_pitch_floor_above_the_saved_ceiling(
    client, tmp_path, monkeypatch
):
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.cli.config.get_config_path",
        lambda: config_path,
    )

    resp = client.put("/api/v1/config", json={"pitch_floor": 590, "pitch_ceiling": 500})

    assert resp.status_code == 422
    assert resp.json()["code"] == "config_validation"
    assert "pitch_ceiling" in resp.json()["message"]


def test_update_config_rejects_invalid_model(client, tmp_path, monkeypatch):
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.cli.config.get_config_path",
        lambda: config_path,
    )

    resp = client.put("/api/v1/config", json={"whisper_model": "huge"})

    assert resp.status_code == 422
    assert resp.json()["code"] == "config_validation"


def test_update_config_rejects_invalid_backend(client, tmp_path, monkeypatch):
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.cli.config.get_config_path",
        lambda: config_path,
    )

    resp = client.put("/api/v1/config", json={"whisper_backend": "banana"})

    assert resp.status_code == 422
    assert resp.json()["code"] == "config_validation"


def test_upload_rejects_pitch_ceiling_below_floor(client):
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"pitch_floor": "200", "pitch_ceiling": "150"},
    )
    assert resp.status_code == 422
    assert "greater than" in resp.json()["error"]


def test_upload_rejects_unknown_sibilant_method(client):
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"sibilant_method": "allosaurus"},
    )
    assert resp.status_code == 422
    assert "sibilant_method" in resp.json()["error"]


def test_upload_rejects_unparseable_boolean_setting(client):
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"adaptive_pitch": "maybe"},
    )
    assert resp.status_code == 422
    assert "boolean" in resp.json()["error"].lower()


def test_upload_accepts_speaker_similarity_fields(client):
    captured: dict[str, object] = {}

    def fake_analyze_sound(
        sound, *, config, transcript_segments=None, speaker_similarity_outcome=None,
    ):
        captured["method"] = config.speaker_similarity_method
        captured["reference"] = config.speaker_reference_name
        return _FakeAnalysisResult()

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(
            patch(
                WEB_RUN_WORKSPACE_ANALYSIS,
                side_effect=fake_analyze_sound,
            )
        )
        stack.enter_context(
            patch(
                WEB_EXTRACT_TIMELINE,
                return_value=_FakeTimeline(),
            )
        )
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=WhisperNotAvailableError("not installed"),
            )
        )
        resp = client.post(
            "/api/v1/jobs",
            files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
            data={"speaker_reference": "my_target"},
        )

    assert resp.status_code == 200
    # Reference alone implies cosine, matching the CLI default.
    assert captured["method"] == "cosine"
    assert captured["reference"] == "my_target"


def test_upload_speaker_reference_alone_implies_cosine(client):
    captured: dict[str, object] = {}

    def fake_analyze_sound(
        sound, *, config, transcript_segments=None, speaker_similarity_outcome=None,
    ):
        captured["method"] = config.speaker_similarity_method
        return _FakeAnalysisResult()

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(
            patch(
                WEB_RUN_WORKSPACE_ANALYSIS,
                side_effect=fake_analyze_sound,
            )
        )
        stack.enter_context(
            patch(
                WEB_EXTRACT_TIMELINE,
                return_value=_FakeTimeline(),
            )
        )
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=WhisperNotAvailableError("not installed"),
            )
        )
        resp = client.post(
            "/api/v1/jobs",
            files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
            data={
                "speaker_reference": "my_target",
                "speaker_similarity_method": "off",
            },
        )

    assert resp.status_code == 200
    # Explicit "off" overrides the reference-implied default.
    assert captured["method"] == "off"


def test_upload_rejects_unknown_speaker_similarity_method(client):
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"speaker_similarity_method": "maybe"},
    )
    assert resp.status_code == 422
    assert "speaker_similarity_method" in resp.json()["error"]


def test_upload_rejects_unsanitisable_speaker_reference(client):
    # Mirrors the CLI guard: a name that fails sanitize_name must be
    # rejected at form-parse time, not silently bypassed to show up
    # later as enrollment_malformed (a misleading reason for a typo).
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"speaker_reference": "Bad Name!"},
    )
    assert resp.status_code == 422
    assert "speaker_reference" in resp.json()["error"]


def test_upload_empty_speaker_reference_is_treated_as_absent(client):
    # A blank submission from the HTML form (empty <select> value)
    # must behave identically to not sending the field at all: method
    # stays off and reference stays None.
    captured: dict[str, object] = {}

    def fake_analyze_sound(
        sound, *, config, transcript_segments=None, speaker_similarity_outcome=None,
    ):
        captured["method"] = config.speaker_similarity_method
        captured["reference"] = config.speaker_reference_name
        return _FakeAnalysisResult()

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(
            patch(
                WEB_RUN_WORKSPACE_ANALYSIS,
                side_effect=fake_analyze_sound,
            )
        )
        stack.enter_context(
            patch(
                WEB_EXTRACT_TIMELINE,
                return_value=_FakeTimeline(),
            )
        )
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )

        resp = client.post(
            "/api/v1/jobs",
            files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
            data={"speaker_reference": "   "},
        )

    assert resp.status_code == 200, resp.text
    assert captured["method"] == "off"
    assert captured["reference"] is None


def test_speaker_references_endpoint_returns_metadata(client, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.references_api.list_enrollments",
        lambda: [
            Enrollment(
                name="my_target",
                embedding=(0.1, 0.2),
                embedding_model_name="wespeaker_voxceleb_resnet34",
                embedding_model_version="LM",
                source_path="/a.wav",
                source_sha256="sha",
                created_at="2026-04-18T00:00:00+00:00",
            ),
        ],
    )

    resp = client.get("/api/v1/speaker-references")

    assert resp.status_code == 200
    payload = resp.json()
    assert len(payload["references"]) == 1
    ref = payload["references"][0]
    assert ref["name"] == "my_target"
    assert ref["embedding_model_name"] == "wespeaker_voxceleb_resnet34"
    assert ref["embedding_model_version"] == "LM"
    assert "created_at" in ref
    # Embedding data must not leak out of the API; only metadata is exposed.
    assert "embedding" not in ref


def test_references_endpoint_returns_metadata(client, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.references_api.list_enrollments",
        lambda: [
            Enrollment(
                name="my_target",
                embedding=(0.1, 0.2),
                embedding_model_name="wespeaker_voxceleb_resnet34",
                embedding_model_version="LM",
                source_path="/a.wav",
                source_sha256="sha",
                created_at="2026-04-18T00:00:00+00:00",
            ),
        ],
    )

    resp = client.get("/api/v1/references")

    assert resp.status_code == 200
    assert resp.json()["references"][0]["name"] == "my_target"


def test_create_reference_uses_shared_enrollment_helper(client, monkeypatch):
    captured: dict[str, object] = {}

    def fake_enroll(path, *, name, model_path=None):
        captured["path_exists"] = path.exists()
        captured["name"] = name
        captured["model_path"] = model_path
        return Enrollment(
            name=name,
            embedding=(0.1, 0.2),
            embedding_model_name="wespeaker",
            embedding_model_version="v1",
            source_path=str(path),
            source_sha256="abc",
            created_at="2026-01-01T00:00:00+00:00",
        )

    monkeypatch.setattr(references_api, "enroll_from_audio", fake_enroll)
    monkeypatch.setattr(references_api, "list_enrollments", lambda: [])

    resp = client.post(
        "/api/v1/references",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"name": "baseline"},
    )

    assert resp.status_code == 201
    assert resp.json()["name"] == "baseline"
    assert captured == {"path_exists": True, "name": "baseline", "model_path": None}


def test_create_reference_rejects_oversized_files(client, monkeypatch):
    """Reference uploads should share the job upload limit and 413 shape."""
    monkeypatch.setattr(analysis_runtime, "UPLOAD_SIZE_LIMIT_BYTES", 4)
    monkeypatch.setattr(references_api, "list_enrollments", lambda: [])

    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("oversized reference must not reach enrollment")

    monkeypatch.setattr(references_api, "enroll_from_audio", fail_if_called)

    resp = client.post(
        "/api/v1/references",
        files={"file": ("voice.wav", BytesIO(b"12345"), "audio/wav")},
        data={"name": "baseline"},
    )

    assert resp.status_code == 413
    assert resp.json() == {
        "code": "upload_too_large",
        "message": "Upload exceeds 500 MB limit",
        "error": "Upload exceeds 500 MB limit",
    }
    assert not any(analysis_runtime._upload_dir.iterdir())


def test_create_reference_rejects_duplicate(client, monkeypatch):
    monkeypatch.setattr(
        references_api,
        "list_enrollments",
        lambda: [
            Enrollment(
                name="baseline",
                embedding=(0.1, 0.2),
                embedding_model_name="wespeaker",
                embedding_model_version="v1",
                source_path="/tmp/a.wav",
                source_sha256="abc",
                created_at="2026-01-01T00:00:00+00:00",
            )
        ],
    )

    resp = client.post(
        "/api/v1/references",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"name": "baseline"},
    )

    assert resp.status_code == 409
    assert resp.json()["code"] == "reference_exists"


def test_create_reference_maps_missing_neural_extra(client, monkeypatch):
    monkeypatch.setattr(references_api, "list_enrollments", lambda: [])

    def fake_enroll(*_args, **_kwargs):
        raise references_api.NeuralUnavailableError("onnxruntime is not installed")

    monkeypatch.setattr(references_api, "enroll_from_audio", fake_enroll)

    resp = client.post(
        "/api/v1/references",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"name": "baseline"},
    )

    assert resp.status_code == 503
    body = resp.json()
    assert body["code"] == "neural_unavailable"
    assert "make sync" in body["details"]["install_hint"]


@pytest.fixture
def neural_tier_installed(tmp_path, monkeypatch):
    """Let enroll_from_audio reach the audio loader without onnxruntime or the model."""

    model_path = tmp_path / "wespeaker.onnx"
    model_path.write_bytes(b"model")
    monkeypatch.setattr(enrollment_cmd.neural, "is_available", lambda: True)
    monkeypatch.setattr(enrollment_cmd, "resolve_model_path", lambda *_args: model_path)
    monkeypatch.setattr(references_api, "list_enrollments", lambda: [])


def test_create_reference_rejects_non_audio_suffix(client, neural_tier_installed):
    resp = client.post(
        "/api/v1/references",
        files={"file": ("notes.txt", BytesIO(b"not audio"), "text/plain")},
        data={"name": "baseline"},
    )

    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_failed"
    assert resp.json()["message"] == (
        "Unsupported audio format. Supported: .wav, .mp3, .aif, .aiff, .flac, .m4a"
    )
    assert not any(analysis_runtime._upload_dir.iterdir())


def test_create_reference_reports_unreadable_audio(client, neural_tier_installed):
    # A RIFF/WAVE header that ends partway through its fmt chunk.
    truncated_wav = b"RIFF\x24\x7d\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x80\x3e"

    resp = client.post(
        "/api/v1/references",
        files={"file": ("broken.wav", BytesIO(truncated_wav), "audio/wav")},
        data={"name": "baseline"},
    )

    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "validation_failed"
    assert body["message"].startswith("Failed to load 'broken.wav': Reached end of file")
    assert not any(analysis_runtime._upload_dir.iterdir())


def test_create_reference_reports_too_short_embedding_input(client, monkeypatch):
    monkeypatch.setattr(references_api, "list_enrollments", lambda: [])

    def fake_enroll(*_args, **_kwargs):
        raise AudioTooShortError("Audio is too short to compute speaker embedding.")

    monkeypatch.setattr(references_api, "enroll_from_audio", fake_enroll)

    resp = client.post(
        "/api/v1/references",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"name": "baseline"},
    )

    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_failed"
    assert resp.json()["message"] == "Audio is too short to compute speaker embedding."


def test_create_reference_maps_inference_failure_to_unavailable(client, monkeypatch):
    monkeypatch.setattr(references_api, "list_enrollments", lambda: [])

    def fake_enroll(*_args, **_kwargs):
        raise InferenceFailedError("onnxruntime failed while running wespeaker")

    monkeypatch.setattr(references_api, "enroll_from_audio", fake_enroll)

    resp = client.post(
        "/api/v1/references",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"name": "baseline"},
    )

    assert resp.status_code == 503
    assert resp.json()["code"] == "neural_unavailable"
    assert resp.json()["message"] == "onnxruntime failed while running wespeaker"


def test_delete_reference_removes_enrollment(client, tmp_path, monkeypatch):
    monkeypatch.setattr(enrollments_module, "enrollment_dir", lambda: tmp_path)
    save_enrollment(
        name="baseline",
        embedding=(0.1, 0.2),
        embedding_model_name="wespeaker",
        embedding_model_version="v1",
        artifact_sha256="a" * 64,
        preprocessing_id="b" * 64,
        source_path="/tmp/a.wav",
        source_sha256="abc",
    )

    resp = client.delete("/api/v1/references/baseline")

    assert resp.status_code == 204
    assert not (tmp_path / "baseline.json").exists()


def test_delete_reference_reports_missing(client):
    resp = client.delete("/api/v1/references/missing")

    assert resp.status_code == 404
    assert resp.json()["code"] == "reference_not_found"


def test_incomplete_job_is_visible_without_result_payload(client):
    """Incomplete jobs are visible, but do not expose a result payload."""
    _seed_job("queued123", status="queued", result=None)

    resp = client.get("/api/v1/jobs/queued123")

    assert resp.status_code == 200
    assert resp.json()["status"] == "queued"
    assert "result" not in resp.json()


def test_get_job_does_not_duplicate_result_or_shadow_envelope(client):
    """M4: the result blob rides only under ``result`` — it is not merged into
    the top level (no doubled payload), and result keys never shadow envelope
    fields (status/error/label)."""
    # A result blob that deliberately collides with envelope keys.
    _seed_job(
        "done-m4",
        status="done",
        filename="voice.wav",
        result={
            "analysis": {"pitch": {}},
            "ranges": {"pitch": {}},
            "status": "SHADOW",
            "error": "SHADOW",
            "label": "SHADOW",
        },
    )

    body = client.get("/api/v1/jobs/done-m4").json()

    # Result keys are not merged onto the top level.
    assert "analysis" not in body
    assert "ranges" not in body
    # Envelope fields win over same-named result keys.
    assert body["status"] == "done"
    assert body["error"] is None
    assert body["label"] == "voice.wav"
    # The blob is still served, once, under "result".
    assert body["result"]["analysis"] == {"pitch": {}}
    assert body["result"]["status"] == "SHADOW"


def test_audio_unknown_job(client):
    """Requesting audio for a non-existent job should return 404."""
    resp = client.get("/api/v1/jobs/nonexistent/audio")
    assert resp.status_code == 404


def test_sessions_endpoint(client):
    """Sessions endpoint should return completed labeled analysis jobs."""
    _seed_job(
        "session-1",
        status="done",
        filename="voice.wav",
        result={"analysis": {"pitch": {}}},
        last_heartbeat=datetime(2026, 4, 2, 10, tzinfo=UTC).timestamp(),
    )
    resp = client.get("/api/v1/sessions")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["items"] == [
        {
            "id": "session-1",
            "label": "voice.wav",
            "timestamp": "2026-04-02T10:00:00+00:00",
            "filename": "voice.wav",
            "duration_seconds": None,
            "headlines": {},
            "has_audio": True,
            "method_versions": {"f0": "1", "formant_dispersion": "1", "pitch_expressiveness": "1"},
        }
    ]
    # The current target bands accompany the list for Home's strip/chart.
    assert set(payload["targets"]) == {"pitch", "resonance", "expressiveness"}


def _sidecar(
    vector: tuple[float, ...],
    *,
    artifact_sha256: str | None = _WESPEAKER_ARTIFACT_SHA256,
    preprocessing_id: str | None = _WESPEAKER_PREPROCESSING_ID,
) -> SessionEmbedding:
    return SessionEmbedding(
        vector,
        "wespeaker_voxceleb_resnet34",
        "LM",
        artifact_sha256=artifact_sha256,
        preprocessing_id=preprocessing_id,
    )


def _seed_trajectory(rows: tuple[tuple[str, int, SessionEmbedding | None], ...]) -> None:
    store = analysis_runtime._get_job_store()
    for job_id, day, sidecar in rows:
        _seed_job(
            job_id,
            status="done",
            filename=f"{job_id}.wav",
            result={"analysis": {}},
            last_heartbeat=datetime(2026, 4, day, 10, tzinfo=UTC).timestamp(),
        )
        if sidecar is not None:
            save_session_embedding(store.session_embedding_path(job_id), sidecar)


def test_similarity_trajectory_uses_earliest_compatible_private_embedding(client):
    _seed_trajectory(
        (
            ("take-1", 1, _sidecar((1.0, 0.0))),
            # take-2 has no sidecar (optional-extra case).
            ("take-2", 2, None),
            # A schema-1 sidecar with the same name and version is legacy.
            ("take-3", 3, _sidecar((1.0, 0.0), artifact_sha256=None, preprocessing_id=None)),
            ("take-4", 4, _sidecar((0.8, 0.6))),
        )
    )

    response = client.get("/api/v1/sessions/similarity-trajectory")

    assert response.status_code == 200
    payload = response.json()
    assert payload["reference"] == {
        "kind": "earliest_session",
        "id": "take-1",
        "label": "take-1.wav",
        "created_at": "2026-04-01T10:00:00+00:00",
        "embedding_model_name": "wespeaker_voxceleb_resnet34",
        "embedding_model_version": "LM",
    }
    assert payload["points"] == [
        {
            "session_id": "take-1",
            "label": "take-1.wav",
            "timestamp": "2026-04-01T10:00:00+00:00",
            "similarity": 1.0,
        },
        {
            "session_id": "take-4",
            "label": "take-4.wav",
            "timestamp": "2026-04-04T10:00:00+00:00",
            "similarity": 0.8,
        },
    ]
    assert payload["unavailable_session_count"] == 2
    assert '"embedding":' not in response.text


def test_similarity_trajectory_excludes_other_artifact_and_preprocessing_cohorts(client):
    _seed_trajectory(
        (
            ("other-artifact", 1, _sidecar((1.0, 0.0), artifact_sha256="c" * 64)),
            ("other-recipe", 2, _sidecar((1.0, 0.0), preprocessing_id="d" * 64)),
            ("current-first", 3, _sidecar((0.6, 0.8))),
            ("current-latest", 4, _sidecar((0.0, 1.0))),
        )
    )

    payload = client.get("/api/v1/sessions/similarity-trajectory").json()

    assert payload["reference"]["id"] == "current-first"
    assert [(point["session_id"], point["similarity"]) for point in payload["points"]] == [
        ("current-first", 1.0),
        ("current-latest", 0.8),
    ]
    assert payload["unavailable_session_count"] == 2


def test_similarity_trajectory_with_only_legacy_sidecars_has_no_reference(client):
    _seed_trajectory(
        (("legacy", 1, _sidecar((1.0, 0.0), artifact_sha256=None, preprocessing_id=None)),)
    )

    payload = client.get("/api/v1/sessions/similarity-trajectory").json()

    assert payload == {"reference": None, "points": [], "unavailable_session_count": 1}


def _target_enrollment(**identity: str) -> Enrollment:
    return Enrollment(
        name="target",
        embedding=(0.0, 1.0),
        embedding_model_name="wespeaker_voxceleb_resnet34",
        embedding_model_version="LM",
        source_path="/a.wav",
        source_sha256="sha",
        created_at="2026-03-01T10:00:00+00:00",
        **identity,
    )


def test_similarity_trajectory_can_use_named_speaker_reference(client, monkeypatch):
    _seed_trajectory((("named-trajectory", 2, _sidecar((0.8, 0.6))),))
    monkeypatch.setattr(
        sessions_api,
        "load_enrollment",
        lambda _name: _target_enrollment(
            artifact_sha256=_WESPEAKER_ARTIFACT_SHA256,
            preprocessing_id=_WESPEAKER_PREPROCESSING_ID,
        ),
    )

    payload = client.get(
        "/api/v1/sessions/similarity-trajectory?reference=target"
    ).json()

    assert payload["reference"]["kind"] == "speaker_reference"
    assert payload["reference"]["id"] == "target"
    assert payload["points"][0]["similarity"] == 0.6


def test_similarity_trajectory_rejects_a_legacy_named_reference(client, monkeypatch):
    _seed_trajectory((("named-trajectory", 2, _sidecar((0.8, 0.6))),))
    monkeypatch.setattr(sessions_api, "load_enrollment", lambda _name: _target_enrollment())

    response = client.get("/api/v1/sessions/similarity-trajectory?reference=target")

    assert response.status_code == 409
    assert response.json()["code"] == "embedding_model_mismatch"


def test_similarity_trajectory_gracefully_reports_missing_embeddings(client):
    _seed_job(
        "legacy-session",
        status="done",
        result={"analysis": {}},
    )

    response = client.get("/api/v1/sessions/similarity-trajectory")

    assert response.status_code == 200
    assert response.json() == {
        "reference": None,
        "points": [],
        "unavailable_session_count": 1,
    }


def test_similarity_trajectory_rejects_invalid_or_missing_named_reference(
    client, monkeypatch
):
    invalid = client.get(
        "/api/v1/sessions/similarity-trajectory?reference=Bad%20Name!"
    )
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "invalid_name"

    monkeypatch.setattr(
        sessions_api,
        "load_enrollment",
        lambda _name: (_ for _ in ()).throw(
            sessions_api.EnrollmentNotFoundError("missing")
        ),
    )
    missing = client.get(
        "/api/v1/sessions/similarity-trajectory?reference=missing"
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "reference_not_found"


def test_sessions_endpoint_surfaces_errored_jobs_separately(client):
    """Errored analyses ride in an additive `errored` array — never mixed into
    `items` — carrying the failure message and audio availability (#348)."""
    _seed_job(
        "done-1",
        status="done",
        filename="ok.wav",
        result={"analysis": {}},
        last_heartbeat=datetime(2026, 4, 2, 10, tzinfo=UTC).timestamp(),
    )
    _seed_job(
        "err-1",
        status="error",
        filename="broken.wav",
        error="Analysis failed: dispersion crash",
        last_heartbeat=datetime(2026, 4, 3, 10, tzinfo=UTC).timestamp(),
    )

    payload = client.get("/api/v1/sessions").json()

    # The done session is the only item; the errored job never pollutes it.
    assert [i["id"] for i in payload["items"]] == ["done-1"]
    assert payload["errored"] == [
        {
            "id": "err-1",
            "label": None,
            "timestamp": "2026-04-03T10:00:00+00:00",
            "filename": "broken.wav",
            "error": "Analysis failed: dispersion crash",
            "has_audio": True,
        }
    ]


def test_sessions_errored_reports_missing_audio(client):
    """A retry needs the audio; the errored row says up front when it's gone so
    the client can offer delete-only (a retry would 404)."""
    _seed_job("err-noaudio", status="error", filename="gone.wav", error="boom")
    Path(analysis_runtime._get_job_store().get("err-noaudio").audio_path).unlink()

    errored = client.get("/api/v1/sessions").json()["errored"]
    row = next(e for e in errored if e["id"] == "err-noaudio")
    assert row["has_audio"] is False


def test_sessions_errored_tolerates_a_malformed_error_blob(client):
    """job.error comes off disk untyped; a row whose error isn't a dict (a
    hand-edited or corrupt blob) must degrade to the generic message, never
    500 the whole library listing."""
    _seed_job("err-malformed", status="error", filename="weird.wav", error="boom")
    # Simulate a hand-edited blob: replace the structured error dict with a
    # bare string directly on disk (the store itself only writes dicts).
    blob_path = analysis_runtime._get_job_store().jobs_dir / "err-malformed" / "job.json"
    blob = json.loads(blob_path.read_text())
    blob["error"] = "not-a-dict"
    blob_path.write_text(json.dumps(blob))

    resp = client.get("/api/v1/sessions")

    assert resp.status_code == 200
    row = next(e for e in resp.json()["errored"] if e["id"] == "err-malformed")
    assert row["error"] == "Analysis failed."


def test_sessions_errored_group_only_on_the_first_page(client):
    """A paginated scroll through saved sessions must not re-list failures on
    every page — the errored group rides only the uncursored first page."""

    _seed_job("err-page", status="error", filename="x.wav", error="boom")

    first = client.get("/api/v1/sessions").json()
    assert [e["id"] for e in first["errored"]] == ["err-page"]

    paged = client.get("/api/v1/sessions?cursor=" + encode_cursor("2099-01-01", "zzz")).json()
    assert paged["errored"] == []


def test_sessions_report_missing_audio_sidecar(client):
    """has_audio flips off when the persisted audio file is gone.

    Sessions saved before audio persistence (or whose sidecar was pruned)
    must say so up front, so the client can disable the transport instead
    of rendering a dead-looking player (UX review F2/N4).
    """
    _seed_job("session-noaudio", status="done", filename="old.wav", result={})
    job = analysis_runtime._get_job_store().get("session-noaudio")
    Path(job.audio_path).unlink()

    item = next(
        i for i in client.get("/api/v1/sessions").json()["items"] if i["id"] == "session-noaudio"
    )
    assert item["has_audio"] is False

    detail = client.get("/api/v1/sessions/session-noaudio").json()
    assert detail["has_audio"] is False


def test_sessions_endpoint_extracts_headline_metrics(client):
    """Per-session headline values come from the stored metric payloads."""
    result = {
        "metrics": [
            {"key": "f0", "value": 138.0},
            {"key": "formant_dispersion", "value": 1142.0},
            {"key": "pitch_expressiveness", "value": 3.1},
            {"key": "duration_seconds", "value": 329.0},
            {"key": "hnr_db", "value": 20.0},  # not a headline metric
        ]
    }
    _seed_job("s-head", status="done", filename="h.wav", result=result)

    item = next(i for i in client.get("/api/v1/sessions").json()["items"] if i["id"] == "s-head")
    assert item["headlines"] == {
        "f0": 138.0,
        "formant_dispersion": 1142.0,
        "pitch_expressiveness": 3.1,
    }
    assert item["duration_seconds"] == 329.0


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

    monkeypatch.setattr(results_view, "load_config", lambda: UserConfig())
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


def test_sessions_expressiveness_band_reflects_saved_override(client, monkeypatch):
    """The expressiveness band (no gendered reference range) is the typical
    default reshaped by target_overrides["expressiveness"], like the other
    bands."""

    monkeypatch.setattr(results_view, "load_config", lambda: UserConfig())
    monkeypatch.setattr(
        results_view,
        "load_preferences",
        lambda: Preferences(target_overrides={"expressiveness": TargetOverride(low=2.5, high=5.0)}),
    )
    payload = client.get("/api/v1/sessions").json()
    assert payload["targets"]["expressiveness"] == {"low": 2.5, "high": 5.0}


@pytest.mark.parametrize(
    "blob",
    [
        None,
        {},
        {"metrics": 5},  # non-list (corrupt) — must not raise / 500
        {"metrics": "nope"},
        {"metrics": [None, "x", {"key": "f0"}]},  # f0 present but value missing
        {"metrics": [{"key": "f0", "value": None}]},
    ],
)
def test_session_headlines_tolerates_malformed_blob(blob):
    # A missing/corrupt/valueless metric yields all-None headline scalars
    # (f0, formant_dispersion, pitch_expressiveness, duration_seconds).
    assert _extract_headline_values(blob) == (None, None, None, None)


def test_sessions_endpoint_excludes_unlabeled_jobs(client):
    """Only completed saved jobs appear in the session view."""
    _seed_job("saved", status="done", filename="saved.wav", result={"ok": True})
    job = analysis_runtime._get_job_store().get("saved")
    assert job is not None
    analysis_runtime._get_job_store().update("saved", label=None)
    _seed_job("web-session", status="done", filename="web.wav", result={"ok": True})
    resp = client.get("/api/v1/sessions")

    assert resp.status_code == 200
    data = resp.json()["items"]
    assert len(data) == 1
    assert data[0]["id"] == "web-session"


def test_sessions_endpoint_includes_methods_with_denormalized_headlines(client):
    """The listing serves cached headlines and each headline's resolved method version."""
    _seed_job(
        "session-1",
        status="done",
        filename="voice.wav",
        result={
            "analysis": {
                "pitch": {"median": 187.5},
                "analysis_method_version": {"formants.formant_dispersion_hz": "2"},
            },
            "metrics": [
                {"key": "f0", "value": 187.5},
                {"key": "formant_dispersion", "value": 1180.0},
                {"key": "pitch_expressiveness", "value": 4.25},
                {"key": "duration_seconds", "value": 12.5},
            ],
        },
    )

    data = client.get("/api/v1/sessions").json()["items"]

    assert len(data) == 1
    item = data[0]
    assert set(item) == {
        "id",
        "label",
        "timestamp",
        "filename",
        "duration_seconds",
        "headlines",
        "has_audio",
        "method_versions",
    }
    assert item["id"] == "session-1"
    assert item["label"] == "voice.wav"
    assert item["filename"] == "voice.wav"
    assert item["duration_seconds"] == 12.5
    assert item["headlines"] == {
        "f0": 187.5,
        "formant_dispersion": 1180.0,
        "pitch_expressiveness": 4.25,
    }
    assert item["has_audio"] is True
    assert item["method_versions"] == {
        "f0": "1",
        "formant_dispersion": "2",
        "pitch_expressiveness": "1",
    }


def test_sessions_endpoint_handles_bad_cursor(client):
    """Bad pagination cursors should return a safe JSON error."""
    resp = client.get("/api/v1/sessions?cursor=not-valid")

    assert resp.status_code == 500
    body = resp.json()
    assert body["code"] == "session_read_failed"
    assert "Failed to load saved sessions" in body["message"]


def test_sessions_endpoint_skips_corrupt_job_result(client):
    """M5: a single corrupt session blob is skipped-and-warned, not fatal — the
    session list must not 500 the whole dashboard on one bad row."""
    _seed_job(
        "session-1",
        status="done",
        filename="voice.wav",
        result={"analysis": {"pitch": {}}},
    )
    _corrupt_job_result("session-1")

    resp = client.get("/api/v1/sessions")

    assert resp.status_code == 200
    assert resp.json()["items"] == []


def test_exercises_endpoint_skips_unreadable_history_job(client):
    _seed_job(
        "broken-analysis",
        status="done",
        result={"analysis": _FakeAnalysisResult().to_dict()},
    )
    _corrupt_job_result("broken-analysis")
    _seed_job(
        "good-analysis",
        status="done",
        result={"analysis": _FakeAnalysisResult().to_dict()},
    )

    resp = client.get("/api/v1/exercises")

    assert resp.status_code == 200
    assert resp.json()["profile"]["history_count"] == 1


def test_get_job_wraps_corrupt_result(client):
    _seed_job("job-1", status="done", result={"analysis": {}})
    _corrupt_job_result("job-1")

    resp = client.get("/api/v1/jobs/job-1")

    assert resp.status_code == 500
    assert resp.json()["code"] == "job_read_failed"


def test_job_events_wraps_corrupt_result(client):
    _seed_job("job-1", status="done", result={"analysis": {}})
    _corrupt_job_result("job-1")

    resp = client.get("/api/v1/jobs/job-1/events")

    assert resp.status_code == 500
    assert resp.json()["code"] == "job_read_failed"


def test_get_audio_wraps_corrupt_result(client):
    _seed_job("job-1", status="done", result={"analysis": {}})
    _corrupt_job_result("job-1")

    resp = client.get("/api/v1/jobs/job-1/audio")

    assert resp.status_code == 500
    assert resp.json()["code"] == "job_read_failed"


def test_watchdog_skips_corrupt_jobs_and_marks_stale_jobs(client):
    now = datetime(2026, 6, 2, 12, tzinfo=UTC).timestamp()
    _seed_job("broken", status="done", result={"analysis": {}}, last_heartbeat=now)
    _corrupt_job_result("broken")
    _seed_job(
        "stuck",
        status="queued",
        last_heartbeat=now - analysis_runtime.WATCHDOG_TIMEOUT_SECONDS - 1,
    )

    analysis_runtime._watchdog_check(now=now)

    stuck = analysis_runtime._get_job_store().get("stuck")
    assert stuck is not None
    assert stuck.status == "error"


def test_static_index(client):
    """The index.html should be served at root."""
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Vocal Analyzer" in resp.text


def test_upload_happy_path_returns_completed_result(client):
    """Uploading audio should synchronously produce a completed result in tests."""
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        timeline_mock = stack.enter_context(
            patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline())
        )
        segment_formants_mock = stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        resp = _upload(client)

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    status_resp = client.get(f"/api/v1/jobs/{job_id}")
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "done"
    assert status_resp.json()["filename"] == "voice.wav"

    result_resp = client.get(f"/api/v1/jobs/{job_id}")
    assert result_resp.status_code == 200
    payload = result_resp.json()["result"]
    assert set(payload["ranges"]) == {"pitch", "formant_dispersion"}
    assert payload["ranges"]["formant_dispersion"]["metric_name"] == "Formant Dispersion"
    assert payload["summary"] == "Looks good."
    assert payload["transcript"]["full_text"] == "hello world"
    assert payload["transcript"]["backend_name"] == "faster-whisper"
    assert payload["transcript_status"] == {
        "state": "available",
        "model": "small",
        "requested_backend": "auto",
        "backend": "faster-whisper",
    }
    assert payload["timeline"]["word_segments"] == [
        {"text": "hello", "start": 0.0, "end": 0.5},
        {"text": "world", "start": 0.6, "end": 1.0},
    ]
    assert payload["alignment"]["backend_name"] == "transcript"
    assert payload["alignment"]["requested_backend"] == "transcript"
    assert payload["alignment"]["language"] == "en"
    assert payload["alignment"]["word_status"] == {
        "state": "available",
        "reason": "transcript_segments",
    }
    assert payload["alignment"]["phone_status"]["state"] == "unavailable"
    assert payload["alignment"]["phone_status"]["reason"] == "phone_model_unavailable"
    assert payload["alignment"]["vowel_status"]["reason"] == "phone_model_unavailable"
    assert payload["alignment"]["word_segments"] == [
        {"text": "hello", "start": 0.0, "end": 0.5},
        {"text": "world", "start": 0.6, "end": 1.0},
    ]
    # New canonical metrics array — single source of truth for the dashboard.
    assert "metrics" in payload
    assert isinstance(payload["metrics"], list) and payload["metrics"]
    metric_keys = {m["key"] for m in payload["metrics"]}
    assert {"f0", "formant_dispersion"} <= metric_keys  # PRIMARY
    assert {"hnr_db", "vtl_cm", "pitch_range"} <= metric_keys  # SECONDARY
    f0_metric = next(m for m in payload["metrics"] if m["key"] == "f0")
    assert f0_metric["category"] == "primary"
    assert f0_metric["classification"] == "feminine"
    assert f0_metric["formatted_value"] == "205.0 Hz"
    assert f0_metric["tooltip"]
    assert f0_metric["extras"]["evidence_status"]["tier"] == "externally anchored"
    # Structured per-metric confidence travels alongside the metrics
    # array so the dashboard can surface degraded-metric badges without
    # pattern-matching on warning text.
    assert payload["metric_evidence"]["pitch"] == {
        "confidence": "high",
        "reasons": [],
    }
    assert payload["metric_evidence"]["resonance"]["confidence"] == "low"
    assert "high_f0_burg_instability" in payload["metric_evidence"]["resonance"]["reasons"]
    # Evidence status is a separate acoustic-boundary payload, distinct
    # from per-recording measurement confidence.
    assert payload["evidence_status"]["schema_version"] == "metric-evidence-status-v1"
    assert "do not claim perceived gender" in payload["evidence_status"]["validation_boundary"]
    assert payload["evidence_status"]["counts"]["externally anchored"] >= 4
    evidence_by_key = {row["key"]: row for row in payload["evidence_status"]["metrics"]}
    assert evidence_by_key["f0"]["tier"] == "externally anchored"
    assert evidence_by_key["formant_dispersion"]["tier"] == "continuity-tested"
    # Vowel chart SVGs are populated only when per-vowel data exists; this
    # synthetic fixture has whole-recording formants only, so both should
    # come back as null rather than empty strings.
    assert "vowel_space_svg" in payload
    assert "vowel_bars_svg" in payload
    assert payload["vowel_space_svg"] is None
    assert payload["vowel_bars_svg"] is None
    timeline_mock.assert_called_once()
    workspace_passed_to_timeline = timeline_mock.call_args.args[0]
    assert workspace_passed_to_timeline.formant_analysis.formant is not None
    segment_formants_mock.assert_called_once()
    assert segment_formants_mock.call_args.kwargs["max_formant"] == 5250.0
    assert segment_formants_mock.call_args.kwargs["pitch_median_hz"] == 205.0
    # Identity check, not just non-None: a regression that threaded a
    # freshly-constructed Formant (instead of the workspace's prepared
    # one) would still be non-None but would defeat the reuse goal.
    assert (
        segment_formants_mock.call_args.kwargs["formant_obj"]
        is workspace_passed_to_timeline.formant_analysis.formant
    )
    # voiced_times moved from kwarg to required third positional in #83.
    assert np.array_equal(
        segment_formants_mock.call_args.args[2],
        np.array([0.1, 0.2, 0.3]),
    )


def test_upload_serves_vowel_chart_svgs_when_per_vowel_data_present(client):
    """When per-vowel data exists, the API ships server-rendered SVG strings."""
    fake_result = _FakeAnalysisResult().with_per_vowel_data()

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, return_value=fake_result))
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="Looks good."))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=WhisperNotAvailableError("not installed"),
            )
        )
        resp = _upload(client)

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]
    payload = client.get(f"/api/v1/jobs/{job_id}").json()["result"]

    # Both vowel chart SVGs should be non-empty server-rendered strings
    # mirroring the standalone HTML report.
    assert isinstance(payload["vowel_space_svg"], str)
    assert payload["vowel_space_svg"].startswith("<svg")
    assert "open" in payload["vowel_space_svg"]
    assert "close-front" in payload["vowel_space_svg"]

    assert isinstance(payload["vowel_bars_svg"], str)
    assert payload["vowel_bars_svg"].startswith("<svg")
    assert payload["vowel_bars_svg"].count("<rect") == 2


def test_upload_preserves_null_gated_timeline_formant_spans(client):
    timeline = _FakeTimeline(
        formant_tracks=[
            [0.1, 620.0, 1820.0, 3010.0],
            [0.2, None, None, None],
            [0.3, 640.0, 1840.0, 3030.0],
        ]
    )

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=timeline))
        resp = _upload(client)

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]
    payload = client.get(f"/api/v1/jobs/{job_id}").json()["result"]

    assert payload["timeline"]["formant_tracks"][1] == [0.2, None, None, None]


def test_upload_marks_whisper_unavailable_without_failing_job(client):
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=WhisperNotAvailableError("not installed"),
            )
        )
        resp = _upload(client)

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    result_resp = client.get(f"/api/v1/jobs/{job_id}")
    payload = result_resp.json()["result"]

    assert result_resp.status_code == 200
    assert payload["transcript"] is None
    assert payload["transcript_status"] == {
        "state": "unavailable",
        "message": "Transcription unavailable for this recording.",
    }
    assert payload["timeline"]["word_segments"] == []
    assert payload["alignment"]["backend_name"] is None
    assert payload["alignment"]["word_status"] == {
        "state": "unavailable",
        "reason": "transcript_unavailable",
        "message": "Transcript unavailable for alignment.",
    }


def test_upload_word_gated_surfaces_install_hint_when_whisper_unavailable(client):
    """If a user explicitly picked word_gated, silent degradation isn't enough.

    The CLI fails fast with an install hint; the web path can't fail
    fast because the rest of the analysis is still useful, but the
    transcript_status message has to tell the user how to unlock the
    method they asked for.
    """
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=WhisperNotAvailableError("not installed"),
            )
        )
        resp = _upload(client, sibilant_method="word_gated")

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]
    payload = client.get(f"/api/v1/jobs/{job_id}").json()["result"]

    assert payload["transcript_status"]["state"] == "unavailable"
    message = payload["transcript_status"]["message"]
    assert "word-gated" in message
    assert "make sync" in message


def test_upload_alignment_mfa_request_falls_back_to_transcript_words(client):
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        resp = _upload(client, alignment_backend="mfa")

    assert resp.status_code == 200
    payload = client.get(f"/api/v1/jobs/{resp.json()['job_id']}").json()["result"]

    assert payload["alignment"]["requested_backend"] == "mfa"
    assert payload["alignment"]["backend_name"] == "transcript"
    assert payload["alignment"]["word_status"]["state"] == "available"
    assert payload["alignment"]["word_status"]["reason"] == "transcript_backend_fallback"
    assert payload["alignment"]["phone_status"]["reason"] == "alignment_backend_unavailable"


def test_upload_alignment_unsupported_language_keeps_words_but_flags_phone_layers(
    client,
):
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        resp = _upload(client, alignment_language="fr")

    assert resp.status_code == 200
    payload = client.get(f"/api/v1/jobs/{resp.json()['job_id']}").json()["result"]

    assert payload["alignment"]["language"] == "fr"
    assert payload["alignment"]["word_status"]["state"] == "available"
    assert payload["alignment"]["phone_status"]["reason"] == "unsupported_language"
    assert payload["alignment"]["vowel_status"]["reason"] == "unsupported_language"


def test_upload_alignment_survives_segment_formant_failure(client):
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                side_effect=RuntimeError("formant boom"),
            )
        )
        resp = _upload(client)

    assert resp.status_code == 200
    payload = client.get(f"/api/v1/jobs/{resp.json()['job_id']}").json()["result"]

    assert payload["transcript"] is None
    assert payload["transcript_status"]["state"] == "error"
    assert payload["alignment"]["word_status"]["state"] == "available"
    assert payload["alignment"]["word_segments"] == [
        {"text": "hello", "start": 0.0, "end": 0.5},
        {"text": "world", "start": 0.6, "end": 1.0},
    ]
    assert payload["timeline"]["word_segments"] == payload["alignment"]["word_segments"]


def test_upload_alignment_phone_and_vowel_layers_flow_to_timeline(client):
    fake_alignment = AlignmentData(
        backend_name="mfa",
        requested_backend="mfa",
        language="en",
        word_status=SegmentLayerStatus(state="available", reason="forced_alignment"),
        phone_status=SegmentLayerStatus(state="available", reason="forced_alignment"),
        vowel_status=SegmentLayerStatus(state="available", reason="forced_alignment"),
        word_segments=[WordSegment(text="sip", start=0.1, end=0.4)],
        phone_segments=[PhoneSegment(label="S", start=0.1, end=0.2, word_text="sip")],
        vowel_segments=[
            AlignedVowelSegment(
                label="IH",
                start=0.2,
                end=0.3,
                word_text="sip",
                vowel_class="close-front",
            )
        ],
    )

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(
            patch(
                "vocal_analyzer.pipeline.build_alignment_data", return_value=fake_alignment,
            )
        )
        resp = _upload(client, alignment_backend="mfa")

    assert resp.status_code == 200
    payload = client.get(f"/api/v1/jobs/{resp.json()['job_id']}").json()["result"]

    assert payload["alignment"]["phone_segments"] == [
        {"label": "S", "start": 0.1, "end": 0.2, "word_text": "sip"}
    ]
    assert payload["timeline"]["phone_segments"] == payload["alignment"]["phone_segments"]
    assert payload["timeline"]["vowel_segments"] == [
        {
            "label": "IH",
            "start": 0.2,
            "end": 0.3,
            "word_text": "sip",
            "vowel_class": "close-front",
        }
    ]


def test_upload_alignment_backend_error_surfaces_unavailable_status(client):
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(
            patch(
                "vocal_analyzer.pipeline.build_alignment_data",
                side_effect=AlignmentBackendError("mfa model missing"),
            )
        )
        resp = _upload(client, alignment_backend="mfa")

    assert resp.status_code == 200
    payload = client.get(f"/api/v1/jobs/{resp.json()['job_id']}").json()["result"]

    assert payload["alignment"]["word_status"] == {
        "state": "unavailable",
        "reason": "alignment_unavailable",
        "message": "mfa model missing",
    }
    assert payload["timeline"]["word_segments"] == []


def test_upload_alignment_unexpected_error_surfaces_error_status(client):
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(
            patch(
                "vocal_analyzer.pipeline.build_alignment_data",
                side_effect=RuntimeError("serializer bug"),
            )
        )
        resp = _upload(client)

    assert resp.status_code == 200
    payload = client.get(f"/api/v1/jobs/{resp.json()['job_id']}").json()["result"]

    assert payload["alignment"]["word_status"] == {
        "state": "error",
        "reason": "alignment_error",
        "message": "Alignment failed, so aligned segment layers are unavailable.",
    }
    assert payload["timeline"]["word_segments"] == []


def test_upload_marks_transcription_exception_without_failing_job(client):
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=RuntimeError("decoder exploded"),
            )
        )
        resp = _upload(client)

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    result_resp = client.get(f"/api/v1/jobs/{job_id}")
    payload = result_resp.json()["result"]

    assert result_resp.status_code == 200
    assert payload["transcript"] is None
    assert payload["transcript_status"] == {
        "state": "error",
        "message": "Transcription failed, so these results do not include transcript data.",
    }
    assert payload["timeline"]["word_segments"] == []


def test_upload_surfaces_distinct_status_on_rehydration_landmine(client, caplog):
    """Missing voiced_times sidecar must surface a distinct error, not a generic Whisper failure.

    The rehydration landmine (issue #83) should NEVER happen during live
    analysis — it is a forward-looking guard against a future caller that
    rehydrates an AnalysisResult from disk and reaches the transcription
    path. If it does fire, it must be distinguishable from a Whisper crash
    so the operator can diagnose the analyzer bug rather than chasing a
    red herring in the transcription pipeline. See PR #85 review, Critical #1.

    Since the transcribe-before-analyze refactor, the guard fires in
    Phase B (segment-formants attachment) rather than wrapping the
    whisper call; the distinct error message and log record are the
    operator-facing contract.
    """
    broken_result = _FakeAnalysisResult()
    broken_result._result.voiced_times = None  # simulate rehydrated result

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(
            patch(
                WEB_RUN_WORKSPACE_ANALYSIS,
                return_value=broken_result,
            )
        )
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        # Transcription succeeds; the landmine is independent and must
        # still surface with its distinct message.
        stub_transcript = SimpleNamespace(
            full_text="",
            segments=[],
            model_name="base",
            vowel_formants=[],
            to_dict=lambda: {
                "full_text": "",
                "segments": [],
                "model_name": "base",
                "vowel_formants": [],
            },
        )
        transcribe_mock = stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                return_value=stub_transcript,
            )
        )
        with caplog.at_level("ERROR"):
            resp = _upload(client)

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    result_resp = client.get(f"/api/v1/jobs/{job_id}")
    payload = result_resp.json()["result"]

    assert result_resp.status_code == 200
    assert payload["transcript"] is None
    assert payload["transcript_status"] == {
        "state": "error",
        "message": (
            "Internal error: analysis state is incomplete (voiced_times "
            "sidecar missing). Please retry the analysis; if the problem "
            "persists, re-record the audio."
        ),
    }
    # Transcription legitimately runs first under the new architecture,
    # but the landmine still surfaces with a distinct log record so
    # operators can grep for it.
    transcribe_mock.assert_called_once()
    assert any("Rehydration landmine hit" in record.message for record in caplog.records), (
        "expected distinct 'Rehydration landmine hit' error log"
    )


def test_upload_classifies_optional_dep_importerror_as_unavailable(client):
    """ImportError on a whitelisted optional dep surfaces as unavailable + install hint.

    The ImportError catch in web/api.py whitelists known optional
    transcription dependencies (faster_whisper, ctranslate2, onnxruntime).
    A failure from one of these should surface the uv-sync install hint.
    See PR #89 second-review Important #2.
    """
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=ImportError("No module named 'ctranslate2'", name="ctranslate2"),
            )
        )
        resp = _upload(client)

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    result_resp = client.get(f"/api/v1/jobs/{job_id}")
    payload = result_resp.json()["result"]

    assert result_resp.status_code == 200
    assert payload["transcript"] is None
    assert payload["transcript_status"]["state"] == "unavailable"
    assert "make sync" in payload["transcript_status"]["message"]


def test_upload_word_gated_surfaces_install_hint_on_optional_importerror(client):
    """The word_gated install hint must cover both transcription failure paths.

    A user who requested word_gated hitting the optional-dep ImportError
    branch should get the same method-aware install hint as the
    WhisperNotAvailableError branch — the root cause is identical.
    """
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=ImportError("No module named 'faster_whisper'", name="faster_whisper"),
            )
        )
        resp = _upload(client, sibilant_method="word_gated")

    assert resp.status_code == 200
    payload = client.get(f"/api/v1/jobs/{resp.json()['job_id']}").json()["result"]
    message = payload["transcript_status"]["message"]
    assert payload["transcript_status"]["state"] == "unavailable"
    assert "word-gated" in message
    assert "make sync" in message


def test_upload_classifies_first_party_importerror_as_error(client):
    """ImportError on a non-whitelisted module must NOT be mis-labelled as 'install me'.

    Regression for PR #89 second-review Important #2: the original catch
    swallowed ANY ImportError as "optional dependency missing, run uv sync".
    If a refactor broke a first-party import (e.g. WordSegment or
    extract_segment_formants), the user would see an "install me"
    message for a dependency they already have — actively misleading
    for triage. The fix whitelists known optional deps and re-classifies
    everything else as a generic error so the user learns the real
    failure mode.
    """
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=ImportError(
                    "cannot import name 'WordSegment' from 'vocal_analyzer.models.timeline'",
                    name="vocal_analyzer.models.timeline",
                ),
            )
        )
        resp = _upload(client)

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    result_resp = client.get(f"/api/v1/jobs/{job_id}")
    payload = result_resp.json()["result"]

    assert result_resp.status_code == 200
    assert payload["transcript"] is None
    # Must be "error" — NOT "unavailable" — and must NOT contain a
    # "uv sync" install hint, because the missing symbol is first-party
    # and the user can't fix it with an install.
    assert payload["transcript_status"]["state"] == "error"
    assert "uv sync" not in payload["transcript_status"]["message"]
    assert payload["transcript_status"]["message"] == (
        "Transcription failed, so these results do not include transcript data."
    )


def test_run_analysis_exits_cleanly_when_job_is_evicted_mid_run(monkeypatch, tmp_path):
    monkeypatch.setattr(analysis_runtime, "_job_store", JobStore(tmp_path / "store"))
    audio_path = tmp_path / "voice.wav"
    audio_path.write_bytes(b"audio")
    _seed_job("evicted1", audio_path=audio_path)

    original_update_job = analysis_runtime._update_job

    def _evicting_update_job(job_id: str, **fields):
        if fields.get("progress") == "Building timeline data...":
            analysis_runtime._get_job_store().delete(job_id)
            return False
        return original_update_job(job_id, **fields)

    monkeypatch.setattr(analysis_runtime, "_update_job", _evicting_update_job)

    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        analysis_runtime._run_analysis("evicted1", audio_path, attempt=0)

    assert analysis_runtime._get_job_store().get("evicted1") is None


def test_upload_sanitizes_filename(client):
    """Multipart filenames should be reduced to a safe basename."""
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        resp = _upload(client, filename="../../evil.wav")

    job_id = resp.json()["job_id"]
    status_resp = client.get(f"/api/v1/jobs/{job_id}")
    assert status_resp.json()["filename"] == "evil.wav"

    store = analysis_runtime._get_job_store()
    job = store.get(job_id)
    assert job is not None
    audio_path = store.resolve_audio_path(job.id, job.audio_path)
    assert audio_path is not None
    assert audio_path.parent == store.jobs_dir / job_id


def test_upload_rejects_oversized_files(client, monkeypatch):
    """Uploads larger than the configured limit should return 413."""
    monkeypatch.setattr(analysis_runtime, "UPLOAD_SIZE_LIMIT_BYTES", 4)

    resp = _upload(client, content=b"12345")

    assert resp.status_code == 413
    assert "500 MB limit" in resp.json()["error"]
    assert not any(analysis_runtime._upload_dir.iterdir())


def test_upload_rejects_oversized_files_after_handle_closes(client, monkeypatch):
    """Oversized cleanup should unlink only after the file handle has closed."""
    monkeypatch.setattr(analysis_runtime, "UPLOAD_SIZE_LIMIT_BYTES", 4)
    writer_state: dict[str, object] = {}
    unlink_closed_states: list[bool] = []

    class _TrackingWriter:
        def __init__(self, path: Path) -> None:
            self.path = path
            self.closed = False
            self.writes: list[bytes] = []

        def __enter__(self):
            self.path.touch(exist_ok=True)
            writer_state["writer"] = self
            return self

        def __exit__(self, *_args):
            self.closed = True
            return False

        def write(self, chunk: bytes) -> None:
            self.writes.append(chunk)

    async def _fake_chunks(_upload):
        yield b"1234"
        yield b"1"

    def _tracking_open(path: Path, *_args, **_kwargs):
        return _TrackingWriter(path)

    store = analysis_runtime._get_job_store()
    original_delete = store.delete

    def _tracking_delete(job_id: str) -> bool:
        writer = writer_state["writer"]
        unlink_closed_states.append(getattr(writer, "closed", False))
        return original_delete(job_id)

    monkeypatch.setattr(analysis_runtime, "_iter_upload_chunks", _fake_chunks)
    monkeypatch.setattr(analysis_runtime.Path, "open", _tracking_open, raising=False)
    monkeypatch.setattr(store, "delete", _tracking_delete)

    resp = _upload(client)

    assert resp.status_code == 413
    assert resp.json()["error"] == "Upload exceeds 500 MB limit"
    assert unlink_closed_states == [True]
    assert not any(analysis_runtime._upload_dir.iterdir())


def test_upload_write_failure_returns_safe_error_and_cleans_partial_file(client, monkeypatch):
    """Disk write failures should not leak raw 500s or temp files."""

    class _BrokenWriter:
        def __init__(self, path: Path) -> None:
            self.path = path

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def write(self, _chunk: bytes) -> None:
            self.path.touch(exist_ok=True)
            raise OSError("disk full")

    async def _fake_chunks(_upload):
        yield b"chunk"

    def _broken_open(path: Path, *_args, **_kwargs):
        return _BrokenWriter(path)

    monkeypatch.setattr(analysis_runtime, "_iter_upload_chunks", _fake_chunks)
    monkeypatch.setattr(analysis_runtime.Path, "open", _broken_open, raising=False)

    resp = _upload(client)

    assert resp.status_code == 500
    assert resp.json()["error"] == "Failed to save uploaded audio."
    assert not any(analysis_runtime._upload_dir.iterdir())


def test_analysis_failure_sets_error_status(client, monkeypatch):
    """Known analysis failures should transition the job into error state."""
    monkeypatch.setattr(analysis_runtime._executor, "submit", _run_inline_allow_error)

    with ExitStack() as stack:
        _enter_analysis_patches(
            stack,
            include_transcript=False,
            load_audio_side_effect=AudioLoadError("bad audio"),
        )
        upload_resp = _upload(client)

    job_id = upload_resp.json()["job_id"]
    status_resp = client.get(f"/api/v1/jobs/{job_id}")

    assert upload_resp.status_code == 200
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "error"
    assert status_resp.json()["error"]["message"] == "bad audio"


def test_audio_endpoint_uses_fixed_audio_mime_type(client):
    """Audio playback should preserve a more specific content type than audio/wav."""
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        upload_resp = _upload(
            client,
            filename="voice.mp3",
            content=b"fake-mp3",
            content_type="audio/mpeg",
        )

    job_id = upload_resp.json()["job_id"]
    audio_resp = client.get(f"/api/v1/jobs/{job_id}/audio")

    assert audio_resp.status_code == 200
    assert audio_resp.headers["content-type"].startswith("audio/mpeg")
    # Inline disposition so media elements will play it (UX review F2).
    assert audio_resp.headers["content-disposition"].startswith("inline")


def test_expire_jobs_preserves_completed_durable_jobs(client):
    """Completed jobs persist instead of expiring from process memory."""
    audio_path = analysis_runtime._get_job_store().artifact_path("expired1", "expired.wav")
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    audio_path.write_bytes(b"audio")
    _seed_job(
        "expired1",
        status="done",
        audio_path=audio_path,
        result={"ok": True},
        completed_at=10.0,
    )

    analysis_runtime._expire_jobs(now=10.0 + analysis_runtime.WATCHDOG_TIMEOUT_SECONDS + 1)

    assert analysis_runtime._get_job_store().get("expired1") is not None
    assert audio_path.exists()


# ── Watchdog ──────────────────────────────────────────────────


def test_update_job_bumps_updated_at(client):
    """Every ``_update_job`` call refreshes the durable updated_at heartbeat."""
    _seed_job("bump1", status="analyzing", last_heartbeat=100.0)
    before = analysis_runtime._get_job_store().get("bump1")
    assert before is not None

    analysis_runtime._update_job("bump1", progress="Extracting pitch...")

    after = analysis_runtime._get_job_store().get("bump1")
    assert after is not None
    assert after.updated_at > before.updated_at


def test_reconcile_tolerates_a_corrupt_completed_blob(client):
    """M5: one corrupt result blob on a completed session must not abort
    reconciling the still-active jobs (the scan is index-only)."""
    _seed_job("corrupt-done", status="done", result={"analysis": {}})
    _corrupt_job_result("corrupt-done")
    _seed_job("abandoned1", status="analyzing")

    analysis_runtime.reconcile_abandoned_jobs()

    assert analysis_runtime._get_job_snapshot("abandoned1")["status"] == "error"


_DAY_SECONDS = 24 * 60 * 60


def test_retention_sweep_prunes_errored_jobs_past_the_window(client, caplog):
    """An errored job older than the retention window is deleted with its audio,
    and the destructive delete is logged (#342)."""
    seeded_at = 1_000_000.0
    _seed_job("err-old", status="error", error="boom", last_heartbeat=seeded_at)
    audio = Path(analysis_runtime._get_job_store().get("err-old").audio_path)
    assert audio.exists()

    with caplog.at_level("WARNING"):
        analysis_runtime.prune_errored_jobs(
            retention_days=14, now=seeded_at + 15 * _DAY_SECONDS
        )

    assert analysis_runtime._get_job_store().get("err-old") is None
    assert not audio.exists()
    # The destructive delete logs enough to correlate a vanished take: the id,
    # the reclaimed directory, and when the job errored (its updated_at).
    entry = next(
        rec.getMessage() for rec in caplog.records if "deleted errored job err-old" in rec.message
    )
    assert str(analysis_runtime._get_job_store().jobs_dir / "err-old") in entry
    assert "errored since" in entry
    expected_updated_at = datetime.fromtimestamp(seeded_at, tz=UTC).isoformat()
    assert expected_updated_at in entry


def test_retention_sweep_deletes_at_exactly_the_boundary(client):
    """A job updated exactly N days ago is on the reclaim side of the cutoff."""
    seeded_at = 1_000_000.0
    _seed_job("err-boundary", status="error", error="boom", last_heartbeat=seeded_at)

    analysis_runtime.prune_errored_jobs(
        retention_days=14, now=seeded_at + 14 * _DAY_SECONDS
    )

    assert analysis_runtime._get_job_store().get("err-boundary") is None


def test_retention_sweep_keeps_errored_jobs_inside_the_window(client):
    """A recently errored job stays put — the sweep only reclaims old failures."""
    seeded_at = 1_000_000.0
    _seed_job("err-fresh", status="error", error="boom", last_heartbeat=seeded_at)

    analysis_runtime.prune_errored_jobs(
        retention_days=14, now=seeded_at + 1 * _DAY_SECONDS
    )

    assert analysis_runtime._get_job_store().get("err-fresh") is not None


def test_retention_sweep_never_touches_non_errored_jobs(client):
    """Held/queued/analyzing/done jobs are immune however old they are — only
    ``error`` rows are reclaimed, so the sweep can't eat live or saved audio."""
    seeded_at = 1_000_000.0
    for job_id, status in (
        ("keep-held", "held"),
        ("keep-queued", "queued"),
        ("keep-analyzing", "analyzing"),
        ("keep-done", "done"),
    ):
        _seed_job(job_id, status=status, last_heartbeat=seeded_at)

    analysis_runtime.prune_errored_jobs(
        retention_days=14, now=seeded_at + 999 * _DAY_SECONDS
    )

    store = analysis_runtime._get_job_store()
    for job_id in ("keep-held", "keep-queued", "keep-analyzing", "keep-done"):
        assert store.get(job_id) is not None, job_id


def test_retention_sweep_disabled_when_retention_is_zero(client):
    """retention_days=0 disables the sweep entirely (keep until deleted by hand)."""
    seeded_at = 1_000_000.0
    _seed_job("err-zero", status="error", error="boom", last_heartbeat=seeded_at)

    analysis_runtime.prune_errored_jobs(
        retention_days=0, now=seeded_at + 999 * _DAY_SECONDS
    )

    assert analysis_runtime._get_job_store().get("err-zero") is not None


def test_retention_sweep_partial_rmtree_leaves_trash_for_the_next_sweep(
    client, monkeypatch
):
    """A failed rmtree leaves renamed trash that the next sweep reclaims."""

    seeded_at = 1_000_000.0
    _seed_job("err-locked", status="error", error="boom", last_heartbeat=seeded_at)
    audio = Path(analysis_runtime._get_job_store().get("err-locked").audio_path)
    real_rmtree = shutil.rmtree
    calls = {"n": 0}

    def flaky_rmtree(path, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("simulated EBUSY: file is locked")
        return real_rmtree(path, *args, **kwargs)

    monkeypatch.setattr("vocal_analyzer.storage.jobs.shutil.rmtree", flaky_rmtree)

    store = analysis_runtime._get_job_store()
    jobs_dir = audio.parent.parent

    # First sweep commits the logical delete; the physical cleanup fails
    # after the directory was moved aside as trash.
    analysis_runtime.prune_errored_jobs(retention_days=14, now=seeded_at + 15 * _DAY_SECONDS)
    assert store.get("err-locked") is None
    trash = [p for p in jobs_dir.iterdir() if ".deleting-" in p.name]
    assert len(trash) == 1
    assert (trash[0] / audio.name).exists()

    # The next sweep reclaims the trash.
    analysis_runtime.prune_errored_jobs(retention_days=14, now=seeded_at + 15 * _DAY_SECONDS)
    assert [p for p in jobs_dir.iterdir() if ".deleting-" in p.name] == []


def test_retention_sweep_reads_retention_days_from_config(client, monkeypatch):
    """With no explicit argument the sweep resolves the window from config."""

    monkeypatch.setattr(
        analysis_runtime, "load_config", lambda: UserConfig(errored_job_retention_days=7)
    )
    seeded_at = 1_000_000.0
    _seed_job("err-cfg", status="error", error="boom", last_heartbeat=seeded_at)

    analysis_runtime.prune_errored_jobs(now=seeded_at + 8 * _DAY_SECONDS)

    assert analysis_runtime._get_job_store().get("err-cfg") is None


def test_list_sessions_skips_unreadable_session_and_keeps_the_rest(client):
    """M5: a single corrupt session blob must not 500 the whole session list;
    the readable sessions still come back."""
    _seed_job(
        "good-sess",
        status="done",
        filename="good.wav",
        result={"metrics": [{"key": "f0", "value": 180.0}]},
    )
    # An all-NULL-column (legacy-shaped) row forces the blob fallback; corrupt it.
    _seed_job("bad-sess", status="done", filename="bad.wav", result={})
    _corrupt_job_result("bad-sess")

    resp = client.get("/api/v1/sessions")

    assert resp.status_code == 200
    assert {item["id"] for item in resp.json()["items"]} == {"good-sess"}


def test_status_endpoint_surfaces_watchdog_error(client, monkeypatch):
    """A stuck job is surfaced through the real `/api/v1/jobs/{job_id}` path."""
    _seed_job("http_stuck", status="analyzing", last_heartbeat=100.0)
    analysis_runtime._watchdog_check(now=100.0 + analysis_runtime.WATCHDOG_TIMEOUT_SECONDS + 1)

    resp = client.get("/api/v1/jobs/http_stuck")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "error"
    assert body["error"]["message"] == analysis_runtime.WATCHDOG_STUCK_ERROR_MESSAGE


@pytest.mark.parametrize(
    ("heartbeat_offset", "expected_status"),
    [
        (-1, "error"),  # strictly older than cutoff → stale
        (0, "error"),  # exactly at cutoff → stale (`<=` boundary)
        (+1, "analyzing"),  # strictly newer than cutoff → fresh
    ],
)
def test_watchdog_cutoff_is_inclusive(client, heartbeat_offset, expected_status):
    """Pin the boundary: ``last_heartbeat <= cutoff`` counts as stuck."""
    now = 10_000.0
    cutoff = now - analysis_runtime.WATCHDOG_TIMEOUT_SECONDS
    _seed_job(
        "boundary",
        status="analyzing",
        last_heartbeat=cutoff + heartbeat_offset,
    )

    analysis_runtime._watchdog_check(now=now)

    snapshot = analysis_runtime._get_job_snapshot("boundary")
    assert snapshot is not None
    assert snapshot["status"] == expected_status


def test_watchdog_handles_mixed_state_in_one_pass(client):
    """Mixed-state sweep: two stuck + one progressing + one terminal.

    Pins the sweep's state-machine behaviour: each job is classified
    independently, and a future "simplification" that short-circuits
    on first match (e.g. early return, break-on-flip) would fail here.
    Not a race test — true concurrent-flip races can't be exercised
    without hooking inside the critical section; the atomic design is
    reviewed by inspection of `_watchdog_check`.
    """
    now = 10_000.0
    _seed_job("stuck_a", status="analyzing", last_heartbeat=0.0)
    _seed_job("stuck_b", status="transcribing", last_heartbeat=0.0)
    _seed_job("fresh", status="analyzing", last_heartbeat=now)
    _seed_job(
        "terminal",
        status="done",
        last_heartbeat=0.0,
        completed_at=0.0,
        result={"ok": True},
    )

    analysis_runtime._watchdog_check(now=now)

    assert analysis_runtime._get_job_snapshot("stuck_a")["status"] == "error"
    assert analysis_runtime._get_job_snapshot("stuck_b")["status"] == "error"
    assert analysis_runtime._get_job_snapshot("fresh")["status"] == "analyzing"
    assert analysis_runtime._get_job_snapshot("terminal")["status"] == "done"


def test_watchdog_scan_does_not_read_result_blobs(client, monkeypatch):
    """H1: the sweep is an index-only scan — it never reads a done job's blob.

    Completed sessions dominate the store; opening each result.json per sweep is
    the O(N) hot path this fixes. Only the one stale job the sweep actually flips
    is read (the status-guarded transition re-reads it under the lock).
    """
    now = 10_000.0
    for i in range(3):
        _seed_job(f"done-{i}", status="done", last_heartbeat=0.0, result={"blob": i})
    _seed_job("stale", status="analyzing", last_heartbeat=0.0)

    store = analysis_runtime._get_job_store()
    read_ids: list[str] = []
    original_get = store.get
    monkeypatch.setattr(
        store, "get", lambda job_id: (read_ids.append(job_id), original_get(job_id))[1]
    )

    analysis_runtime._watchdog_check(now=now)

    # No completed blob was opened; only the flipped job was read.
    assert not any(job_id.startswith("done-") for job_id in read_ids)
    assert analysis_runtime._get_job_snapshot("stale")["status"] == "error"


def test_watchdog_does_not_overwrite_job_completed_between_scan_and_flip(client, monkeypatch):
    """H2: a worker that lands ``done`` between scan and flip keeps its result,
    and the lost flip publishes no phantom ``error`` event over SSE/WS."""
    now = 10_000.0
    _seed_job("racer", status="analyzing", last_heartbeat=0.0)
    store = analysis_runtime._get_job_store()

    original_list_active = store.list_active

    def racing_list_active(**kwargs):
        rows = original_list_active(**kwargs)
        # The worker completes the job right after the sweep snapshots it stale.
        store.update("racer", status="done", result={"ok": True})
        return rows

    monkeypatch.setattr(store, "list_active", racing_list_active)

    subscriber = analysis_runtime._event_bus.subscribe("racer")
    try:
        analysis_runtime._watchdog_check(now=now)
    finally:
        analysis_runtime._event_bus.unsubscribe("racer", subscriber)

    job = store.get("racer")
    assert job is not None
    assert job.status == "done"
    assert job.result == {"ok": True}

    # The losing flip must not emit an error event onto a job the client already
    # saw resolve to done: the watchdog transition returns None and stays silent.
    events = []
    while True:
        try:
            events.append(subscriber.get_nowait())
        except queue.Empty:
            break
    assert not any(event.type == "error" for event in events)


def test_expire_jobs_throttles_request_triggered_sweeps(client, monkeypatch):
    """H1: without an explicit ``now``, sweeps are floored to one per interval."""
    monkeypatch.setattr(analysis_runtime, "WATCHDOG_MIN_SWEEP_INTERVAL_SECONDS", 60.0)
    monkeypatch.setattr(analysis_runtime, "_last_watchdog_sweep_monotonic", None)
    calls = 0

    def counting_check(now=None):
        nonlocal calls
        calls += 1

    monkeypatch.setattr(analysis_runtime, "_watchdog_check", counting_check)

    analysis_runtime._expire_jobs()
    analysis_runtime._expire_jobs()
    analysis_runtime._expire_jobs()

    assert calls == 1  # subsequent request-triggered sweeps are throttled out

    # An explicit now= (tests driving a fixed clock) always bypasses the throttle.
    analysis_runtime._expire_jobs(now=123.0)
    analysis_runtime._expire_jobs(now=124.0)
    assert calls == 3


# ── Session persistence + load endpoints ──────────────────────


def _upload_with_analysis(client):
    """Upload a file through the full mocked analysis pipeline, return job_id."""
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        resp = _upload(client)
    assert resp.status_code == 200
    return resp.json()["job_id"]


def test_upload_persists_session(client, tmp_path):
    """A completed upload should write a durable JobStore session."""
    _upload_with_analysis(client)

    sessions_resp = client.get("/api/v1/sessions")
    assert sessions_resp.status_code == 200
    sessions = sessions_resp.json()["items"]
    assert len(sessions) == 1
    assert sessions[0]["filename"] == "voice.wav"

    session_id = sessions[0]["id"]
    session_dir = analysis_runtime._get_job_store().jobs_dir / session_id
    assert session_dir.exists()
    assert (session_dir / "job.json").exists()
    assert (session_dir / "result.json").exists()
    assert any(f.name.startswith("audio") for f in session_dir.iterdir())


def test_get_session_metrics_carry_classification_regardless_of_global_flag(client):
    """Classification is a display decision the CLIENT gates per surface
    (gender-prefs.ts: surface_display override → global default). The web read
    path therefore always attaches it — a surface pinned "on" needs the data
    even while the global default is off. Config isolation comes from the
    client fixture."""
    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]

    before = client.get(f"/api/v1/sessions/{session_id}").json()["result"]["metrics"]
    assert any(m.get("classification") for m in before), "fixture should classify by default"

    assert client.put("/api/v1/config", json={"show_classification": False}).status_code == 200

    after = client.get(f"/api/v1/sessions/{session_id}").json()["result"]["metrics"]
    assert any(m.get("classification") for m in after), (
        "the payload keeps classification when the global flag is off — "
        "showing it is the per-surface client decision"
    )


def test_get_session_metrics_follow_saved_target_overrides(client):
    """Target-band overrides ride the same read-time funnel as the gender
    toggle (the editability keystone): reshaping the pitch target via
    preferences must update targets without reclassifying a saved session. A recompute that
    resolves only the base profile would pass the toggle test and still
    regress this."""
    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]

    def f0_classification():
        metrics = client.get(f"/api/v1/sessions/{session_id}").json()["result"]["metrics"]
        return next(m for m in metrics if m["key"] == "f0")["classification"]

    assert f0_classification() == "feminine"  # fixture median 205 Hz, band 165-255

    resp = client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 220, "high": 280}}},
    )
    assert resp.status_code == 200

    # 205 Hz stays feminine in the reference overlay but falls below the personal target.
    assert f0_classification() == "feminine"
    served = client.get(f"/api/v1/sessions/{session_id}").json()["result"]
    assert served["targets"]["pitch"] == {"low": 220, "high": 280}


def test_job_result_includes_resolved_targets(client):
    """The fresh-analysis blob must carry ``targets`` itself: GET /jobs/{id}
    serves the stored result verbatim (no read-time refresh), and the Studio
    verdict + bay meters render from it right after an upload — losing this
    field silently downgrades the verdict to the generic sentence."""
    job_id = _upload_with_analysis(client)

    resp = client.get(f"/api/v1/jobs/{job_id}")
    assert resp.status_code == 200
    targets = resp.json()["result"]["targets"]
    assert set(targets) == {"pitch", "resonance", "expressiveness"}
    assert targets["pitch"] == {"low": 165.0, "high": 255.0}  # base feminine band
    assert targets["expressiveness"] == {"low": 3.0, "high": 6.0}


def test_job_result_includes_expressiveness_override(client):
    resp = client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"expressiveness": {"low": 2.5, "high": 5.5}}},
    )
    assert resp.status_code == 200

    job_id = _upload_with_analysis(client)

    targets = client.get(f"/api/v1/jobs/{job_id}").json()["result"]["targets"]
    assert targets["expressiveness"] == {"low": 2.5, "high": 5.5}


def test_target_band_none_for_tracking_only_profile():
    """The tracking-only profile targets nothing, so per-result ``targets``
    serve None per metric — the JS side treats that as "no verdict deltas,
    no meters" rather than inventing a band."""

    profile = get_profile("custom_tracking_only")
    assert presentation.target_band(profile, PITCH_METRIC) is None
    assert presentation.target_band(profile, RESONANCE_METRIC) is None


def test_get_session_targets_follow_saved_overrides(client):
    """The result payload carries the resolved target bands (``targets``) the
    Studio verdict and bay meters measure deltas against, and a preferences
    edit reaches already-saved sessions at read time like the other display
    decisions."""
    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]

    before = client.get(f"/api/v1/sessions/{session_id}").json()["result"]["targets"]
    # Same key set the session *list* serves — the Studio compare view reads
    # per-session targets, so expressiveness must be present here too.
    assert set(before) == {"pitch", "resonance", "expressiveness"}
    assert before["pitch"] == {"low": 165.0, "high": 255.0}  # base feminine band

    resp = client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 145, "high": 175}}},
    )
    assert resp.status_code == 200

    after = client.get(f"/api/v1/sessions/{session_id}").json()["result"]["targets"]
    assert after["pitch"] == {"low": 145.0, "high": 175.0}


def test_get_session_summary_rebuilds_through_the_live_profile(client):
    """PR #344 rebuilt metrics + evidence_status through the live profile, but
    the stored summary paragraph baked the analysis-time classification
    language. Reading a session now recomputes the summary through the SAME
    live profile. Personal target overrides now preserve reference classes (#517)."""
    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]

    def summary():
        return client.get(f"/api/v1/sessions/{session_id}").json()["result"]["summary"]

    # Fixture median 205 Hz sits in the base feminine band (165-255), so the
    # analysis-time summary names the feminine-labeled reference band.
    assert "feminine-labeled reference band" in summary()

    # Move the personal target without changing the reference classification.
    resp = client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 220, "high": 280}}},
    )
    assert resp.status_code == 200

    after = summary()
    assert "feminine-labeled reference band" in after
    # Summary and metric payload retain the same immutable reference classification.
    metrics = client.get(f"/api/v1/sessions/{session_id}").json()["result"]["metrics"]
    assert next(m for m in metrics if m["key"] == "f0")["classification"] == "feminine"


def test_get_job_summary_is_the_at_analysis_time_payload(client):
    """The raw job view serves the AT-ANALYSIS-TIME payload verbatim — an
    in-flight run shows the result THIS run produced, not a retro-edited one.
    Unlike GET /sessions/{id}, a later preference change must NOT rewrite the
    job's summary (the intentional split noted in _get_job_response, #346)."""
    job_id = _upload_with_analysis(client)

    def job_summary():
        return client.get(f"/api/v1/jobs/{job_id}").json()["result"]["summary"]

    before = job_summary()

    resp = client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 220, "high": 280}}},
    )
    assert resp.status_code == 200

    # The session read of the SAME result rebuilds its summary through the
    # override (covered by the sibling test); the job view does not — it serves
    # the stored payload verbatim, so an override never rewrites it.
    assert job_summary() == before, "the job view is served verbatim, not rebuilt"


def test_get_session_refreshes_evidence_status_too(client):
    """The recompute must replace evidence_status alongside metrics — a
    stored sentinel value must not leak through a successful rebuild."""
    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]

    store = analysis_runtime._get_job_store()
    tampered = dict(store.get(session_id).result)
    tampered["evidence_status"] = {"sentinel": True}
    store.update(session_id, result=tampered)

    served = client.get(f"/api/v1/sessions/{session_id}").json()["result"]
    assert served["evidence_status"] != {"sentinel": True}
    assert served["evidence_status"]  # rebuilt, not blanked


def test_get_session_serves_stored_metrics_when_analysis_wont_rehydrate(client):
    """A legacy/malformed stored analysis must degrade to the stored metric
    payloads (frozen display), never a 500 on the session view."""
    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]

    store = analysis_runtime._get_job_store()
    broken = dict(store.get(session_id).result)
    broken["analysis"] = {"not": "an analysis payload"}
    sentinel = [{"key": "f0", "value": 180.0, "classification": "stored-as-is"}]
    broken["metrics"] = sentinel
    store.update(session_id, result=broken)

    resp = client.get(f"/api/v1/sessions/{session_id}")
    assert resp.status_code == 200
    assert resp.json()["result"]["metrics"] == sentinel


def test_get_session_survives_display_pipeline_surprises(client, monkeypatch, caplog):
    """The recompute's fallback contract is "never fail the session view":
    even an exception type nobody anticipated (here AttributeError from the
    display pipeline) must degrade to the stored payloads, not a 500 — and the
    deliberate stale fallback must be LOUD in logs (error, not a warning):
    every read of the session is now serving data the current preferences no
    longer describe."""

    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]
    stored_metrics = client.get(f"/api/v1/sessions/{session_id}").json()["result"]["metrics"]

    def _boom(*_args, **_kwargs):
        raise AttributeError("display pipeline surprise")

    monkeypatch.setattr(presentation, "build_metric_displays", _boom)

    with caplog.at_level(logging.ERROR, logger=results_view.logger.name):
        resp = client.get(f"/api/v1/sessions/{session_id}")
    assert resp.status_code == 200
    assert resp.json()["result"]["metrics"] == stored_metrics
    assert any(
        rec.levelno == logging.ERROR and "would not rebuild through the live profile" in rec.message
        for rec in caplog.records
    ), "the stale fallback must log at ERROR severity"


def test_get_session_summary_failure_keeps_the_rebuilt_metrics(client, monkeypatch, caplog):
    """The summary rebuild is nested in its own try: prose is decoration next
    to the metrics, so a summary defect must fall back to the STORED summary
    only (with a warning) — it must not discard the successfully rebuilt
    metrics/evidence/targets and silently serve the fully stale payload."""

    _upload_with_analysis(client)
    session_id = _session_items(client)[0]["id"]

    # Move the personal target so the rebuilt target state differs from storage.
    resp = client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 220, "high": 280}}},
    )
    assert resp.status_code == 200

    stored_summary = analysis_runtime._get_job_store().get(session_id).result["summary"]

    def _boom(*_args, **_kwargs):
        raise RuntimeError("summary prose surprise")

    monkeypatch.setattr(presentation, "generate_summary", _boom)

    with caplog.at_level(logging.WARNING, logger=results_view.logger.name):
        served = client.get(f"/api/v1/sessions/{session_id}").json()["result"]

    # Metrics still rebuilt through the live override — not the stale payload.
    f0 = next(m for m in served["metrics"] if m["key"] == "f0")
    assert f0["classification"] == "feminine"
    assert f0["extras"]["target_state"] == "below"
    assert served["targets"]["pitch"] == {"low": 220.0, "high": 280.0}
    # Only the summary degraded, to the stored paragraph.
    assert served["summary"] == stored_summary
    assert any("live-profile summary rebuild failed" in rec.message for rec in caplog.records), (
        "the summary-only fallback must be logged"
    )


def test_get_session_audio_returns_file(client, tmp_path):
    """GET /api/v1/sessions/{id}/audio should serve the stored audio bytes."""
    _upload_with_analysis(client)

    sessions = _session_items(client)
    session_id = sessions[0]["id"]

    resp = client.get(f"/api/v1/sessions/{session_id}/audio")
    assert resp.status_code == 200
    assert len(resp.content) > 0
    # Inline disposition: Chromium refuses to play media served as an
    # attachment, which silently killed history playback (UX review F2).
    assert resp.headers["content-disposition"].startswith("inline")

    head_resp = client.head(f"/api/v1/sessions/{session_id}/audio")
    assert head_resp.status_code == 200
    assert head_resp.content == b""
    assert head_resp.headers["content-length"] == str(len(resp.content))


def test_get_session_audio_not_found(client):
    resp = client.get("/api/v1/sessions/nonexistent-id-12345/audio")
    assert resp.status_code == 404

    head_resp = client.head("/api/v1/sessions/nonexistent-id-12345/audio")
    assert head_resp.status_code == 404


def test_get_session_wraps_corrupt_result(client):
    _seed_job("session-1", status="done", result={"analysis": {}})
    _corrupt_job_result("session-1")

    resp = client.get("/api/v1/sessions/session-1")

    assert resp.status_code == 500
    assert resp.json()["code"] == "session_read_failed"


def test_get_session_wraps_value_error_from_store(client, monkeypatch):
    """A ValueError from the job store must return the structured envelope.

    The session routes historically caught only OSError/JSONDecodeError here,
    so a ValueError leaked as an unstructured 500 while every sibling job
    route returned ``session_read_failed``/``job_read_failed``.
    """

    def _raise(job_id: str) -> None:
        raise ValueError("corrupt row")

    monkeypatch.setattr(analysis_runtime._get_job_store(), "get", _raise)

    resp = client.get("/api/v1/sessions/session-1")
    assert resp.status_code == 500
    assert resp.json()["code"] == "session_read_failed"

    audio_resp = client.get("/api/v1/sessions/session-1/audio")
    assert audio_resp.status_code == 500
    assert audio_resp.json()["code"] == "session_read_failed"


def test_rerun_session_creates_new_session(client):
    """Re-running a session should create a second session from the same audio."""
    _upload_with_analysis(client)

    sessions_before = _session_items(client)
    assert len(sessions_before) == 1
    original_id = sessions_before[0]["id"]

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                return_value=[],
            )
        )
        resp = client.post(
            f"/api/v1/sessions/{original_id}/jobs",
            data={"pitch_ceiling": "800"},
        )

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    status_resp = client.get(f"/api/v1/jobs/{job_id}")
    assert status_resp.json()["status"] == "done"

    sessions_after = _session_items(client)
    assert len(sessions_after) == 2
    ids = {s["id"] for s in sessions_after}
    assert original_id in ids
    assert len(ids) == 2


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


def test_delete_session_removes_record_and_files(client, tmp_path):
    """DELETE /api/v1/sessions/{id} should remove the session record and files."""
    _upload_with_analysis(client)

    sessions = _session_items(client)
    assert len(sessions) == 1
    session_id = sessions[0]["id"]
    session_dir = analysis_runtime._get_job_store().jobs_dir / session_id
    assert session_dir.exists()

    resp = client.delete(f"/api/v1/sessions/{session_id}")
    assert resp.status_code == 204

    assert _session_items(client) == []
    assert not session_dir.exists()


def test_delete_session_not_found(client):
    resp = client.delete("/api/v1/sessions/nonexistent-id-12345")
    assert resp.status_code == 404


def test_delete_session_wraps_corrupt_result(client):
    _seed_job("session-1", status="done", result={"analysis": {}})
    _corrupt_job_result("session-1")

    resp = client.delete("/api/v1/sessions/session-1")

    assert resp.status_code == 500
    assert resp.json()["code"] == "session_read_failed"


def test_delete_session_retains_row_when_the_database_write_fails(
    client,
    monkeypatch,
):
    """A row-delete failure retains the session fully intact for retry."""
    _upload_with_analysis(client)
    sessions = _session_items(client)
    assert len(sessions) == 1
    session_id = sessions[0]["id"]

    store = analysis_runtime._get_job_store()

    def failing_delete(job_id: str) -> bool:
        raise sqlite3.OperationalError("simulated locked database")

    monkeypatch.setattr(store, "delete", failing_delete)

    resp = client.delete(f"/api/v1/sessions/{session_id}")
    assert resp.status_code == 500
    body = resp.json()
    assert body["code"] == "session_delete_failed"
    assert body["message"] == (
        "Session could not be deleted because the session index is "
        "temporarily unavailable; the session was retained so you can retry."
    )
    assert [item["id"] for item in _session_items(client)] == [session_id]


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


def test_recordings_play_after_the_data_folder_is_copied_to_a_new_path(
    client, tmp_path, monkeypatch
):
    """A data folder copied to another path keeps every session's recording (#774)."""
    _upload_with_analysis(client)
    # Rows written by older versions hold the absolute path under the old folder.
    _seed_job("legacy-session", status="done", filename="old.wav", result={})
    recordings = {
        item["id"]: client.get(f"/api/v1/sessions/{item['id']}/audio").content
        for item in _session_items(client)
    }
    assert len(recordings) == 2

    old_root = analysis_runtime._get_job_store().root
    new_root = tmp_path / "moved-data"
    shutil.copytree(old_root, new_root)
    shutil.rmtree(old_root)
    monkeypatch.setattr(analysis_runtime, "_job_store", JobStore(new_root))

    items = _session_items(client)
    assert {item["id"]: item["has_audio"] for item in items} == dict.fromkeys(recordings, True)
    for session_id, content in recordings.items():
        resp = client.get(f"/api/v1/sessions/{session_id}/audio")
        assert resp.status_code == 200
        assert resp.content == content
        assert client.get(f"/api/v1/sessions/{session_id}").json()["has_audio"] is True


# --- Goal profile -------------------------------------------------------------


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
    assert payload["default_profile"] == "feminine_reference"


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

    # Androgynous targets the (narrow) androgynous band — its own label lookup.
    androgynous = by_key["androgynous_reference"]["target_bands"]
    assert androgynous["pitch"] == {"low": 155.0, "high": 165.0}
    assert androgynous["resonance"] == {"low": 1100.0, "high": 1175.0}
    assert androgynous["expressiveness"] == {"low": 3.0, "high": 6.0}

    # A tracking-only profile targets nothing → no editable bands.
    assert by_key["custom_tracking_only"]["target_bands"] == {}


def test_upload_rejects_unknown_goal_profile(client):
    resp = client.post(
        "/api/v1/jobs",
        files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        data={"goal_profile": "bogus"},
    )
    assert resp.status_code == 422
    assert "Unknown voice goal profile" in resp.json()["error"]
    assert "bogus" in resp.json()["error"]


def test_web_payload_carries_f0_tilt_coherence_when_present(client):
    """End-to-end: f0_tilt_coherence flows through to the web result blob."""

    fake_result = _FakeAnalysisResult()
    fake_result._result.f0_tilt_coherence = F0TiltCoherence(score=0.82, classification="matched")

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(
            patch(
                WEB_RUN_WORKSPACE_ANALYSIS,
                return_value=fake_result,
            )
        )
        stack.enter_context(patch(WEB_EXTRACT_TIMELINE, return_value=_FakeTimeline()))
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="ok"))
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=WhisperNotAvailableError("not installed"),
            )
        )
        upload = client.post(
            "/api/v1/jobs",
            files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        )

    assert upload.status_code == 200
    job_id = upload.json()["job_id"]
    result_resp = client.get(f"/api/v1/jobs/{job_id}")
    assert result_resp.status_code == 200
    blob = result_resp.json()["result"]
    # Raw analysis payload carries the coherence record
    assert blob["analysis"]["f0_tilt_coherence"]["classification"] == "matched"
    # Tile is present in the metric_displays array
    coherence_tiles = [m for m in blob["metrics"] if m.get("key") == "f0_tilt_coherence"]
    assert len(coherence_tiles) == 1
    assert coherence_tiles[0]["formatted_value"] == "matched (0.82)"


def test_upload_threads_goal_profile_to_analysis_config(client):
    """End-to-end: a goal_profile form value must reach analyze_sound's config."""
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
                "vocal_analyzer.engine.transcription.transcribe_audio",
                side_effect=WhisperNotAvailableError("not installed"),
            )
        )
        resp = client.post(
            "/api/v1/jobs",
            files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
            data={"goal_profile": "masculine_reference"},
        )

    assert resp.status_code == 200
    assert captured["goal_profile"] == "masculine_reference"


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
        *, attempt,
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


# ── LTAS payload tests ────────────────────────────────────────────────


def test_upload_payload_carries_ltas_fields_in_voice_quality(client):
    """When the analyzer produces LTAS fields, the web payload exposes
    them under analysis.voice_quality and as SECONDARY tile entries in
    metric_displays."""
    fake_result = _FakeAnalysisResult().with_voice_quality_and_ltas()
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, return_value=fake_result))
        resp = _upload(client)

    job_id = resp.json()["job_id"]
    payload = client.get(f"/api/v1/jobs/{job_id}").json()["result"]

    voice_quality_payload = payload["analysis"]["voice_quality"]
    assert voice_quality_payload["alpha_ratio_db"] == -12.4
    assert voice_quality_payload["hammarberg_index_db"] == 18.7
    assert voice_quality_payload["spectral_slope_db_per_oct"] == -7.3

    metric_keys = {m["key"] for m in payload["metrics"]}
    assert {"alpha_ratio", "hammarberg_index", "spectral_slope"} <= metric_keys


def test_upload_payload_carries_perturbation_fields_in_voice_quality(client):
    """When the analyzer produces jitter/shimmer, the web payload exposes
    them under analysis.voice_quality and as descriptive tile entries."""
    fake_result = _FakeAnalysisResult().with_voice_quality_and_perturbation()
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, return_value=fake_result))
        resp = _upload(client)

    job_id = resp.json()["job_id"]
    payload = client.get(f"/api/v1/jobs/{job_id}").json()["result"]

    voice_quality_payload = payload["analysis"]["voice_quality"]
    assert voice_quality_payload["jitter_local_percent"] == 0.42
    assert voice_quality_payload["shimmer_local_percent"] == 3.25

    metric_keys = {m["key"] for m in payload["metrics"]}
    assert {"jitter_local", "shimmer_local"} <= metric_keys


def test_upload_payload_carries_sibilant_fields(client):
    """When the analyzer produces heuristic sibilants, the web payload
    exposes the raw result, metric display tile, detail rows, and evidence."""
    fake_result = _FakeAnalysisResult().with_sibilants()
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, return_value=fake_result))
        resp = _upload(client)

    job_id = resp.json()["job_id"]
    payload = client.get(f"/api/v1/jobs/{job_id}").json()["result"]

    sibilants_payload = payload["analysis"]["sibilants"]
    assert sibilants_payload == {
        "center_of_gravity_hz": 7234.5,
        "spread_hz": 918.2,
        "skewness": 0.31,
        "kurtosis": 2.84,
        "segment_count": 4,
        "total_duration_s": 0.32,
        "method": "energy",
    }

    metric_keys = {m["key"] for m in payload["metrics"]}
    assert {
        "sibilant_cog",
        "sibilant_spread",
        "sibilant_skewness",
        "sibilant_kurtosis",
    } <= metric_keys
    cog_metric = next(m for m in payload["metrics"] if m["key"] == "sibilant_cog")
    assert cog_metric["category"] == "secondary"
    assert cog_metric["classification"] == ""
    assert cog_metric["extras"]["confidence"] == "moderate"
    assert cog_metric["extras"]["confidence_reasons"] == ["heuristic_detector"]
    assert payload["metric_evidence"]["sibilants"] == {
        "confidence": "moderate",
        "reasons": ["heuristic_detector"],
    }


def test_upload_payload_carries_word_gated_sibilant_fields(client):
    """A word_gated analysis surfaces method=word_gated and high confidence."""
    fake_result = _FakeAnalysisResult().with_word_gated_sibilants()
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, return_value=fake_result))
        resp = _upload(client, sibilant_method="word_gated")

    job_id = resp.json()["job_id"]
    payload = client.get(f"/api/v1/jobs/{job_id}").json()["result"]

    sibilants_payload = payload["analysis"]["sibilants"]
    assert sibilants_payload["method"] == "word_gated"
    cog_metric = next(m for m in payload["metrics"] if m["key"] == "sibilant_cog")
    assert cog_metric["extras"]["confidence"] == "high"
    assert cog_metric["extras"]["confidence_reasons"] == ["word_gated"]
    assert payload["metric_evidence"]["sibilants"] == {
        "confidence": "high",
        "reasons": ["word_gated"],
    }


def test_upload_word_gated_threads_transcript_segments_to_analyzer(client):
    """When sibilant_method=word_gated, transcribe runs before analyze
    and the segments flow through to analyze_sound."""

    captured: dict = {}

    stub_transcript = SimpleNamespace(
        full_text="sass cat",
        segments=[
            SimpleNamespace(text="sass", start=0.0, end=0.3),
            SimpleNamespace(text="cat", start=0.4, end=0.6),
        ],
        model_name="base",
        vowel_formants=[],
        to_dict=lambda: {
            "full_text": "sass cat",
            "segments": [
                {"text": "sass", "start": 0.0, "end": 0.3},
                {"text": "cat", "start": 0.4, "end": 0.6},
            ],
            "model_name": "base",
            "vowel_formants": [],
        },
    )

    def fake_analyze_sound(
        sound, *, config, transcript_segments=None, speaker_similarity_outcome=None,
    ):
        captured["sibilant_method"] = config.sibilant_method
        captured["segments_text"] = [seg.text for seg in (transcript_segments or [])]
        return _FakeAnalysisResult().with_word_gated_sibilants()

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, side_effect=fake_analyze_sound))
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
        resp = _upload(client, sibilant_method="word_gated")

    assert resp.status_code == 200
    assert captured["sibilant_method"] == "word_gated"
    assert captured["segments_text"] == ["sass", "cat"]


def test_upload_web_pipeline_reuses_prepared_workspace(client):
    captured: dict[str, object] = {}
    formant_obj = object()
    workspace = SimpleNamespace(
        sound=object(),
        audio_info=SimpleNamespace(sample_rate=44_100),
        selected_formant_ceiling_hz=5250.0,
        formant_analysis=SimpleNamespace(formant=formant_obj),
    )
    transcript = SimpleNamespace(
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

    def fake_analyze_sound(
        workspace_arg, *, config, transcript_segments=None, speaker_similarity_outcome=None,
    ):
        captured["analysis_workspace"] = workspace_arg
        captured["segments"] = transcript_segments
        return _FakeAnalysisResult()

    def fake_extract_timeline(workspace_arg):
        captured["timeline_workspace"] = workspace_arg
        return _FakeTimeline()

    def fake_extract_segment_formants(*_args, **kwargs):
        captured["segment_formant_obj"] = kwargs.get("formant_obj")
        return []

    with ExitStack() as stack:
        stack.enter_context(patch(f"{WEB_RUNTIME}.load_audio", return_value=object()))
        stack.enter_context(
            patch(
                "vocal_analyzer.pipeline.prepare_analysis_workspace",
                return_value=workspace,
            )
        )
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, side_effect=fake_analyze_sound))
        stack.enter_context(
            patch(
                WEB_EXTRACT_TIMELINE,
                side_effect=fake_extract_timeline,
            )
        )
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                return_value=transcript,
            )
        )
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                side_effect=fake_extract_segment_formants,
            )
        )
        stack.enter_context(patch(f"{PRESENTATION}.generate_summary", return_value="Looks good."))

        resp = _upload(client)

    assert resp.status_code == 200
    assert captured["analysis_workspace"] is workspace
    assert captured["timeline_workspace"] is workspace
    assert captured["segments"] == transcript.segments
    assert captured["segment_formant_obj"] is formant_obj


def test_upload_payload_omits_sibilant_fields_when_absent(client):
    """Absent sibilants should not create empty dashboard placeholders."""
    fake_result = _FakeAnalysisResult()
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, return_value=fake_result))
        resp = _upload(client)

    job_id = resp.json()["job_id"]
    payload = client.get(f"/api/v1/jobs/{job_id}").json()["result"]

    assert "sibilants" not in payload["analysis"]
    metric_keys = {m["key"] for m in payload["metrics"]}
    assert metric_keys.isdisjoint(
        {
            "sibilant_cog",
            "sibilant_spread",
            "sibilant_skewness",
            "sibilant_kurtosis",
        }
    )


def test_upload_surfaces_segment_formants_failure_distinct_status(client):
    """A post-analysis segment-formants crash must not poison the dashboard.

    extract_segment_formants runs in Phase B (after analyze_sound) and
    is guarded by its own try/except. A crash should surface a distinct
    transcript_status message so the user understands the transcript is
    unavailable for segment-level reasons (not the whisper stage
    itself), while the primary analysis still lands.
    """
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.transcription.transcribe_audio",
                return_value=SimpleNamespace(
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
                ),
            )
        )
        stack.enter_context(
            patch(
                "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                side_effect=RuntimeError("formant shape mismatch"),
            )
        )
        resp = _upload(client)

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]
    payload = client.get(f"/api/v1/jobs/{job_id}").json()["result"]

    assert payload["transcript_status"] == {
        "state": "error",
        "message": (
            "Segment-level formants failed, so these results do not include transcript data."
        ),
    }
    # Primary analysis still landed.
    assert payload["analysis"] is not None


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


def test_upload_payload_includes_ltas_unavailable_in_voice_quality_evidence(client):
    """When LTAS is missing but voice_quality is otherwise present, the
    voice_quality evidence reasons include the ltas_unavailable token
    so the dashboard can surface why the LTAS tiles are absent."""
    fake_result = _FakeAnalysisResult().with_voice_quality_no_ltas()
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        stack.enter_context(patch(WEB_RUN_WORKSPACE_ANALYSIS, return_value=fake_result))
        resp = _upload(client)

    job_id = resp.json()["job_id"]
    payload = client.get(f"/api/v1/jobs/{job_id}").json()["result"]

    voice_quality_payload = payload["analysis"]["voice_quality"]
    assert "alpha_ratio_db" not in voice_quality_payload
    assert "hammarberg_index_db" not in voice_quality_payload
    assert "spectral_slope_db_per_oct" not in voice_quality_payload

    metric_keys = {m["key"] for m in payload["metrics"]}
    assert metric_keys.isdisjoint({"alpha_ratio", "hammarberg_index", "spectral_slope"})

    assert "ltas_unavailable" in payload["metric_evidence"]["voice_quality"]["reasons"]
    # The coherence evidence inherits voice_quality reasons via
    # _build_metric_evidence's union; the web payload exposes the same
    # token under f0_tilt_coherence so a downstream UI can show that
    # the coherence summary was computed without LTAS context.
    assert "ltas_unavailable" in payload["metric_evidence"]["f0_tilt_coherence"]["reasons"]


def test_patch_preferences_persists_override(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    resp = client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 145, "high": 175, "anchor": 160}}},
    )
    assert resp.status_code == 200
    assert resp.json()["target_overrides"]["pitch"]["high"] == 175.0
    assert load_preferences(path).target_overrides["pitch"].low == 145.0


@pytest.mark.skipif(
    os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions enforced"
)
def test_patch_preferences_on_unreadable_file_is_refused(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    path.write_text('{"target_overrides": {}}\n', encoding="utf-8")
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    path.chmod(0o000)
    try:
        resp = client.patch(
            "/api/v1/preferences",
            json={"target_overrides": {"pitch": {"low": 145, "high": 175}}},
        )
    finally:
        path.chmod(0o644)

    assert resp.status_code == 500
    assert resp.json()["code"] == "preferences_save_failed"
    assert path.read_text(encoding="utf-8") == '{"target_overrides": {}}\n'


def test_get_preferences_with_invalid_utf8_returns_defaults(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    path.write_bytes(b'{"target_overrides": "\xff"}')
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)

    resp = client.get("/api/v1/preferences")

    assert resp.status_code == 200
    assert resp.json()["target_overrides"] == {}


def test_patch_preferences_clears_override_with_null(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 145, "high": 175}}},
    )
    resp = client.patch("/api/v1/preferences", json={"target_overrides": {"pitch": None}})
    assert resp.status_code == 200
    assert "pitch" not in resp.json()["target_overrides"]


def test_patch_preferences_persists_surface_display_override(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    resp = client.patch(
        "/api/v1/preferences",
        json={"surface_display": {"studio": {"gender_coding": "off"}}},
    )
    assert resp.status_code == 200
    assert resp.json()["surface_display"]["studio"]["gender_coding"] == "off"
    assert load_preferences(path).surface_display["studio"].gender_coding == "off"


def test_patch_preferences_surface_display_merges_per_field(client, tmp_path, monkeypatch):
    """A PATCH that names one surface_display field must not reset the others:
    gender-coding writes (gender-prefs.ts) and feedback-mode writes
    (practice.ts) are independent controls that share the storage object."""

    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    # Seed both fields on the practice surface.
    client.patch(
        "/api/v1/preferences",
        json={"surface_display": {"practice": {"gender_coding": "on", "feedback_mode": "blind"}}},
    )
    # A gender-coding-only patch keeps the stored feedback_mode…
    resp = client.patch(
        "/api/v1/preferences",
        json={"surface_display": {"practice": {"gender_coding": "inherit"}}},
    )
    assert resp.status_code == 200
    practice = resp.json()["surface_display"]["practice"]
    assert practice["gender_coding"] == "inherit"
    assert practice["feedback_mode"] == "blind"
    # …and a feedback-mode-only patch keeps the stored gender_coding.
    resp = client.patch(
        "/api/v1/preferences",
        json={"surface_display": {"practice": {"feedback_mode": "glance"}}},
    )
    practice = resp.json()["surface_display"]["practice"]
    assert practice["gender_coding"] == "inherit"
    assert practice["feedback_mode"] == "glance"
    stored = load_preferences(path).surface_display["practice"]
    assert stored.gender_coding == "inherit"
    assert stored.feedback_mode == "glance"


def test_patch_preferences_clears_surface_display_with_null(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    client.patch(
        "/api/v1/preferences",
        json={"surface_display": {"home": {"gender_coding": "on"}}},
    )
    resp = client.patch("/api/v1/preferences", json={"surface_display": {"home": None}})
    assert resp.status_code == 200
    assert "home" not in resp.json()["surface_display"]


def test_ui_catalog_endpoint_lists_surfaces(client):
    resp = client.get("/api/v1/ui/catalog")
    assert resp.status_code == 200
    body = resp.json()
    assert {s["surface"] for s in body["surfaces"]} == {"home", "studio", "practice"}
    assert any(f["key"] == "formant_dispersion" for f in body["fields"])


def test_patch_preferences_accepts_legal_layout(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path",
        lambda: tmp_path / "preferences.json",
    )
    resp = client.patch(
        "/api/v1/preferences",
        json={
            "layout": {
                "studio": [
                    {"id": "verdict", "type": "verdict"},
                    {"id": "bay", "type": "patch_bay", "fields": ["formant_dispersion"]},
                ]
            }
        },
    )
    assert resp.status_code == 200
    assert resp.json()["layout"]["studio"][1]["type"] == "patch_bay"


def test_patch_preferences_persists_display(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    resp = client.patch(
        "/api/v1/preferences",
        json={"display": {"resonance_unit": "vtl_cm", "default_timeline_zoom": "full"}},
    )
    assert resp.status_code == 200
    assert resp.json()["display"]["resonance_unit"] == "vtl_cm"
    assert load_preferences(path).display.default_timeline_zoom == "full"


def test_patch_preferences_merges_display_per_field(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    save_preferences(
        Preferences(display=DisplayPrefs(resonance_unit="vtl_cm", default_timeline_zoom="full")),
        path,
    )
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)

    resp = client.patch(
        "/api/v1/preferences",
        json={"display": {"resonance_unit": "dispersion_hz"}},
    )

    assert resp.status_code == 200
    assert resp.json()["display"] == {
        "resonance_unit": "dispersion_hz",
        "default_timeline_zoom": "full",
    }
    assert load_preferences(path).display.default_timeline_zoom == "full"


@pytest.mark.parametrize("field", ["resonance_unit", "default_timeline_zoom"])
def test_patch_preferences_rejects_explicit_null_display_field(
    client, tmp_path, monkeypatch, field
):
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path",
        lambda: tmp_path / "preferences.json",
    )

    resp = client.patch("/api/v1/preferences", json={"display": {field: None}})

    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_failed"


def test_get_preferences_keeps_complete_display_wire_shape(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path",
        lambda: tmp_path / "preferences.json",
    )

    resp = client.get("/api/v1/preferences")

    assert resp.status_code == 200
    assert resp.json()["display"] == {
        "resonance_unit": "dispersion_hz",
        "default_timeline_zoom": "phrase",
    }


def test_patch_preferences_rejects_a_stale_entity_tag(client, tmp_path, monkeypatch):
    """Two tabs read the same preferences; the first PATCH wins and the second,
    still holding the first read's ETag, gets 409 and writes nothing."""

    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    tab_a = client.get("/api/v1/preferences").headers["ETag"]
    tab_b = client.get("/api/v1/preferences").headers["ETag"]
    assert tab_a == tab_b

    first = client.patch(
        "/api/v1/preferences",
        json={"display": {"resonance_unit": "vtl_cm"}},
        headers={"If-Match": tab_a},
    )
    assert first.status_code == 200
    assert first.headers["ETag"] != tab_a

    stale = client.patch(
        "/api/v1/preferences",
        json={"display": {"default_timeline_zoom": "full"}},
        headers={"If-Match": tab_b},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "preferences_conflict"
    stored = load_preferences(path).display
    assert (stored.resonance_unit, stored.default_timeline_zoom) == ("vtl_cm", "phrase")


def test_patch_preferences_accepts_the_entity_tag_of_its_own_write(client, tmp_path, monkeypatch):
    """The ETag a PATCH returns matches what GET returns next, so a tab can keep
    saving without reading in between."""
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path",
        lambda: tmp_path / "preferences.json",
    )
    initial = client.get("/api/v1/preferences").headers["ETag"]
    first = client.patch(
        "/api/v1/preferences",
        json={"target_overrides": {"pitch": {"low": 145, "high": 175}}},
        headers={"If-Match": initial},
    )
    assert client.get("/api/v1/preferences").headers["ETag"] == first.headers["ETag"]

    second = client.patch(
        "/api/v1/preferences",
        json={"display": {"default_timeline_zoom": "full"}},
        headers={"If-Match": first.headers["ETag"]},
    )

    assert second.status_code == 200
    assert second.json()["target_overrides"]["pitch"] == {"low": 145.0, "high": 175.0}
    assert second.json()["display"]["default_timeline_zoom"] == "full"


def test_patch_preferences_without_if_match_merges_as_before(client, tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr("vocal_analyzer.web.preferences.get_preferences_path", lambda: path)
    client.patch("/api/v1/preferences", json={"display": {"resonance_unit": "vtl_cm"}})

    resp = client.patch("/api/v1/preferences", json={"display": {"default_timeline_zoom": "full"}})

    assert resp.status_code == 200
    assert resp.json()["display"] == {"resonance_unit": "vtl_cm", "default_timeline_zoom": "full"}


def test_effective_profile_applies_overrides_and_always_classifies(monkeypatch):
    """The display keystone: saved overrides reach the resolved profile
    build_metric_displays renders from — and classification stays available
    even with the global flag off (per-surface display gating lives in the
    client, not the payload)."""


    monkeypatch.setattr(results_view, "load_config", lambda: UserConfig(show_classification=False))
    monkeypatch.setattr(
        results_view,
        "load_preferences",
        lambda: Preferences(
            target_overrides={RESONANCE_METRIC: TargetOverride(low=1200.0, high=1400.0)}
        ),
    )
    result = SimpleNamespace(goal_profile="feminine_reference")
    profile = results_view._effective_profile_for_result(result)

    # The override reshaped the resonance target band...
    assert profile.target_bands[RESONANCE_METRIC].low == 1200.0
    assert profile.target_bands[RESONANCE_METRIC].high == 1400.0
    # ...and the classify set survives the global off-flag.
    assert profile.classify_metrics == get_profile("feminine_reference").classify_metrics


def test_effective_profile_is_behavior_preserving_by_default(monkeypatch):


    monkeypatch.setattr(results_view, "load_config", lambda: UserConfig())
    monkeypatch.setattr(results_view, "load_preferences", Preferences)
    result = SimpleNamespace(goal_profile="feminine_reference")
    profile = results_view._effective_profile_for_result(result)

    base = get_profile("feminine_reference")
    assert profile.classify_metrics == base.classify_metrics
    assert dict(profile.metric_targets) == dict(base.metric_targets)


def test_practice_records_api_roundtrip(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 134.0,
            "percent_in_target": 68.0,
            "exercise": "pitch-slides",
            "exercise_id": "pitch-glide",
            "exercise_adherence": 75,
            "median_pitch_hz": 158.0,
            "target_low": 145.0,
            "target_high": 175.0,
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["percent_in_target"] == 68.0
    assert "id" in body
    # The server stamps a valid ISO-8601 timestamp (load-bearing: records sort
    # lexicographically by it).
    datetime.fromisoformat(body["timestamp"])
    # Supplied optionals round-trip; an omitted optional comes back as null.
    assert body["median_pitch_hz"] == 158.0
    assert body["median_dispersion_hz"] is None

    listing = client.get("/api/v1/practice-records").json()
    assert len(listing["items"]) == 1
    item = listing["items"][0]
    assert item["exercise"] == "pitch-slides"
    assert item["exercise_id"] == "pitch-glide"
    assert item["exercise_adherence"] == 75
    assert item["dispersion_estimator"] is None
    assert item["target_low"] == 145.0 and item["target_high"] == 175.0
    assert item["median_dispersion_hz"] is None


def test_practice_record_server_stamps_the_live_resonance_estimator(
    client, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 12.0, "median_dispersion_hz": 1105.5},
    )
    assert resp.status_code == 201
    assert resp.json()["dispersion_estimator"] == "live_lpc_f1_f3_v1"
    item = client.get("/api/v1/practice-records").json()["items"][0]
    assert item["dispersion_estimator"] == "live_lpc_f1_f3_v1"
    assert item["median_dispersion_hz"] == 1105.5


def test_practice_record_accepts_a_bandless_take_via_endpoint(client, tmp_path, monkeypatch):
    """A take practiced with no pitch band targeted (tracking-only profile)
    POSTs with percent_in_target omitted — the wire contract the client's
    band-less save path depends on. It must land as an honest null through the
    full POST → store → GET path, never a fabricated 0%, and the band edges
    stay null alongside it."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 90.0,
            "exercise": "free practice",
            "median_pitch_hz": 171.0,
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["percent_in_target"] is None
    assert body["median_pitch_hz"] == 171.0

    item = client.get("/api/v1/practice-records").json()["items"][0]
    assert item["percent_in_target"] is None
    assert item["target_low"] is None and item["target_high"] is None
    # An explicit JSON null is the same contract as omission.
    resp = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 12.0, "percent_in_target": None},
    )
    assert resp.status_code == 201
    assert resp.json()["percent_in_target"] is None


def test_practice_record_guided_fields_roundtrip_via_endpoint(client, tmp_path, monkeypatch):
    """The guided-session fields survive the full POST → store → GET path, so a
    refactor that drops a passthrough kwarg in the handler fails loudly."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 42.0,
            "percent_in_target": 71.0,
            "target_low": 145.0,
            "target_high": 175.0,
            "self_rating": 4,
            "feedback_mode": "glance",
            "stage_kind": "drill",
            "plan_id": "guided-bright",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["self_rating"] == 4
    assert body["feedback_mode"] == "glance"
    assert body["stage_kind"] == "drill"
    assert body["plan_id"] == "guided-bright"

    item = client.get("/api/v1/practice-records").json()["items"][0]
    assert item["self_rating"] == 4
    assert item["feedback_mode"] == "glance"
    assert item["stage_kind"] == "drill"
    assert item["plan_id"] == "guided-bright"


def test_practice_record_rejects_out_of_range_self_rating(client, tmp_path, monkeypatch):
    """The DTO bounds (ge=1, le=5) turn a bad rating into a 422 client error —
    without them it would reach PracticeRecord.__post_init__ as a 500."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    for bad in (0, 6):
        resp = client.post(
            "/api/v1/practice-records",
            json={"duration_seconds": 10, "percent_in_target": 50, "self_rating": bad},
        )
        assert resp.status_code == 422


def test_practice_record_rejects_out_of_range(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": -1, "percent_in_target": 150},
    )
    assert resp.status_code == 422


def test_practice_record_rejects_unpaired_band(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 10, "percent_in_target": 50, "target_low": 145},
    )
    assert resp.status_code == 422


def test_practice_record_rejects_uncoupled_percent_and_band(client, tmp_path, monkeypatch):
    """percent_in_target exists exactly when a band does (the DTO's documented
    contract): a percentage with no band to score against, or a band whose
    take mysteriously has no score, are both malformed writes — 422, not a
    silently stored contradiction."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    percent_without_band = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 10.0, "percent_in_target": 50.0},
    )
    assert percent_without_band.status_code == 422
    band_without_percent = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 10.0, "target_low": 145.0, "target_high": 175.0},
    )
    assert band_without_percent.status_code == 422


def test_practice_record_rejects_inverted_band(client, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 10,
            "percent_in_target": 50,
            "target_low": 200,
            "target_high": 150,
        },
    )
    assert resp.status_code == 422


def test_delete_practice_record_endpoint(client, tmp_path, monkeypatch):
    """DELETE removes exactly the named record (204) and answers an honest
    404 for unknown ids — Home's row delete leans on both."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    created = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 30.0,
            "percent_in_target": 50.0,
            "target_low": 145.0,
            "target_high": 175.0,
        },
    ).json()

    resp = client.delete(f"/api/v1/practice-records/{created['id']}")
    assert resp.status_code == 204

    assert client.get("/api/v1/practice-records").json()["items"] == []
    # Idempotence is the client's job; the server reports the truth.
    again = client.delete(f"/api/v1/practice-records/{created['id']}")
    assert again.status_code == 404
    assert again.json()["code"] == "practice_record_not_found"


def test_delete_practice_record_disk_failure_is_structured(client, monkeypatch):
    """Disk trouble must answer the same way the POST sibling does — a
    logged, coded 500 — never a bare framework traceback."""
    monkeypatch.setattr(
        api, "delete_practice_record", lambda _id: (_ for _ in ()).throw(OSError("disk full"))
    )

    resp = client.delete("/api/v1/practice-records/whatever")
    assert resp.status_code == 500
    assert resp.json()["code"] == "practice_delete_failed"


@pytest.mark.skipif(
    os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions enforced"
)
def test_practice_save_on_unreadable_file_is_refused(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.json"
    path.write_text("[]\n", encoding="utf-8")
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    path.chmod(0o000)
    try:
        resp = client.post(
            "/api/v1/practice-records",
            json={"duration_seconds": 60.0},
        )
    finally:
        path.chmod(0o644)

    assert resp.status_code == 500
    assert resp.json()["code"] == "practice_save_failed"
    assert path.read_text(encoding="utf-8") == "[]\n"


def test_practice_records_with_invalid_utf8_list_empty_then_save(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.json"
    path.write_bytes(b"[\xff]")
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)

    listing = client.get("/api/v1/practice-records")
    assert listing.status_code == 200
    assert listing.json()["items"] == []

    resp = client.post(
        "/api/v1/practice-records",
        json={"duration_seconds": 60.0},
    )
    assert resp.status_code == 201
    assert [item["id"] for item in client.get("/api/v1/practice-records").json()["items"]] == [
        resp.json()["id"]
    ]
    (aside,) = tmp_path.glob("practice.json.corrupt-*")
    assert aside.read_bytes() == b"[\xff]"


# ── Held realtime takes: the Save / Discard decision ──────────────────


def test_analyze_held_job_submits_and_flips_to_queued(client, monkeypatch):
    """POST /jobs/{id}/analyze is the Save go-signal: the held job (WAV
    already durable, settings already stored) flips to queued and lands on
    the executor exactly once."""
    submitted = []
    monkeypatch.setattr(
        analysis_runtime._executor,
        "submit",
        lambda fn, *args, **kwargs: submitted.append(args[0]),
    )
    _seed_job("held-1", status="held")

    resp = client.post("/api/v1/jobs/held-1/analyze")

    assert resp.status_code == 202
    assert resp.json() == {"job_id": "held-1"}
    assert submitted == ["held-1"]
    job = analysis_runtime._get_job_store().get("held-1")
    assert job.status == "queued"


def test_analyze_held_job_rejects_non_held_status(client, monkeypatch):
    """A job that is not waiting on a save decision must not be re-submitted
    through this endpoint — that would race the worker already running it."""
    submitted = []
    monkeypatch.setattr(
        analysis_runtime._executor, "submit", lambda *a, **k: submitted.append("analysis")
    )
    for job_id, status in (("q-1", "queued"), ("d-1", "done")):
        _seed_job(job_id, status=status)

        resp = client.post(f"/api/v1/jobs/{job_id}/analyze")

        assert resp.status_code == 409, status
        assert resp.json()["code"] == "job_not_held"
    assert submitted == []


def test_analyze_held_job_404s_for_unknown_job(client):
    resp = client.post("/api/v1/jobs/nope/analyze")

    assert resp.status_code == 404
    assert resp.json()["code"] == "job_not_found"


def test_analyze_held_job_404s_when_audio_is_gone(client, monkeypatch):
    monkeypatch.setattr(analysis_runtime._executor, "submit", lambda *a, **k: None)
    _seed_job("held-2", status="held")
    job = analysis_runtime._get_job_store().get("held-2")
    Path(job.audio_path).unlink()

    resp = client.post("/api/v1/jobs/held-2/analyze")

    assert resp.status_code == 404
    assert resp.json()["code"] == "audio_not_found"


def test_analyze_retries_an_errored_job(client, monkeypatch):
    """POST /jobs/{id}/analyze retries an errored analysis: the job flips from
    error back to queued (error cleared) and lands on the executor once (#348)."""
    submitted = []
    monkeypatch.setattr(
        analysis_runtime._executor,
        "submit",
        lambda fn, *args, **kwargs: submitted.append(args[0]),
    )
    _seed_job("retry-1", status="error", error="Analysis failed: boom")

    resp = client.post("/api/v1/jobs/retry-1/analyze")

    assert resp.status_code == 202
    assert resp.json() == {"job_id": "retry-1"}
    assert submitted == ["retry-1"]
    job = analysis_runtime._get_job_store().get("retry-1")
    assert job.status == "queued"
    assert job.error is None  # the prior failure is cleared on retry


def test_double_retry_is_gated_by_the_transition(client, monkeypatch):
    """Two retries race: the first flips error→queued, the second must see the
    job already queued and answer with a structured 409 (not a second submit)."""
    submitted = []
    monkeypatch.setattr(
        analysis_runtime._executor, "submit", lambda fn, *a, **k: submitted.append(a[0])
    )
    _seed_job("retry-race", status="error", error="boom")
    real_transition = analysis_runtime._get_job_store().transition

    def steal_then_transition(job_id, **kwargs):
        # Another retry wins the flip between this request's status check and
        # its own transition attempt.
        real_transition(job_id, from_status="error", status="queued")
        return real_transition(job_id, **kwargs)

    monkeypatch.setattr(analysis_runtime._get_job_store(), "transition", steal_then_transition)

    resp = client.post("/api/v1/jobs/retry-race/analyze")

    assert resp.status_code == 409
    assert resp.json()["code"] == "job_not_held"
    assert resp.json()["details"]["status"] == "queued"
    assert submitted == []


def test_retry_of_errored_job_with_pruned_audio_fails_cleanly(client, monkeypatch):
    """Retrying an errored job whose audio was already reclaimed (retention
    sweep / manual cleanup) must be a structured 404, never a 500."""
    monkeypatch.setattr(analysis_runtime._executor, "submit", lambda *a, **k: None)
    _seed_job("retry-noaudio", status="error", error="boom")
    Path(analysis_runtime._get_job_store().get("retry-noaudio").audio_path).unlink()

    resp = client.post("/api/v1/jobs/retry-noaudio/analyze")

    assert resp.status_code == 404
    assert resp.json()["code"] == "audio_not_found"
    # The job stays errored — a failed retry must not strand it in queued.
    assert analysis_runtime._get_job_store().get("retry-noaudio").status == "error"


def test_delete_session_accepts_a_held_take(client):
    """Discard deletes the held job and its WAV — a held job has no worker
    touching it, so the delete cannot race an in-flight analysis."""
    _seed_job("held-3", status="held")
    audio = Path(analysis_runtime._get_job_store().get("held-3").audio_path)
    assert audio.exists()

    resp = client.delete("/api/v1/sessions/held-3")

    assert resp.status_code == 204
    assert analysis_runtime._get_job_store().get("held-3") is None
    assert not audio.exists()


def test_delete_session_accepts_an_errored_job(client):
    """An errored analysis is deletable so its directory (and any audio) can be
    reclaimed — before #342 an errored job had no delete path and leaked forever."""
    _seed_job("err-1", status="error", error="Analysis failed: boom")
    audio = Path(analysis_runtime._get_job_store().get("err-1").audio_path)
    assert audio.exists()

    resp = client.delete("/api/v1/sessions/err-1")

    assert resp.status_code == 204
    assert analysis_runtime._get_job_store().get("err-1") is None
    assert not audio.exists()


def test_delete_session_still_rejects_in_flight_jobs(client):
    """Queued/analyzing jobs stay undeletable — a worker may be writing."""
    for job_id, status in (("q-2", "queued"), ("a-2", "analyzing")):
        _seed_job(job_id, status=status)

        resp = client.delete(f"/api/v1/sessions/{job_id}")

        assert resp.status_code == 404, status
        assert analysis_runtime._get_job_store().get(job_id) is not None


def test_practice_record_post_accepts_and_returns_session_id(client):
    resp = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 42.0,
            "percent_in_target": 61.5,
            "target_low": 145.0,
            "target_high": 175.0,
            "exercise": "Pitch glide",
            "session_id": "abc12345",
        },
    )

    assert resp.status_code == 201
    assert resp.json()["session_id"] == "abc12345"
    listed = client.get("/api/v1/practice-records").json()["items"]
    assert listed[0]["session_id"] == "abc12345"


def test_practice_record_post_is_idempotent_per_record_id(client, tmp_path, monkeypatch):
    """A retried Save (lost POST response) re-sends the same client-minted
    record_id; the second POST must no-op, leaving exactly one row (#341)."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    body = {
        "duration_seconds": 42.0,
        "percent_in_target": 61.5,
        "target_low": 145.0,
        "target_high": 175.0,
        "exercise": "Pitch glide",
        "session_id": "abc12345",
        "record_id": "recap-fixed-id",
    }

    first = client.post("/api/v1/practice-records", json=body)
    second = client.post("/api/v1/practice-records", json=body)

    assert first.status_code == 201
    assert second.status_code == 200
    # Both responses describe the same single record.
    assert first.json()["id"] == "recap-fixed-id"
    assert second.json()["id"] == "recap-fixed-id"

    listed = client.get("/api/v1/practice-records").json()["items"]
    assert [r["id"] for r in listed] == ["recap-fixed-id"]
    assert listed[0]["session_id"] == "abc12345"


def test_practice_record_record_id_respects_the_64_char_cap(client, tmp_path, monkeypatch):
    """The record_id field caps at 64 chars (the DTO contract): a 64-char id is
    accepted, 65 is rejected — so a client can't smuggle an unbounded key."""
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.json",
    )
    base = {
        "duration_seconds": 10.0,
        "percent_in_target": 50.0,
        "target_low": 145.0,
        "target_high": 175.0,
    }

    at_cap = client.post("/api/v1/practice-records", json={**base, "record_id": "x" * 64})
    assert at_cap.status_code == 201
    assert at_cap.json()["id"] == "x" * 64

    over_cap = client.post("/api/v1/practice-records", json={**base, "record_id": "x" * 65})
    assert over_cap.status_code == 422


def test_watchdog_deletes_stale_held_jobs_with_their_audio(client):
    """An abandoned hold (recap never resolved) is DELETED by the sweep —
    erroring it would strand a WAV no API path can remove."""
    _seed_job("held-stale", status="held", last_heartbeat=100.0)
    audio = Path(analysis_runtime._get_job_store().get("held-stale").audio_path)
    assert audio.exists()

    analysis_runtime._watchdog_check(now=100.0 + analysis_runtime.WATCHDOG_TIMEOUT_SECONDS + 1)

    assert analysis_runtime._get_job_store().get("held-stale") is None
    assert not audio.exists()


def test_watchdog_held_delete_db_error_does_not_abort_the_sweep(client, monkeypatch):
    """A transient DB error deleting one stale hold must be isolated: the sweep
    keeps going (and never bubbles a 500 out of the calling route)."""

    now = 100.0 + analysis_runtime.WATCHDOG_TIMEOUT_SECONDS + 1
    _seed_job("held-boom", status="held", last_heartbeat=100.0)
    _seed_job("stuck-after", status="analyzing", last_heartbeat=100.0)
    store = analysis_runtime._get_job_store()

    def boom(job_id, status):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(store, "delete_if_status", boom)

    # Must not raise despite the held-delete failing.
    analysis_runtime._watchdog_check(now=now)

    # The other stale job is still flipped — the sweep was not aborted.
    assert analysis_runtime._get_job_snapshot("stuck-after")["status"] == "error"


def test_watchdog_leaves_fresh_held_jobs_alone(client):
    """A hold inside the timeout window — a recap the user is looking at —
    must survive the sweep untouched."""
    _seed_job("held-fresh", status="held", last_heartbeat=100.0)

    analysis_runtime._watchdog_check(now=100.0 + analysis_runtime.WATCHDOG_TIMEOUT_SECONDS - 5)

    job = analysis_runtime._get_job_store().get("held-fresh")
    assert job is not None
    assert job.status == "held"


def test_reconcile_deletes_held_jobs_from_a_previous_process(client):
    """A restart kills the recap that owned the hold — nothing can resolve it
    now, so reconcile deletes it instead of stranding an errored WAV."""
    _seed_job("held-orphan", status="held")
    audio = Path(analysis_runtime._get_job_store().get("held-orphan").audio_path)

    analysis_runtime.reconcile_abandoned_jobs()

    assert analysis_runtime._get_job_store().get("held-orphan") is None
    assert not audio.exists()


def test_save_after_expiry_404s_instead_of_conflating(client, monkeypatch):
    """Save on a hold past the watchdog window reads as job-not-found (the
    sweep at the endpoint's entry deletes it first) — not a misleading 409
    the client would take as "already submitted"."""
    monkeypatch.setattr(analysis_runtime._executor, "submit", lambda *a, **k: None)
    _seed_job("held-old", status="held", last_heartbeat=100.0)  # epoch-stale

    resp = client.post("/api/v1/jobs/held-old/analyze")

    assert resp.status_code == 404
    assert resp.json()["code"] == "job_not_found"


def test_analyze_held_job_409_carries_the_jobs_actual_status(client, monkeypatch):
    """The client needs to distinguish 'already submitted — proceed' from
    other states; the 409 details carry the status. (Errored jobs are now
    submittable via retry, so they 202 instead — covered separately.)"""
    monkeypatch.setattr(analysis_runtime._executor, "submit", lambda *a, **k: None)
    for job_id, status in (("st-q", "queued"), ("st-d", "done")):
        _seed_job(job_id, status=status)

        resp = client.post(f"/api/v1/jobs/{job_id}/analyze")

        assert resp.status_code == 409, status
        assert resp.json()["details"]["status"] == status


def test_analyze_held_job_transition_is_the_submit_gate(client, monkeypatch):
    """If the status-guarded transition loses (a concurrent Save or Discard
    got there first), nothing is submitted — the executor fires exactly once
    per held job no matter how the race lands."""
    submitted = []
    monkeypatch.setattr(
        analysis_runtime._executor, "submit", lambda fn, *a, **k: submitted.append(a[0])
    )
    _seed_job("held-race", status="held")
    real_transition = analysis_runtime._get_job_store().transition

    def steal_then_transition(job_id, **kwargs):
        # Simulate the race: another Save wins the flip between this
        # request's status check and its transition attempt.
        real_transition(job_id, from_status="held", status="queued")
        return real_transition(job_id, **kwargs)

    monkeypatch.setattr(analysis_runtime._get_job_store(), "transition", steal_then_transition)

    resp = client.post("/api/v1/jobs/held-race/analyze")

    assert resp.status_code == 409
    assert resp.json()["details"]["status"] == "queued"
    assert submitted == []


def test_held_label_survives_completion_into_the_session_list(client, monkeypatch):
    """The whole link rests on this seam: a held take's label ('Practice —
    Pitch glide') must survive _mark_job_terminal's filename fallback (gated
    on label is None) and surface in GET /sessions, or Home's dedupe stops
    matching and every saved take completes as 'realtime-session.wav'."""
    monkeypatch.setattr(
        analysis_runtime._executor,
        "submit",
        lambda fn, job_id, *a, **k: analysis_runtime._mark_job_terminal(job_id, status="done"),
    )
    _seed_job("held-label", status="held", filename="realtime-session.wav")
    analysis_runtime._get_job_store().update("held-label", label="Practice — Pitch glide")

    resp = client.post("/api/v1/jobs/held-label/analyze")
    assert resp.status_code == 202

    items = client.get("/api/v1/sessions").json()["items"]
    listed = next(item for item in items if item["id"] == "held-label")
    assert listed["label"] == "Practice — Pitch glide"


@pytest.mark.parametrize("method", ["get", "head"])
def test_session_audio_refuses_external_and_symlink_paths(client, tmp_path, method):
    _upload_with_analysis(client)
    store = analysis_runtime._get_job_store()
    session_id = _session_items(client)[0]["id"]
    outside = tmp_path / "private.wav"
    outside.write_bytes(b"private")
    store.update(session_id, audio_path=str(outside))
    assert getattr(client, method)(f"/api/v1/sessions/{session_id}/audio").status_code == 404
    link = store.jobs_dir / session_id / "escape.wav"
    link.symlink_to(outside)
    store.update(session_id, audio_path=str(link))
    assert getattr(client, method)(f"/api/v1/sessions/{session_id}/audio").status_code == 404


@pytest.mark.parametrize("filename", ["x.html", "x.svg"])
@pytest.mark.parametrize("polyglot", [False, True])
def test_upload_rejects_active_content_suffix(client, filename, polyglot):
    content = BytesIO()
    with wave.open(content, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\0\0" * 16000)
    payload = content.getvalue() if polyglot else b"<svg onload='alert(1)'></svg>"
    response = _upload(client, filename=filename, content=payload)
    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"


@pytest.mark.parametrize("route", ["jobs", "sessions"])
@pytest.mark.parametrize("filename", ["x.html", "x.svg"])
def test_legacy_active_content_is_download_only(client, route, filename):
    _seed_job("legacy-content", status="done", filename=filename, result={})
    response = client.get(f"/api/v1/{route}/legacy-content/audio")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-disposition"].startswith("attachment")
    assert response.headers["content-security-policy"] == "sandbox"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("status", ["queued", "analyzing", "error"])
def test_undecoded_audio_is_download_only(client, status):
    _seed_job("undecoded", status=status, error="decode failed" if status == "error" else None)
    response = client.get("/api/v1/jobs/undecoded/audio")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-disposition"].startswith("attachment")


@pytest.mark.parametrize("route", ["jobs", "sessions"])
@pytest.mark.parametrize("suffix,media_type", [(".wav", "audio/wav"), (".mp3", "audio/mpeg")])
def test_audio_range_preserves_inline_transport(client, tmp_path, route, suffix, media_type):
    path = analysis_runtime._get_job_store().artifact_path("range-audio", "voice" + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    sound = parselmouth.Sound(np.sin(np.arange(32000) * 2 * np.pi * 220 / 16000), 16000)
    sound.scale_peak(0.5)
    if suffix == ".mp3":

        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            pytest.skip("ffmpeg is required to generate real MP3 bytes")
        wav_path = tmp_path / "source.wav"
        sound.save(str(wav_path), "WAV")
        subprocess.run([ffmpeg, "-v", "error", "-i", str(wav_path), str(path)], check=True)
    else:
        sound.save(str(path), "WAV")
    assert analysis_runtime.load_audio(path).duration > 1.0
    _seed_job("range-audio", status="done", filename="voice" + suffix, audio_path=path, result={})
    response = client.get(f"/api/v1/{route}/range-audio/audio", headers={"Range": "bytes=0-31"})
    assert response.status_code == 206
    assert response.content == path.read_bytes()[:32]
    assert response.headers["content-type"] == media_type
    assert response.headers["content-disposition"].startswith("inline")
    assert response.headers["content-security-policy"] == "sandbox"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_rerun_rejects_legacy_active_content(client):
    _seed_job("legacy-rerun", status="done", filename="x.html", result={})
    response = client.post("/api/v1/sessions/legacy-rerun/jobs")
    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"


def test_local_take_rejects_active_content_suffix(client, tmp_path):
    path = tmp_path / "x.html"
    path.write_bytes(b"<html>content</html>")

    with pytest.raises(RaisedApiError, match="Unsupported audio format"):
        analysis_runtime.submit_analysis_job_from_audio(path, filename=path.name, hold=True)


def test_upload_reserves_full_id_before_writing_audio(client, monkeypatch):
    seen = []

    async def inspect_upload(_file, path):
        job_id = path.parent.name
        assert len(job_id) == 32
        assert analysis_runtime._get_job_store().get(job_id) is not None
        assert not path.exists()
        seen.append(job_id)
        return True

    monkeypatch.setattr(analysis_runtime, "_save_bounded_upload", inspect_upload)
    response = _upload(client)
    assert response.status_code == 413
    assert len(seen) == 1
    assert analysis_runtime._get_job_store().get(seen[0]) is None
    assert not (analysis_runtime._get_job_store().jobs_dir / seen[0]).exists()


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


def test_targets_endpoint_does_not_read_sessions(client, monkeypatch):
    def fail():
        raise AssertionError("target fetch must not access session store")
    monkeypatch.setattr(analysis_runtime, "_get_job_store", fail)
    response = client.get("/api/v1/targets")
    assert response.status_code == 200
    assert set(response.json()["targets"]) == {"pitch", "resonance", "expressiveness"}
    assert response.json()["target_directions"]["pitch"] == "up"


@pytest.mark.parametrize("coding", [True, False])
def test_write_summary_uses_resolved_policy(client, coding):
    client.put("/api/v1/config", json={"show_classification": coding})
    client.patch(
        "/api/v1/preferences", json={"target_overrides": {"pitch": {"low": 220, "high": 280}}}
    )
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        summary = stack.enter_context(
            patch(f"{PRESENTATION}.generate_summary", wraps=generate_summary)
        )
        response = _upload(client)
    assert response.status_code == 200
    policy = summary.call_args.kwargs["profile"]
    assert policy.target_bands["pitch"].low == 220
    assert summary.call_args.kwargs["show_classification"] is coding
    payload = client.get(f"/api/v1/jobs/{response.json()['job_id']}").json()["result"]
    assert payload is not None
    pitch = next(m for m in payload["metrics"] if m["key"] == "f0")
    assert pitch["classification"] == "feminine"
    assert pitch["extras"]["target_state"] == "below"
    assert ("feminine-labeled reference band" in payload["summary"]) is coding


def test_config_settings_roundtrip_through_realtime_start(client):
    client.put("/api/v1/config", json={"whisper_model": "medium"})
    settings = client.get("/api/v1/config").json()["analysis_settings"]
    assert settings["model"] == "medium"
    message = {
        "config": {
            **settings,
            "schema_version": "realtime-config-v1",
            "sample_rate_hz": 48000,
            "pitch_floor_hz": settings["pitch_floor"],
            "pitch_ceiling_hz": settings["pitch_ceiling"],
        }
    }
    _config_from_start_message(message)
    parsed = _settings_from_start_message(message)
    assert parsed.whisper_model == "medium"
    assert parsed.whisper_backend == settings["backend"]
    for key, value in settings.items():
        if key not in {"model", "backend"}:
            assert getattr(parsed, key) == value


@pytest.mark.parametrize("route", ["jobs", "sessions"])
@pytest.mark.parametrize("range_header,status", [("invalid", 400), ("bytes=100-200", 416)])
def test_audio_range_errors_keep_security_headers(client, route, range_header, status):
    _seed_job("invalid-range", status="done", result={})
    response = client.get(
        f"/api/v1/{route}/invalid-range/audio", headers={"Range": range_header}
    )
    assert response.status_code == status
    assert response.headers["content-security-policy"] == "sandbox"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.json()["code"] == "validation_failed"
    assert response.json()["message"] == response.json()["error"]
    if status == 416:
        assert response.headers["content-range"] == "bytes */4"


@pytest.mark.parametrize(
    ("handler", "dto", "payload", "persistence"),
    [
        ("update_config", "ConfigUpdate", {}, "persist_config_update"),
        ("update_preferences", "PreferencesPatch", {}, "persist_preferences_patch"),
        ("create_practice_record", "PracticeRecordCreate",
         {"duration_seconds": 1, "exercise": "test"},
         "append_practice_record"),
    ],
)
def test_write_handlers_persist_off_event_loop(handler, dto, payload, persistence, monkeypatch):


    class WorkerReachedError(Exception):
        pass

    loop_thread = threading.get_ident()
    worker_threads = []

    def persist(**kwargs):
        worker_threads.append(threading.get_ident())
        raise WorkerReachedError

    monkeypatch.setattr(api, persistence, persist)
    with pytest.raises(WorkerReachedError):
        args = [getattr(api, dto)(**payload)]
        if handler == "create_practice_record":
            args.append(Response())
        asyncio.run(getattr(api, handler)(*args))
    assert worker_threads and worker_threads[0] != loop_thread


def test_live_result_json_preserves_unavailable_hnr(monkeypatch):
    result = _FakeAnalysisResult()._result
    result.harmonicity = HarmonicityResult(None)
    result.metric_evidence["harmonicity"] = MetricEvidence(
        confidence="unavailable", reasons=("no_valid_harmonicity_frames",)
    )
    monkeypatch.setattr(
        results_view, "_effective_profile_for_result", lambda _: get_profile(result.goal_profile)
    )
    payload = results_view._result_with_live_metrics({"analysis": result.to_dict()}, "test")
    transported = json.loads(json.dumps(payload, allow_nan=False))
    assert transported["analysis"]["harmonicity"]["mean_hnr_db"] is None
    metric = next(m for m in transported["metrics"] if m["key"] == "hnr_db")
    assert metric["value"] is None
    assert metric["formatted_value"] == "unavailable"
    assert metric["extras"]["confidence_reasons"] == ["no_valid_harmonicity_frames"]


def test_stale_fallback_still_resolves_headline_method_versions(monkeypatch):
    """A stored report from before method_versions existed, whose display no
    longer rebuilds, still tells Compare which headline methods it used."""
    result = _FakeAnalysisResult()._result
    result.analysis_method_version = {"formants.formant_dispersion_hz": "2"}

    def _boom(*_args, **_kwargs):
        raise AttributeError("display pipeline surprise")

    monkeypatch.setattr(presentation, "build_metric_displays", _boom)
    payload = results_view._result_with_live_metrics({"analysis": result.to_dict()}, "test")

    assert payload is not None
    assert payload["method_versions"] == {
        "f0": "1",
        "formant_dispersion": "2",
        "pitch_expressiveness": "1",
    }


@pytest.mark.parametrize("entry", ["upload", "rerun", "held"])
def test_forced_job_id_collision_preserves_existing_artifacts(client, monkeypatch, tmp_path, entry):
    job_id = "a" * 32
    _seed_job(job_id, status="done", result={"original": True})
    store = analysis_runtime._get_job_store()
    job_dir = store.jobs_dir / job_id
    before = {p.name: p.read_bytes() for p in job_dir.iterdir()}
    monkeypatch.setattr(analysis_runtime.uuid, "uuid4", lambda: SimpleNamespace(hex=job_id))
    if entry == "rerun":
        assert client.post(f"/api/v1/sessions/{job_id}/jobs").status_code == 500
    elif entry == "upload":
        resp = _upload(client)
        assert resp.status_code == 500
        assert resp.json()["code"] == "audio_save_failed"
        assert resp.json()["message"] == "Failed to create analysis job."
    else:
        source = tmp_path / "source.wav"
        source.write_bytes(b"new audio")
        with pytest.raises(sqlite3.IntegrityError):
            analysis_runtime.submit_analysis_job_from_audio(
                source, filename="source.wav", hold=True
            )
    assert before == {p.name: p.read_bytes() for p in job_dir.iterdir()}
    assert store.get(job_id).status == "done"
    assert store.get(job_id).result == {"original": True}


def test_held_take_has_full_uuid_before_copy(client, monkeypatch, tmp_path):
    source = tmp_path / "source.wav"
    source.write_bytes(b"audio")
    original = analysis_runtime.shutil.copy2

    def copy(source, destination):
        job_id = destination.parent.name
        assert uuid.UUID(hex=job_id).hex == job_id
        assert analysis_runtime._get_job_store().get(job_id) is not None
        return original(source, destination)

    monkeypatch.setattr(analysis_runtime.shutil, "copy2", copy)
    job_id = analysis_runtime.submit_analysis_job_from_audio(
        source, filename="source.wav", hold=True
    )
    assert len(job_id) == 32


@pytest.mark.parametrize("bad", [
    {"error_unit": "cents", "median_offset": float("nan")},
    {"offset_iqr": -1},
    {"segment_scores": [dict(segment_id="s", percent_within=None, median_offset=None,
                            offset_iqr=None, scored_seconds=1, goal_dwell_s=None,
                            error_unit="hz", eligible=False, reason=None)] * 9},
    {"segment_scores": [dict(segment_id="s", percent_within=500, median_offset=None,
                            offset_iqr=None, scored_seconds=1, goal_dwell_s=None,
                            error_unit="hz", eligible=False, reason=None)]},
    {"chain_vowel": "oo"},
    {"median_offset": 10},
    {"scored_seconds": float("inf")},
    {"phrase_text": "x" * 501},
])
def test_practice_details_rejected_before_write(client, tmp_path, monkeypatch, bad):
    path = tmp_path / "practice.json"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    response = client.post("/api/v1/practice-records", content=json.dumps({
        "duration_seconds": 5, **bad,
    }), headers={"content-type": "application/json"})
    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"
    json.dumps(response.json(), allow_nan=False)
    assert not path.exists()


def test_nested_nonfinite_context_and_segment_scores_have_json_safe_errors(client):
    context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())
    context["feedback"]["intervals"][0]["start_s"] = float("nan")
    for details in [
        {"context": context},
        {"segment_scores": [dict(segment_id="s", percent_within=None,
                                median_offset=float("inf"), offset_iqr=None, scored_seconds=1,
                                goal_dwell_s=None, error_unit="cents",
                                eligible=False, reason=None)]},
    ]:
        response = client.post("/api/v1/practice-records", content=json.dumps({
            "duration_seconds": 5, **details,
        }), headers={"content-type": "application/json"})
        assert response.status_code == 422
        json.dumps(response.json(), allow_nan=False)


def test_oversized_context_anchor_rejected_before_write(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.json"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())
    context["target"]["anchor_hz"] = 10**400
    response = client.post("/api/v1/practice-records", json={
        "duration_seconds": 5, "context": context,
    })
    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"
    assert "anchor_hz" in response.text
    assert not path.exists()


def test_free_practice_context_roundtrips_create_and_list(client, tmp_path, monkeypatch):
    path = tmp_path / "practice.json"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    context = json.loads(Path("tests/fixtures/web/take_context_free.json").read_text())
    response = client.post("/api/v1/practice-records", json={
        "duration_seconds": 5, "record_id": "free-take", "context": context,
    })
    assert response.status_code == 201
    listing = client.get("/api/v1/practice-records")
    assert listing.status_code == 200
    [stored] = json.loads(path.read_text())
    [listed] = listing.json()["items"]
    for row in [response.json(), stored, listed]:
        assert row["id"] == "free-take"
        assert row["duration_seconds"] == 5
        assert row["context"]["exercise"] is None
        assert row["context"]["score_method"] is None
        assert row["context"]["target"]["goal_fingerprint"] is None
        assert row["context"]["supplied"]["text_ids"] is None


@pytest.mark.parametrize("unit", ["hz", "cents"])
def test_practice_offsets_context_and_retry_roundtrip(client, tmp_path, monkeypatch, unit):
    path = tmp_path / "practice.json"
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path", lambda: path)
    context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())
    first = client.post("/api/v1/practice-records", json={
        "duration_seconds": 5, "record_id": "frozen-take", "error_unit": unit,
        "median_offset": 10, "offset_iqr": 2, "context": context,
    })
    assert first.status_code == 201
    before = path.read_bytes()
    retry = client.post("/api/v1/practice-records", json={
        "duration_seconds": 6, "record_id": "frozen-take",
    })
    assert retry.status_code == 200
    assert retry.json()["duration_seconds"] == 5
    assert path.read_bytes() == before
    [row] = client.get("/api/v1/practice-records").json()["items"]
    assert row["median_offset"] == 10
    assert row["error_unit"] == unit
    assert row["context"]["supplied"]["chain_step"] == 4
    assert row["context"]["target"]["anchor_source"] == "saved"


@pytest.mark.parametrize("level", [True, "3", 0, 5])
def test_practice_chant_level_requires_json_integer_one_to_four(client, level):
    response = client.patch("/api/v1/preferences", json={
        "surface_display": {"practice": {"chant_level": level}},
    })
    assert response.status_code == 422


def test_practice_preferences_preserve_context_and_partial_surface_updates(client):
    response = client.patch("/api/v1/preferences", json={
        "target_overrides": {"pitch": {"step_context": "abc123"}},
        "surface_display": {"practice": {"chant_level": 3, "tour_seen": True}},
    })
    assert response.status_code == 200
    client.patch("/api/v1/preferences", json={
        "surface_display": {"practice": {"feedback_mode": "blind"}},
    })
    prefs = client.get("/api/v1/preferences").json()
    assert prefs["target_overrides"]["pitch"]["step_context"] == "abc123"
    assert prefs["surface_display"]["practice"]["chant_level"] == 3
    assert prefs["surface_display"]["practice"]["tour_seen"] is True
    assert prefs["surface_display"]["practice"]["feedback_mode"] == "blind"


def test_practice_retry_with_identical_timestamp_returns_200(client, tmp_path, monkeypatch):
    monkeypatch.setattr("vocal_analyzer.web.practice_records.get_practice_path",
                        lambda: tmp_path / "practice.json")
    with patch("vocal_analyzer.web.api.datetime") as clock:
        clock.now.return_value = datetime(2026, 10, 19, tzinfo=UTC)
        first = client.post("/api/v1/practice-records", json={
            "duration_seconds": 5, "record_id": "same-time",
        })
        retry = client.post("/api/v1/practice-records", json={
            "duration_seconds": 7, "record_id": "same-time",
        })
    assert first.status_code == 201
    assert retry.status_code == 200
    assert retry.json()["duration_seconds"] == 5
