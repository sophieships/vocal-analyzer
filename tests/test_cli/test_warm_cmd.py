"""Tests for the `vocal-analyzer warm-whisper` prefetch command."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from vocal_analyzer.cli.app import app
from vocal_analyzer.cli.config import UserConfig

runner = CliRunner()


@pytest.fixture(autouse=True)
def _default_backend(monkeypatch):
    monkeypatch.setattr("vocal_analyzer.engine.transcription._is_macos_arm64", lambda: False)
    monkeypatch.setattr("vocal_analyzer.cli.warm_cmd.load_config", UserConfig)


def _fake_hf(calls: list[str]):
    def snapshot_download(repo_id, *args, **kwargs):
        calls.append(repo_id)
        return "/tmp/hf-cache/models--Systran--faster-whisper"

    return SimpleNamespace(snapshot_download=snapshot_download)


def test_warm_whisper_downloads_default_model(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setitem(sys.modules, "huggingface_hub", _fake_hf(calls))

    result = runner.invoke(app, ["warm-whisper"])

    assert result.exit_code == 0, result.output
    assert calls == ["Systran/faster-whisper-small"]
    assert "Cached" in result.output


def test_warm_whisper_uses_selected_model(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setitem(sys.modules, "huggingface_hub", _fake_hf(calls))

    result = runner.invoke(app, ["warm-whisper", "--model", "tiny"])

    assert result.exit_code == 0, result.output
    assert calls == ["Systran/faster-whisper-tiny"]


def test_warm_whisper_rejects_unknown_model(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setitem(sys.modules, "huggingface_hub", _fake_hf(calls))

    result = runner.invoke(app, ["warm-whisper", "--model", "enormous"])

    assert result.exit_code != 0
    assert calls == []


def test_warm_whisper_missing_dependency_prints_hint(monkeypatch) -> None:
    # A None entry in sys.modules makes `import huggingface_hub` raise ImportError.
    monkeypatch.setitem(sys.modules, "huggingface_hub", None)

    result = runner.invoke(app, ["warm-whisper"])

    assert result.exit_code == 1
    # Collapse rich's line-wrapping so the hint matches regardless of width.
    normalized = " ".join(result.output.split())
    assert "uv sync --extra transcribe" in normalized


def test_warm_whisper_auto_warms_mlx_on_apple_silicon(monkeypatch):
    calls = []
    monkeypatch.setitem(sys.modules, "huggingface_hub", _fake_hf(calls))
    monkeypatch.setattr("vocal_analyzer.engine.transcription._is_macos_arm64", lambda: True)
    monkeypatch.setattr(
        "vocal_analyzer.engine.transcription._is_mlx_whisper_installed", lambda: True
    )
    result = runner.invoke(app, ["warm-whisper", "--model", "tiny"])
    assert result.exit_code == 0, result.output
    assert calls == ["mlx-community/whisper-tiny-mlx"]


def test_warm_whisper_warms_the_configured_backend(monkeypatch):
    calls = []
    monkeypatch.setitem(sys.modules, "huggingface_hub", _fake_hf(calls))
    monkeypatch.setattr("vocal_analyzer.engine.transcription._is_macos_arm64", lambda: True)
    monkeypatch.setattr(
        "vocal_analyzer.engine.transcription._is_mlx_whisper_installed", lambda: True
    )
    monkeypatch.setattr(
        "vocal_analyzer.cli.warm_cmd.load_config",
        lambda: UserConfig(whisper_backend="faster-whisper"),
    )
    result = runner.invoke(app, ["warm-whisper", "--model", "tiny"])
    assert result.exit_code == 0, result.output
    assert calls == ["Systran/faster-whisper-tiny"]
