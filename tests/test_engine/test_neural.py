"""Tests for the optional neural-inference availability guard."""

from __future__ import annotations

import builtins
import subprocess
import sys

import pytest

from vocal_analyzer.engine import neural


def test_module_imports_without_onnxruntime():
    # Even if onnxruntime is missing, importing the package must succeed:
    # analyzer/import paths depend on this being side-effect-free.
    #
    # Runs in a subprocess: an in-process importlib.reload(neural) permanently
    # forks the module's class identities within the worker (anything imported
    # before the reload holds the old OnnxRuntimeNotAvailableError, anything
    # after holds the new one), which made except-clauses in OTHER tests
    # order-dependently miss the exception under pytest-xdist.
    code = (
        "import sys; sys.modules['onnxruntime'] = None; "
        "from vocal_analyzer.engine import neural; "
        "assert hasattr(neural, 'is_available'); "
        "assert hasattr(neural, 'OnnxRuntimeNotAvailableError')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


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


def test_is_available_returns_false_on_non_import_error(monkeypatch):
    # Some onnxruntime wheels raise ``RuntimeError`` at first import
    # when a GPU provider fails to initialise. ``is_available`` must
    # still return False, not crash the caller.
    real_import = builtins.__import__

    def _flaky_import(name, *args, **kwargs):
        if name == "onnxruntime":
            raise RuntimeError("simulated provider init failure")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _flaky_import)
    assert neural.is_available() is False


def test_is_available_returns_false_on_broken_wheel_os_error(monkeypatch):
    # A broken/incompatible wheel whose shared library cannot be loaded
    # surfaces as ``OSError`` (e.g. a missing ``libcudart``) at import.
    # ``is_available`` treats that as "not available" rather than crashing.
    real_import = builtins.__import__

    def _broken_wheel_import(name, *args, **kwargs):
        if name == "onnxruntime":
            raise OSError("libcudart.so: cannot open shared object file")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _broken_wheel_import)
    assert neural.is_available() is False


def test_is_available_propagates_unexpected_exception(monkeypatch):
    # ``is_available`` only flattens the *expected* import failure modes
    # (ImportError/OSError/RuntimeError) to False. An unexpected exception
    # type — likely a bug in the probe rather than a benign "missing
    # onnxruntime" — must propagate rather than be masked as "unavailable".
    real_import = builtins.__import__

    def _unexpected_import(name, *args, **kwargs):
        if name == "onnxruntime":
            raise ValueError("unexpected probe failure")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _unexpected_import)
    with pytest.raises(ValueError, match="unexpected probe failure"):
        neural.is_available()


def test_is_available_lets_keyboard_interrupt_propagate(monkeypatch):
    # ``is_available`` must catch any ``Exception`` subclass to preserve
    # its "never raises" contract, but ``BaseException`` subclasses like
    # ``KeyboardInterrupt`` and ``SystemExit`` have to escape so users
    # can still Ctrl-C out of a hung onnxruntime import.
    real_import = builtins.__import__

    def _interrupt_import(name, *args, **kwargs):
        if name == "onnxruntime":
            raise KeyboardInterrupt()
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _interrupt_import)
    with pytest.raises(KeyboardInterrupt):
        neural.is_available()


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
