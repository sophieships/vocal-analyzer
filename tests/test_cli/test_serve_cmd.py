"""Tests for the serve CLI command."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from types import ModuleType
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from vocal_analyzer.cli.app import app

runner = CliRunner()


@contextmanager
def _installed_uvicorn(module: ModuleType | None) -> Iterator[None]:
    """Replace uvicorn alone; None makes importing it fail.

    ``patch.dict`` on ``sys.modules`` also drops every module first imported inside it, so
    the web modules ``serve`` loads would be imported a second time by a later test.
    """
    with pytest.MonkeyPatch.context() as patched:
        patched.setitem(sys.modules, "uvicorn", module)
        yield


def test_serve_requires_uvicorn():
    with _installed_uvicorn(None):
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

    with _installed_uvicorn(fake_uvicorn):
        result = runner.invoke(app, ["serve", "--host", "0.0.0.0", "--port", "9000", "--no-open"])

    assert result.exit_code == 0
    assert "http://0.0.0.0:9000" in result.output
    assert captured["kwargs"] == {"host": "0.0.0.0", "port": 9000, "log_level": "warning"}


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
        _installed_uvicorn(_fake_uvicorn()),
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
        _installed_uvicorn(_fake_uvicorn()),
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


def _serve(args: list[str]) -> tuple[object, str]:
    """Run serve with a fake uvicorn; return the app it would have served and the output."""
    captured: dict[str, object] = {}
    module = ModuleType("uvicorn")
    module.run = lambda app_obj, **_kwargs: captured.setdefault("app", app_obj)  # type: ignore[attr-defined]
    with _installed_uvicorn(module):
        result = runner.invoke(app, ["serve", "--no-open", *args])
    assert result.exit_code == 0, result.output
    return captured["app"], " ".join(result.output.split())


def _status(served: object, base_url: str) -> int:
    from fastapi.testclient import TestClient

    return TestClient(served, base_url=base_url).get("/api/v1/health").status_code  # type: ignore[arg-type]


def test_serve_answers_the_bound_address_and_each_allow_host(monkeypatch) -> None:
    monkeypatch.setenv("VOCAL_ALLOWED_HOSTS", "laptop.tail.ts.net")
    served, _ = _serve(
        ["--host", "192.168.1.20", "--allow-host", "phone.tail.ts.net", "--allow-host", "nas"]
    )
    assert _status(served, "http://192.168.1.20:8642") == 200
    assert _status(served, "https://phone.tail.ts.net") == 200
    assert _status(served, "http://nas:8642") == 200
    assert _status(served, "https://laptop.tail.ts.net") == 200
    assert _status(served, "http://localhost:8642") == 200
    assert _status(served, "http://attacker.example:8642") == 400


def test_serve_on_all_interfaces_does_not_answer_every_name(monkeypatch) -> None:
    monkeypatch.delenv("VOCAL_ALLOWED_HOSTS", raising=False)
    served, _ = _serve(["--host", "0.0.0.0"])
    assert _status(served, "http://127.0.0.1:8642") == 200
    assert _status(served, "http://0.0.0.0:8642") == 400
    assert _status(served, "http://192.168.1.20:8642") == 400


def test_serve_warns_on_a_reachable_address_without_an_access_key(monkeypatch) -> None:
    monkeypatch.delenv("VOCAL_WEB_SECRET", raising=False)
    monkeypatch.delenv("VOCAL_PUBLISHED_HOST", raising=False)
    _, output = _serve(["--host", "0.0.0.0"])
    assert "0.0.0.0 is reachable from other devices" in output
    assert "VOCAL_WEB_SECRET is not set" in output


def test_serve_does_not_warn_on_loopback_or_with_an_access_key(monkeypatch) -> None:
    monkeypatch.delenv("VOCAL_WEB_SECRET", raising=False)
    monkeypatch.delenv("VOCAL_PUBLISHED_HOST", raising=False)
    for host in ("127.0.0.1", "localhost", "::1", "127.0.0.2"):
        _, output = _serve(["--host", host])
        assert "reachable from other devices" not in output, host
    monkeypatch.setenv("VOCAL_WEB_SECRET", "s3cret")
    _, output = _serve(["--host", "0.0.0.0"])
    assert "reachable from other devices" not in output


def test_serve_in_a_container_warns_by_the_published_address(monkeypatch) -> None:
    monkeypatch.delenv("VOCAL_WEB_SECRET", raising=False)
    monkeypatch.setenv("VOCAL_PUBLISHED_HOST", "127.0.0.1")
    _, output = _serve(["--host", "0.0.0.0"])
    assert "reachable from other devices" not in output
    monkeypatch.setenv("VOCAL_PUBLISHED_HOST", "192.168.1.20")
    _, output = _serve(["--host", "0.0.0.0"])
    assert "192.168.1.20 is reachable from other devices" in output
