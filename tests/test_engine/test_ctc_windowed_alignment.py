# ruff: noqa: RUF001 (espeak phone symbols are IPA letters)
"""The CTC backend on takes over one window, with a hand-built model output.

Every word is three phones on frames f, f+2..f+3 and f+5 of an 8-frame slot, so its phones
span frame units (f, f+1.5), (f+1.5, f+4.5) and (f+4.5, f+6): blanks inside a word are split
at their midpoint. The fake model reads the frame index off the samples it is given (sample i
holds i // 320), so each call returns the rows of the take's own frames.
"""

import random
from pathlib import Path

import numpy as np
import pytest

from vocal_analyzer.engine.alignment import AlignmentRequest, UnalignedWord
from vocal_analyzer.engine.ctc_alignment import CtcWav2Vec2AlignmentBackend, expected_frames
from vocal_analyzer.models.timeline import PhoneSegment
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment

VOCAB = {"<pad>": 0, "k": 1, "æ": 2, "t": 3, "s": 4, "ɪ": 5, "n": 6}
WORDS = {
    "cat": ("K", "AE1", "T"),
    "sit": ("S", "IH1", "T"),
    "tin": ("T", "IH1", "N"),
    "sat": ("S", "AE1", "T"),
    "kin": ("K", "IH1", "N"),
    "tan": ("T", "AE1", "N"),
}
SYMBOL = {"K": 1, "AE1": 2, "T": 3, "S": 4, "IH1": 5, "N": 6}
LIMIT_SAMPLES = 30 * 16_000


def t(frame: float) -> float:
    return 0.0025 + 0.02 * frame


class _Take:
    """Model rows for words starting at the given frames, and the calls the backend makes."""

    def __init__(self, samples: int, starts: list[int], seed: int = 1) -> None:
        self.samples = samples
        chooser = random.Random(seed)
        self.words = [chooser.choice(sorted(WORDS)) for _ in starts]
        self.starts = starts
        rows = np.full((expected_frames(samples), len(VOCAB)), 0.005)
        rows[:, 0] = 0.97
        for word, f in zip(self.words, starts, strict=True):
            for frame, phone in zip((f, f + 2, f + 3, f + 5), (0, 1, 1, 2), strict=True):
                rows[frame] = 0.01
                rows[frame, 0] = 0.25
                rows[frame, SYMBOL[WORDS[word][phone]]] = 0.7
        self.rows = np.log(rows)
        self.calls: list[int] = []

    def log_probs(self, samples: np.ndarray) -> np.ndarray:
        self.calls.append(len(samples))
        first = int(samples[0])
        return self.rows[first : first + expected_frames(len(samples))]

    def expected_phones(self, skip: frozenset[int] = frozenset()) -> list[PhoneSegment]:
        phones = []
        for index, (word, f) in enumerate(zip(self.words, self.starts, strict=True)):
            if index in skip:
                continue
            for label, (a, b) in zip(
                WORDS[word], ((f, f + 1.5), (f + 1.5, f + 4.5), (f + 4.5, f + 6)), strict=True
            ):
                phones.append(
                    PhoneSegment(label, round(t(a), 4), round(t(b), 4), word, word_index=index)
                )
        return phones


def _align(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    take: _Take,
    times: list[tuple[float, float]],
):
    backend = CtcWav2Vec2AlignmentBackend(cache_dir=tmp_path)
    monkeypatch.setattr(backend, "unavailable_reason", lambda: None)
    monkeypatch.setattr(
        backend, "load_samples", lambda path: (np.arange(take.samples) // 320).astype(np.float32)
    )
    monkeypatch.setattr(backend, "log_probs", take.log_probs)
    backend._vocab = VOCAB
    transcript = TranscriptResult(
        full_text=" ".join(take.words),
        segments=[TranscriptSegment(w, s, e) for w, (s, e) in zip(take.words, times, strict=True)],
        model_name="test",
        vowel_formants=[],
    )
    pronunciations = tuple(WORDS[w] for w in take.words)
    return backend.align(AlignmentRequest(Path("take.wav"), transcript, "en", pronunciations))


def _without_confidence(phones: tuple[PhoneSegment, ...]) -> list[PhoneSegment]:
    return [
        PhoneSegment(p.label, p.start, p.end, p.word_text, word_index=p.word_index) for p in phones
    ]


def _exact_times(take: _Take) -> list[tuple[float, float]]:
    return [(t(f), t(f + 6)) for f in take.starts]


def test_a_take_within_the_limit_is_one_model_call_over_all_of_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    take = _Take(10 * 16_000, list(range(25, 400, 50)))
    result = _align(monkeypatch, tmp_path, take, _exact_times(take))
    assert take.calls == [160_000]
    assert _without_confidence(result.phone_segments) == take.expected_phones()


def test_a_long_take_is_read_in_windows_and_joined_on_its_own_clock(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # 45 s; groups of five words 100 frames apart from frame 50, with 1.24 s pauses between
    # groups. The first window starts 0.5 s before the first word (1.0025 s), floored to the
    # 20 ms grid: 0.50 s, sample 8,000. Its latest pause cut that fits in 30 s follows group 14,
    # whose last word ends at t(1488) = 29.7625 s; the window reads 0.5 s past it, to 30.2625 s
    # (sample 484,200). The next starts 0.5 s before group 15 (31.0025 s), floored to 30.50 s,
    # and runs to the end of the take: samples 488,000 to 720,000.
    starts = [50 + 100 * group + 8 * k for group in range(22) for k in range(5)]
    take = _Take(45 * 16_000, starts)
    result = _align(monkeypatch, tmp_path, take, _exact_times(take))
    assert take.calls == [476_200, 232_000]
    assert result.metadata["windows"] == "2"
    assert _without_confidence(result.phone_segments) == take.expected_phones()
    assert [w.start for w in result.word_segments] == [round(t(f), 4) for f in starts]


def test_a_phone_across_an_imprecise_cut_is_still_found(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # 40 s of words with no pause, every recognised time 0.2 s late. The cut falls at a
    # recognised word boundary, so the word after it really starts 0.2 s before the cut; the
    # padded edges and their filler tokens still give every phone its own frames.
    starts = list(range(25, 1990, 8))
    take = _Take(40 * 16_000, starts)
    late = [(t(f) + 0.2, t(f + 8) + 0.2) for f in starts]
    result = _align(monkeypatch, tmp_path, take, late)
    assert len(take.calls) == 2
    assert all(call <= LIMIT_SAMPLES for call in take.calls)
    assert _without_confidence(result.phone_segments) == take.expected_phones()


def test_a_word_longer_than_the_window_gets_no_time_and_is_named(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # 48 s: five words from 1 s, a word the recogniser timed from 6 s to 41 s, five words from
    # 42 s. The long word leaves no cut inside 30 s; the words around it are aligned.
    starts = [50 + 8 * k for k in range(5)] + [300] + [2100 + 8 * k for k in range(5)]
    take = _Take(48 * 16_000, starts)
    times = _exact_times(take)
    times[5] = (6.0, 41.0)
    result = _align(monkeypatch, tmp_path, take, times)
    assert result.unaligned_words == (UnalignedWord(5, take.words[5], "longer_than_window"),)
    assert [w.text for w in result.word_segments] == take.words[:5] + take.words[6:]
    assert _without_confidence(result.phone_segments) == take.expected_phones(frozenset({5}))
    assert len(take.calls) == 2
