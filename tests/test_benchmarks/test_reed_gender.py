"""Hand-written metadata rows and generated signals for the research-local suite."""

from __future__ import annotations

import csv
import hashlib
import io
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from benchmarks import transfer
from benchmarks.validation import reed_gender as reed
from benchmarks.validation import reed_gender_report as report
from benchmarks.validation import reed_gender_signals as signals


def _inventory_row(
    name: str, file_id: int = 1, *, restricted: bool = False, content_type: str = "audio/wav"
) -> dict:
    return {
        "label": name,
        "restricted": restricted,
        "dataFile": {
            "id": file_id,
            "contentType": content_type,
            "filesize": 100,
            "checksum": {"type": "MD5", "value": "f" * 32},
        },
    }


def test_inventory_requires_explicit_public_status_and_expected_names() -> None:
    rows = [
        _inventory_row("C91_EGG.wav", 10),
        _inventory_row("C91_WOR.wav", 11, restricted=True),
        _inventory_row("C91_AFT.wav", 12, content_type="text/plain"),
        _inventory_row("C91_RAI.wav", 13),
        _inventory_row("../C92_WOR.wav", 14),
        _inventory_row("C92_PER.wav", 15),
        {"label": "C93_RAI.wav"},
    ]

    wavs = reed.public_wavs(rows)

    assert wavs == {
        "C91_EGG.wav": reed.SourceFile("C91_EGG.wav", 10, 100, "f" * 32),
        "C91_RAI.wav": reed.SourceFile("C91_RAI.wav", 13, 100, "f" * 32),
    }
    assert reed.inventory_digest(wavs) == reed.inventory_digest(reed.public_wavs(reversed(rows)))


def test_cohort_matches_tasks_and_uses_only_stated_gender(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reed, "COHORT_SIZE", 1)
    table = io.StringIO(
        "Participant,Gender Identity,Born,Sex Assigned at Birth\n"
        "C91,non-binary,1990,\n"
        "C92,woman,1940,\n"
        "C93,man,1990,\n"
        "C94,woman,1990,\n"
        "C95,,1990,AMAB\n"
    )
    rows = list(csv.DictReader(table))
    names = [f"C9{i}_{task}.wav" for i in (1, 2, 3, 5) for task in ("EGG", "WOR", "AFT", "RAI")]
    names += ["C94_WOR.wav", "C94_AFT.wav", "C94_RAI.wav", "C94_EGG_1.wav"]
    wavs = reed.public_wavs([_inventory_row(name, i) for i, name in enumerate(names, 1)])

    cohort = reed.select_cohort(rows, wavs)

    assert [(speaker.speaker_id, speaker.group) for speaker in cohort] == [
        ("C91", "non-binary"),
        ("C92", "woman"),
        ("C93", "man"),
    ]
    assert [file.name for file in cohort[0].speech] == ["C91_WOR.wav", "C91_AFT.wav", "C91_RAI.wav"]
    assert reed.select_cohort(list(reversed(rows)), wavs) == cohort
    del wavs["C91_EGG.wav"]
    with pytest.raises(ValueError, match="lacks the public task set"):
        reed.select_cohort(rows, wavs)


def test_wrong_inventory_pin_refuses_before_any_data_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        reed,
        "_fetch_json",
        lambda _url: {"data": {"versionNumber": 1, "versionMinorNumber": 1, "files": []}},
    )
    with pytest.raises(ValueError, match="inventory SHA-256 changed"):
        reed.load_cohort(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_oversize_download_leaves_no_cache_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = b"1234"
    monkeypatch.setattr(transfer.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(body))
    monkeypatch.setattr(transfer, "ARCHIVE_DOWNLOAD_ATTEMPTS", 1)
    source = reed.SourceFile("C91_EGG.wav", 10, 3, hashlib.md5(body).hexdigest())

    with pytest.raises(RuntimeError, match="exceeds the 3-byte download limit"):
        reed.download_wav(tmp_path, source)

    assert list(tmp_path.iterdir()) == []


def test_stereo_original_keeps_two_native_rate_channels(tmp_path: Path) -> None:
    path = tmp_path / "stereo.wav"
    samples = np.array([[1, -32768], [3, 32767], [5, -6]], dtype="<i2")
    with wave.open(str(path), "wb") as output:
        output.setparams((2, 2, 44100, 0, "NONE", "not compressed"))
        output.writeframes(samples.tobytes())

    channels, rate = signals.read_pcm16(path)

    assert rate == 44100
    assert channels.tolist() == [[1, 3, 5], [-32768, 32767, -6]]


def test_alignment_finds_mic_by_multiple_anchors_and_refuses_ambiguity() -> None:
    rng = np.random.default_rng(1372)
    task = rng.normal(size=(1000, 3))
    egg = rng.normal(size=(2600, 3))
    microphone = rng.normal(size=(2600, 3))
    microphone[300:1300] = 2 * task + 5

    alignment = signals.find_alignment((egg, microphone), task)

    assert alignment.microphone == 1
    assert alignment.offset_s == pytest.approx(6.0)
    assert alignment.correlation == pytest.approx(1.0)
    assert alignment.anchors == 6
    with pytest.raises(ValueError, match="Ambiguous microphone channel"):
        signals.find_alignment((microphone, microphone), task)


def test_matched_anchors_bound_the_scored_task_span() -> None:
    rng = np.random.default_rng(1372)
    rate = 16000
    hop = round(rate * signals.ALIGN_HOP_S)
    primary_frames = 2000
    time = np.arange(hop) / rate
    carriers = np.sin(2 * np.pi * np.array([700, 1100, 1600])[:, None] * time)
    primary = (rng.uniform(50, 2000, (primary_frames, 3)) @ carriers).astype(np.int16).ravel()
    capture_time = np.arange(3000 * hop) / rate
    microphone = np.zeros(capture_time.size, dtype=np.int16)
    egg = np.round(9000 * np.sin(2 * np.pi * 125 * capture_time)).astype(np.int16)
    displacement = 400 * hop
    for fraction in signals.ANCHOR_POSITIONS[:3]:
        start = round((primary_frames - signals.ANCHOR_FRAMES) * fraction) * hop
        stop = start + signals.ANCHOR_FRAMES * hop
        microphone[start + displacement : stop + displacement] = primary[start:stop]
    stereo = np.stack((microphone, egg))
    alignment = signals.find_alignment(
        (signals.speech_features(microphone, rate), signals.speech_features(egg, rate)),
        signals.speech_features(primary, rate),
    )
    egg_file = reed.SourceFile("C91_EGG.wav", 1, 0, "0" * 32)
    speaker = reed.Speaker("C91", "non-binary", egg_file, ())

    tracks = report._capture_tracks(stereo, rate, alignment.microphone)

    row = report._pitch_row(speaker, tracks, alignment, len(primary) / rate)

    # Anchors start 180, 450 and 720 task frames in, shifted 400 frames (8 s) on the
    # capture: windows 11.6-15.6, 17.0-21.0 and 22.4-26.4 s of a 40 s task.
    assert row.coverage["span"] == pytest.approx(14.8 / 40, abs=0.001)
    assert row.coverage["windows"] == pytest.approx(12.0 / 40, abs=0.001)


def _row(windows_s: tuple[tuple[float, float], ...], duration_s: float = 20.0) -> report.PitchRow:
    times = 0.005 + 0.01 * np.arange(2000)
    tracks = report.CaptureTracks(
        times, np.full(times.size, 100.0), np.full(times.size, 100.0), np.ones(times.size, bool)
    )
    alignment = signals.Alignment(0, 0.0, 1.0, 1.0, len(windows_s), 0.0, windows_s)
    speaker = reed.Speaker("C91", "non-binary", reed.SourceFile("C91_EGG.wav", 1, 0, "0" * 32), ())
    return report._pitch_row(speaker, tracks, alignment, duration_s)


def test_span_runs_from_first_to_last_window_and_windows_count_overlap_once() -> None:
    row = _row(((4.0, 8.0), (7.0, 11.0), (15.0, 19.0)))

    assert row.coverage == {"span": pytest.approx(0.75), "windows": pytest.approx(0.55)}
    assert len(row.reference) == 1500
    assert "| all | 1 | 1,500 | 0.00% | 1,500 | 0.00% | 0.00% | 100.00% |" in (
        report._pitch_tables([row], "span")
    )
    assert "| all | 2 | 1,100 | 0.00% | 1,100 | 0.00% | 0.00% | 100.00% |" in (
        report._pitch_tables([row], "windows")
    )


def test_span_scores_gaps_with_the_pitch_range_of_the_whole_capture() -> None:
    rate = 16000
    times = np.arange(30 * rate) / rate
    f0 = np.where((times >= 10) & (times < 14), 90.0, 250.0)
    phase = 2 * np.pi * np.cumsum(f0) / rate
    microphone = sum(np.sin(k * phase) / k for k in range(1, 11))
    stereo = np.round(np.stack((6000 * microphone, 9000 * np.sin(phase)))).astype(np.int16)
    alignment = signals.Alignment(0, 0.0, 1.0, 1.0, 2, 0.0, ((10.005, 14.005), (20.005, 24.005)))
    speaker = reed.Speaker("C91", "non-binary", reed.SourceFile("C91_EGG.wav", 1, 0, "0" * 32), ())

    row = report._pitch_row(speaker, report._capture_tracks(stereo, rate, 0), alignment, 30.0)

    frame_times = 10.01 + 0.01 * np.arange(len(row.reference))
    gap = (frame_times > 15) & (frame_times < 19)
    low = (frame_times > 10.5) & (frame_times < 13.5)
    assert len(row.reference) == 1400
    assert np.median(row.estimate[gap]) == pytest.approx(250, rel=0.05)
    # Over the whole capture the analyzer's adaptive floor is 0.75 * 250 Hz, so the
    # 90 Hz stretch is not tracked at 90 Hz; a 4 s slice of it alone would be.
    assert np.median(row.reference[low]) == pytest.approx(90, rel=0.05)
    assert not np.any(np.abs(row.estimate[low] / 90 - 1) <= 0.2)


def test_alignment_ranks_only_clusters_with_three_anchors(monkeypatch: pytest.MonkeyPatch) -> None:
    matches = [(0, 0.96), (1, 0.96), (70, 0.57), (71, 0.57), (72, 0.57)]
    monkeypatch.setattr(signals, "_anchor_matches", Mock(side_effect=[matches, []]))

    alignment = signals.find_alignment((np.zeros((200, 3)),) * 2, np.zeros((200, 3)))

    assert alignment.anchors == 3
    assert alignment.offset_s == pytest.approx(1.42)


def test_report_includes_unscored_speaker_and_task_reasons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = [reed.SourceFile(f"C91_{task}.wav", 1, 0, "0" * 32) for task in ("EGG", *reed.TASKS)]
    speaker = reed.Speaker("C91", "non-binary", sources[0], tuple(sources[1:]))
    monkeypatch.setattr(reed, "load_cohort", lambda _cache: [speaker])
    monkeypatch.setattr(reed, "download_wav", lambda cache, source: cache / source.name)
    monkeypatch.setattr(signals, "read_pcm16", lambda _path: (np.zeros((2, 100)), 16000))
    monkeypatch.setattr(signals, "speech_features", lambda *_: np.zeros((200, 3)))
    monkeypatch.setattr(
        signals, "find_alignment", Mock(side_effect=ValueError("No consistent alignment"))
    )
    sound = SimpleNamespace(values=np.zeros((1, 100)), sampling_frequency=16000)
    monkeypatch.setattr(report, "load_audio", lambda _path: sound)
    workspace = SimpleNamespace(sound=sound, voiced_info=None, formant_analysis=None)
    monkeypatch.setattr(report, "prepare_analysis_workspace", lambda *_, **__: workspace)
    monkeypatch.setattr(report, "extract_formants", lambda *_, **__: report.FormantResult())

    output = report.run(tmp_path)

    assert "Pitch scored on 0 of 2 tasks" in output
    assert (
        "| C91 | non-binary | Unscored (No consistent alignment) | "
        "Unscored (No consistent alignment) |"
    ) in output


def test_creak_intervals_require_irregular_periods_and_sustain() -> None:
    regular = np.arange(0.1, 0.3, 0.01)
    irregular = 0.50 + np.cumsum(np.tile([0.007, 0.018], 10))
    times = np.arange(0.01, 1.0, 0.01)

    labels = signals.creak_frames(np.r_[regular, irregular], times)

    assert not labels[times < 0.48].any()
    assert labels[(times > 0.55) & (times < 0.70)].all()
    assert not labels[times > 0.80].any()
    assert not signals.creak_frames(np.array([]), times).any()


def test_native_reference_masks_disagreement_and_clipping(monkeypatch: pytest.MonkeyPatch) -> None:
    rate = 44100
    samples = np.zeros(rate, dtype=np.int16)
    samples[rate // 2] = 32767

    def stub(
        _samples: np.ndarray, sample_rate: int, times: np.ndarray
    ) -> signals.egg_f0.EggReference:
        assert sample_rate == rate
        degg = np.full(times.size, 120.0)
        praat = np.where(times < 0.2, 240.0, degg)
        labels = signals.egg_f0.agreement_labels(degg, praat)
        return signals.egg_f0.EggReference(times, labels, degg, praat, np.array([]), 1)

    monkeypatch.setattr(signals.egg_f0, "egg_reference", stub)

    times, reference, creak = signals.instrumental_reference(samples, rate)

    assert np.isnan(reference[times < 0.2]).all()
    assert np.isnan(reference[(times > 0.45) & (times < 0.55)]).all()
    assert reference[times > 0.6].tolist() == [120.0] * int((times > 0.6).sum())
    assert not creak.any()


def test_clipping_cannot_leave_a_creak_interval_shorter_than_four_frames(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rate = 16000
    times = np.arange(0.01, 1.0, 0.01)
    closures = 0.40 + np.cumsum(np.tile([0.005, 0.011], 3))
    samples = np.zeros(rate, dtype=np.int16)
    samples[round(0.465 * rate)] = 32767
    f0 = np.full(times.size, 100.0)
    stub = signals.egg_f0.EggReference(times, f0, f0, f0, closures, 1)
    monkeypatch.setattr(signals.egg_f0, "egg_reference", lambda *_: stub)

    assert np.count_nonzero(signals.creak_frames(closures, times)) == 6
    _, _, creak = signals.instrumental_reference(samples, rate)
    assert not creak.any()


def _scored(
    speaker: str, reference: list[float], estimate: list[float], creak: bool = False
) -> report.PitchRow:
    return report.PitchRow(
        speaker,
        "non-binary",
        signals.Alignment(0, 0, 1, 1, 6, 0),
        {"span": 1.0, "windows": 0.5},
        np.array(reference, dtype=float),
        np.array(estimate, dtype=float),
        np.full(len(reference), creak),
        np.arange(len(reference)) < 2,
    )


def test_pitch_tables_exclude_masks_from_error_denominators() -> None:
    row = _scored("C91", [100, 100, 100, np.nan, 0.0], [0, 50, 105, 200, 0], creak=True)

    lines = report._pitch_tables([row], "span")

    assert (
        "| non-binary | 1 | 1 | 4 | 3 | 2 | 20.00% | 75.00% | 33.33% | 50.00% | 50.00% |" in lines
    )
    assert "| all | 1 | 5 | 20.00% | 3 | 33.33% | 33.33% | 33.33% |" in lines


def test_pitch_error_rates_are_unavailable_with_no_mutually_voiced_frames() -> None:
    row = _scored("C91", [100.0, 100.0], [0.0, 0.0])

    assert (
        "| non-binary | 1 | 1 | 2 | 2 | 0 | 0.00% | 0.00% | 100.00% | n/a | n/a |"
    ) in report._pitch_tables([row], "span")


def test_speaker_spread_shows_median_and_range_of_per_speaker_rates() -> None:
    rows = [
        _scored("C91", [100, 100, 100, 100], [0, 100, 100, 200]),
        _scored("C92", [100, 100], [100, 100]),
        _scored("C93", [100, 100], [0, 0]),
    ]

    span = report._speaker_spread_table(rows, "span")
    windows = report._speaker_spread_table(rows, "windows")

    # Missing 25%, 0% and 100%; octave error 1 of 3 and 0 of 2 mutually voiced frames.
    assert "| non-binary | 3 | 25.00% | 0.00% to 100.00% | 2 | 16.67% | 0.00% to 33.33% |" in span
    assert "| woman | 0 | n/a | n/a | 0 | n/a | n/a |" in span
    # The windows hold C91's first two frames only: missing 50%, no octave error.
    assert "| non-binary | 3 | 50.00% | 0.00% to 100.00% | 2 | 0.00% | 0.00% to 0.00% |" in windows


def test_reed_decoder_requires_all_frames_declared_in_header(tmp_path: Path) -> None:
    path = tmp_path / "truncated.wav"
    with wave.open(str(path), "wb") as output:
        output.setparams((2, 2, 44100, 0, "NONE", "not compressed"))
        output.writeframes(np.zeros((4, 2), dtype="<i2").tobytes())
    path.write_bytes(path.read_bytes()[:-4])

    with pytest.raises(ValueError, match="truncated PCM WAV"):
        signals.read_pcm16(path)
