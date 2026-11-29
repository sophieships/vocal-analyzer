"""Candidate 2: Whisper cross-attention timing with the given text as the forced decoder tokens.

The app's faster-whisper runtime (CTranslate2) aligns a fixed token sequence: ``WhisperModel.
find_alignment`` runs ``ctranslate2.models.Whisper.align``, which decodes the given tokens and
reads word timing by dynamic time warping over the alignment heads' cross-attention (20 ms steps).
Nothing is transcribed, so the timing follows the given words, not Whisper's. The model is the
app's default, ``small``, at the app's int8 CPU setting, from ``Systran/faster-whisper-small``
(MIT). One 30 s window is aligned, so utterances are capped at 29.5 s.

The forced text is tokenized as openai-whisper tokenizes it. The pinned ``tokenizer.json`` lacks
the first byte-pair merge, ``Ġ t``, so it encodes " the" as a bare space token plus "the";
2,293 of the 2,620 test-clean transcripts then differ from openai-whisper's tiktoken encoding.
Transcription never encodes text, so this only affects forced text. ``with_first_merge``
restores the merge, and with it all 2,620 encodings match.

Whisper gives word (and BPE token) times, not phones: each word's interval is split into equal
shares, one per dictionary phone (``proportional_phones``). Each phone's confidence is the mean
token probability of its word.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from benchmarks.models import ArchiveSpec
from benchmarks.phone_aligner.contract import (
    PhoneAlignment,
    PhoneAlignmentRequest,
    proportional_phones,
)
from benchmarks.phone_aligner.corpus import fetch
from vocal_analyzer.benchmark_reader.paths import CACHE_DIR
from vocal_analyzer.models.transcription import TranscriptSegment

REPOSITORY = "Systran/faster-whisper-small"
REVISION = "536b0662742c02347bc0e980a01041f333bce120"
MODEL_FILES = {
    "config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
    "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}
MAX_DURATION_S = 29.5
FIRST_MERGE = "Ġ t"


def model_dir() -> Path:
    return CACHE_DIR / "models" / f"faster-whisper-small-{REVISION[:7]}"


def fetch_model() -> Path:
    for name, digest in MODEL_FILES.items():
        spec = ArchiveSpec(
            key=f"whisper-{name}",
            url=f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{name}",
            format="pinned_http_files",
            expected_digest=digest,
        )
        fetch(spec, model_dir() / name)
    return model_dir()


def with_first_merge(tokenizer_json: str) -> Any:
    """A ``tokenizers.Tokenizer`` from ``tokenizer_json`` with ``Ġ t`` as the first merge."""
    import tokenizers  # type: ignore[import-untyped]

    spec = json.loads(tokenizer_json)
    merges = spec["model"]["merges"]
    if FIRST_MERGE not in merges:
        spec["model"]["merges"] = [FIRST_MERGE, *merges]
    return tokenizers.Tokenizer.from_str(json.dumps(spec))


class WhisperForcedAligner:
    name = "whisper-small-forced"

    def __init__(self, threads: int | None = None) -> None:
        self.threads = threads
        self._model: Any = None

    def is_available(self) -> bool:
        try:
            import faster_whisper  # noqa: F401
        except ImportError:
            return False
        return True

    def load(self) -> None:
        from faster_whisper import WhisperModel
        from faster_whisper.tokenizer import Tokenizer

        directory = fetch_model()
        self._model = WhisperModel(
            str(directory), device="cpu", compute_type="int8", cpu_threads=self.threads or 0
        )
        self._tokenizer = Tokenizer(
            with_first_merge((directory / "tokenizer.json").read_text(encoding="utf-8")),
            self._model.model.is_multilingual,
            task="transcribe",
            language="en",
        )
        self.model_bytes = sum(path.stat().st_size for path in directory.iterdir())

    def align(self, request: PhoneAlignmentRequest) -> PhoneAlignment:
        from faster_whisper.audio import decode_audio, pad_or_trim

        if self._model is None:
            self.load()
        model = self._model
        audio = decode_audio(str(request.audio_path), sampling_rate=16000)
        if len(audio) > MAX_DURATION_S * 16000:
            raise ValueError(f"{request.audio_path} is longer than {MAX_DURATION_S} s")
        features = model.feature_extractor(audio)
        encoder_output = model.encode(pad_or_trim(features))
        tokens = self._tokenizer.encode(" " + " ".join(request.words))
        timed = model.find_alignment(self._tokenizer, [tokens], encoder_output, features.shape[-1])[
            0
        ]
        if [entry["word"].strip() for entry in timed] != list(request.words):
            raise ValueError("Whisper split the text into different words")
        words = tuple(
            TranscriptSegment(word, float(entry["start"]), float(entry["end"]))
            for word, entry in zip(request.words, timed, strict=True)
        )
        confidences = [round(float(entry["probability"]), 4) for entry in timed]
        phones = proportional_phones(words, request.pronunciations, confidences)
        return PhoneAlignment(self.name, words, phones, {"model": REPOSITORY, "revision": REVISION})
