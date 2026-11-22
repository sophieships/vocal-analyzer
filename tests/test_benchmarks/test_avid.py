from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import numpy as np
import parselmouth
import pytest

from benchmarks.validation import avid, avid_report, avid_run
from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.pitch import extract_pitch_frame_track

HEADER = "Filename,Speaker_ID,Intensity_category_label,Gender,L_eqZF"


def test_parse_avid_labels_preserves_filename_and_effort() -> None:
    sentence, paragraph = avid.parse_labels(
        [
            HEADER,
            "sp3_s2_sen4_loud 2.wav,3,loud,Female,87.3",
            "sp3_s1_para1_veryloud.wav,3,veryloud,Female,93.1",
        ]
    )

    assert sentence == avid.Segment("sp3_s2_sen4_loud 2.wav", 3, "female", 2, "sen", 4, "loud")
    assert sentence.member == "AVID/Repository 2/SENT/sp3_s2_sen4_loud 2.wav"
    assert paragraph.member == "AVID/Repository 2/PARA/sp3_s1_para1_veryloud.wav"


@pytest.mark.parametrize(
    "row",
    [
        "sp3_s2_sen4_loud.wav,9,loud,Female,87.3",
        "sp3_s2_sen4_loud.wav,3,normal,Female,87.3",
        "../sp3_s2_sen4_loud.wav,3,loud,Female,87.3",
        "sp3_s2_sen26_loud.wav,3,loud,Female,87.3",
    ],
)
def test_parse_avid_rejects_invalid_identity(row: str) -> None:
    with pytest.raises(ValueError, match="AVID"):
        avid.parse_labels([HEADER, row])


def test_selection_pairs_same_text_at_all_efforts_in_each_session() -> None:
    labels = [HEADER]
    expected = {}
    for speaker, sex in [(1, "Female"), (2, "Male")]:
        tasks = [(session, f"sen{n}") for session in (1, 2) for n in range(1, 6)]
        expected[speaker] = {
            f"sp{speaker}_s{session}_{task}_{effort}.wav"
            for session, task in [*tasks, (1, "para1")]
            for effort in avid.INTENSITIES
        }
        for session, task in [*tasks, (1, "para1")]:
            for effort in avid.INTENSITIES:
                labels.append(
                    f"sp{speaker}_s{session}_{task}_{effort}.wav,{speaker},{effort},{sex},80"
                )
        for session, task in [(1, "sen6"), (2, "sen25"), (1, "para2"), (2, "para1")]:
            labels.append(f"sp{speaker}_s{session}_{task}_soft.wav,{speaker},soft,{sex},80")
    labels.extend(["sp4_s2_sen4_loud.wav,4,loud,Male,80", "sp4_s2_sen4_loud 2.wav,4,loud,Male,80"])
    segments = avid.parse_labels(labels)
    selected = avid.select_segments(reversed(segments), 1)
    assert list(selected) == [1, 2]
    for speaker, cuts in selected.items():
        assert len(cuts) == len(expected[speaker])
        assert {row.filename for row in cuts} == expected[speaker]
    with pytest.raises(ValueError, match="Duplicate"):
        avid.select_segments([*segments, segments[0]], 1)


@pytest.mark.parametrize("clip_rate", [16_000, 44_100])
def test_locate_preserves_released_cut_after_gain_and_polarity_change(clip_rate: int) -> None:
    rate = avid.ORIGINAL_RATE_HZ
    original = np.random.default_rng(1366).normal(0, 0.02, size=rate * 4).astype(np.float32)
    start = 75_069
    end = start + rate
    original[start:end] *= 2
    clip = -0.4 * avid.resample(original[start:end], rate, clip_rate)
    coarse = avid.resample(original, rate, avid.SEARCH_RATE_HZ)

    found_start, found_end, verified = avid.locate(original, coarse, clip, clip_rate)
    assert found_start == pytest.approx(start, abs=2)
    assert found_end == pytest.approx(end, abs=2)
    assert verified.mean() > 0.9


def test_locate_masks_the_unmatched_part_of_a_published_cut() -> None:
    rate = avid.ORIGINAL_RATE_HZ
    rng = np.random.default_rng(1366)
    original = rng.normal(0, 0.02, size=3 * rate).astype(np.float32)
    start = rate
    clip = original[start : start + rate].copy()
    clip[rate // 2 :] = rng.normal(0, 0.02, size=rate - rate // 2)
    coarse = avid.resample(original, rate, avid.SEARCH_RATE_HZ)

    found_start, end, verified = avid.locate(original, coarse, clip, rate)
    assert (found_start, end) == (start, start + rate)
    assert np.all(verified[: rate // 4])
    assert not np.any(verified[-(rate // 4) :])


def test_locate_recovers_verified_block_from_a_misleading_whole_cut_peak() -> None:
    rate = avid.ORIGINAL_RATE_HZ
    rng = np.random.default_rng(1366)
    clip = rng.normal(0, 0.02, rate).astype(np.float32)
    original = rng.normal(0, 0.02, 6 * rate).astype(np.float32)
    copied = 3 * rate // 5
    original[rate : rate + copied] = clip[:copied]
    original[4 * rate : 5 * rate] = 0.75 * clip + np.sqrt(1 - 0.75**2) * rng.normal(0, 0.02, rate)
    coarse = avid.resample(original, rate, avid.SEARCH_RATE_HZ)

    start, end, verified = avid.locate(original, coarse, clip, rate)

    assert (start, end) == (rate, 2 * rate)
    assert verified.sum() / rate > 0.55
    assert not verified[-rate // 4 :].any()


def test_sentence_reference_keeps_egg_context_at_both_cut_edges() -> None:
    rate = avid.ORIGINAL_RATE_HZ
    time_s = np.arange(2 * rate) / rate
    egg = np.exp(-4 * ((time_s * 200.0) % 1.0))
    start, end = rate // 4, rate + rate // 4
    speech = np.sin(2 * np.pi * 200.0 * time_s[start:end])
    sound = parselmouth.Sound(speech, sampling_frequency=rate)
    segment = avid.Segment("test.wav", 1, "female", 1, "sen", 1, "normal")
    found = avid_run.Located(segment, sound, start, end, np.ones(speech.size, dtype=bool))

    row = avid_run.sentence_result(found, egg, delay_s=0.001)

    np.testing.assert_allclose(row.reference[[0, -1]], 200.0, atol=2.0)


def sawtooth_egg(f0_hz: np.ndarray) -> np.ndarray:
    """EGG-like wave that jumps up once per cycle, at the start of each period."""
    phase = np.cumsum(f0_hz) / avid.ORIGINAL_RATE_HZ
    return np.exp(-4 * (phase % 1.0))


def frame_times(sound: parselmouth.Sound) -> np.ndarray:
    return extract_pitch_frame_track(preprocess_audio(sound), time_step=avid_run.F0_HOP_S).times_s


def step_egg_cut() -> tuple[avid_run.Located, np.ndarray]:
    """A 1 s cut at 0.5 s, EGG stepping from 150 to 250 Hz at 1.0 s, first 0.25 s unverified."""
    rate = avid.ORIGINAL_RATE_HZ
    time_s = np.arange(5 * rate // 2) / rate
    egg = sawtooth_egg(np.where(time_s < 1.0, 150.0, 250.0))
    start, end = rate // 2, 3 * rate // 2
    sound = parselmouth.Sound(np.sin(2 * np.pi * 200.0 * time_s[: end - start]), rate)
    verified = np.ones(end - start, dtype=bool)
    verified[: rate // 4] = False
    segment = avid.Segment("test.wav", 1, "female", 1, "sen", 1, "normal")
    return avid_run.Located(segment, sound, start, end, verified), egg


def test_sentence_reference_reads_the_egg_earlier_by_the_acoustic_delay() -> None:
    found, egg = step_egg_cut()
    times_s = frame_times(found.sound)

    row = avid_run.sentence_result(found, egg, delay_s=0.2)

    # Cut time t is original time 0.5 + t; the EGG 0.2 s earlier is at 0.3 + t, so the
    # 150 Hz to 250 Hz step at 1.0 s appears at cut time 0.7 s.
    np.testing.assert_allclose(row.reference[(times_s >= 0.4) & (times_s <= 0.6)], 150.0, atol=3.0)
    np.testing.assert_allclose(row.reference[(times_s >= 0.8) & (times_s <= 0.95)], 250.0, atol=3.0)


def test_sentence_reference_is_blank_where_the_cut_is_unverified() -> None:
    found, egg = step_egg_cut()
    times_s = frame_times(found.sound)

    row = avid_run.sentence_result(found, egg, delay_s=0.2)

    assert np.isnan(row.reference[times_s < 0.24]).all()
    assert np.isfinite(row.reference[(times_s > 0.26) & (times_s < 0.6)]).all()


def resonant_session(delay_samples: Callable[[np.ndarray], np.ndarray]) -> np.ndarray:
    """1.5 s of 200 Hz EGG (row 0) and microphone speech (row 1).

    Each EGG closure reaches the microphone ``delay_samples(closures)`` samples later as a
    damped 700 Hz resonance, so the two channels carry different waveforms.
    """
    from scipy.signal import lfilter

    rate = avid.ORIGINAL_RATE_HZ
    size = 3 * rate // 2
    egg = sawtooth_egg(np.full(size, 200.0))
    closures = np.flatnonzero(np.diff(egg) > 0.5) + 1
    arrivals = closures + delay_samples(closures)
    pulses = np.zeros(size)
    pulses[arrivals[arrivals < size]] = 1.0
    pole = 0.97 * np.exp(2j * np.pi * 700.0 / rate)
    speech = lfilter([1.0], [1.0, -2 * pole.real, abs(pole) ** 2], pulses)
    speech += np.random.default_rng(1366).normal(0, 1e-4, size)
    return np.stack([egg, speech]).astype(np.float32)


def session_cut(raw: np.ndarray, verified: np.ndarray) -> avid_run.Located:
    """The microphone cut from 0.25 s to 1.25 s of ``raw``."""
    rate = avid.ORIGINAL_RATE_HZ
    start, end = rate // 4, 5 * rate // 4
    sound = parselmouth.Sound(raw[1, start:end].astype(float), rate)
    segment = avid.Segment("test.wav", 1, "female", 1, "sen", 1, "normal")
    return avid_run.Located(segment, sound, start, end, verified)


def test_score_session_takes_egg_from_the_channel_opposite_the_microphone() -> None:
    raw = resonant_session(lambda closures: np.full(closures.size, 44))
    found = session_cut(raw, np.ones(avid.ORIGINAL_RATE_HZ, dtype=bool))

    rows, audit = avid_run.score_session([found], raw, mic=1)

    # 44 samples at 44.1 kHz is 0.998 ms. The band-pass and the resonance move the
    # detected peaks by up to 3 samples.
    assert audit["delay_ms"] == pytest.approx(0.998, abs=0.07)
    assert np.nanmedian(rows[0].reference) == pytest.approx(200.0, abs=2.0)


def test_score_session_estimates_the_delay_from_verified_closures_only() -> None:
    rate = avid.ORIGINAL_RATE_HZ
    # The cut starts at 0.25 s and its first 0.6 s is unverified. There the speech follows
    # each closure by 110 samples (2.494 ms); in the verified 0.4 s, by 44 (0.998 ms).
    boundary = rate // 4 + 3 * rate // 5
    raw = resonant_session(lambda closures: np.where(closures < boundary, 110, 44))
    verified = np.ones(rate, dtype=bool)
    verified[: 3 * rate // 5] = False

    _, audit = avid_run.score_session([session_cut(raw, verified)], raw, mic=1)

    assert audit["delay_ms"] == pytest.approx(0.998, abs=0.07)


def two_session_clips(rate: int, raw: np.ndarray) -> dict[avid.Segment, np.ndarray]:
    """Three anchors per session in channel 0 of ``raw``, at 1/3/5 s and 10/12/14 s."""
    clips = {}
    for session, starts in [(1, (1, 3, 5)), (2, (10, 12, 14))]:
        for number, start in enumerate(starts, 1):
            cut = avid.Segment("anchor.wav", 1, "female", session, "sen", number, "normal")
            clips[cut] = raw[0, start * rate : (start + 1) * rate]
    return clips


def test_speaker_pitch_rejects_two_originals_that_match_equally_well(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rate = avid.ORIGINAL_RATE_HZ
    raw = np.random.default_rng(1366).normal(0, 0.02, (2, 16 * rate)).astype(np.float32)
    clips = two_session_clips(rate, raw)
    monkeypatch.setattr(avid, "read_wav", lambda *_: (rate, raw))
    monkeypatch.setattr(
        avid_run,
        "read_speech",
        lambda _, cut: parselmouth.Sound(clips[cut], sampling_frequency=rate),
    )
    monkeypatch.setattr(avid_run, "score_session", lambda matches, *_: (matches, {}))

    with pytest.raises(ValueError, match="Ambiguous AVID original"):
        avid_run.speaker_pitch(None, ["first.wav", "copy.wav"], list(clips))


def test_speaker_pitch_rejects_cuts_that_overlap_in_the_original(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rate = avid.ORIGINAL_RATE_HZ
    raw = np.random.default_rng(1366).normal(0, 0.02, (2, 18 * rate)).astype(np.float32)
    clips = two_session_clips(rate, raw)
    first = avid.Segment("sp1_s2_sen4_normal.wav", 1, "female", 2, "sen", 4, "normal")
    second = avid.Segment("sp1_s2_sen5_normal.wav", 1, "female", 2, "sen", 5, "normal")
    clips[first] = raw[0, 16 * rate : 17 * rate]
    clips[second] = raw[0, 33 * rate // 2 : 35 * rate // 2]
    monkeypatch.setattr(avid, "read_wav", lambda *_: (rate, raw))
    monkeypatch.setattr(
        avid_run,
        "read_speech",
        lambda _, cut: parselmouth.Sound(clips[cut], sampling_frequency=rate),
    )
    monkeypatch.setattr(avid_run, "score_session", lambda matches, *_: (matches, {}))

    with pytest.raises(ValueError, match=r"sp1_s2_sen4_normal\.wav.*sp1_s2_sen5_normal\.wav"):
        avid_run.speaker_pitch(None, ["original.wav"], list(clips))


def span(filename: str, start: int, end: int) -> avid_run.Located:
    segment = avid.Segment(filename, 1, "female", 2, "sen", 4, "normal")
    sound = parselmouth.Sound(np.zeros(end - start), sampling_frequency=avid.ORIGINAL_RATE_HZ)
    return avid_run.Located(segment, sound, start, end, np.ones(end - start, dtype=bool))


def test_cuts_may_touch_but_not_share_a_sample_of_the_original() -> None:
    selected = [span("a.wav", 0, 100)]

    avid_run.reject_overlaps("original.wav", selected, [span("b.wav", 100, 200)])

    assert [row.segment.filename for row in selected] == ["a.wav", "b.wav"]
    with pytest.raises(ValueError, match=r"b\.wav \[100, 200\) and c\.wav \[199, 300\)"):
        avid_run.reject_overlaps("original.wav", selected, [span("c.wav", 199, 300)])


def fake_archive(
    monkeypatch: pytest.MonkeyPatch,
    raws: dict[str, np.ndarray],
    clips: dict[avid.Segment, np.ndarray],
) -> None:
    rate = avid.ORIGINAL_RATE_HZ
    monkeypatch.setattr(avid, "read_wav", lambda _, name, __: (rate, raws[name]))
    monkeypatch.setattr(
        avid_run,
        "read_speech",
        lambda _, cut: parselmouth.Sound(clips[cut], sampling_frequency=rate),
    )
    monkeypatch.setattr(avid_run, "score_session", lambda matches, *_: (matches, {}))


def test_speaker_pitch_needs_two_verified_anchors_in_each_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rate = avid.ORIGINAL_RATE_HZ
    rng = np.random.default_rng(1366)
    raw = rng.normal(0, 0.02, (2, 16 * rate)).astype(np.float32)
    clips = two_session_clips(rate, raw)
    # Session-2 anchors 2 and 3 become noise that occurs nowhere in the original.
    for cut in clips:
        if cut.session == 2 and cut.number > 1:
            clips[cut] = rng.normal(0, 0.02, rate).astype(np.float32)
    fake_archive(monkeypatch, {"original.wav": raw}, clips)

    with pytest.raises(ValueError, match="No ordered AVID session anchors"):
        avid_run.speaker_pitch(None, ["original.wav"], list(clips))


def test_speaker_pitch_scores_anchors_only_inside_their_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rate = avid.ORIGINAL_RATE_HZ
    rng = np.random.default_rng(1366)
    cuts = [
        avid.Segment("anchor.wav", 1, "female", session, "sen", number, "normal")
        for session in (1, 2)
        for number in (1, 2, 3)
    ]
    clips = {cut: rng.normal(0, 0.02, rate).astype(np.float32) for cut in cuts}
    # Anchor start seconds in the order of ``cuts``. In shifted.wav the third session-1
    # anchor sits among the session-2 anchors, after the 7 s split between the medians
    # (3 s and 11.5 s), and the third session-2 anchor is missing. In session 1,
    # complete.wav verifies three anchors inside the session and shifted.wav two.
    layouts = {"shifted.wav": [1, 3, 11, 10, 13, None], "complete.wav": [1, 3, 5, 10, 12, 14]}
    raws = {}
    for name, starts in layouts.items():
        raws[name] = rng.normal(0, 0.02, (2, 16 * rate)).astype(np.float32)
        for cut, start in zip(cuts, starts, strict=True):
            if start is not None:
                raws[name][0, start * rate : (start + 1) * rate] = clips[cut]
    fake_archive(monkeypatch, raws, clips)

    _, audits = avid_run.speaker_pitch(None, list(layouts), cuts)

    assert [audit["original_member"] for audit in audits] == ["complete.wav", "complete.wav"]


def test_speaker_pitch_rejects_a_cut_that_matches_only_the_other_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rate = avid.ORIGINAL_RATE_HZ
    rng = np.random.default_rng(1366)
    raw = rng.normal(0, 0.02, (2, 18 * rate)).astype(np.float32)
    clips = {}
    for session, starts in [(1, (1, 3, 5)), (2, (10, 12, 14))]:
        for number, start in enumerate(starts, 1):
            cut = avid.Segment("anchor.wav", 1, "female", session, "sen", number, "normal")
            clips[cut] = raw[0, start * rate : (start + 1) * rate]
        repeated = avid.Segment("repeated.wav", 1, "female", session, "sen", 1, "soft")
        clips[repeated] = raw[0, 16 * rate : 17 * rate]

    monkeypatch.setattr(avid, "read_wav", lambda *_: (rate, raw))
    monkeypatch.setattr(
        avid_run,
        "read_speech",
        lambda _, cut: parselmouth.Sound(clips[cut], sampling_frequency=rate),
    )
    monkeypatch.setattr(avid_run, "score_session", lambda matches, *_: (matches, {}))

    rows, audits = avid_run.speaker_pitch(None, ["original.wav"], list(clips))

    assert audits[0]["rejected_matches"]["repeated.wav"] < avid.MIN_MATCH_SECONDS
    repeated_matches = [row for row in rows if row.segment.filename == "repeated.wav"]
    assert [(row.segment.session, row.start) for row in repeated_matches] == [(2, 16 * rate)]


def test_metric_deltas_drop_only_missing_metric_pairs() -> None:
    segment = avid.Segment("test.wav", 1, "female", 1, "para", 1, "normal")
    rows = [
        avid_report.ParagraphRow(segment, 1200.0, 5.0, None),
        avid_report.ParagraphRow(replace(segment, intensity="loud"), 1250.0, 7.0, 3.0),
        avid_report.ParagraphRow(replace(segment, speaker=2), 1300.0, 9.0, 2.0),
        avid_report.ParagraphRow(replace(segment, speaker=2, intensity="loud"), 1250.0, 13.0, 3.0),
    ]
    assert avid_report.paired_deltas(rows, "loud", 0) == [50.0, -50.0]
    assert avid_report.paired_deltas(rows, "loud", 1) == [2.0, 4.0]
    assert avid_report.paired_deltas(rows, "loud", 2) == [1.0]
    assert avid_report.bootstrap([2.0, 4.0]) == (2.0, 4.0)


def test_pitch_pool_uses_reference_masks_and_shared_metrics() -> None:
    segment = avid.Segment("test.wav", 1, "female", 1, "sen", 1, "loud")
    row = avid_report.PitchRow(
        segment,
        np.array([260.0, 260.0, 0.0, np.nan]),
        np.array([130.0, 263.0, 0.0, 150.0]),
        0,
        100,
        1,
    )
    assert avid_report.pitch_line("female loud", [row]) == (
        "| female loud | 1 | 1 | 4 | 3 | 2 | 50.00 | 3.00 | 100.00 |"
    )


def test_pitch_cells_follow_the_same_high_f0_women_at_all_efforts() -> None:
    rows = []
    for speaker, pitches in [(1, [220, 230, 260, 240]), (2, [170, 200, 240, 280])]:
        for effort, f0 in zip(avid.INTENSITIES, pitches, strict=True):
            segment = avid.Segment("test.wav", speaker, "female", 1, "sen", 1, effort)
            track = np.array([float(f0)])
            rows.append(avid_report.PitchRow(segment, track, track, 0, 1, 0))

    high = [cell for label, cell in avid_report.pitch_cells(rows) if "250 Hz" in label]

    assert [[(row.segment.speaker, row.segment.intensity) for row in cell] for cell in high] == [
        [(1, effort)] for effort in avid.INTENSITIES
    ]
