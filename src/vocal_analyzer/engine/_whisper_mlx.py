"""MLX Whisper backend implementation for Apple Silicon.

Requires the optional ``mlx-whisper`` package::

    make sync

This module is a private implementation detail of
``vocal_analyzer.engine.transcription``; callers should go through
:func:`transcribe_audio`.
"""

from __future__ import annotations

import importlib
from collections.abc import Mapping
from pathlib import Path
from threading import Lock
from typing import Any, Protocol, cast

from vocal_analyzer.engine.install_hints import TRANSCRIPTION_INSTALL_HINT
from vocal_analyzer.engine.method_versions import TRANSCRIPTION_METHOD_VERSIONS
from vocal_analyzer.engine.transcript_cleanup import (
    COMPRESSION_RATIO_THRESHOLD,
    LOGPROB_THRESHOLD,
    NO_SPEECH_THRESHOLD,
    WhisperSegment,
    WhisperWord,
    kept_words,
)
from vocal_analyzer.engine.transcription_errors import (
    TranscriptionPayloadError,
    WhisperNotAvailableError,
)
from vocal_analyzer.engine.whisper_models import cached_whisper_model, whisper_model_repo
from vocal_analyzer.models.transcription import TranscriptResult, joined_text

_MLX_TRANSCRIPTION_LOCK = Lock()


class _MlxWhisperModule(Protocol):
    # Keyword options as the library names them; see the call below.
    def transcribe(self, audio: str, **options: Any) -> Mapping[str, Any]: ...


def _require_mlx_whisper() -> _MlxWhisperModule:
    """Import and return mlx_whisper, raising a clear error if missing."""
    try:
        return cast(_MlxWhisperModule, importlib.import_module("mlx_whisper"))
    except ImportError as e:
        raise WhisperNotAvailableError(
            f"mlx-whisper is not installed. {TRANSCRIPTION_INSTALL_HINT}"
        ) from e


def _require_word_value(word: Mapping[str, Any], key: str) -> Any:
    value = word.get(key)
    if value is None:
        raise TranscriptionPayloadError(
            f"mlx-whisper word payload is missing {key!r}. This usually indicates "
            "an upstream API change or a misconfigured model."
        )
    return value


def _optional_metric(
    payload: Mapping[str, Any], key: str, owner: str = "segment"
) -> float | None:
    value = payload.get(key)
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as e:
        raise TranscriptionPayloadError(
            f"mlx-whisper {owner} has a non-numeric {key!r}."
        ) from e


def _segment_from_payload(segment: object) -> WhisperSegment:
    if not isinstance(segment, Mapping):
        raise TranscriptionPayloadError("mlx-whisper segment payload is not a mapping.")
    words_payload = segment.get("words")
    if not isinstance(words_payload, list):
        raise TranscriptionPayloadError(
            "mlx-whisper segment is missing word timestamps despite "
            "word_timestamps=True. This usually indicates an upstream "
            "API change or a misconfigured model."
        )
    words: list[WhisperWord] = []
    for word in words_payload:
        if not isinstance(word, Mapping):
            raise TranscriptionPayloadError("mlx-whisper word payload is not a mapping.")
        text = str(_require_word_value(word, "word"))
        try:
            start = float(_require_word_value(word, "start"))
            end = float(_require_word_value(word, "end"))
        except (TypeError, ValueError) as e:
            raise TranscriptionPayloadError(
                f"mlx-whisper word {text.strip()!r} has non-numeric start/end timing."
            ) from e
        words.append(
            WhisperWord(
                text=text,
                start=start,
                end=end,
                probability=_optional_metric(word, "probability", "word"),
            )
        )
    return WhisperSegment(
        words=words,
        compression_ratio=_optional_metric(segment, "compression_ratio"),
        avg_logprob=_optional_metric(segment, "avg_logprob"),
        no_speech_prob=_optional_metric(segment, "no_speech_prob"),
    )


def transcribe_mlx_whisper(
    audio_path: Path,
    model_name: str,
    *,
    language: str | None = None,
) -> TranscriptResult:
    """Transcribe ``audio_path`` with mlx-whisper at word granularity.

    ``language`` is a Whisper language code; None lets Whisper detect it. Each window is
    decoded without the previous window's text, so one repetition loop cannot seed the next,
    and hallucinated segments and non-words are dropped (``transcript_cleanup``).
    """
    model_repo = whisper_model_repo("mlx", model_name)
    with _MLX_TRANSCRIPTION_LOCK:
        mlx_whisper = _require_mlx_whisper()
        # mlx-whisper loads an existing folder without contacting the Hub. Given a repo
        # name it downloads the model on first use and checks the Hub on every load.
        cached = cached_whisper_model("mlx", model_name)
        payload = mlx_whisper.transcribe(
            str(audio_path),
            path_or_hf_repo=str(cached) if cached is not None else model_repo,
            word_timestamps=True,
            verbose=None,
            language=language,
            condition_on_previous_text=False,
            compression_ratio_threshold=COMPRESSION_RATIO_THRESHOLD,
            logprob_threshold=LOGPROB_THRESHOLD,
            no_speech_threshold=NO_SPEECH_THRESHOLD,
        )

    segments_payload = payload.get("segments")
    if not isinstance(segments_payload, list):
        raise TranscriptionPayloadError(
            "mlx-whisper result is missing a list-valued 'segments' payload."
        )
    segments = kept_words(
        (_segment_from_payload(segment) for segment in segments_payload),
        language,
        payload.get("language"),
    )
    return TranscriptResult(
        full_text=joined_text(segments),
        segments=segments,
        model_name=model_name,
        vowel_formants=[],
        backend_name="mlx",
        language=language or payload.get("language"),
        method_version=TRANSCRIPTION_METHOD_VERSIONS["mlx"],
    )
