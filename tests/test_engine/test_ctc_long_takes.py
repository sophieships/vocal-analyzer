# ruff: noqa: RUF001 (espeak phone symbols are IPA letters)
"""The CTC backend on takes over one model call, with a hand-built model output.

Every word is three phones on frames f, f+2..f+3 and f+5 of an 8-frame slot, so its phones
span frame units (f, f+1.5), (f+1.5, f+4.5) and (f+4.5, f+6): blanks inside a word are split
at their midpoint. The fake model reads the frame index off the samples it is given (sample i
holds i // 320), so each call returns the rows of the take's own frames.

A 70 s take has 1,120,000 samples and (1,120,000 - 400) // 320 + 1 = 3,499 frames. Calls hold
1,499 frames (479,760 samples) and start 1,499 - 2 * 50 = 1,399 frames apart: at frames 0 and
1,399, and the last at 3,499 - 1,499 = 2,000. The first overlap, frames 1,399 to 1,498, is split
at (0 + 1,499 + 1,399) // 2 = 1,449; the second, frames 2,000 to 2,897, at
(1,399 + 1,499 + 2,000) // 2 = 2,449. Frame 2,449 lies 1,399 + 1,498 - 2,449 = 448 frames from
the second call's last frame and 449 from the third call's first.
"""

import random
from pathlib import Path

import numpy as np
import pytest

from vocal_analyzer.engine.alignment import AlignmentRequest, AlignmentResult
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
SECONDS_70 = 70 * 16_000
CALL_SAMPLES = 479_760


def t(frame: float) -> float:
    return 0.0025 + 0.02 * frame


class _Take:
    """Model rows for words starting at the given frames, and the calls the backend makes.

    ``edge_frames`` blanks out that many frames at each inner edge of every call (an edge the
    take's own start or end does not make), as the model's context loss there would.
    """

    def __init__(self, samples: int, starts: list[int], edge_frames: int = 0) -> None:
        self.samples = samples
        chooser = random.Random(1)
        self.words = [chooser.choice(sorted(WORDS)) for _ in starts]
        self.starts = starts
        self.edge_frames = edge_frames
        rows = np.full((expected_frames(samples), len(VOCAB)), 0.005)
        rows[:, 0] = 0.97
        for word, f in zip(self.words, starts, strict=True):
            for frame, phone in zip((f, f + 2, f + 3, f + 5), (0, 1, 1, 2), strict=True):
                rows[frame] = 0.01
                rows[frame, 0] = 0.25
                rows[frame, SYMBOL[WORDS[word][phone]]] = 0.7
        self.rows = np.log(rows)
        self.calls: list[tuple[int, int]] = []

    def log_probs(self, samples: np.ndarray) -> np.ndarray:
        first = int(samples[0])
        self.calls.append((first, len(samples)))
        rows = self.rows[first : first + expected_frames(len(samples))].copy()
        blank = np.log(np.r_[0.994, np.full(len(VOCAB) - 1, 0.001)])
        if self.edge_frames and first > 0:
            rows[: self.edge_frames] = blank
        if self.edge_frames and first + len(rows) < len(self.rows):
            rows[-self.edge_frames :] = blank
        return rows

    def expected_phones(self) -> list[PhoneSegment]:
        phones = []
        for index, (word, f) in enumerate(zip(self.words, self.starts, strict=True)):
            for label, (a, b) in zip(
                WORDS[word], ((f, f + 1.5), (f + 1.5, f + 4.5), (f + 4.5, f + 6)), strict=True
            ):
                phones.append(
                    PhoneSegment(label, round(t(a), 4), round(t(b), 4), word, word_index=index)
                )
        return phones


def _backend(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, take: _Take
) -> CtcWav2Vec2AlignmentBackend:
    backend = CtcWav2Vec2AlignmentBackend(cache_dir=tmp_path)
    monkeypatch.setattr(backend, "unavailable_reason", lambda: None)
    monkeypatch.setattr(
        backend, "load_samples", lambda path: (np.arange(take.samples) // 320).astype(np.float32)
    )
    monkeypatch.setattr(backend, "log_probs", take.log_probs)
    backend._vocab = VOCAB
    return backend


def _align(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    take: _Take,
    times: list[tuple[float, float]] | None = None,
) -> AlignmentResult:
    times = times if times is not None else [(t(f), t(f + 6)) for f in take.starts]
    transcript = TranscriptResult(
        full_text=" ".join(take.words),
        segments=[TranscriptSegment(w, s, e) for w, (s, e) in zip(take.words, times, strict=True)],
        model_name="test",
        vowel_formants=[],
    )
    pronunciations = tuple(WORDS[w] for w in take.words)
    return _backend(monkeypatch, tmp_path, take).align(
        AlignmentRequest(Path("take.wav"), transcript, "en", pronunciations)
    )


def _without_confidence(phones: tuple[PhoneSegment, ...]) -> list[PhoneSegment]:
    return [
        PhoneSegment(p.label, p.start, p.end, p.word_text, word_index=p.word_index) for p in phones
    ]


def test_a_take_of_30_s_or_less_is_one_model_call_over_all_of_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for samples in (160_000, 480_000):
        take = _Take(samples, list(range(25, expected_frames(samples) - 8, 50)))
        result = _align(monkeypatch, tmp_path, take)
        assert take.calls == [(0, samples)]
        assert _without_confidence(result.phone_segments) == take.expected_phones()


def test_a_take_one_sample_over_30_s_is_one_call_of_the_samples_its_frames_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # 480,001 samples hold (480,001 - 400) // 320 + 1 = 1,499 frames, which read the first
    # 1,498 * 320 + 400 = 479,760 samples.
    take = _Take(480_001, list(range(25, 1_490, 50)))
    result = _align(monkeypatch, tmp_path, take)
    assert take.calls == [(0, CALL_SAMPLES)]
    assert _without_confidence(result.phone_segments) == take.expected_phones()


def test_a_long_take_is_read_in_calls_of_at_most_30_s_on_its_own_clock(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A word every 8 frames from frame 25 to frame 3,489: words lie across both joins (1,449
    # and 2,449) and across every call's first and last frame.
    take = _Take(SECONDS_70, list(range(25, 3490, 8)))
    result = _align(monkeypatch, tmp_path, take)
    assert take.calls == [(0, CALL_SAMPLES), (1_399, CALL_SAMPLES), (2_000, CALL_SAMPLES)]
    assert _without_confidence(result.phone_segments) == take.expected_phones()
    assert [w.start for w in result.word_segments] == [round(t(f), 4) for f in take.starts]


def test_a_phone_across_a_calls_edge_takes_its_frames_from_the_call_it_is_inside(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Each call loses its 10 frames at an inner edge to blank. Words start at 1,395 (across
    # the second call's first frame, 1,399), 1,445 (across the join at 1,449) and 1,494 (across
    # the first call's last frame, 1,498); a call holding those frames near its edge would
    # lose their phones.
    take = _Take(SECONDS_70, [100, 1_395, 1_445, 1_494, 2_445, 3_400], edge_frames=10)
    result = _align(monkeypatch, tmp_path, take)
    assert _without_confidence(result.phone_segments) == take.expected_phones()
    # The word from frame 1,445: frame units (1,445, 1,446.5), (1,446.5, 1,449.5), (1,449.5,
    # 1,451), each at 2.5 ms + 20 ms per frame.
    across_join = result.phone_segments[6:9]
    assert [(p.start, p.end) for p in across_join] == [
        (28.9025, 28.9325),
        (28.9325, 28.9925),
        (28.9925, 29.0225),
    ]


@pytest.mark.parametrize(
    ("samples", "last_start", "second_join"),
    # 3,499 frames: calls at 0, 1,399 and 2,000, joins at 1,449 and 2,449 (module docstring).
    # 3,500 frames (80 samples more): the last call starts at 2,001, and frame 2,449 lies 448
    # frames inside both the second call and the third, a tie the third call takes.
    [(SECONDS_70, 2_000, 2_449), (SECONDS_70 + 80, 2_001, 2_449)],
)
def test_each_frame_comes_from_the_call_it_lies_farthest_inside(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    samples: int,
    last_start: int,
    second_join: int,
) -> None:
    # The fake marks every call's frames: column 0 holds the frame's index within its call,
    # column 1 the call's number.
    calls: list[int] = []

    def marking(part: np.ndarray) -> np.ndarray:
        calls.append(int(part[0]))
        rows = np.zeros((expected_frames(len(part)), len(VOCAB)))
        rows[:, 0] = np.arange(len(rows))
        rows[:, 1] = len(calls) - 1
        return rows

    take = _Take(samples, [25])
    backend = _backend(monkeypatch, tmp_path, take)
    monkeypatch.setattr(backend, "log_probs", marking)
    joined = backend.emissions(backend.load_samples(Path("take.wav")), [0, 1])
    frames = last_start + 1_499
    frame, call = joined[:, 0], joined[:, 1]
    assert calls == [0, 1_399, last_start]
    assert len(joined) == frames
    assert call[:1_449].tolist() == [0] * 1_449
    assert call[1_449:second_join].tolist() == [1] * (second_join - 1_449)
    assert call[second_join:].tolist() == [2] * (frames - second_join)
    # Each call's frame k is take frame k + the call's first frame.
    assert (frame + np.asarray(calls)[call.astype(int)]).tolist() == list(range(frames))


@pytest.mark.parametrize("times", ["zero", "shuffled", "far off"])
def test_the_transcripts_word_times_do_not_change_the_alignment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, times: str
) -> None:
    take = _Take(SECONDS_70, list(range(25, 3490, 40)))
    correct = [(t(f), t(f + 6)) for f in take.starts]
    given = {
        "zero": [(0.0, 0.0)] * len(correct),
        "shuffled": random.Random(3).sample(correct, len(correct)),
        "far off": [(s + 41.0, e + 41.0) for s, e in correct],
    }[times]
    expected = _align(monkeypatch, tmp_path, take, correct)
    assert _without_confidence(expected.phone_segments) == take.expected_phones()
    assert _align(monkeypatch, tmp_path, take, given) == expected
