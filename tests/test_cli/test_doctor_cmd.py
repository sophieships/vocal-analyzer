"""Tests for the `vocal-analyzer doctor` capability report."""

from __future__ import annotations

import importlib.util
import shutil

import pytest
from typer.testing import CliRunner

from vocal_analyzer.cli.app import app
from vocal_analyzer.cli.display import console
from vocal_analyzer.config import UserConfig

runner = CliRunner()

# Optional dependencies doctor probes via find_spec. The tests toggle only
# these and delegate every other lookup to the real resolver so typer/rich
# internals are unaffected.
_OPTIONAL = {"faster_whisper", "mlx_whisper", "onnxruntime", "fastapi", "uvicorn"}


def _patch_find_spec(monkeypatch, present: bool) -> None:
    real = importlib.util.find_spec

    def fake(name, *args, **kwargs):
        if name in _OPTIONAL:
            return object() if present else None
        return real(name, *args, **kwargs)

    monkeypatch.setattr(importlib.util, "find_spec", fake)


def test_doctor_flags_missing_extras_with_install_hints(monkeypatch) -> None:
    _patch_find_spec(monkeypatch, present=False)

    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 0
    assert "missing" in result.output
    # Missing extras point at the command that installs all of them together.
    assert "make sync" in result.output


def test_doctor_reports_available_when_specs_resolve(monkeypatch) -> None:
    _patch_find_spec(monkeypatch, present=True)

    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 0
    assert "available" in result.output


def _flat(output: str) -> str:
    """Join a table row's cells with single spaces."""
    return " ".join(output.replace("│", " ").split())


@pytest.fixture(autouse=True)
def _wide_console(monkeypatch) -> None:
    # Wide enough that no cell wraps, so each row prints on one line.
    monkeypatch.setattr(console, "width", 250)


@pytest.fixture
def _faster_whisper_backend(monkeypatch) -> None:
    _patch_find_spec(monkeypatch, present=True)
    monkeypatch.setattr("vocal_analyzer.engine.transcription._is_macos_arm64", lambda: False)
    monkeypatch.setattr("vocal_analyzer.cli.doctor_cmd.load_config", UserConfig)


@pytest.mark.usefixtures("_faster_whisper_backend")
def test_doctor_reports_a_cached_whisper_model_as_available(hf_cache) -> None:
    hf_cache("Systran/faster-whisper-small", ("config.json", "model.bin", "tokenizer.json"))

    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 0
    assert "transcription — faster-whisper model 'small' available" in _flat(result.output)


@pytest.mark.usefixtures("_faster_whisper_backend")
def test_doctor_names_the_download_a_missing_whisper_model_causes(hf_cache) -> None:
    hf_cache("Systran/faster-whisper-small", ("config.json",))

    result = runner.invoke(app, ["doctor"])

    output = _flat(result.output)
    assert "transcription — faster-whisper model 'small' missing" in output
    assert "uv run vocal-analyzer warm-whisper --model small" in output
    assert "downloads about 460 MB from Hugging Face" in output


def test_doctor_says_what_a_missing_ffmpeg_disables(monkeypatch) -> None:
    real_which = shutil.which
    monkeypatch.setattr(
        shutil, "which", lambda name, *a, **k: None if name == "ffmpeg" else real_which(name)
    )

    result = runner.invoke(app, ["doctor"])

    output = _flat(result.output)
    assert "ffmpeg (audio decode) missing" in output
    assert ".m4a files cannot be read and MLX transcription fails" in output
