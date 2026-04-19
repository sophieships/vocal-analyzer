"""Tests for the optional neural-inference availability guard."""

from __future__ import annotations

import builtins
import importlib
import sys

import pytest

from vocal_analyzer.engine import neural


def test_module_imports_without_onnxruntime(monkeypatch):
    # Even if onnxruntime is missing, importing the package must succeed:
    # analyzer/import paths depend on this being side-effect-free.
    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    importlib.reload(neural)

    assert hasattr(neural, "is_available")
    assert hasattr(neural, "OnnxRuntimeNotAvailableError")


def test_is_available_returns_false_when_missing(monkeypatch):
    real_import = builtins.__import__

    def _broken_import(name, *args, **kwargs):
        if name == "onnxruntime":
            raise ImportError("stubbed missing")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _broken_import)
    assert neural.is_available() is False


def test_is_available_returns_true_when_present(monkeypatch):
    stub = type(sys)("onnxruntime")
    monkeypatch.setitem(sys.modules, "onnxruntime", stub)

    assert neural.is_available() is True


def test_require_onnxruntime_raises_clear_error(monkeypatch):
    real_import = builtins.__import__

    def _broken_import(name, *args, **kwargs):
        if name == "onnxruntime":
            raise ImportError("simulated absent wheel")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _broken_import)
    with pytest.raises(neural.OnnxRuntimeNotAvailableError, match="uv sync --extra neural"):
        neural._require_onnxruntime()


def test_require_onnxruntime_preserves_import_cause(monkeypatch):
    real_import = builtins.__import__

    def _broken_import(name, *args, **kwargs):
        if name == "onnxruntime":
            raise ImportError("underlying cause")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _broken_import)
    with pytest.raises(neural.OnnxRuntimeNotAvailableError) as exc_info:
        neural._require_onnxruntime()

    assert isinstance(exc_info.value.__cause__, ImportError)
    assert "underlying cause" in str(exc_info.value.__cause__)


def test_require_onnxruntime_returns_module_when_available(monkeypatch):
    stub = type(sys)("onnxruntime")
    stub.InferenceSession = object  # placeholder — real sessions tested elsewhere
    monkeypatch.setitem(sys.modules, "onnxruntime", stub)

    module = neural._require_onnxruntime()
    assert module is stub
