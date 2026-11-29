"""Fake analysis results, upload helpers and job seeding shared by the web API tests."""

from __future__ import annotations

import time
from contextlib import ExitStack
from dataclasses import replace
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from tests.helpers.jobs import create_in_status
from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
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
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.web import analysis_runtime

WEB_RUNTIME = "vocal_analyzer.web.analysis_runtime"
PRESENTATION = "vocal_analyzer.summaries.presentation"

WEB_RUN_WORKSPACE_ANALYSIS = "vocal_analyzer.pipeline.analyze_workspace"
WEB_EXTRACT_TIMELINE = "vocal_analyzer.pipeline.extract_timeline_from_workspace"

# Identity of the WeSpeaker model artifact the speaker-embedding sidecars carry.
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
        ``build_metric_evidence`` uses in production.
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
    record_id: str | None = None,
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
    if record_id is not None:
        data["record_id"] = record_id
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
    attempt: int = 0,
) -> None:
    path = audio_path or analysis_runtime._get_job_store().artifact_path(job_id, filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(b"RIFF")
    created_at = datetime.fromtimestamp(
        last_heartbeat if last_heartbeat is not None else time.time(),
        tz=UTC,
    ).isoformat()
    job = replace(Job.new(id=job_id, input={}, audio_path=str(path), filename=filename),
                  attempt=attempt)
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
    create_in_status(analysis_runtime._get_job_store(), job)


def _corrupt_job_result(job_id: str) -> None:
    result_path = analysis_runtime._get_job_store().jobs_dir / job_id / "result.json"
    result_path.write_text("{not-json}\n")


def _session_items(client: TestClient) -> list[dict]:
    payload = client.get("/api/v1/sessions").json()
    return payload["items"]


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
