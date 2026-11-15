"""Where each Whisper backend's weights live on Hugging Face, and whether they are cached.

The loaders, ``warm-whisper`` and ``doctor`` share these lookups. A cached model is
found with ``local_files_only=True``, so checking for one never contacts the network.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from vocal_analyzer.engine.transcription import ResolvedWhisperBackendName

_MLX_MODEL_REPOS: Final[dict[str, str]] = {
    "tiny": "mlx-community/whisper-tiny-mlx",
    "base": "mlx-community/whisper-base-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
}

# Rounded download size of each model, measured from cached snapshots: tiny to small
# for both backends, medium for MLX only.
WHISPER_DOWNLOAD_SIZES: Final[dict[str, str]] = {
    "tiny": "75 MB",
    "base": "140 MB",
    "small": "460 MB",
    "medium": "1.5 GB",
}

# Files each backend reads from the snapshot folder. faster-whisper fetches the
# tokenizer from the Hub when tokenizer.json is absent, so it counts as required.
_FASTER_WHISPER_FILES: Final[tuple[str, ...]] = ("config.json", "model.bin", "tokenizer.json")
_MLX_WEIGHT_FILES: Final[tuple[str, ...]] = ("weights.safetensors", "weights.npz")


def whisper_model_repo(backend: ResolvedWhisperBackendName, model_name: str) -> str:
    """The Hugging Face repository that holds ``model_name`` for ``backend``."""
    if backend == "faster-whisper":
        return f"Systran/faster-whisper-{model_name}"
    try:
        return _MLX_MODEL_REPOS[model_name]
    except KeyError as e:
        raise ValueError(
            f"Unsupported MLX Whisper model '{model_name}'. "
            f"Choose from: {', '.join(_MLX_MODEL_REPOS)}"
        ) from e


def _has_model_files(backend: ResolvedWhisperBackendName, folder: Path) -> bool:
    if backend == "faster-whisper":
        return all((folder / name).is_file() for name in _FASTER_WHISPER_FILES)
    return (folder / "config.json").is_file() and any(
        (folder / name).is_file() for name in _MLX_WEIGHT_FILES
    )


def cached_whisper_model(backend: ResolvedWhisperBackendName, model_name: str) -> Path | None:
    """The cached snapshot folder for ``model_name``, or None when its files are not cached.

    Reads only the local Hugging Face cache (``$HF_HUB_CACHE``, else ``$HF_HOME/hub``,
    else ``~/.cache/huggingface/hub``).
    """
    try:
        import huggingface_hub
        from huggingface_hub.errors import LocalEntryNotFoundError
    except ImportError:
        # Without huggingface_hub no backend is installed, so nothing can be cached.
        return None
    repo_id = whisper_model_repo(backend, model_name)
    try:
        folder = Path(huggingface_hub.snapshot_download(repo_id, local_files_only=True))
    except LocalEntryNotFoundError:
        return None
    # snapshot_download returns the snapshot folder without checking its contents.
    return folder if _has_model_files(backend, folder) else None


__all__ = ["WHISPER_DOWNLOAD_SIZES", "cached_whisper_model", "whisper_model_repo"]
