"""The tube-truth corpus: its grid, its speakers and the truth each render carries."""

import numpy as np
import parselmouth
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


def test_static_vowel_noise_repeats_per_entry_and_differs_between_entries() -> None:
    first = render_static(StaticVowel("tube-seed-a", "schwa", 15.5, 120.0, "modal"))
    again = render_static(StaticVowel("tube-seed-a", "schwa", 15.5, 120.0, "modal"))
    other = render_static(StaticVowel("tube-seed-b", "schwa", 15.5, 120.0, "modal"))

    np.testing.assert_array_equal(first.samples, again.samples)
    assert not np.array_equal(first.samples, other.samples)


def test_sentence_pitch_follows_each_vowel_semitone_offset() -> None:
    rendered = render_sentence(Speaker("tube-test", 15.5, 165.0, "modal"), 0)
    sound = parselmouth.Sound(rendered.samples, rendered.sample_rate_hz)
    pitch = sound.to_pitch(time_step=0.005, pitch_floor=75.0, pitch_ceiling=400.0)

    def median_f0(start_s: float, end_s: float) -> float:
        times = pitch.xs()
        values = pitch.selected_array["frequency"]
        window = values[(times >= start_s) & (times <= end_s) & (values > 0)]
        return float(np.median(window))

    vowel_i = median_f0(0.355, 0.395)
    vowel_o = median_f0(1.105, 1.145)

    assert vowel_o == pytest.approx(165.0, rel=0.01)
    assert vowel_i / vowel_o == pytest.approx(1.1225, rel=0.01)
