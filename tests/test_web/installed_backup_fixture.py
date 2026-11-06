"""Installed-app data for the backup tests: a temporary data and config folder with one saved
session (with an edited transcript), one failed analysis, a practice record, a speaker reference
and custom settings."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.config import persist_config_update
from vocal_analyzer.models.edited_transcript import WhisperTimedWord, edit_transcript
from vocal_analyzer.storage.edited_transcripts import save_edited_transcript
from vocal_analyzer.storage.enrollments import save_enrollment
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.session_embeddings import SessionEmbedding, save_session_embedding
from vocal_analyzer.web import analysis_runtime
from vocal_analyzer.web.practice_records import append_practice_record
from vocal_analyzer.web.preferences import (
    DisplayPrefs,
    Preferences,
    TargetOverride,
    save_preferences,
)

REPO = Path(__file__).parents[2]
BROWSER_IMPORT = REPO / "tests" / "test_web" / "installed-backup-browser-import.ts"

# The smallest report the browser's AnalysisReport validator accepts
# (tests/test_web/browser-store-fixture.ts) with a 200 Hz median pitch, plus the analysis
# timestamp the installed app needs to present it.
REPORT = {
    "analysis": {
        "timestamp": "2026-10-01T10:00:00+00:00",
        "audio_info": {
            "duration_seconds": 1,
            "sample_rate": 16000,
            "num_channels": 1,
            "file_path": "voice.wav",
        },
        "pitch": {
            "mean": 200,
            "median": 200,
            "min": 180,
            "max": 220,
            "std_dev": 10,
            "range": 40,
            "percentage_voiced": 1,
        },
        "formants": {},
        "harmonicity": {"mean_hnr_db": None},
        "spectral_tilt": None,
    },
    "timeline": {
        "duration": 1,
        "pitch_contour": [[0, None]],
        "formant_tracks": [],
        "intensity_contour": [],
        "waveform_samples": [],
        "waveform_sample_rate": 4000,
    },
    "metrics": [],
}
# The browser's speaker model identity (web/app/inference/speaker-identity.ts).
SPEAKER = {
    "model_name": "wespeaker_voxceleb_resnet34",
    "model_version": "LM",
    "artifact_sha256": "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068",
    "preprocessing_id": "114537c08f23d34dbf0df7b208717449af19ed6b9690fc54ff1a998312dce3d5",
}
# 256 equal components of a unit vector.
VECTOR = (0.0625,) * 256


@dataclass(frozen=True)
class InstalledData:
    store: JobStore
    data: Path
    config: Path


def isolate(monkeypatch: pytest.MonkeyPatch, root: Path) -> InstalledData:
    """Point the job store, practice records, references, config and preferences at ``root``."""
    data, config = root / "data", root / "config"
    store = JobStore(data)
    monkeypatch.setattr(analysis_runtime, "_job_store", store)
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path", lambda: data / "practice.db"
    )
    monkeypatch.setattr(
        "vocal_analyzer.storage.enrollments.enrollment_dir", lambda: data / "enrollments"
    )
    monkeypatch.setattr("vocal_analyzer.config.get_config_path", lambda: config / "config.toml")
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path", lambda: config / "preferences.json"
    )
    return InstalledData(store, data, config)


def _job_with_audio(store: JobStore, job: Job, audio: bytes) -> None:
    path = store.artifact_path(job.id, "take.wav")
    store.create(job.with_updates(audio_path=store.stored_audio_path(path)))
    path.write_bytes(audio)


def seed(installed: InstalledData) -> None:
    """One saved session (1,000 bytes of audio, a speaker vector, practice record rec-1, the
    edited transcript "hi there" over Whisper's "hello"), one failed analysis (500 bytes),
    reference "me", the feminine profile, a 165-255 Hz pitch band and resonance in cm
    (vtl_cm)."""
    store = installed.store
    session = Job.new(
        id="session1", input={"record_id": "rec-1"}, filename="take.wav"
    ).with_updates(status="done", phase="done", label="Morning", result=REPORT)
    _job_with_audio(store, session, b"\x01" * 1000)
    save_session_embedding(
        store.session_embedding_path("session1"),
        SessionEmbedding(embedding=VECTOR, **SPEAKER),
    )
    save_edited_transcript(
        store,
        "session1",
        edit_transcript(
            [WhisperTimedWord("hello", 0.0, 0.8)],
            ["hi", "there"],
            edited_at="2026-10-01T10:05:00+00:00",
        ),
    )
    failed = Job.new(
        id="failed1", input={"goal_profile": "feminine_reference"}, filename="failed.wav"
    ).with_updates(
        status="error", phase="error", error={"code": "analysis_failed", "message": "No"}
    )
    _job_with_audio(store, failed, b"\x02" * 500)
    append_practice_record(
        record_id="rec-1",
        duration_seconds=30.0,
        percent_in_target=50.0,
        timestamp="2026-10-01T10:00:00+00:00",
    )
    save_enrollment(
        name="me",
        embedding=VECTOR,
        embedding_model_name=SPEAKER["model_name"],
        embedding_model_version=SPEAKER["model_version"],
        artifact_sha256=SPEAKER["artifact_sha256"],
        preprocessing_id=SPEAKER["preprocessing_id"],
        source_path="me.wav",
        source_sha256="a" * 64,
        directory=installed.data / "enrollments",
        created_at="2026-10-01T09:00:00+00:00",
    )
    persist_config_update(goal_profile="feminine_reference")
    save_preferences(
        Preferences(
            target_overrides={"pitch": TargetOverride(low=165.0, high=255.0)},
            display=DisplayPrefs(resonance_unit="vtl_cm"),
        )
    )


# What a restore adds when the backup holds nothing new.
NOTHING_ADDED = {
    "sessions": 0,
    "unfinished_analyses": 0,
    "practice_records": 0,
    "speaker_references": 0,
}


def restore(client: TestClient, backup: bytes, **params: str):
    """POST ``backup`` to the restore endpoint with ``params``."""
    return client.post(
        "/api/v1/backup/restore",
        params=params,
        files={"file": ("backup.vab", backup, "application/vnd.vocal-analyzer.backup")},
    )


def browser_import(backup: Path) -> dict:
    """What a fresh browser store holds after restoring ``backup``."""
    if shutil.which("node") is None:
        pytest.skip("node is required to read the backup with the browser's reader")
    result = subprocess.run(
        ["node", "--import", "tsx", str(BROWSER_IMPORT), str(backup)],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=REPO,
        env=dict(os.environ),
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)
