"""Tests for load_inference_session error paths and delegation."""

from __future__ import annotations

import hashlib
import sys
from types import SimpleNamespace

import pytest

from vocal_analyzer.engine import neural
from vocal_analyzer.engine.neural.manifest import (
    ModelIntegrityError,
    NeuralModelManifest,
)
from vocal_analyzer.engine.neural.session import (
    clear_session_cache,
    get_cached_inference_session,
    load_inference_session,
)


def _manifest_for(path, **overrides) -> NeuralModelManifest:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    defaults = dict(
        name="stub",
        version="v1",
        sha256=digest,
        filename=path.name,
    )
    defaults.update(overrides)
    return NeuralModelManifest(**defaults)


def _install_stub_onnxruntime(monkeypatch):
    calls: list[dict] = []

    class FakeInferenceSession:
        def __init__(self, path, sess_options=None, providers=None):
            calls.append(
                {
                    "path": path,
                    "sess_options": sess_options,
                    "providers": providers,
                }
            )
            self.path = path
            self.providers = providers

    stub = SimpleNamespace(InferenceSession=FakeInferenceSession)
    monkeypatch.setitem(sys.modules, "onnxruntime", stub)
    return calls


def test_load_raises_without_onnxruntime(monkeypatch, tmp_path):
    path = tmp_path / "m.onnx"
    path.write_bytes(b"payload")
    manifest = _manifest_for(path)
    monkeypatch.setitem(sys.modules, "onnxruntime", None)

    with pytest.raises(neural.OnnxRuntimeNotAvailableError):
        load_inference_session(manifest, path)


def test_load_raises_on_missing_file(monkeypatch, tmp_path):
    path = tmp_path / "missing.onnx"
    manifest = NeuralModelManifest(name="x", version="v1", sha256="0" * 64, filename="missing.onnx")
    _install_stub_onnxruntime(monkeypatch)

    with pytest.raises(FileNotFoundError):
        load_inference_session(manifest, path)


def test_load_raises_on_sha_mismatch(monkeypatch, tmp_path):
    path = tmp_path / "m.onnx"
    path.write_bytes(b"real payload")
    manifest = NeuralModelManifest(name="x", version="v1", sha256="0" * 64, filename="m.onnx")
    _install_stub_onnxruntime(monkeypatch)

    with pytest.raises(ModelIntegrityError):
        load_inference_session(manifest, path)


def test_load_returns_inference_session_on_success(monkeypatch, tmp_path):
    path = tmp_path / "m.onnx"
    path.write_bytes(b"correct payload")
    manifest = _manifest_for(path)
    calls = _install_stub_onnxruntime(monkeypatch)

    session = load_inference_session(manifest, path, providers=["CPUExecutionProvider"])

    assert len(calls) == 1
    assert calls[0]["path"] == str(path)
    assert calls[0]["providers"] == ["CPUExecutionProvider"]
    assert calls[0]["sess_options"] is None
    assert session.path == str(path)


def test_load_passes_session_options_through(monkeypatch, tmp_path):
    path = tmp_path / "m.onnx"
    path.write_bytes(b"opts payload")
    manifest = _manifest_for(path)
    calls = _install_stub_onnxruntime(monkeypatch)

    sentinel = object()
    load_inference_session(manifest, path, session_options=sentinel)

    assert calls[0]["sess_options"] is sentinel


@pytest.mark.parametrize("file_present", [False, True])
def test_missing_runtime_wins_over_file_state(monkeypatch, tmp_path, file_present):
    # load_inference_session calls _require_onnxruntime() first (session.py:68),
    # so the missing-runtime error wins whether the file is absent or present
    # (and thus sha-mismatched). The user needs the install hint before they
    # can act on either; swapping the order would send them chasing a download
    # they still can't use. The file state is dead setup either way.
    path = tmp_path / "m.onnx"
    if file_present:
        path.write_bytes(b"whatever payload")
    manifest = NeuralModelManifest(name="x", version="v1", sha256="0" * 64, filename="m.onnx")
    monkeypatch.setitem(sys.modules, "onnxruntime", None)

    with pytest.raises(neural.OnnxRuntimeNotAvailableError):
        load_inference_session(manifest, path)


def test_get_cached_inference_session_reuses_session(monkeypatch, tmp_path):
    """Two loads with identical inputs return the same session, built once."""
    path = tmp_path / "m.onnx"
    path.write_bytes(b"cached payload")
    manifest = _manifest_for(path)
    calls = _install_stub_onnxruntime(monkeypatch)
    clear_session_cache()
    try:
        first = get_cached_inference_session(manifest, path)
        second = get_cached_inference_session(manifest, path)

        assert first is second, "cache hit must return the same session object"
        assert len(calls) == 1, "InferenceSession must be constructed only once"
    finally:
        clear_session_cache()


def test_clear_session_cache_forces_rebuild(monkeypatch, tmp_path):
    """clear_session_cache() drops the cached session so the next load rebuilds."""
    path = tmp_path / "m.onnx"
    path.write_bytes(b"rebuild payload")
    manifest = _manifest_for(path)
    calls = _install_stub_onnxruntime(monkeypatch)
    clear_session_cache()
    try:
        first = get_cached_inference_session(manifest, path)
        clear_session_cache()
        rebuilt = get_cached_inference_session(manifest, path)

        assert rebuilt is not first, "clearing the cache must force a fresh session"
        assert len(calls) == 2, "each cold load reconstructs the session"
    finally:
        clear_session_cache()
