"""Known-anatomy voices and the scoring of resonance readings against them."""

import math

import numpy as np
import pytest

from benchmarks.resonance_truth.changes import (
    BASE,
    CHANGES,
    LENGTHS,
    PARTS,
    articulated,
    dispersion_hz,
    vowel_poles,
)
from benchmarks.resonance_truth.readings import READINGS, spectrum_stand_ins
from benchmarks.resonance_truth.run import displayed
from benchmarks.resonance_truth.score import fooled_by, length_slope, responds, summarize
from benchmarks.resonance_truth.voices import CONTROLS, VOICES, _after, _warp, render_control
from benchmarks.tube.shapes import SHAPES


def _change(name: str):
    return next(change for change in CHANGES if change.name == name)


@pytest.mark.parametrize(
    ("part", "growth_cm"),
    [
        ("lips_spread", -0.4),
        ("lips_rounded", 0.8),
        ("larynx_raised", -1.0),
        ("larynx_lowered", 1.0),
        ("tongue_forward", 0.0),
        ("tongue_back", 0.0),
    ],
)
def test_each_articulator_changes_only_its_own_length(part: str, growth_cm: float) -> None:
    moved = articulated(SHAPES["e"], 17.5, part)

    assert moved.length_cm == pytest.approx(17.5 + growth_cm)


def test_articulators_move_resonances_the_textbook_way() -> None:
    base = np.array(list(vowel_poles(17.5, "").values()))
    rounded = np.array(list(vowel_poles(17.5, "lips_rounded").values()))
    lowered = np.array(list(vowel_poles(17.5, "larynx_lowered").values()))

    # Rounding lowers every formant; a longer pharynx lowers their mean in every vowel.
    assert np.all(rounded[:, :3] < base[:, :3])
    assert np.all(np.log(lowered[:, :4] / base[:, :4]).mean(axis=1) < 0)


def test_dispersion_is_the_spacing_of_evenly_spaced_formants() -> None:
    assert dispersion_hz(np.array([500.0, 1500.0, 2500.0, 3500.0])) == pytest.approx(1000.0)


def test_warp_moves_an_envelope_peak_by_the_length_ratio() -> None:
    rate, bins = 16_000, 513
    hz = np.linspace(0.0, rate / 2.0, bins)
    envelope = np.exp(-(((hz - 1500.0) / 100.0) ** 2))[None, :] + 1e-6

    moved = _warp(envelope, VOICES[4], LENGTHS[0], rate)

    assert hz[np.argmax(moved[0])] == pytest.approx(1500.0 / 0.9, abs=hz[1])


def test_playing_a_clip_faster_scales_its_whole_spectrum() -> None:
    clip = VOICES[4].clip
    before, rate = render_control(CONTROLS[0], clip, 1.0)
    after, _ = render_control(CONTROLS[0], clip, 0.9)

    assert len(after) == round(0.9 * len(before))
    assert _loudest_hz(after, rate) == pytest.approx(_loudest_hz(before, rate) / 0.9, rel=0.01)


def _loudest_hz(samples: np.ndarray, rate: int) -> float:
    return float(np.argmax(np.abs(np.fft.rfft(samples))) * rate / len(samples))


def test_the_gauge_draws_a_three_second_median() -> None:
    trace = np.concatenate([np.full(200, 1000.0), np.full(200, 1100.0)])

    shown = displayed(trace)

    assert np.isnan(shown[3])
    # The new level wins once it fills more than half of the last 150 packets.
    assert (shown[200 + 74], shown[200 + 75]) == (1050.0, 1100.0)


def test_treble_shelf_moves_treble_balance_by_its_size_on_split_tones() -> None:
    rate = 16_000
    time = np.arange(rate) / rate
    tones = np.sin(2 * np.pi * 500.0 * time) + np.sin(2 * np.pi * 6000.0 * time)

    before = spectrum_stand_ins(tones, rate)["treble"]
    after = spectrum_stand_ins(_after(tones, rate, "treble_up"), rate)["treble"]

    assert before == pytest.approx(0.0, abs=0.1)
    assert after == pytest.approx(10.0, abs=0.3)


def _rows(voice: str, *, fooled: bool) -> dict[tuple[str, str], dict[str, float]]:
    """A reading that halves every length change, plus one unrelated 3% movement."""
    rows = {}
    for change in CHANGES:
        value = 1000.0 * change.length**-0.5
        if fooled and change.name == "nasal":
            value *= math.exp(0.03)
        rows[voice, change.name] = dict.fromkeys(READINGS, value)
    return rows


def test_slope_is_the_share_of_a_length_change_a_reading_shows() -> None:
    result = length_slope(_rows("v", fooled=False), "v", "dispersion")

    assert result["slope"] == pytest.approx(0.5)
    assert (result["right"], result["steps"]) == (4, 4)


def test_unrelated_movement_is_stated_as_the_length_change_it_imitates() -> None:
    summary = summarize(_rows("v", fooled=True), ["v"])["dispersion"]

    # 3% of movement at half response looks like a 6% shorter tract.
    assert summary["equivalents"]["nasal"]["median"] == pytest.approx(6.0)
    assert fooled_by(summary) == ["nasal"]
    assert not responds(summary)


def test_a_pitch_counts_only_where_enough_voices_show_a_number() -> None:
    rows = {}
    for voice in "abcd":
        for change in CHANGES:
            rows[voice, change.name] = dict.fromkeys(READINGS, 1000.0 / change.length)
    withheld = {("e", change.name): dict.fromkeys(READINGS) for change in CHANGES}

    kept = summarize(rows | withheld, list("abcde"))["scale"]["pitch"]["200 Hz"]
    fewer = {key: value for key, value in rows.items() if key[0] != "d"}
    fewer |= {("d", change.name): dict.fromkeys(READINGS) for change in CHANGES}
    dropped = summarize(fewer | withheld, list("abcde"))["scale"]["pitch"]["200 Hz"]

    assert (kept["good"], kept["voices"], kept["usable"]) == (4, 4, True)
    assert (dropped["good"], dropped["voices"], dropped["usable"]) == (3, 3, False)


def test_every_change_alters_one_thing() -> None:
    for change in CHANGES:
        altered = [
            change.length != 1.0,
            bool(change.part),
            bool(change.source),
            bool(change.after),
            bool(change.content),
            change.rate != 1.0,
        ]
        assert sum(altered) == (
            0 if change in (BASE, *(c for c in CHANGES if c.group == "pitch")) else 1
        )
    assert len(PARTS) == 6
