"""Regression: the neural tier must stay strictly optional.

These tests lock the rule that ``vocal_analyzer`` never imports
``onnxruntime`` at module load time. If any production import path
starts to require the ``[neural]`` extra, these tests fail loudly.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap


def _run_without_onnxruntime(code: str) -> subprocess.CompletedProcess:
    # Block onnxruntime from the child interpreter so we exercise the
    # "extra not installed" behaviour even when the dev environment
    # happens to have it available.
    script = textwrap.dedent(
        f"""
        import sys
        sys.modules['onnxruntime'] = None
        {code}
        """
    )
    return subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )


def test_top_level_import_does_not_require_onnxruntime():
    result = _run_without_onnxruntime("import vocal_analyzer")

    assert result.returncode == 0, result.stderr


def test_analyzer_import_does_not_require_onnxruntime():
    result = _run_without_onnxruntime("from vocal_analyzer.engine.analyzer import analyze_sound")

    assert result.returncode == 0, result.stderr


def test_neural_package_import_does_not_require_onnxruntime():
    result = _run_without_onnxruntime(
        "from vocal_analyzer.engine import neural; "
        "print(neural.is_available())"
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"


def test_neural_submodule_imports_do_not_require_onnxruntime():
    # cache and manifest are pure stdlib; session defers the onnxruntime
    # import into load_inference_session.
    result = _run_without_onnxruntime(
        "import vocal_analyzer.engine.neural.cache; "
        "import vocal_analyzer.engine.neural.manifest; "
        "import vocal_analyzer.engine.neural.session"
    )

    assert result.returncode == 0, result.stderr


def test_load_inference_session_without_extra_prints_install_hint(tmp_path):
    model_path = tmp_path / "m.onnx"
    model_path.write_bytes(b"payload-bytes")

    script = textwrap.dedent(
        f"""
        import sys, hashlib, pathlib
        sys.modules['onnxruntime'] = None
        data = pathlib.Path({str(model_path)!r}).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        from vocal_analyzer.engine.neural.manifest import NeuralModelManifest
        from vocal_analyzer.engine.neural.session import load_inference_session
        from vocal_analyzer.engine.neural import OnnxRuntimeNotAvailableError
        manifest = NeuralModelManifest(
            name='stub', version='v1', sha256=digest, filename='m.onnx'
        )
        try:
            load_inference_session(manifest, pathlib.Path({str(model_path)!r}))
        except OnnxRuntimeNotAvailableError as exc:
            print('HINT_OK' if 'uv sync --extra neural' in str(exc) else 'HINT_MISSING')
        else:
            print('NO_ERROR')
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "HINT_OK"
