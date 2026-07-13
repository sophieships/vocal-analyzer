"""Tests for NeuralModelManifest validation and integrity verification."""

from __future__ import annotations

import dataclasses
import hashlib

import pytest

from vocal_analyzer.engine.neural.manifest import (
    ModelIntegrityError,
    NeuralModelManifest,
    compute_sha256,
    verify_sha256,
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


def test_manifest_accepts_valid_fields():
    manifest = _make_manifest(
        description="test description",
        input_spec="float32[1, 16000]",
        output_spec="float32[1, 256]",
        tags=("speaker", "embedding"),
    )

    assert manifest.name == "test-model"
    assert manifest.version == "v1"
    assert manifest.sha256 == VALID_SHA
    assert manifest.tags == ("speaker", "embedding")


def test_manifest_is_immutable():
    manifest = _make_manifest()
    with pytest.raises(dataclasses.FrozenInstanceError):
        manifest.name = "other"  # type: ignore[misc]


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
        "",
        "abc",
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


def test_verify_sha256_passes_on_match(tmp_path):
    path = tmp_path / "model.onnx"
    payload = b"body"
    path.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    manifest = _make_manifest(sha256=digest)

    verify_sha256(path, manifest)


def test_verify_sha256_raises_on_mismatch(tmp_path):
    path = tmp_path / "model.onnx"
    path.write_bytes(b"corrupted")
    manifest = _make_manifest()  # defaults to all-zeros sha

    with pytest.raises(ModelIntegrityError, match="sha256 mismatch"):
        verify_sha256(path, manifest)


def test_verify_sha256_raises_on_missing_file(tmp_path):
    path = tmp_path / "missing.onnx"
    manifest = _make_manifest()

    with pytest.raises(FileNotFoundError, match="model file not found"):
        verify_sha256(path, manifest)
