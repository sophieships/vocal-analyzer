"""Tests for the serve CLI command."""

from __future__ import annotations

from types import ModuleType
from unittest.mock import patch

from typer.testing import CliRunner

from vocal_analyzer.cli.app import app

runner = CliRunner()


def test_serve_requires_uvicorn():
    with patch.dict("sys.modules", {"uvicorn": None}):
        result = runner.invoke(app, ["serve", "--no-open"])

    assert result.exit_code == 1
    assert "Web dependencies not installed" in result.output
    # The diagnostic should name the actual missing module so a
    # `benchmarks`/`onnxruntime` transitive failure can't masquerade
    # as a missing-extra issue (the regression this format guards).
    assert "uvicorn" in result.output


def test_serve_starts_uvicorn_without_opening_browser():
    fake_uvicorn = ModuleType("uvicorn")
    captured: dict[str, object] = {}

    def _run(app_obj, **kwargs):
        captured["app"] = app_obj
        captured["kwargs"] = kwargs

    fake_uvicorn.run = _run  # type: ignore[attr-defined]

    with patch.dict("sys.modules", {"uvicorn": fake_uvicorn}):
        result = runner.invoke(app, ["serve", "--host", "0.0.0.0", "--port", "9000", "--no-open"])

    assert result.exit_code == 0
    assert "http://0.0.0.0:9000" in result.output
    assert captured["kwargs"] == {"host": "0.0.0.0", "port": 9000, "log_level": "warning"}


def test_serve_real_importerror_shows_uv_install_hint():
    original_import = __import__

    def _import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "vocal_analyzer.web.app":
            raise ImportError(
                "No module named 'vocal_analyzer.web.app'",
                name="vocal_analyzer.web.app",
            )
        return original_import(name, globals, locals, fromlist, level)

    with patch("builtins.__import__", side_effect=_import):
        result = runner.invoke(app, ["serve", "--no-open"])

    assert result.exit_code == 1
    assert "Web dependencies not installed" in result.output
    assert "uv sync --extra web" in result.output
    assert "vocal_analyzer.web.app" in result.output


def test_serve_importerror_surfaces_transitive_module_name():
    """A non-extras module failing to import (e.g. benchmarks) should
    name itself in the error so users don't chase the wrong fix."""
    original_import = __import__

    def _import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "vocal_analyzer.web.app":
            raise ImportError("No module named 'benchmarks'", name="benchmarks")
        return original_import(name, globals, locals, fromlist, level)

    with patch("builtins.__import__", side_effect=_import):
        result = runner.invoke(app, ["serve", "--no-open"])

    assert result.exit_code == 1
    assert "benchmarks" in result.output


def _fake_uvicorn() -> ModuleType:
    module = ModuleType("uvicorn")
    module.run = lambda _app, **_kwargs: None  # type: ignore[attr-defined]
    return module


def test_serve_warns_when_optional_capabilities_missing():
    """A stripped web install must announce reduced capabilities at startup."""
    with (
        patch.dict("sys.modules", {"uvicorn": _fake_uvicorn()}),
        patch(
            "vocal_analyzer.capabilities.transcription_capabilities",
            return_value={"faster_whisper": False, "mlx": False},
        ),
        patch(
            "vocal_analyzer.capabilities.speaker_similarity_capabilities",
            return_value={"onnxruntime": False, "model_present": False},
        ),
    ):
        result = runner.invoke(app, ["serve", "--no-open"])

    assert result.exit_code == 0
    output = result.output.replace("\n", " ")
    assert "reduced capabilities" in output
    assert "whisper transcription" in output
    assert "speaker similarity" in output.lower()


def test_serve_no_banner_when_all_capabilities_present():
    """A full install stays quiet — no reduced-capability banner."""
    with (
        patch.dict("sys.modules", {"uvicorn": _fake_uvicorn()}),
        patch(
            "vocal_analyzer.capabilities.transcription_capabilities",
            return_value={"faster_whisper": True, "mlx": False},
        ),
        patch(
            "vocal_analyzer.capabilities.speaker_similarity_capabilities",
            return_value={"onnxruntime": True, "model_present": True},
        ),
    ):
        result = runner.invoke(app, ["serve", "--no-open"])

    assert result.exit_code == 0
    assert "reduced capabilities" not in result.output
