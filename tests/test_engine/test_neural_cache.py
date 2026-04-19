"""Tests for the neural model cache path helpers."""

from __future__ import annotations

from pathlib import Path

import pytest
from platformdirs import user_cache_dir

from vocal_analyzer.engine.neural.cache import (
    CACHE_ENV_VAR,
    default_model_cache_dir,
    resolve_model_path,
)


def test_default_cache_dir_uses_platformdirs(monkeypatch):
    monkeypatch.delenv(CACHE_ENV_VAR, raising=False)

    result = default_model_cache_dir()

    assert result == Path(user_cache_dir("vocal-analyzer")) / "models"


def test_default_cache_dir_respects_env_override(monkeypatch, tmp_path):
    override = tmp_path / "custom-cache"
    monkeypatch.setenv(CACHE_ENV_VAR, str(override))

    assert default_model_cache_dir() == override


def test_default_cache_dir_ignores_empty_env(monkeypatch):
    # An explicitly empty env var should fall back to the platform default
    # rather than resolving to the current working directory.
    monkeypatch.setenv(CACHE_ENV_VAR, "")

    assert default_model_cache_dir() == Path(user_cache_dir("vocal-analyzer")) / "models"


def test_default_cache_dir_ignores_whitespace_env(monkeypatch):
    # Whitespace-only values are treated as unset. Otherwise
    # ``VOCAL_ANALYZER_MODEL_CACHE="   "`` would silently resolve to a
    # ``Path("   ")`` directory relative to CWD and scatter model files.
    monkeypatch.setenv(CACHE_ENV_VAR, "   ")

    assert default_model_cache_dir() == Path(user_cache_dir("vocal-analyzer")) / "models"


def test_default_cache_dir_strips_surrounding_whitespace(monkeypatch, tmp_path):
    # Paths are usable even when a shell leaves trailing whitespace on export.
    override = tmp_path / "wrapped"
    monkeypatch.setenv(CACHE_ENV_VAR, f"  {override}  ")

    assert default_model_cache_dir() == override


def test_resolve_model_path_layout(tmp_path):
    path = resolve_model_path(
        "wespeaker-resnet34",
        "v1",
        "model.onnx",
        cache_dir=tmp_path,
    )

    assert path == tmp_path / "wespeaker-resnet34" / "v1" / "model.onnx"


def test_resolve_model_path_uses_default_when_no_cache_dir(monkeypatch, tmp_path):
    monkeypatch.setenv(CACHE_ENV_VAR, str(tmp_path))

    path = resolve_model_path("dummy", "v2", "m.onnx")

    assert path == tmp_path / "dummy" / "v2" / "m.onnx"


def test_resolve_model_path_does_not_touch_filesystem(tmp_path):
    path = resolve_model_path("x", "v1", "m.onnx", cache_dir=tmp_path)

    assert not path.exists()
    assert not path.parent.exists()


@pytest.mark.parametrize(
    ("name", "version", "filename"),
    [
        ("", "v1", "m.onnx"),
        ("a", "", "m.onnx"),
        ("a", "v1", ""),
    ],
)
def test_resolve_model_path_rejects_empty_parts(name, version, filename, tmp_path):
    with pytest.raises(ValueError, match="must be a non-empty string"):
        resolve_model_path(name, version, filename, cache_dir=tmp_path)
