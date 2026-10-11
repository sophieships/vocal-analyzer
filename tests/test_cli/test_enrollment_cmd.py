"""Tests for the enroll-reference and list-references CLI commands."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest
from typer.testing import CliRunner

from vocal_analyzer.cli import enrollment_cmd
from vocal_analyzer.cli.app import app

runner = CliRunner()


@pytest.fixture
def enrollment_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect enrollment storage into a tmp directory for this test."""
    import vocal_analyzer.storage.enrollments as enrollments_module

    monkeypatch.setattr(enrollments_module, "enrollment_dir", lambda: tmp_path)
    return tmp_path


def _write_audio(tmp_path: Path, name: str = "source.wav") -> Path:
    """Write a small WAV-like file; the test stubs audio loading so
    contents only need to be stable for source_sha256 hashing."""
    path = tmp_path / name
    path.write_bytes(b"RIFF....WAVEfmt fake audio payload")
    return path


def test_enroll_reference_happy_path(
    enrollment_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = _write_audio(tmp_path)
    model = tmp_path / "m.onnx"
    model.write_bytes(b"fake-model")

    monkeypatch.setattr(enrollment_cmd.neural, "is_available", lambda: True)
    monkeypatch.setattr("vocal_analyzer.engine.audio.load_audio", lambda _p: MagicMock())
    embedding = np.array([0.6, 0.8] + [0.0] * 254, dtype=np.float32)
    monkeypatch.setattr(
        "vocal_analyzer.engine.neural.speaker_embedding.compute_speaker_embedding",
        lambda _s, _m, _p: (embedding, "wespeaker_voxceleb_resnet34", "LM"),
    )

    result = runner.invoke(
        app,
        [
            "enroll-reference",
            str(audio),
            "--name",
            "My_Target",
            "--model-path",
            str(model),
        ],
    )

    assert result.exit_code == 0, result.output
    assert "Enrolled" in result.output
    assert "my_target" in result.output
    assert "descriptive tracking cue" in result.output

    saved = enrollment_dir / "my_target.json"
    assert saved.exists()
    data = json.loads(saved.read_text())
    assert data["name"] == "my_target"
    assert data["embedding_model_name"] == "wespeaker_voxceleb_resnet34"
    assert data["embedding_model_version"] == "LM"
    assert data["artifact_sha256"] == (
        "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"
    )
    assert data["preprocessing_id"] == (
        "114537c08f23d34dbf0df7b208717449af19ed6b9690fc54ff1a998312dce3d5"
    )
    assert len(data["embedding"]) == 256
    # source_sha256 must be the actual SHA256 of the on-disk audio bytes,
    # not a truncated or constant value — this is the provenance trail.
    assert data["source_sha256"] == hashlib.sha256(audio.read_bytes()).hexdigest()


def test_enroll_reference_hashes_source_in_chunks(
    enrollment_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Guard against a buffered-read regression: write >1 MiB of
    # deterministic-but-non-repeating bytes and confirm the stored
    # sha256 still matches hashlib's whole-file digest.
    audio = tmp_path / "large.wav"
    payload = bytes((i * 17 + 3) & 0xFF for i in range(2_000_000))
    audio.write_bytes(payload)

    model = tmp_path / "m.onnx"
    model.write_bytes(b"fake-model")

    monkeypatch.setattr(enrollment_cmd.neural, "is_available", lambda: True)
    monkeypatch.setattr("vocal_analyzer.engine.audio.load_audio", lambda _p: MagicMock())
    embedding = np.array([0.6, 0.8] + [0.0] * 254, dtype=np.float32)
    monkeypatch.setattr(
        "vocal_analyzer.engine.neural.speaker_embedding.compute_speaker_embedding",
        lambda _s, _m, _p: (embedding, "wespeaker_voxceleb_resnet34", "LM"),
    )

    result = runner.invoke(
        app,
        [
            "enroll-reference",
            str(audio),
            "--name",
            "large",
            "--model-path",
            str(model),
        ],
    )

    assert result.exit_code == 0, result.output
    data = json.loads((enrollment_dir / "large.json").read_text())
    assert data["source_sha256"] == hashlib.sha256(payload).hexdigest()


def test_enroll_reference_errors_when_runtime_missing(
    enrollment_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = _write_audio(tmp_path)
    model = tmp_path / "m.onnx"
    model.write_bytes(b"x")
    monkeypatch.setattr(enrollment_cmd.neural, "is_available", lambda: False)

    result = runner.invoke(
        app,
        [
            "enroll-reference",
            str(audio),
            "--name",
            "target",
            "--model-path",
            str(model),
        ],
    )

    assert result.exit_code == 1
    assert "onnxruntime is not installed" in result.output
    assert not any(enrollment_dir.glob("*.json"))


def test_enroll_reference_errors_when_model_file_missing(
    enrollment_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = _write_audio(tmp_path)
    missing = tmp_path / "missing.onnx"
    monkeypatch.setattr(enrollment_cmd.neural, "is_available", lambda: True)

    result = runner.invoke(
        app,
        [
            "enroll-reference",
            str(audio),
            "--name",
            "target",
            "--model-path",
            str(missing),
        ],
    )

    assert result.exit_code == 1
    assert "Model file not found" in result.output
    assert "wespeaker.md" in result.output


def test_enroll_reference_errors_on_invalid_name(
    enrollment_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio = _write_audio(tmp_path)
    model = tmp_path / "m.onnx"
    model.write_bytes(b"x")
    monkeypatch.setattr(enrollment_cmd.neural, "is_available", lambda: True)
    monkeypatch.setattr("vocal_analyzer.engine.audio.load_audio", lambda _p: MagicMock())
    monkeypatch.setattr(
        "vocal_analyzer.engine.neural.speaker_embedding.compute_speaker_embedding",
        lambda _s, _m, _p: (np.ones(256, dtype=np.float32), "m", "v"),
    )

    result = runner.invoke(
        app,
        [
            "enroll-reference",
            str(audio),
            "--name",
            "bad name",
            "--model-path",
            str(model),
        ],
    )

    assert result.exit_code == 1
    assert "lowercase" in result.output or "letters" in result.output


def test_enroll_reference_surfaces_audio_load_error(
    enrollment_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.audio import AudioLoadError

    audio = _write_audio(tmp_path)
    model = tmp_path / "m.onnx"
    model.write_bytes(b"x")
    monkeypatch.setattr(enrollment_cmd.neural, "is_available", lambda: True)

    def raise_load(_path: Path):
        raise AudioLoadError("corrupt WAV")

    monkeypatch.setattr("vocal_analyzer.engine.audio.load_audio", raise_load)

    result = runner.invoke(
        app,
        [
            "enroll-reference",
            str(audio),
            "--name",
            "target",
            "--model-path",
            str(model),
        ],
    )

    assert result.exit_code == 1
    assert "corrupt WAV" in result.output


def test_enroll_reference_surfaces_sha_mismatch(
    enrollment_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.neural.manifest import ModelIntegrityError

    audio = _write_audio(tmp_path)
    model = tmp_path / "m.onnx"
    model.write_bytes(b"x")
    monkeypatch.setattr(enrollment_cmd.neural, "is_available", lambda: True)
    monkeypatch.setattr("vocal_analyzer.engine.audio.load_audio", lambda _p: MagicMock())

    def raise_integrity(_s, _m, _p):
        raise ModelIntegrityError("sha256 mismatch")

    monkeypatch.setattr(
        "vocal_analyzer.engine.neural.speaker_embedding.compute_speaker_embedding",
        raise_integrity,
    )

    result = runner.invoke(
        app,
        [
            "enroll-reference",
            str(audio),
            "--name",
            "target",
            "--model-path",
            str(model),
        ],
    )

    assert result.exit_code == 1
    assert "sha256 mismatch" in result.output


def test_list_references_empty(
    enrollment_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The list command reads from list_enrollments which defaults to the
    # user_data_dir path; monkeypatch it to point at the tmp directory
    # directly to keep the test hermetic.
    import vocal_analyzer.cli.enrollment_cmd as cmd

    monkeypatch.setattr(cmd, "list_enrollments", lambda: [])

    result = runner.invoke(app, ["list-references"])

    assert result.exit_code == 0
    assert "No enrolled references" in result.output


def test_list_references_renders_table(
    enrollment_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vocal_analyzer.cli.enrollment_cmd as cmd
    from vocal_analyzer.storage.enrollments import Enrollment

    entries = [
        Enrollment(
            name="alice",
            embedding=(1.0, 0.0),
            embedding_model_name="wespeaker_voxceleb_resnet34",
            embedding_model_version="LM",
            source_path="/a.wav",
            source_sha256="sha_a",
            created_at="2026-04-18T10:00:00+00:00",
        ),
        Enrollment(
            name="bob",
            embedding=(0.0, 1.0),
            embedding_model_name="wespeaker_voxceleb_resnet34",
            embedding_model_version="LM",
            source_path="/b.wav",
            source_sha256="sha_b",
            created_at="2026-04-18T11:00:00+00:00",
        ),
    ]
    monkeypatch.setattr(cmd, "list_enrollments", lambda: entries)

    result = runner.invoke(app, ["list-references"])

    assert result.exit_code == 0
    assert "alice" in result.output
    assert "bob" in result.output
    assert "wespeaker_voxceleb_resnet34" in result.output
