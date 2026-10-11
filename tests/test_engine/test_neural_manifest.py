"""Tests for NeuralModelManifest validation and integrity verification."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from vocal_analyzer.engine.neural import manifest as manifest_module
from vocal_analyzer.engine.neural.manifest import (
    WESPEAKER_PREPROCESSING_ID,
    NeuralModelManifest,
    compute_sha256,
)

VALID_SHA = "0" * 64


def _make_manifest(**overrides) -> NeuralModelManifest:
    defaults = dict(
        name="test-model",
        version="v1",
        sha256=VALID_SHA,
        filename="model.onnx",
    )
    defaults.update(overrides)
    return NeuralModelManifest(**defaults)


def test_manifest_normalizes_sha_to_lowercase():
    manifest = _make_manifest(sha256="A" * 64)

    assert manifest.sha256 == "a" * 64


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("name", ""),
        ("version", ""),
        ("filename", ""),
    ],
)
def test_manifest_rejects_empty_required_fields(field_name, value):
    kwargs = {"name": "n", "version": "v", "filename": "f.onnx", "sha256": VALID_SHA}
    kwargs[field_name] = value

    with pytest.raises(ValueError, match="must be non-empty"):
        NeuralModelManifest(**kwargs)


@pytest.mark.parametrize(
    "bad_sha",
    [
        "0" * 63,
        "0" * 65,
    ],
)
def test_manifest_rejects_wrong_length_sha(bad_sha):
    with pytest.raises(ValueError, match="64-character hex digest"):
        _make_manifest(sha256=bad_sha)


def test_manifest_rejects_non_hex_sha():
    with pytest.raises(ValueError, match="lowercase hex digits"):
        _make_manifest(sha256="z" * 64)


def test_compute_sha256_matches_hashlib(tmp_path):
    path = tmp_path / "blob"
    # ~1.28 MB so the read spans multiple _READ_CHUNK_BYTES (1 MB) chunks,
    # exercising the chunked-read loop in compute_sha256 (manifest.py:89-95).
    payload = bytes(range(256)) * 5000
    path.write_bytes(payload)

    expected = hashlib.sha256(payload).hexdigest()

    assert compute_sha256(path) == expected


def test_preprocessing_id_names_the_current_fbank_source():
    """A features.py edit without a new preprocessing identity would let
    embeddings from two front-ends share a cohort (docs/neural/wespeaker.md)."""
    features = Path(manifest_module.__file__).with_name("features.py")
    recipe = (
        "praat-resample-16000-precision50-if-higher;mono-mean-float64;"
        f"fbank-source:{hashlib.sha256(features.read_bytes()).hexdigest()};"
        "batch-float32;embedding-l2-float32"
    )

    assert hashlib.sha256(recipe.encode()).hexdigest() == WESPEAKER_PREPROCESSING_ID
