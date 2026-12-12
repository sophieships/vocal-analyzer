"""Installed phone alignment, with independent Whisper evidence for supplied words."""

from __future__ import annotations

import logging
import re
from dataclasses import replace
from difflib import SequenceMatcher
from pathlib import Path

from vocal_analyzer.engine.alignment import AlignmentRequest, build_alignment_data
from vocal_analyzer.models.timeline import AlignmentData, SegmentLayerStatus
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment

logger = logging.getLogger(__name__)


def _key(word: str) -> str:
    return re.sub(r"^\W+|\W+$", "", word.casefold().replace("\u2019", "'"))


def align_reading(
    audio_path: Path, transcript: TranscriptResult | None, passage: str | None, language: str
) -> AlignmentData:
    """Keep word timestamps on failure. Never treat the prompt as recognized speech."""
    backend = "ctc_wav2vec2"
    fallback = build_alignment_data(
        transcript=transcript if transcript and transcript.segments else None,
        requested_backend=backend,
        language=language,
    )
    if (
        not transcript
        or not transcript.segments
        or language != "en"
        or transcript.language not in (None, "en")
    ):
        return fallback
    try:
        from vocal_analyzer.engine.ctc_alignment import CtcWav2Vec2AlignmentBackend
        from vocal_analyzer.engine.pronunciation import load_lexicon, pronounce

        aligner = CtcWav2Vec2AlignmentBackend()
        if not aligner.is_available():
            return fallback
        words = [word.text for word in transcript.segments]
        prompt = transcript
        if passage:
            words = passage.split()
            prompt = TranscriptResult(
                passage, [TranscriptSegment(w, 0, 0) for w in words], "passage", []
            )
        aligned = aligner.align(
            AlignmentRequest(audio_path, prompt, language, pronounce(words, load_lexicon()))
        )
        if passage:
            # Match occurrences in order, including repeated words. A forced phone on an
            # inserted word can still bear a prompt label, so check the time as well.
            spoken = transcript.segments
            matches = SequenceMatcher(
                None, list(map(_key, words)), [_key(w.text) for w in spoken], autojunk=False
            )
            kept = {
                i + k: spoken[j + k]
                for i, j, size in matches.get_matching_blocks()
                for k in range(size)
            }

            def verified(index: int | None, start: float, end: float) -> bool:
                word = kept.get(index) if index is not None else None
                return word is not None and word.start <= (start + end) / 2 < word.end

            aligned = replace(
                aligned,
                phone_segments=tuple(
                    p for p in aligned.phone_segments if verified(p.word_index, p.start, p.end)
                ),
                vowel_segments=tuple(
                    v for v in aligned.vowel_segments if verified(v.word_index, v.start, v.end)
                ),
            )
        data = build_alignment_data(transcript=transcript, alignment_result=aligned)
        if not data.phone_segments:
            data.phone_status = SegmentLayerStatus(state="unavailable", reason="no_verified_phones")
        if not data.vowel_segments:
            data.vowel_status = SegmentLayerStatus(state="unavailable", reason="no_verified_vowels")
        return data
    except Exception:
        # Optional runtimes raise their own exceptions on corrupt or incompatible models.
        logger.warning("Phone alignment failed. Keeping transcript timing.", exc_info=True)
        return fallback
