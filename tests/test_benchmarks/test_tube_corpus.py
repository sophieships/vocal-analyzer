"""The tube-truth corpus: its grid, its speakers and the truth each render carries."""

import numpy as np
import pytest

from benchmarks.tube.corpus import (
    SENTENCES,
    Speaker,
    StaticVowel,
    render_sentence,
    render_static,
    speakers,
    static_vowels,
)
from benchmarks.tube.render import TAIL_S


def test_corpus_entries_are_unique_and_cover_the_grid() -> None:
    vowels = static_vowels()
    voices = speakers()

    assert len({item.entry_id for item in vowels}) == len(vowels) == 2 * 5 * 6 * 10
    assert len({voice.speaker_id for voice in voices}) == len(voices) == 2 * 5 * 4
    assert max(item.f0_hz for item in vowels) == 600.0


def test_speaker_scale_is_reference_length_over_tract_length() -> None:
    assert Speaker("s", 14.0, 220.0, "modal").scale == pytest.approx(1.25)


def test_static_vowel_truth_scales_with_tract_length() -> None:
    long = render_static(StaticVowel("long", "schwa", 17.5, 120.0, "modal"))
    short = render_static(StaticVowel("short", "schwa", 14.0, 120.0, "modal"))

    ratio = short.frame_resonances[0][2].frequency_hz / long.frame_resonances[0][2].frequency_hz
    assert ratio == pytest.approx(1.25, rel=0.02)


def test_sentence_truth_moves_between_the_vowels_of_the_sentence() -> None:
    speaker = Speaker("tube-test", 15.5, 165.0, "modal")
    rendered = render_sentence(speaker, 0)
    f1 = np.array([frame[0].frequency_hz for frame in rendered.frame_resonances])
    vowel_frames = round(0.25 / 0.005)
    schwa, vowel_i, vowel_a = (f1[index * vowel_frames + vowel_frames // 2] for index in range(3))

    assert SENTENCES[0][1][0] == "i"
    assert vowel_i < schwa < vowel_a
    assert len(rendered.samples) == round((8 * 0.25 + TAIL_S) * 48_000)
