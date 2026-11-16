# ruff: noqa: RUF001 (espeak phone symbols are IPA letters)
"""Candidate 1: CTC forced alignment on a wav2vec2 phone model, run through ONNX Runtime.

The model is ``facebook/wav2vec2-lv-60-espeak-cv-ft`` (Apache-2.0; wav2vec2 large pretrained on
Libri-Light, fine-tuned on Common Voice to espeak phone labels) in the ONNX export of
``onnx-community/wav2vec2-lv-60-espeak-cv-ft-ONNX``. No phonemizer runs: each CMUdict phone maps to
the espeak symbol the model's vocabulary uses (``ARPABET_TO_ESPEAK``), so espeak-ng (GPL-3.0) is
not a dependency.

The trellis is the CTC Viterbi path (blank between tokens, a blank skippable between two different
tokens), the torchaudio forced-alignment method written in NumPy. Each phone gets the frames its
token is emitted on; blank frames between two phones of one word are split at their midpoint, and
blank frames between words stay unassigned (they are pauses or the word edge). Frames are 20 ms.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from benchmarks.models import ArchiveSpec
from benchmarks.paths import CACHE_DIR
from benchmarks.phone_aligner.contract import (
    AlignedPhone,
    PhoneAlignment,
    PhoneAlignmentRequest,
)
from benchmarks.phone_aligner.corpus import fetch
from benchmarks.phone_aligner.lexicon import base, stress
from vocal_analyzer.engine.audio import load_audio, preprocess_audio
from vocal_analyzer.models.transcription import TranscriptSegment

REPOSITORY = "onnx-community/wav2vec2-lv-60-espeak-cv-ft-ONNX"
REVISION = "c69750f5043e5e1f8a71ab95dd3b98338c280c92"
_BASE_URL = f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}"
# Published file -> (sha256, bytes); the sha256 of each .onnx is its Git LFS object id.
MODEL_FILES = {
    "onnx/model.onnx": (
        "93265694093f5f91497181ed9d7791f43bc818d2e23c46caf988fd9b8b1a1fba",
        1264009987,
    ),
    "onnx/model_int8.onnx": (
        "74174710e34035bbb7f611601d016c32fc575de7a6f53b1078107dc10a84e7ae",
        317712780,
    ),
    "onnx/model_quantized.onnx": (
        "3d1479b5c70836645a4310902479f7f7e8bbc8c16c58745d918804f4f6f9d120",
        317712852,
    ),
    "onnx/model_fp16.onnx": (
        "7ff53b55abe98dc26da93f445e39d33b95491d4f0292e1fef5bcbfa40aa22932",
        632331247,
    ),
}
VOCAB = ("vocab.json", "d732ab2456c0c017930001dc9af0b41b3b93d25b2eb9740bf9d925508d7d87d0")
VARIANTS = {
    "fp32": "onnx/model.onnx",
    "int8": "onnx/model_int8.onnx",
    "uint8": "onnx/model_quantized.onnx",
    "fp16": "onnx/model_fp16.onnx",
}
SAMPLE_RATE = 16000

# AH and ER are reduced (ə, ɚ) when unstressed; the other vowels ignore stress.
ARPABET_TO_ESPEAK = {
    "AA": "ɑː",
    "AE": "æ",
    "AH": "ʌ",
    "AO": "ɔː",
    "AW": "aʊ",
    "AY": "aɪ",
    "EH": "ɛ",
    "ER": "ɜː",
    "EY": "eɪ",
    "IH": "ɪ",
    "IY": "iː",
    "OW": "oʊ",
    "OY": "ɔɪ",
    "UH": "ʊ",
    "UW": "uː",
    "B": "b",
    "CH": "tʃ",
    "D": "d",
    "DH": "ð",
    "F": "f",
    "G": "ɡ",
    "HH": "h",
    "JH": "dʒ",
    "K": "k",
    "L": "l",
    "M": "m",
    "N": "n",
    "NG": "ŋ",
    "P": "p",
    "R": "ɹ",
    "S": "s",
    "SH": "ʃ",
    "T": "t",
    "TH": "θ",
    "V": "v",
    "W": "w",
    "Y": "j",
    "Z": "z",
    "ZH": "ʒ",
}
_UNSTRESSED = {"AH": "ə", "ER": "ɚ"}


def espeak_symbol(label: str) -> str:
    phone = base(label)
    if stress(label) == 0 and phone in _UNSTRESSED:
        return _UNSTRESSED[phone]
    return ARPABET_TO_ESPEAK[phone]


def model_dir() -> Path:
    return CACHE_DIR / "models" / f"wav2vec2-lv-60-espeak-cv-ft-onnx-{REVISION[:7]}"


def fetch_model(variant: str) -> tuple[Path, Path]:
    """Download the variant's .onnx and the vocabulary into the benchmark cache."""
    published = VARIANTS[variant]
    paths = []
    for name, digest in ((published, MODEL_FILES[published][0]), VOCAB):
        spec = ArchiveSpec(
            key=f"ctc-{Path(name).name}",
            url=f"{_BASE_URL}/{name}",
            format="pinned_http_files",
            expected_digest=digest,
        )
        paths.append(fetch(spec, model_dir() / name))
    return paths[0], paths[1]


def ctc_viterbi(log_probs: np.ndarray, tokens: Sequence[int], blank: int) -> np.ndarray:
    """Per frame, the index into ``tokens`` of the token the best CTC path emits; -1 is blank."""
    frames, length = log_probs.shape[0], len(tokens)
    states = 2 * length + 1
    extended = np.full(states, blank)
    extended[1::2] = tokens
    can_skip = np.zeros(states, dtype=bool)
    can_skip[3::2] = extended[3::2] != extended[1:-2:2]
    score = np.full(states, -np.inf)
    score[0] = log_probs[0, blank]
    score[1] = log_probs[0, extended[1]]
    back = np.zeros((frames, states), dtype=np.int8)
    for t in range(1, frames):
        step = np.concatenate(([-np.inf], score[:-1]))
        jump = np.where(can_skip, np.concatenate(([-np.inf, -np.inf], score[:-2])), -np.inf)
        candidates = np.stack([score, step, jump])
        back[t] = candidates.argmax(axis=0)
        score = candidates[back[t], np.arange(states)] + log_probs[t, extended]
    state = states - 1 if score[-1] >= score[-2] else states - 2
    if not np.isfinite(score[state]):
        raise ValueError(f"{frames} frames cannot hold {length} tokens")
    path = np.empty(frames, dtype=int)
    for t in range(frames - 1, -1, -1):
        path[t] = state
        state -= int(back[t, state])
    return np.where(path % 2 == 1, (path - 1) // 2, -1)


def spans_from_frames(
    assignment: np.ndarray, word_of_token: Sequence[int], frame_s: float
) -> list[tuple[float, float]]:
    """Start and end in seconds of every token, by the module's blank-frame rule."""
    count = len(word_of_token)
    first = [int(np.flatnonzero(assignment == k)[0]) for k in range(count)]
    last = [int(np.flatnonzero(assignment == k)[-1]) + 1 for k in range(count)]
    starts, ends = [float(f) for f in first], [float(f) for f in last]
    for k in range(count - 1):
        if word_of_token[k] == word_of_token[k + 1]:
            ends[k] = starts[k + 1] = (last[k] + first[k + 1]) / 2
    return [
        (round(s * frame_s, 4), round(e * frame_s, 4)) for s, e in zip(starts, ends, strict=True)
    ]


class CtcPhoneAligner:
    name = "ctc-wav2vec2-espeak"

    def __init__(self, variant: str = "int8", threads: int | None = None) -> None:
        self.variant = variant
        self.threads = threads
        self._session: object | None = None

    def is_available(self) -> bool:
        try:
            import onnxruntime  # noqa: F401
        except ImportError:
            return False
        return True

    def load(self) -> None:
        import onnxruntime

        model_path, vocab_path = fetch_model(self.variant)
        self.vocab = json.loads(vocab_path.read_text())
        missing = sorted(
            (set(ARPABET_TO_ESPEAK.values()) | set(_UNSTRESSED.values())) - set(self.vocab)
        )
        if missing:
            raise RuntimeError(f"Vocabulary lacks {missing}")
        options = onnxruntime.SessionOptions()
        if self.threads:
            options.intra_op_num_threads = self.threads
        self._session = onnxruntime.InferenceSession(
            str(model_path), options, providers=["CPUExecutionProvider"]
        )
        self.model_bytes = model_path.stat().st_size + vocab_path.stat().st_size

    def log_probs(self, audio_path: Path) -> tuple[np.ndarray, float]:
        """Per-frame log posteriors and the frame step in seconds (samples per frame / rate)."""
        sound = preprocess_audio(load_audio(audio_path))
        if int(sound.sampling_frequency) != SAMPLE_RATE:
            raise ValueError(f"{audio_path} is not {SAMPLE_RATE} Hz")
        samples = np.asarray(sound.values[0], dtype=np.float32)
        samples = (samples - samples.mean()) / np.sqrt(samples.var() + 1e-7)
        session = self._session
        assert session is not None
        name = session.get_inputs()[0].name  # type: ignore[attr-defined]
        logits = session.run(None, {name: samples[None, :]})[0][0].astype(np.float64)  # type: ignore[attr-defined]
        shifted = logits - logits.max(axis=1, keepdims=True)
        frame_s = len(samples) / logits.shape[0] / SAMPLE_RATE
        return shifted - np.log(np.exp(shifted).sum(axis=1, keepdims=True)), frame_s

    def align(self, request: PhoneAlignmentRequest) -> PhoneAlignment:
        if self._session is None:
            self.load()
        log_probs, frame_s = self.log_probs(request.audio_path)
        labels: list[str] = []
        word_of_token: list[int] = []
        for index, pronunciation in enumerate(request.pronunciations):
            labels.extend(pronunciation)
            word_of_token.extend([index] * len(pronunciation))
        tokens = [self.vocab[espeak_symbol(label)] for label in labels]
        assignment = ctc_viterbi(log_probs, tokens, self.vocab["<pad>"])
        phones = []
        spans = spans_from_frames(assignment, word_of_token, frame_s)
        for k, ((start, end), label) in enumerate(zip(spans, labels, strict=True)):
            frames = np.flatnonzero(assignment == k)
            confidence = float(np.exp(log_probs[frames, tokens[k]]).mean())
            phones.append(AlignedPhone(label, start, end, word_of_token[k], round(confidence, 4)))
        words = []
        for index, word in enumerate(request.words):
            own = [p for p in phones if p.word_index == index]
            if own:
                words.append(TranscriptSegment(word, own[0].start, own[-1].end))
        return PhoneAlignment(self.name, tuple(words), tuple(phones), {"variant": self.variant})
