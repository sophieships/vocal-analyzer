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
