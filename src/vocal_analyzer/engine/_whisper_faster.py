"""faster-whisper backend implementation.

Requires the optional ``faster-whisper`` package::

    uv sync --extra transcribe-faster

This module is a private implementation detail of
``vocal_analyzer.engine.transcription``; callers should always go
through :func:`transcribe_audio` which dispatches to the selected
backend.
"""

from __future__ import annotations

from pathlib import Path

from vocal_analyzer.engine.transcription_errors import (
    TranscriptionPayloadError,
    WhisperNotAvailableError,
)
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment


def _require_faster_whisper():
    """Import and return faster_whisper, raising a clear error if missing."""
    try:
        import faster_whisper  # type: ignore[import-untyped]

        return faster_whisper
    except ImportError as e:
        raise WhisperNotAvailableError(
            "faster-whisper is not installed. Install it with:\n"
            "  uv sync --extra transcribe-faster"
        ) from e


def transcribe_faster_whisper(
    audio_path: Path,
    model_name: str,
) -> TranscriptResult:
    """Transcribe ``audio_path`` with faster-whisper at word granularity.

    Uses ``compute_type="int8"`` which is CTranslate2's standard CPU
    precision. For word-timestamp accuracy comparisons against
    openai-whisper this has been empirically adequate; higher precision
    (``int8_float16`` / ``float32``) is left unexposed here because the
    eval is the place to surface the tradeoff, not the runtime.
    """
    faster_whisper = _require_faster_whisper()

    model = faster_whisper.WhisperModel(model_name, device="cpu", compute_type="int8")
    # beam_size=1 (greedy) for parity with openai-whisper, which decodes
    # greedily at its default temperature=0 pass. Leaving faster-whisper
    # on its default beam_size=5 would do ~5x more decoder work per step
    # without a measurable transcript quality gain on this pipeline's
    # fixtures; see spikes/whisper_summary.md.
    segments_iter, _info = model.transcribe(
        str(audio_path), word_timestamps=True, beam_size=1
    )

    segments: list[TranscriptSegment] = []
    full_text_parts: list[str] = []
    for seg in segments_iter:
        full_text_parts.append(seg.text)
        if seg.words is None:
            # word_timestamps=True was requested; if words is None here the
            # backend dropped them silently — that's the same class of
            # failure we surface for openai-whisper's missing-key case.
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
    )
