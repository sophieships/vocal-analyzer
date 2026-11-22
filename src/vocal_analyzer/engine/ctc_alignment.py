# ruff: noqa: RUF001 (espeak phone symbols are IPA letters)
"""Phone-level forced alignment with a wav2vec2 CTC phone model in ONNX Runtime.

The model is ``facebook/wav2vec2-lv-60-espeak-cv-ft`` (Apache-2.0; wav2vec2 large pretrained on
Libri-Light, fine-tuned on Common Voice to espeak phone labels) in the ONNX export of
``onnx-community/wav2vec2-lv-60-espeak-cv-ft-ONNX``. No phonemizer runs: each dictionary phone
(``engine/pronunciation.py``) maps to the espeak symbol in the model's vocabulary
(``ARPABET_TO_ESPEAK``), so espeak-ng (GPL-3.0) is not a dependency.

The trellis is the CTC Viterbi path over the whole take and the whole transcript
(``engine/ctc_trellis.py``); the transcript's word times are not read. A word without a
pronunciation is one wildcard token; the word yields no phones and gets the time between the
phones around it (``spans_from_frames``). Each phone gets the frames its token is emitted on;
blank frames between two phones of one word are split at their midpoint, and blank frames
between two known words stay unassigned (pauses or word edges).

The model's attention grows with the square of the frames in one call (measured once each:
4.54 GB resident at 120 s, over 12 GB at 300 s). A take of ``CALL_LIMIT_SAMPLES`` (30 s) or
less is one call. A longer take is read in calls of ``CHUNK_FRAMES`` frames that start on the
frame grid, so a call's frame k is frame k of the whole take moved by the call's first frame.
Neighboring calls overlap by at least ``2 * CHUNK_MARGIN_FRAMES``, and each frame of an overlap
comes from the call in which it lies farther from an inner edge (a tie goes to the later call);
the take's own start and end have no margin. On the 310 s benchmark take (measured once), a
frame within 5 frames of an inner edge had a different most likely token from the same frame
read farther inside another call 11.8 % of the time, 5 to 9 frames in 5.4 %, 50 to 99 frames
in 4.2 % and 400 or more 2.7 % (``benchmarks/PHONE_ALIGNER_LONG_TAKES.md``).

Frame times come from the feature encoder's geometry. Its seven convolutions have kernels
(10, 3, 3, 3, 3, 2, 2) and strides (5, 2, 2, 2, 2, 2, 2) samples, with no padding:

- stride: 5 * 2**6 = 320 samples = 20 ms at 16 kHz;
- receptive field: 1 + 9*1 + 2*5 + 2*10 + 2*20 + 2*40 + 1*80 + 1*160 = 400 samples = 25 ms;
- frame k reads samples [320k, 320k + 400), centered at 320k + 200 samples = 20k + 12.5 ms;
- a recording of N samples gives (N - 400) // 320 + 1 frames, which ``log_probs`` checks.

Frame k therefore stands for the 20 ms cell centered on its window, [20k + 2.5, 20k + 22.5) ms,
and a frame index f (fractional at a split blank) is at ``FRAME_ORIGIN_S + f * FRAME_STEP_S``.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path
from typing import Any, ClassVar, Final

import numpy as np

from vocal_analyzer.engine import neural
from vocal_analyzer.engine.alignment import (
    SUPPORTED_PHONE_VOWEL_ALIGNMENT_LANGUAGES,
    AlignmentBackendError,
    AlignmentBackendName,
    AlignmentRequest,
    AlignmentResult,
    AlignmentUnavailableError,
)
from vocal_analyzer.engine.audio import PREPROCESS_TARGET_HZ, load_audio, preprocess_audio
from vocal_analyzer.engine.ctc_trellis import ctc_viterbi, with_wildcard
from vocal_analyzer.engine.method_versions import ALIGNMENT_METHOD_VERSIONS
from vocal_analyzer.engine.neural.cache import resolve_model_path
from vocal_analyzer.engine.neural.manifest import NeuralModelManifest, verify_sha256
from vocal_analyzer.engine.neural.session import load_inference_session
from vocal_analyzer.engine.pronunciation import base, is_vowel, stress, vowel_class
from vocal_analyzer.models.timeline import AlignedVowelSegment, PhoneSegment
from vocal_analyzer.models.transcription import TranscriptSegment

REPOSITORY: Final = "onnx-community/wav2vec2-lv-60-espeak-cv-ft-ONNX"
REVISION: Final = "c69750f5043e5e1f8a71ab95dd3b98338c280c92"
_BASE_URL: Final = f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}"
_MODEL_NAME: Final = "wav2vec2-lv-60-espeak-cv-ft-onnx"


def _pinned(published: str, sha256: str) -> tuple[str, NeuralModelManifest]:
    manifest = NeuralModelManifest(
        name=_MODEL_NAME, version=REVISION[:7], filename=Path(published).name, sha256=sha256
    )
    return f"{_BASE_URL}/{published}", manifest


# Variant -> (download URL, manifest); the sha256 of each .onnx is its Git LFS object id.
# Sizes: fp32 1,264,009,987 bytes, int8 317,712,780, uint8 317,712,852, fp16 632,331,247.
MODEL_VARIANTS: Final = {
    "fp32": _pinned(
        "onnx/model.onnx", "93265694093f5f91497181ed9d7791f43bc818d2e23c46caf988fd9b8b1a1fba"
    ),
    "int8": _pinned(
        "onnx/model_int8.onnx", "74174710e34035bbb7f611601d016c32fc575de7a6f53b1078107dc10a84e7ae"
    ),
    "uint8": _pinned(
        "onnx/model_quantized.onnx",
        "3d1479b5c70836645a4310902479f7f7e8bbc8c16c58745d918804f4f6f9d120",
    ),
    "fp16": _pinned(
        "onnx/model_fp16.onnx", "7ff53b55abe98dc26da93f445e39d33b95491d4f0292e1fef5bcbfa40aa22932"
    ),
}
VOCAB: Final = _pinned(
    "vocab.json", "d732ab2456c0c017930001dc9af0b41b3b93d25b2eb9740bf9d925508d7d87d0"
)
DEFAULT_VARIANT: Final = "int8"

SAMPLE_RATE: Final = 16_000
STRIDE_SAMPLES: Final = 320
RECEPTIVE_FIELD_SAMPLES: Final = 400
FRAME_STEP_S: Final = STRIDE_SAMPLES / SAMPLE_RATE
FRAME_ORIGIN_S: Final = (RECEPTIVE_FIELD_SAMPLES - STRIDE_SAMPLES) / 2 / SAMPLE_RATE
CALL_LIMIT_SAMPLES: Final = 30 * SAMPLE_RATE
# 1,499 frames: the most that 30 s holds, in 479,760 samples.
CHUNK_FRAMES: Final = (CALL_LIMIT_SAMPLES - RECEPTIVE_FIELD_SAMPLES) // STRIDE_SAMPLES + 1
CHUNK_SAMPLES: Final = (CHUNK_FRAMES - 1) * STRIDE_SAMPLES + RECEPTIVE_FIELD_SAMPLES
CHUNK_MARGIN_FRAMES: Final = 50

# AH and ER are reduced (ə, ɚ) when unstressed; the other vowels ignore stress.
ARPABET_TO_ESPEAK: Final = {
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
_UNSTRESSED: Final = {"AH": "ə", "ER": "ɚ"}
_BLANK: Final = "<pad>"


def espeak_symbol(label: str) -> str:
    phone = base(label)
    if stress(label) == 0 and phone in _UNSTRESSED:
        return _UNSTRESSED[phone]
    return ARPABET_TO_ESPEAK[phone]


def expected_frames(samples: int) -> int:
    """Emission count the encoder geometry gives for ``samples`` samples."""
    return (samples - RECEPTIVE_FIELD_SAMPLES) // STRIDE_SAMPLES + 1


def frame_time(frame: float) -> float:
    """Seconds at frame index ``frame``: the start of its cell, or inside it when fractional."""
    return FRAME_ORIGIN_S + frame * FRAME_STEP_S


def chunk_starts(frames: int) -> list[int]:
    """The first frame of each model call over a take of ``frames`` frames (over one call).

    Calls start ``CHUNK_FRAMES - 2 * CHUNK_MARGIN_FRAMES`` frames apart; the last one ends on
    the take's last frame, so it overlaps the one before it by at least twice the margin.
    """
    starts = list(range(0, frames - CHUNK_FRAMES, CHUNK_FRAMES - 2 * CHUNK_MARGIN_FRAMES))
    return [*starts, max(frames - CHUNK_FRAMES, 0)]


def spans_from_frames(
    assignment: np.ndarray, word_of_token: Sequence[int], unknown: Sequence[bool]
) -> list[tuple[float, float]]:
    """Start and end in seconds of every token.

    Blank frames between two phones of one word are split at their midpoint; blank frames
    between words belong to neither. ``unknown`` marks the wildcard token of a word without a
    pronunciation. The path gives that token only the few frames of one phone, so its span
    runs from the end of the phone before it to the start of the phone after it; two unknown
    words in a row meet at the midpoint between their frames, and at either end of the
    recording the span stops at the token's own frames.
    """
    count = len(word_of_token)
    first = [int(np.flatnonzero(assignment == k)[0]) for k in range(count)]
    last = [int(np.flatnonzero(assignment == k)[-1]) + 1 for k in range(count)]
    starts, ends = [float(f) for f in first], [float(f) for f in last]
    for k in range(count - 1):
        same_word = word_of_token[k] == word_of_token[k + 1]
        if same_word or (unknown[k] and unknown[k + 1]):
            ends[k] = starts[k + 1] = (last[k] + first[k + 1]) / 2
        elif unknown[k + 1]:
            starts[k + 1] = float(last[k])
        elif unknown[k]:
            ends[k] = float(first[k + 1])
    return [
        (round(frame_time(s), 4), round(frame_time(e), 4))
        for s, e in zip(starts, ends, strict=True)
    ]


class CtcWav2Vec2AlignmentBackend:
    """Align dictionary phones to a recording; needs the ``neural`` extra and the model files.

    ``cache_dir`` overrides the model cache root (the benchmark passes its own); ``threads``
    sets ONNX Runtime's intra-op threads.
    """

    name: ClassVar[AlignmentBackendName] = "ctc_wav2vec2"

    def __init__(
        self,
        *,
        variant: str = DEFAULT_VARIANT,
        cache_dir: Path | None = None,
        threads: int | None = None,
    ) -> None:
        self.variant = variant
        self.threads = threads
        self._files = (MODEL_VARIANTS[variant][1], VOCAB[1])
        self.model_path, self.vocab_path = (
            resolve_model_path(m.name, m.version, m.filename, cache_dir=cache_dir)
            for m in self._files
        )
        self._session: Any | None = None
        self._vocab: dict[str, int] = {}

    def unavailable_reason(self) -> str | None:
        if not neural.is_available():
            return "The CTC aligner needs onnxruntime, which the neural extra installs."
        missing = [str(p) for p in (self.model_path, self.vocab_path) if not p.exists()]
        if missing:
            return f"The CTC aligner model is not downloaded: {', '.join(missing)}"
        return None

    def is_available(self) -> bool:
        return self.unavailable_reason() is None

    @property
    def model_bytes(self) -> int:
        return self.model_path.stat().st_size + self.vocab_path.stat().st_size

    def load(self) -> None:
        """Check both files against their digests and open the inference session."""
        reason = self.unavailable_reason()
        if reason is not None:
            raise AlignmentUnavailableError(reason)
        verify_sha256(self.vocab_path, self._files[1])
        vocab = json.loads(self.vocab_path.read_text(encoding="utf-8"))
        missing = sorted({*ARPABET_TO_ESPEAK.values(), *_UNSTRESSED.values(), _BLANK} - set(vocab))
        if missing:
            raise AlignmentBackendError(f"The CTC aligner vocabulary lacks {missing}")
        import onnxruntime

        options = onnxruntime.SessionOptions()
        if self.threads:
            options.intra_op_num_threads = self.threads
        self._session = load_inference_session(
            self._files[0],
            self.model_path,
            providers=["CPUExecutionProvider"],
            session_options=options,
        )
        self._vocab = vocab

    def load_samples(self, audio_path: Path) -> np.ndarray:
        """The take at the model's 16 kHz, before the per-call normalization."""
        sound = preprocess_audio(load_audio(audio_path))
        if int(sound.sampling_frequency) != SAMPLE_RATE:
            raise AlignmentUnavailableError(
                f"The CTC aligner needs audio at {PREPROCESS_TARGET_HZ} Hz or more; "
                f"{audio_path.name} is {sound.sampling_frequency:g} Hz."
            )
        return np.asarray(sound.values[0], dtype=np.float32)

    def log_probs(self, samples: np.ndarray) -> np.ndarray:
        """One model call: per-frame log posteriors of every vocabulary token."""
        if len(samples) < RECEPTIVE_FIELD_SAMPLES:
            raise AlignmentBackendError("The audio is shorter than one model frame.")
        samples = (samples - samples.mean()) / np.sqrt(samples.var() + 1e-7)
        if self._session is None:
            self.load()
        session: Any = self._session
        name = session.get_inputs()[0].name
        logits = np.asarray(session.run(None, {name: samples[None, :]})[0][0], dtype=np.float64)
        if logits.shape[0] != expected_frames(len(samples)):
            raise AlignmentBackendError(
                f"The model emitted {logits.shape[0]} frames for {len(samples)} samples; its "
                f"geometry gives {expected_frames(len(samples))}."
            )
        shifted = logits - logits.max(axis=1, keepdims=True)
        normalized: np.ndarray = shifted - np.log(np.exp(shifted).sum(axis=1, keepdims=True))
        return normalized

    def emissions(self, samples: np.ndarray, columns: Sequence[int]) -> np.ndarray:
        """Log posteriors of the tokens ``columns`` and, last, the wildcard, per frame of the take.

        One call over a take of ``CALL_LIMIT_SAMPLES`` or less; otherwise the calls of
        ``chunk_starts``, joined (module docstring).
        """
        blank = self._vocab[_BLANK]

        def call(part: np.ndarray) -> np.ndarray:
            extended, wildcard = with_wildcard(self.log_probs(part), blank)
            return extended[:, [*columns, wildcard]]

        if len(samples) <= CALL_LIMIT_SAMPLES:
            return call(samples)
        frames = expected_frames(len(samples))
        starts = chunk_starts(frames)
        # Each overlap is split at its middle: frames before it from the earlier call.
        joins = [(a + CHUNK_FRAMES + b) // 2 for a, b in pairwise(starts)]
        joined = np.empty((frames, len(columns) + 1))
        for first, lo, hi in zip(starts, [0, *joins], [*joins, frames], strict=True):
            offset = first * STRIDE_SAMPLES
            joined[lo:hi] = call(samples[offset : offset + CHUNK_SAMPLES])[lo - first : hi - first]
        return joined

    def align(self, request: AlignmentRequest) -> AlignmentResult:
        reason = self.unavailable_reason()
        if reason is not None:
            raise AlignmentUnavailableError(reason)
        if request.language not in (None, *SUPPORTED_PHONE_VOWEL_ALIGNMENT_LANGUAGES):
            raise AlignmentUnavailableError(
                f"The CTC aligner's dictionary is English; the transcript is {request.language}."
            )
        words = [segment.text for segment in request.transcript.segments]
        pronunciations = request.pronunciations
        if pronunciations is None or len(pronunciations) != len(words):
            raise AlignmentUnavailableError(
                "The CTC aligner needs one pronunciation per transcript word (pronounce())."
            )
        if not words:
            raise AlignmentUnavailableError("The CTC aligner needs at least one word.")
        if not self._vocab:
            self.load()
        labels: list[str | None] = []
        word_of_token: list[int] = []
        for index, word_phones in enumerate(pronunciations):
            labels.extend(word_phones or [None])
            word_of_token.extend([index] * max(len(word_phones), 1))
        # The emission matrix keeps only the blank, the transcript's phones and the wildcard.
        columns = sorted(
            {self._vocab[_BLANK], *(self._vocab[espeak_symbol(x)] for x in labels if x)}
        )
        column_of = {token: k for k, token in enumerate(columns)}
        log_probs = self.emissions(self.load_samples(request.audio_path), columns)
        wildcard, blank = len(columns), column_of[self._vocab[_BLANK]]
        tokens = [
            wildcard if label is None else column_of[self._vocab[espeak_symbol(label)]]
            for label in labels
        ]
        try:
            assignment = ctc_viterbi(log_probs, tokens, blank)
        except ValueError as exc:
            raise AlignmentBackendError(f"{request.audio_path.name}: {exc}") from exc
        spans = spans_from_frames(assignment, word_of_token, [label is None for label in labels])
        phones: list[PhoneSegment] = []
        vowels: list[AlignedVowelSegment] = []
        for k, label in enumerate(labels):
            if label is None:
                continue
            (start, end), word = spans[k], word_of_token[k]
            # Mean posterior of the phone's own token over the frames the path gave it.
            confidence = round(float(np.exp(log_probs[assignment == k, tokens[k]]).mean()), 4)
            phones.append(
                PhoneSegment(
                    label=label,
                    start=start,
                    end=end,
                    word_text=words[word],
                    word_index=word,
                    confidence=confidence,
                )
            )
            if is_vowel(label):
                vowels.append(
                    AlignedVowelSegment(
                        label=label,
                        start=start,
                        end=end,
                        word_text=words[word],
                        vowel_class=vowel_class(label),
                        stress=stress(label),
                        word_index=word,
                        confidence=confidence,
                    )
                )
        word_segments = []
        for index, word_text in enumerate(words):
            own = [spans[k] for k, w in enumerate(word_of_token) if w == index]
            word_segments.append(TranscriptSegment(word_text, own[0][0], own[-1][1]))
        return AlignmentResult(
            backend_name=self.name,
            word_segments=tuple(word_segments),
            phone_segments=tuple(phones),
            vowel_segments=tuple(vowels),
            language=request.language,
            metadata={
                "source": "ctc_forced_alignment",
                "model": REPOSITORY,
                "model_revision": REVISION,
                "model_variant": self.variant,
                "method_version": ALIGNMENT_METHOD_VERSIONS[self.name],
            },
        )
