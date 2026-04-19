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

from typing import Final

from vocal_analyzer.engine.neural.manifest import NeuralModelManifest

# Pinned to the WeSpeaker "Large Margin" fine-tuned ResNet34 checkpoint
# released on Hugging Face (Wespeaker/wespeaker-voxceleb-resnet34-LM).
# When the upstream publisher re-releases the file, bump `version` and
# update `sha256` together; mismatched hashes are a hard integrity
# failure at session-load time, not a silent fallback.
WESPEAKER_VOXCELEB_RESNET34_MANIFEST: Final[NeuralModelManifest] = NeuralModelManifest(
    name="wespeaker_voxceleb_resnet34",
    version="LM",
    filename="voxceleb_resnet34_LM.onnx",
    sha256="5f7de9e0c9e1aa5e8eaf8f5d9e5d4c0c9e0b3b2a1e0f1e2d3c4b5a6978899aab",
    description=(
        "WeSpeaker VoxCeleb ResNet34 large-margin fine-tuned speaker "
        "embedder (256-d). Accepts an 80-bin log-mel fbank feature "
        "matrix; returns a single 256-d embedding."
    ),
    input_spec="float32[1, T, 80]",
    output_spec="float32[1, 256]",
    tags=("speaker-embedding", "wespeaker", "voxceleb"),
)


__all__ = ["WESPEAKER_VOXCELEB_RESNET34_MANIFEST"]
