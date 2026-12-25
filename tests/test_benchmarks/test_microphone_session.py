"""The microphone session's cards, stored events and frozen decision rules."""

from collections import Counter
from dataclasses import replace

import numpy as np
import pytest
import vocal_analyzer_core as core

from benchmarks.experiments.microphone_session.cards import PASSAGES, plan
from benchmarks.experiments.microphone_session.replay import (
    measure,
    measure_session,
    pairs_of,
    replay,
)
from benchmarks.experiments.microphone_session.rules import FAKES, READINGS, Pair, judge
from benchmarks.experiments.microphone_session.store import Reading, Session
from benchmarks.experiments.microphone_session.voices import RATE, Delivery, Speaker, record, speak

CONTRAST = [("brightness", 0.10)] * 8
CONTROLS = [(kind, 0.01) for kind in ("unchanged", "pitch", "weight", "breathiness")] * 3


def _pairs(gauge, fake=0.0, contrast_pitch_st=0.5, heard=None):
    """Twenty pairs whose gauge shifts are ``gauge`` and whose fakes all read ``fake``."""
    kinds = [kind for kind, _ in CONTRAST + CONTROLS]
    steps = {"brightness": contrast_pitch_st, "pitch": 4.0}
    return [
        Pair(
            f"p{index:02d}",
            kind,
            {**dict.fromkeys((*READINGS, *FAKES), fake), "gauge": shift},
            steps.get(kind, 0.1),
            heard,
        )
        for index, (kind, shift) in enumerate(zip(kinds, gauge, strict=True))
    ]


GOOD = [shift for _, shift in CONTRAST + CONTROLS]


def test_every_plan_is_balanced_and_keeps_pairs_together():
    for seed in range(200):
        cards = plan(seed)
        assert Counter(card.kind for card in cards) == {
            "brightness": 16,
            "unchanged": 6,
            "pitch": 6,
            "weight": 6,
            "breathiness": 6,
        }
        assert Counter(card.block for card in cards) == {1: 10, 2: 10, 3: 10, 4: 10}
        firsts, seconds = cards[::2], cards[1::2]
        assert [card.pair for card in firsts] == [card.pair for card in seconds]
        assert all(
            a.passage == b.passage and a.block == b.block and a.changed != b.changed
            for a, b in zip(firsts, seconds, strict=True)
        )
        assert sum(card.changed for card in firsts if card.kind == "brightness") == 4
        assert {sum(c.changed for c in firsts if c.kind == k) for k in ("pitch", "weight")} <= {
            1,
            2,
        }


@pytest.mark.parametrize(
    ("wrong", "verdict"), [(0, "PASS"), (1, "PASS"), (2, "CANNOT TELL"), (3, "FAIL"), (8, "FAIL")]
)
def test_direction_count_decides_between_the_three_verdicts(wrong, verdict):
    gauge = [-0.02 if index < wrong else shift for index, shift in enumerate(GOOD)]
    assert judge(_pairs(gauge))[0]["gauge"].verdict == verdict


@pytest.mark.parametrize("kind", ["unchanged", "pitch", "weight", "breathiness"])
@pytest.mark.parametrize(
    ("size", "verdict"), [(0.04, "PASS"), (0.07, "CANNOT TELL"), (0.1, "FAIL")]
)
def test_a_control_that_moves_the_reading_blocks_a_pass(kind, size, verdict):
    pairs = [
        replace(pair, shifts={**pair.shifts, "gauge": -size}) if pair.kind == kind else pair
        for pair in _pairs(GOOD)
    ]
    assert judge(pairs)[0]["gauge"].verdict == verdict


def test_missing_numbers_never_pass_or_fail_a_reading():
    verdict = judge(_pairs([None] * 3 + GOOD[3:]))[0]["gauge"]
    assert (verdict.verdict, verdict.correct, verdict.pairs) == ("CANNOT TELL", 5, 5)
    no_weight = [pair for pair in _pairs(GOOD) if pair.kind != "weight"]
    assert judge(no_weight)[0]["gauge"].verdict == "CANNOT TELL"


def test_a_session_that_a_fake_passes_approves_nothing():
    pairs = _pairs(GOOD)
    fooled = [
        replace(pair, shifts={**pair.shifts, "treble": pair.shifts["gauge"]}) for pair in pairs
    ]
    verdicts, problem = judge(fooled)
    assert verdicts["treble"].verdict == "PASS"
    assert verdicts["gauge"].verdict == "CANNOT TELL"
    assert problem == "a fake meter passed too: treble"


def test_pitch_that_moves_with_brightness_or_an_unheard_control_blocks_a_pass():
    assert judge(_pairs(GOOD, contrast_pitch_st=5.0))[0]["gauge"].verdict == "CANNOT TELL"
    heard = [replace(pair, heard=pair.kind != "breathiness") for pair in _pairs(GOOD)]
    verdicts, problem = judge(heard)
    assert verdicts["gauge"].verdict == "CANNOT TELL"
    assert problem == "the listener did not hear the breathiness change"


def test_an_unheard_brightness_pair_leaves_for_every_meter():
    pairs = [replace(pair, heard=index not in {0, 1}) for index, pair in enumerate(_pairs(GOOD))]
    assert judge(pairs)[0]["gauge"].pairs == 6
    pairs[2] = replace(pairs[2], heard=False)
    assert judge(pairs)[0]["gauge"].verdict == "CANNOT TELL"


def test_only_the_last_finished_attempt_of_a_card_counts(tmp_path):
    session = Session.create(tmp_path, seed=3)
    place = {"card": "r01", "stream": "block-1-1"}
    session.append({"type": "stream_start", "stream": "block-1-1", "sample_rate_hz": 16_000})
    for start in (0, 1_000, 2_000):
        session.append({"type": "reading_start", "sample": start, **place})
        session.append({"type": "reading_end", "sample": start + 500, **place})
    reading = session.readings()["r01"]
    assert (reading.start, reading.end, reading.attempts) == (2_000, 2_500, 3)
    session.append({"type": "reading_start", "sample": 3_000, **place})
    session.append({"type": "stream_start", "stream": "block-1-2", "sample_rate_hz": 16_000})
    with (tmp_path / "events.jsonl").open("a") as log:
        log.write('{"type": "reading_e')
    assert session.readings() == {}


def test_measured_pitch_and_cut_readings_on_a_known_voice(tmp_path):
    session = Session.create(tmp_path, seed=5)
    record(session, Speaker(seed=5, wobble=0.0))
    lines = (tmp_path / "events.jsonl").read_text().splitlines(keepends=True)
    kept = [line for line in lines if "block-1-1" in line]
    (tmp_path / "events.jsonl").write_text("".join(kept))
    measured = measure_session(session)
    assert len(measured) == 10
    pairs, dropped = pairs_of(session, measured)
    assert len(pairs) == 5
    assert set(dropped.values()) == {"a reading is missing"}
    # The renderer fixes these: four semitones for a pitch pair, half of one for brightness.
    expected = {"pitch": 4.0, "brightness": 0.5}
    for pair in pairs:
        assert pair.pitch_st == pytest.approx(expected.get(pair.kind, 0.0), abs=1.2)
    session.append({"type": "reading_start", "card": "r01", "stream": "block-1-1", "sample": 0})
    session.append({"type": "reading_end", "card": "r01", "stream": "block-1-1", "sample": 16_000})
    assert measure_session(session)["r01"].problem == "less than four seconds of voice"
    assert np.isfinite(measured["r02"].snr_db)


@pytest.mark.parametrize("noise", [1e-3, 1e-2])
def test_the_narrow_side_path_gets_the_input_the_gauge_gets(noise):
    """With the shipped filter in its place, the side path must repeat the gauge."""
    rng = np.random.default_rng(4)
    speech = speak(PASSAGES[3], Delivery(gain=0.4), rng, 2.6)[: 6 * RATE]
    sound = np.concatenate([np.zeros(RATE), speech]) + rng.normal(0, noise, RATE + len(speech))
    track = replay(sound.astype("<f4"), RATE, core.SHIPPED_PEAK_FILTER)
    assert np.count_nonzero(np.isfinite(track.shown["gauge"])) > 100
    np.testing.assert_allclose(track.shown["narrow"], track.shown["gauge"], rtol=2e-3)


def test_treble_and_level_come_from_the_voice_and_not_the_gaps(tmp_path):
    """Loud hiss between syllables must not reach the treble fake."""
    rng = np.random.default_rng(6)
    voice = speak(PASSAGES[5], Delivery(), rng, 2.6)
    level = np.sqrt(np.convolve(voice**2, np.ones(320) / 320, "same"))
    hiss = rng.normal(0, 0.05, len(voice)) * (level < 1e-3)
    reading = Reading(plan(1)[0], "block-1-1", 0, len(voice), 1)
    values = []
    for sound in (voice, voice + hiss):
        samples = (sound + rng.normal(0, 1e-4, len(sound))).astype("<f4")
        values.append(measure(reading, replay(samples, RATE), samples, RATE, 1).values["treble"])
    assert values[1] == pytest.approx(values[0], abs=3.0)


def test_lost_sound_and_flattened_peaks_leave_the_session():
    rng = np.random.default_rng(7)
    voice = speak(PASSAGES[5], Delivery(), rng, 2.6) + 0.01
    voice = (voice + rng.normal(0, 1e-4, len(voice))).astype("<f4")
    reading = Reading(plan(1)[0], "block-1-1", 0, len(voice), 1)

    def problem(samples):
        return measure(reading, replay(samples, RATE), samples, RATE, 1).problem

    assert problem(voice) is None
    assert problem(voice[: 7 * RATE]) == "some sound is missing"
    limit = 0.3 * np.abs(voice).max()
    assert problem(np.clip(voice, -limit, limit)) == "the microphone clipped"


def test_one_wild_control_or_a_louder_bright_voice_blocks_a_pass():
    pairs = _pairs(GOOD)
    wild = [replace(p, shifts={**p.shifts, "gauge": 0.5}) if p.pair == "p11" else p for p in pairs]
    assert judge(wild)[0]["gauge"].verdict == "CANNOT TELL"
    louder = [
        replace(p, shifts={**p.shifts, "loudness": 3.0}) if p.kind == "brightness" else p
        for p in pairs
    ]
    assert judge(louder)[0]["gauge"].verdict == "CANNOT TELL"
    lower = [replace(p, pitch_st=-4.0) if p.kind == "pitch" else p for p in pairs]
    assert judge(lower)[0]["gauge"].verdict == "CANNOT TELL"


def test_a_packet_the_core_refuses_costs_one_packet(monkeypatch):
    sound = speak(PASSAGES[3], Delivery(), np.random.default_rng(4), 2.6)[: 5 * RATE]
    whole = replay(sound.astype("<f4"), RATE)

    class Refusing:
        def __init__(self, *args, **options):
            self.core, self.calls = analyzer(*args, **options), 0

        def accept_pcm_json(self, pcm, meta):
            self.calls += 1
            packet = self.core.accept_pcm_json(pcm, meta)
            if self.calls == 100:
                raise ValueError("Eigenvalues did not converge")
            return packet

    analyzer = core.StreamingAnalyzer
    monkeypatch.setattr(core, "StreamingAnalyzer", Refusing)
    track = replay(sound.astype("<f4"), RATE)
    assert len(track.voiced) == len(whole.voiced) == len(track.shown["gauge"])
    np.testing.assert_array_equal(track.f0_hz[100:], whole.f0_hz[100:])
