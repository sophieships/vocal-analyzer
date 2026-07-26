"""Tests for compute_speaker_embedding with a stubbed ONNX session."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine import neural
from vocal_analyzer.engine.neural.manifest import (
    ModelIntegrityError,
    NeuralModelManifest,
)
from vocal_analyzer.engine.neural.speaker_embedding import (
    WESPEAKER_VOXCELEB_RESNET34_MANIFEST,
    AudioTooShortError,
    EmbeddingUnusableError,
    InferenceFailedError,
    compute_speaker_embedding,
)


def _make_sound(duration_s: float = 2.0, sample_rate: int = 16_000) -> parselmouth.Sound:
    t = np.arange(int(duration_s * sample_rate)) / sample_rate
    samples = 0.1 * np.sin(2.0 * np.pi * 440.0 * t).astype(np.float64)
    return parselmouth.Sound(samples, sampling_frequency=sample_rate)


def _manifest_for(path: Path, embedding_dim: int = 256) -> NeuralModelManifest:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return NeuralModelManifest(
        name="stub_embedder",
        version="v1",
        sha256=digest,
        filename=path.name,
        input_spec="float32[1, T, 80]",
        output_spec=f"float32[1, {embedding_dim}]",
    )


def _install_fake_onnxruntime(
    monkeypatch: pytest.MonkeyPatch,
    *,
    embedding: np.ndarray,
    input_name: str = "feats",
) -> list[dict]:
    """Install a fake onnxruntime that records each run call."""
    calls: list[dict] = []

    class FakeInput:
        def __init__(self, name: str) -> None:
            self.name = name

    class FakeInferenceSession:
        def __init__(self, path, sess_options=None, providers=None):
            calls.append(
                {
                    "path": path,
                    "sess_options": sess_options,
                    "providers": providers,
                }
            )
            self._input_name = input_name

        def get_inputs(self):
            return [FakeInput(self._input_name)]

        def run(self, output_names, inputs):
            calls.append({"output_names": output_names, "inputs": inputs})
            # Return a (1, D) array; compute_speaker_embedding will
            # reshape to (D,) and L2-normalise.
            return [np.asarray(embedding, dtype=np.float32).reshape(1, -1)]

    monkeypatch.setitem(
        sys.modules,
        "onnxruntime",
        SimpleNamespace(InferenceSession=FakeInferenceSession),
    )
    return calls


def test_compute_speaker_embedding_happy_path(tmp_path, monkeypatch):
    model_path = tmp_path / "m.onnx"
    model_path.write_bytes(b"fake-onnx")
    manifest = _manifest_for(model_path)
    # Simulate a 256-d embedding the stub model emits
    raw = np.array([3.0, 4.0] + [0.0] * 254, dtype=np.float32)
    calls = _install_fake_onnxruntime(monkeypatch, embedding=raw)

    sound = _make_sound()
    embedding, name, version = compute_speaker_embedding(sound, manifest, model_path)

    assert embedding.shape == (256,)
    assert embedding.dtype == np.float32
    # L2 norm of (3,4,0,...) is 5; normalised → (0.6, 0.8, 0, ...).
    np.testing.assert_allclose(np.linalg.norm(embedding), 1.0, atol=1e-6)
    np.testing.assert_allclose(embedding[:2], [0.6, 0.8], atol=1e-6)
    assert name == manifest.name
    assert version == manifest.version

    # Two calls: construction + run. Verify the run payload.
    run_call = calls[1]
    assert run_call["output_names"] is None
    ((key, arr),) = run_call["inputs"].items()
    assert key == "feats"
    assert arr.dtype == np.float32
    # batch x T x 80: T depends on audio length but 80 mels is pinned
    assert arr.shape[0] == 1
    assert arr.shape[2] == 80


def test_compute_speaker_embedding_uses_session_declared_input_name(
    tmp_path,
    monkeypatch,
):
    model_path = tmp_path / "m.onnx"
    model_path.write_bytes(b"fake-onnx")
    manifest = _manifest_for(model_path)
    raw = np.ones(256, dtype=np.float32)
    calls = _install_fake_onnxruntime(
        monkeypatch,
        embedding=raw,
        input_name="feature",
    )

    compute_speaker_embedding(_make_sound(), manifest, model_path)

    ((key, _),) = calls[1]["inputs"].items()
    assert key == "feature"


def test_compute_speaker_embedding_downsamples_high_rate_audio(
    tmp_path,
    monkeypatch,
):
    model_path = tmp_path / "m.onnx"
    model_path.write_bytes(b"fake-onnx")
    manifest = _manifest_for(model_path)
    raw = np.ones(256, dtype=np.float32)
    calls = _install_fake_onnxruntime(monkeypatch, embedding=raw)

    # 48 kHz input; pipeline must downsample to 16 kHz before fbank.
    sound_48k = _make_sound(duration_s=1.0, sample_rate=48_000)
    compute_speaker_embedding(sound_48k, manifest, model_path)

    arr = next(iter(calls[1]["inputs"].values()))
    # At 16 kHz for ~1 s: 1 + (16000-400)//160 = 98 frames.
    assert arr.shape[1] == 98


def test_compute_speaker_embedding_raises_when_onnxruntime_missing(
    tmp_path,
    monkeypatch,
):
    model_path = tmp_path / "m.onnx"
    model_path.write_bytes(b"fake-onnx")
    manifest = _manifest_for(model_path)
    monkeypatch.setitem(sys.modules, "onnxruntime", None)

    with pytest.raises(neural.OnnxRuntimeNotAvailableError):
        compute_speaker_embedding(_make_sound(), manifest, model_path)


def test_compute_speaker_embedding_raises_on_missing_model_file(
    tmp_path,
    monkeypatch,
):
    missing = tmp_path / "missing.onnx"
    manifest = NeuralModelManifest(
        name="x",
        version="v1",
        sha256="0" * 64,
        filename="missing.onnx",
    )
    _install_fake_onnxruntime(
        monkeypatch,
        embedding=np.ones(256, dtype=np.float32),
    )

    with pytest.raises(FileNotFoundError):
        compute_speaker_embedding(_make_sound(), manifest, missing)


def test_compute_speaker_embedding_raises_on_sha_mismatch(
    tmp_path,
    monkeypatch,
):
    model_path = tmp_path / "m.onnx"
    model_path.write_bytes(b"actual bytes")
    bogus_manifest = NeuralModelManifest(
        name="x",
        version="v1",
        sha256="0" * 64,
        filename="m.onnx",
    )
    _install_fake_onnxruntime(
        monkeypatch,
        embedding=np.ones(256, dtype=np.float32),
    )

    with pytest.raises(ModelIntegrityError):
        compute_speaker_embedding(_make_sound(), bogus_manifest, model_path)


def test_compute_speaker_embedding_rejects_too_short_audio(
    tmp_path,
    monkeypatch,
):
    model_path = tmp_path / "m.onnx"
    model_path.write_bytes(b"fake-onnx")
    manifest = _manifest_for(model_path)
    _install_fake_onnxruntime(
        monkeypatch,
        embedding=np.ones(256, dtype=np.float32),
    )

    # Under 25 ms at 16 kHz (400 samples) yields zero fbank frames.
    tiny = parselmouth.Sound(
        np.zeros(100, dtype=np.float64),
        sampling_frequency=16_000,
    )
    # Pin the concrete subclass so the analyzer's per-gate dispatch
    # cannot silently regress to the pre-split single-ValueError bucket.
    with pytest.raises(AudioTooShortError, match="too short"):
        compute_speaker_embedding(tiny, manifest, model_path)


def test_compute_speaker_embedding_rejects_zero_norm_output(
    tmp_path,
    monkeypatch,
):
    model_path = tmp_path / "m.onnx"
    model_path.write_bytes(b"fake-onnx")
    manifest = _manifest_for(model_path)
    _install_fake_onnxruntime(
        monkeypatch,
        embedding=np.zeros(256, dtype=np.float32),
    )

    with pytest.raises(EmbeddingUnusableError, match="non-positive L2 norm"):
        compute_speaker_embedding(_make_sound(), manifest, model_path)


def test_compute_speaker_embedding_wraps_session_errors_as_inference_failed(
    tmp_path,
    monkeypatch,
):
    # onnxruntime can raise arbitrary subclasses of Exception mid-run
    # (provider crashes, malformed tensors, etc.). The wrapper must
    # translate any such raise into a single InferenceFailedError so
    # the analyzer's targeted except clause can surface inference_failed
    # instead of crashing analyze_sound with an unexpected exception type.
    model_path = tmp_path / "m.onnx"
    model_path.write_bytes(b"fake-onnx")
    manifest = _manifest_for(model_path)

    class CrashingSession:
        def __init__(self, *_a, **_kw) -> None:
            pass

        def get_inputs(self):
            class _In:
                name = "feats"

            return [_In()]

        def run(self, _outputs, _inputs):
            raise RuntimeError("provider exploded")

    monkeypatch.setitem(
        sys.modules,
        "onnxruntime",
        SimpleNamespace(InferenceSession=CrashingSession),
    )

    with pytest.raises(InferenceFailedError, match="provider exploded"):
        compute_speaker_embedding(_make_sound(), manifest, model_path)


@pytest.mark.parametrize("failure_stage", ["initialization", "model_io"])
def test_compute_speaker_embedding_wraps_session_setup_failures(
    tmp_path,
    monkeypatch,
    failure_stage,
):
    """Optional provider/model-I/O faults cannot escape into acoustic jobs."""
    model_path = tmp_path / "m.onnx"
    model_path.write_bytes(b"fake-onnx")
    manifest = _manifest_for(model_path)

    class BrokenSession:
        def __init__(self, *_a, **_kw) -> None:
            if failure_stage == "initialization":
                raise RuntimeError("provider initialization failed")

        def get_inputs(self):
            if failure_stage == "model_io":
                return []
            return [SimpleNamespace(name="feats")]

    monkeypatch.setitem(
        sys.modules,
        "onnxruntime",
        SimpleNamespace(InferenceSession=BrokenSession),
    )

    with pytest.raises(InferenceFailedError, match="loading or running"):
        compute_speaker_embedding(_make_sound(), manifest, model_path)


def test_wespeaker_manifest_input_output_specs() -> None:
    # These spec strings are informational documentation pins only
    # (manifest.py:36-40); no downstream code parses them. They guard against
    # accidental edits to the human-readable shape tags.
    assert "80" in WESPEAKER_VOXCELEB_RESNET34_MANIFEST.input_spec
    assert "256" in WESPEAKER_VOXCELEB_RESNET34_MANIFEST.output_spec
