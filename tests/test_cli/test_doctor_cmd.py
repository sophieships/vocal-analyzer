"""Tests for the `vocal-analyzer doctor` capability report."""

from __future__ import annotations

import importlib.util

from typer.testing import CliRunner

from vocal_analyzer.cli.app import app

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


def test_doctor_runs_and_exits_zero() -> None:
    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 0
    assert "doctor" in result.output
    # Every capability row's label surfaces (words that cannot be line-wrapped).
    for token in ("ffmpeg", "faster-whisper", "onnxruntime", "WeSpeaker"):
        assert token in result.output


def test_doctor_flags_missing_extras_with_install_hints(monkeypatch) -> None:
    _patch_find_spec(monkeypatch, present=False)

    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 0
    assert "missing" in result.output
    # The exact extra names appear as install hints for the missing capabilities.
    assert "transcribe" in result.output
    assert "neural" in result.output


def test_doctor_reports_available_when_specs_resolve(monkeypatch) -> None:
    _patch_find_spec(monkeypatch, present=True)

    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 0
    assert "available" in result.output
