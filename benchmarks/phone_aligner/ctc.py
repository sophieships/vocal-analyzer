"""Candidate 1: the engine's CTC phone aligner (``vocal_analyzer.engine.ctc_alignment``).

This module downloads the pinned model files into the benchmark's model cache and adapts the
benchmark's request and result shapes to the engine backend's.
"""

from __future__ import annotations

from benchmarks.models import ArchiveSpec
from benchmarks.phone_aligner.contract import (
    AlignedPhone,
    PhoneAlignment,
    PhoneAlignmentRequest,
)
from benchmarks.phone_aligner.corpus import fetch
from benchmarks.phone_aligner.lexicon import MODEL_CACHE
from vocal_analyzer.engine import neural
from vocal_analyzer.engine.alignment import AlignmentRequest
from vocal_analyzer.engine.ctc_alignment import (
    MODEL_VARIANTS,
    VOCAB,
    CtcWav2Vec2AlignmentBackend,
)
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment


def fetch_model(backend: CtcWav2Vec2AlignmentBackend) -> None:
    """Download the backend's model variant and vocabulary into its cache paths."""
    for (url, manifest), destination in (
        (MODEL_VARIANTS[backend.variant], backend.model_path),
        (VOCAB, backend.vocab_path),
    ):
        spec = ArchiveSpec(
            key=f"ctc-{manifest.filename}",
            url=url,
            format="pinned_http_files",
            expected_digest=manifest.sha256,
        )
        fetch(spec, destination)


class CtcPhoneAligner:
    name = "ctc-wav2vec2-espeak"

    def __init__(self, variant: str = "int8", threads: int | None = None) -> None:
        self.backend = CtcWav2Vec2AlignmentBackend(
            variant=variant, cache_dir=MODEL_CACHE, threads=threads
        )
        self.model_bytes = 0

    def is_available(self) -> bool:
        return neural.is_available()

    def load(self) -> None:
        fetch_model(self.backend)
        self.backend.load()
        self.model_bytes = self.backend.model_bytes

    def align(self, request: PhoneAlignmentRequest) -> PhoneAlignment:
        # The backend reads only the words' text; their times are unused.
        transcript = TranscriptResult(
            full_text=" ".join(request.words),
            segments=[TranscriptSegment(word, 0.0, 0.0) for word in request.words],
            model_name="reference-text",
            vowel_formants=[],
        )
        result = self.backend.align(
            AlignmentRequest(
                request.audio_path,
                transcript,
                request.language,
                pronunciations=request.pronunciations,
            )
        )
        phones = tuple(
            AlignedPhone(p.label, p.start, p.end, p.word_index, p.confidence)
            for p in result.phone_segments
            if p.word_index is not None
        )
        return PhoneAlignment(
            self.name, result.word_segments, phones, {"variant": self.backend.variant}
        )
