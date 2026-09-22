"""Speaker-embedding extraction pinned to WeSpeaker voxceleb_resnet34_LM.

This module is the bridge between the pure-numpy Fbank extractor
(``features.py``) and a WeSpeaker ONNX checkpoint loaded through the
neural session plumbing. It ships no model artifact; downstream
consumers are expected to download the pinned file and place it at
the path returned by
``vocal_analyzer.engine.neural.cache.resolve_model_path``.

See ``docs/neural/wespeaker.md`` for the download URL, sha256, and
enrollment workflow.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import parselmouth

from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.neural import OnnxRuntimeNotAvailableError
from vocal_analyzer.engine.neural.features import compute_fbank_features
from vocal_analyzer.engine.neural.manifest import (
    WESPEAKER_VOXCELEB_RESNET34_MANIFEST as WESPEAKER_VOXCELEB_RESNET34_MANIFEST,
)
from vocal_analyzer.engine.neural.manifest import ModelIntegrityError, NeuralModelManifest
from vocal_analyzer.engine.neural.session import get_cached_inference_session


class AudioTooShortError(ValueError):
    """Input audio produces zero fbank frames."""


class EmbeddingUnusableError(ValueError):
    """ONNX output had non-positive or non-finite L2 norm."""


class InferenceFailedError(RuntimeError):
    """onnxruntime raised while running the session."""


# WESPEAKER_VOXCELEB_RESNET34_MANIFEST now lives in the stdlib-only
# ``engine.neural.manifest`` module (so capability probes can read it
# without importing parselmouth/numpy) and is re-exported above to keep
# ``from ...speaker_embedding import WESPEAKER_VOXCELEB_RESNET34_MANIFEST``
# working for existing importers.


def _mono_samples(sound: parselmouth.Sound) -> np.ndarray:
    values = np.asarray(sound.values, dtype=np.float64)
    return values if values.ndim == 1 else values.mean(axis=0)


def compute_speaker_features(sound: parselmouth.Sound) -> np.ndarray:
    """Return the shared native/browser float32[1, T, 80] model input."""
    sound = preprocess_audio(sound)
    samples = _mono_samples(sound)
    sample_rate_hz = int(sound.sampling_frequency)
    fbank = compute_fbank_features(samples, sample_rate_hz)
    if fbank.shape[0] == 0:
        raise AudioTooShortError(
            "Audio is too short to compute speaker embedding "
            f"(needs at least one {int(0.025 * sample_rate_hz)}-sample frame)."
        )
    return np.expand_dims(fbank, axis=0).astype(np.float32)



def compute_speaker_embedding(
    sound: parselmouth.Sound,
    manifest: NeuralModelManifest,
    model_path: Path,
) -> tuple[np.ndarray, str, str]:
    """Return an L2-normalised speaker embedding plus the model's name/version.

    The pipeline mirrors WeSpeaker's published inference recipe:
        1. Downsample to 16 kHz mono via ``preprocess_audio``.
        2. Compute an 80-bin Kaldi fbank.
        3. Add a batch dim and cast to float32.
        4. Open the ONNX session (integrity-checked against ``manifest``).
        5. Run inference using the session's declared input name.
        6. L2-normalise the embedding so downstream cosine similarity
           reduces to a dot product.

    Args:
        sound: Input audio. Does not need to be 16 kHz — the pipeline
            downsamples internally.
        manifest: Static manifest for the ONNX artifact.
        model_path: On-disk path to the ``.onnx`` file. Must match
            ``manifest.sha256`` or loading fails with
            ``ModelIntegrityError``.

    Returns:
        ``(embedding, manifest_name, manifest_version)``. ``embedding``
        has shape ``(256,)`` (or whatever dim the pinned model emits)
        and unit L2 norm.

    Raises:
        OnnxRuntimeNotAvailableError: ``onnxruntime`` is not importable.
        FileNotFoundError: ``model_path`` does not exist.
        ModelIntegrityError: sha256 mismatch against ``manifest``.
        AudioTooShortError: input produces zero fbank frames.
        InferenceFailedError: ``session.run`` raised mid-inference.
        EmbeddingUnusableError: model output has non-positive L2 norm.
    """
    fbank_batch = compute_speaker_features(sound)

    try:
        session = get_cached_inference_session(manifest, model_path)
        input_name = session.get_inputs()[0].name
        outputs = session.run(None, {input_name: fbank_batch})
        embedding = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
    except (OnnxRuntimeNotAvailableError, FileNotFoundError, ModelIntegrityError):
        # Preserve the analyzer's more specific optional-tier reason codes.
        raise
    except Exception as exc:  # onnxruntime raises concrete subclasses of Exception
        raise InferenceFailedError(
            f"onnxruntime failed while loading or running "
            f"{manifest.name}/{manifest.version}: {exc}"
        ) from exc

    norm = float(np.linalg.norm(embedding))
    if not np.isfinite(norm) or norm <= 0.0:
        raise EmbeddingUnusableError(
            "Speaker embedding has non-positive L2 norm; model output "
            "is unusable for cosine similarity."
        )
    embedding = embedding / norm
    return embedding, manifest.name, manifest.version


__all__ = [
    "WESPEAKER_VOXCELEB_RESNET34_MANIFEST",
    "AudioTooShortError",
    "EmbeddingUnusableError",
    "InferenceFailedError",
    "compute_speaker_embedding",
    "compute_speaker_features",
]
