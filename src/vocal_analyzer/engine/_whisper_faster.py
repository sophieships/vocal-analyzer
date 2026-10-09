"""faster-whisper backend implementation.

Requires the optional ``faster-whisper`` package::

    make sync

This module is a private implementation detail of
``vocal_analyzer.engine.transcription``; callers should go through
:func:`transcribe_audio`.
"""

from __future__ import annotations

import importlib
import threading
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, cast

from vocal_analyzer.engine.install_hints import TRANSCRIPTION_INSTALL_HINT
from vocal_analyzer.engine.transcription_errors import (
    TranscriptionPayloadError,
    WhisperNotAvailableError,
)
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment

_DEFAULT_DEVICE = "cpu"
_DEFAULT_COMPUTE_TYPE = "int8"
# Cap the cache at one entry: the web model selector lets users swap
# Whisper sizes between requests and each loaded model holds hundreds
# of MB of CTranslate2 weights. Keeping a single warm model preserves
# the steady-state speedup without letting RSS grow with every distinct
# selection.
_MODEL_CACHE_MAX_SIZE = 1
_ModelCacheKey = tuple[str, str, str]


class _WhisperModelProtocol(Protocol):
    def transcribe(
        self,
        audio: str,
        *,
        word_timestamps: bool,
        beam_size: int,
    ) -> tuple[Iterable[Any], Any]: ...


class _WhisperModelFactory(Protocol):
    def __call__(
        self,
        model_name: str,
        *,
        device: str,
        compute_type: str,
    ) -> _WhisperModelProtocol: ...


class _FasterWhisperModule(Protocol):
    WhisperModel: _WhisperModelFactory


@dataclass(frozen=True)
class _CachedWhisperModel:
    model: _WhisperModelProtocol
    transcribe_lock: threading.Lock


_MODEL_CACHE: OrderedDict[_ModelCacheKey, _CachedWhisperModel] = OrderedDict()
_MODEL_CACHE_LOCK = threading.Lock()
_MODEL_CONSTRUCTION_LOCKS: dict[_ModelCacheKey, threading.Lock] = {}


def _require_faster_whisper() -> _FasterWhisperModule:
    """Import and return faster_whisper, raising a clear error if missing."""
    try:
        return cast(_FasterWhisperModule, importlib.import_module("faster_whisper"))
    except ImportError as e:
        raise WhisperNotAvailableError(
            f"faster-whisper is not installed. {TRANSCRIPTION_INSTALL_HINT}"
        ) from e


def clear_whisper_model_cache() -> None:
    """Clear the process-local faster-whisper model cache.

    Intended for tests and explicit lifecycle hooks. Normal CLI/web calls keep
    the warm model in memory so repeated local transcriptions avoid reloading.
    """
    with _MODEL_CACHE_LOCK:
        _MODEL_CACHE.clear()
        _MODEL_CONSTRUCTION_LOCKS.clear()


def _get_cached_model(
    model_name: str,
    *,
    device: str = _DEFAULT_DEVICE,
    compute_type: str = _DEFAULT_COMPUTE_TYPE,
) -> _CachedWhisperModel:
    faster_whisper = _require_faster_whisper()
    key = (model_name, device, compute_type)
    with _MODEL_CACHE_LOCK:
        cached = _MODEL_CACHE.get(key)
        if cached is not None:
            _MODEL_CACHE.move_to_end(key)
            return cached
        construction_lock = _MODEL_CONSTRUCTION_LOCKS.setdefault(
            key,
            threading.Lock(),
        )

    with construction_lock:
        with _MODEL_CACHE_LOCK:
            cached = _MODEL_CACHE.get(key)
            if cached is not None:
                _MODEL_CACHE.move_to_end(key)
                return cached
        try:
            cached = _CachedWhisperModel(
                model=faster_whisper.WhisperModel(
                    model_name,
                    device=device,
                    compute_type=compute_type,
                ),
                transcribe_lock=threading.Lock(),
            )
        except BaseException:
            # Drop the construction-lock entry so a failed load does not
            # leave a stale lock behind in _MODEL_CONSTRUCTION_LOCKS;
            # the next caller will create a fresh lock and retry.
            with _MODEL_CACHE_LOCK:
                _MODEL_CONSTRUCTION_LOCKS.pop(key, None)
            raise
        with _MODEL_CACHE_LOCK:
            _MODEL_CACHE[key] = cached
            _MODEL_CACHE.move_to_end(key)
            while len(_MODEL_CACHE) > _MODEL_CACHE_MAX_SIZE:
                _MODEL_CACHE.popitem(last=False)
            _MODEL_CONSTRUCTION_LOCKS.pop(key, None)
        return cached


def transcribe_faster_whisper(
    audio_path: Path,
    model_name: str,
) -> TranscriptResult:
    """Transcribe ``audio_path`` with faster-whisper at word granularity.

    Uses ``compute_type="int8"`` — CTranslate2's standard CPU precision,
    empirically adequate for word-timestamp accuracy on this pipeline's
    fixtures. Higher-precision modes (``int8_float16`` / ``float32``)
    are left unexposed here.
    """
    cached = _get_cached_model(model_name)
    # beam_size=1 (greedy). The upstream default of 5 does ~5x more
    # decoder work per step with no measurable transcript-quality gain
    # on this pipeline's fixtures.
    segments: list[TranscriptSegment] = []
    full_text_parts: list[str] = []

    with cached.transcribe_lock:
        segments_iter, _info = cached.model.transcribe(
            str(audio_path), word_timestamps=True, beam_size=1
        )
        for seg in segments_iter:
            full_text_parts.append(seg.text)
            if seg.words is None:
                # word_timestamps=True was requested; if words is None here
                # the backend dropped them silently.
                raise TranscriptionPayloadError(
                    "faster-whisper segment is missing word timestamps despite "
                    "word_timestamps=True. This usually indicates an upstream "
                    "API change or a misconfigured model."
                )
            for word in seg.words:
                if word.start is None or word.end is None:
                    raise TranscriptionPayloadError(
                        f"faster-whisper word '{word.word!r}' is missing start/end "
                        "timing. This can happen on very short utterances; the "
                        "per-word formant pipeline requires both to be present."
                    )
                segments.append(
                    TranscriptSegment(
                        text=word.word.strip(),
                        start=round(float(word.start), 3),
                        end=round(float(word.end), 3),
                    )
                )

    return TranscriptResult(
        full_text="".join(full_text_parts).strip(),
        segments=segments,
        model_name=model_name,
        vowel_formants=[],
        backend_name="faster-whisper",
    )
