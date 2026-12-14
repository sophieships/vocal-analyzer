"""Speaker weighting and target-pitch errors in the paired development comparison."""

from collections import Counter

import numpy as np
import parselmouth
import pytest

from benchmarks.validation.pitch_voicing import mix_speech
from benchmarks.validation.prob_pitch import Clip
from benchmarks.validation.reference_tracks import Track
from benchmarks.validation.voicing_scores import counts, paired, subsets, summarize


def test_an_octave_slip_counts_once_and_a_competing_voice_does_not_fill_a_pause():
    ref = np.array([100, 100, 0, 200, 200])
    rust = np.array([50, 0, 210, 240, 255])
    praat = np.array([100, 100, 0, 200, 0])
    result = counts(ref, rust, praat)
    assert result["mutual"] == 3
    assert result["gross"] == 2
    assert result["octave"] == 1
    assert result["missed"] == result["false"] == 1
    assert result["combined"] == 4
    assert result["praat_voicing_disagreements"] == 3
    assert result["praat_pitch_disagreements"] == 1


def test_paired_rates_give_each_eligible_speaker_one_vote():
    speakers = {
        "a": {"praat": Counter(mutual=10, gross=1), "saved": Counter(mutual=8, gross=2)},
        "b": {"praat": Counter(mutual=100, gross=10), "saved": Counter(mutual=100, gross=0)},
        "c": {"praat": Counter(mutual=5, gross=1), "saved": Counter(mutual=0, gross=0)},
    }
    result = paired(speakers, "saved", "gross")
    assert result["speakers"] == 2
    assert result["difference_pp"] == 2.5
    assert result["interval_pp"] == (-10, 15)
    assert paired(speakers, "saved", "false") == {"speakers": 0}
    assert summarize(speakers)["counts"]["saved"]["mutual"] == 108


def test_attack_needs_uninterrupted_unvoiced_labels(short_sine: parselmouth.Sound):
    hz = np.array([0.0] * 10 + [125, 130] + [0.0] * 9 + [np.nan, 200])
    masks = dict(subsets(Clip(short_sine, Track(np.arange(len(hz)) * 0.01, hz))))
    assert np.flatnonzero(masks["attack"]).tolist() == [10]
    assert masks["all"].sum() == 22


def test_shorter_interferer_repeats_at_five_db_below_target():
    target = np.ones(5)
    other = mix_speech(target, np.array([0.0, 1.0])) - target
    assert np.flatnonzero(other).tolist() == [1, 3]
    assert np.mean(other**2) == pytest.approx(0.316227766)
