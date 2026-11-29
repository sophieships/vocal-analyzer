"""Fixture-only checks for KEELE/FDA parsing and research-local scoring."""

from __future__ import annotations

import hashlib
import re
import wave
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from benchmarks import keele_fda as keele_fda_benchmark
from benchmarks import transfer
from benchmarks.keele_fda import AlignedRecording, align_fda, audit_high_passage, compare, score
from benchmarks.models import ArchiveSpec
from benchmarks.validation import arctic_egg_derive, egg_f0, keele_fda
from benchmarks.validation.reference_tracks import Track
from vocal_analyzer.benchmark_reader.paths import BENCHMARKS_DIR


def _npy(rows: list[tuple[float, float]]) -> bytes:
    buffer = BytesIO()
    np.save(buffer, np.array(rows, dtype=[("time", "<f8"), ("pitch", "<f8")]))
    return buffer.getvalue()


def test_report_records_aggregate_results_and_measurement_provenance() -> None:
    report = (BENCHMARKS_DIR / "validation/KEELE_FDA.md").read_text()

    assert "make bench-keele-fda" in report
    assert "SHA-256" in report
    assert all(
        re.search(rf"^\| {label} \| [^|]*\d", report, re.MULTILINE)
        for label in ("f2nw0000", "f4nw0000", "f5nw0000", "KEELE all", "FDA all")
    )


def test_archive_requires_the_pinned_content_even_at_the_expected_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    verify = Mock(wraps=transfer.verify_digest)
    monkeypatch.setattr(transfer, "verify_digest", verify)
    payload = b"fixture"
    path = tmp_path / "sample.zip"
    spec = ArchiveSpec(path.name, path.as_uri(), "zip", hashlib.sha256(payload).hexdigest())
    archive = keele_fda.CorpusArchive(spec, len(payload))
    path.write_bytes(payload)
    assert archive.checked_path(tmp_path) == path
    verify.assert_called_once_with(spec, path)
    path.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="Digest mismatch"):
        archive.checked_path(tmp_path)

    verify.reset_mock()
    path.write_bytes(b"short")
    with pytest.raises(ValueError, match="Size mismatch"):
        archive.checked_path(tmp_path)
    verify.assert_not_called()


def test_keele_reads_timestamps_and_preserves_both_uncertainty_codes() -> None:
    track = keele_fda.parse_keele_pitch(
        _npy([(0, 210), (0.01, 0), (0.02, -170), (0.03, -1), (0.04, -20_000)])
    )
    assert track.times_s.tolist() == [0, 0.01, 0.02, 0.03, 0.04]
    assert track.hz.tolist() == [210, 0, -170, -1, -1]


def test_keele_rejects_non_10ms_grid() -> None:
    with pytest.raises(ValueError, match="10 ms"):
        keele_fda.parse_keele_pitch(_npy([(0, 210), (0.015, 0)]))


def test_keele_rejects_pickled_arrays() -> None:
    buffer = BytesIO()
    np.save(buffer, np.asarray([None], dtype=object))
    with pytest.raises(ValueError, match="allow_pickle=False"):
        keele_fda.parse_keele_pitch(buffer.getvalue())


def test_keele_delegates_wav_decoding_and_rejects_truncated_pcm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buffer = BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(20_000)
        handle.writeframes(np.array([-32768, -8192, 0, 8192, 32767], dtype="<i2").tobytes())
    payload = buffer.getvalue()
    read = Mock(wraps=arctic_egg_derive.read_wav)
    monkeypatch.setattr(arctic_egg_derive, "read_wav", read)

    assert keele_fda._read_keele_wav(payload).tolist() == [-1, -0.25, 0, 0.25, 32767 / 32768]
    read.assert_called_once_with(payload)
    with pytest.raises(ValueError, match="truncated PCM WAV"):
        keele_fda._read_keele_wav(payload[:-2])


def test_fda_interpolates_only_between_events_in_each_segment() -> None:
    segments = keele_fda.parse_fda_fx(
        "XAO1\r\nYMin 120\f\r\n10 200\r\n30 240\r\n=\r\n70 300\r\n85 330"
    )
    grid = np.arange(10) * 0.01
    assert len(segments) == 2
    np.testing.assert_allclose(
        keele_fda.fda_on_grid(segments, grid), [0, 200, 220, 240, 0, 0, 0, 300, 320, 0]
    )


def test_fda_does_not_extend_single_event_to_neighboring_frames() -> None:
    segments = keele_fda.parse_fda_fx("XAO1\f\n20 220\n=\n")
    assert keele_fda.fda_on_grid(segments, np.array([0.01, 0.02, 0.03])).tolist() == [0, 220, 0]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("XAO1\n10 200", "form-feed"),
        ("XAO1\f\n10 0", "positive F0"),
        ("XAO1\f\n20 220\n=\n10 210", "must increase"),
    ],
)
def test_fda_rejects_invalid_events(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        keele_fda.parse_fda_fx(text)


def test_fda_decodes_signed_big_endian_shorts() -> None:
    samples = keele_fda.decode_pcm16(b"\x80\x00\x00\x00\x40\x00\xc0\x00", byte_order=">")
    assert samples.tolist() == [-1, 0, 0.5, -0.5]
    with pytest.raises(ValueError, match="complete samples"):
        keele_fda.decode_pcm16(b"\x80", byte_order=">")


def test_fda_recordings_label_speaker_sex_and_refuse_references_past_the_speech(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    speech = np.zeros(400, dtype=">i2").tobytes()  # 20 ms at 20 kHz
    payloads = {
        "rl/rl001.sig": speech,
        "rl/rl001.fx": b"XAO1\f\n5 100\n15 110\n",
        "sb/sb001.sig": speech,
        "sb/sb001.fx": b"XAO1\f\n5 200\n15 210\n",
    }
    monkeypatch.setattr(keele_fda, "FDA_UTTERANCES", (("rl", "rl001"), ("sb", "sb001")))
    monkeypatch.setattr(keele_fda, "FDA", SimpleNamespace(checked_path=lambda directory: directory))
    monkeypatch.setattr(keele_fda, "_fda_members", lambda path: payloads)

    recordings = list(keele_fda.fda_recordings(tmp_path))

    assert [(row.id, row.speaker, row.sex) for row in recordings] == [
        ("rl001", "rl", "m"),
        ("sb001", "sb", "f"),
    ]
    assert len(recordings[1].speech) == 400
    payloads["sb/sb001.fx"] = b"XAO1\f\n5 200\n20 210\n"
    with pytest.raises(ValueError, match="extends past the speech for sb001"):
        list(keele_fda.fda_recordings(tmp_path))


def test_fda_reference_is_read_at_the_analyzer_frame_times(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    track = SimpleNamespace(
        times_s=np.array([0.005, 0.015, 0.025, 0.035]),
        frequencies_hz=np.array([np.nan, 204.0, 216.0, np.nan]),
    )
    monkeypatch.setattr(keele_fda_benchmark, "_pitch_track", lambda _: track)
    segments = keele_fda.parse_fda_fx("XAO1\f\n10 200\n30 220\n")
    recording = keele_fda.FdaRecording("sb001", "sb", "f", np.zeros(800), segments)

    row = align_fda(recording)

    assert row.times_s.tolist() == [0.005, 0.015, 0.025, 0.035]
    np.testing.assert_allclose(row.reference_hz, [0, 205, 215, 0])
    assert row.estimated_hz.tolist() == [0.0, 204.0, 216.0, 0.0]


def test_keele_masked_scoring_has_a_separate_line_for_each_uncertain_state() -> None:
    row = AlignedRecording(
        "passage",
        "speaker",
        "f",
        np.arange(6) * 0.01,
        np.array([200, 200, 0, 0, -200, -1]),
        np.array([100, 0, 210, 0, 200, 0]),
    )
    result = compare([row], keele=True)
    masked = result["metrics"]
    assert masked["frame_count"] == 4
    assert masked["voiced_precision"] == masked["voiced_recall"] == 0.5
    assert masked["vuv_agreement"] == 0.5
    assert masked["octave_error_rate"] == 1.0
    unmasked = result["uncertain_as_unvoiced"]
    assert unmasked["frame_count"] == 6
    assert unmasked["voiced_precision"] == pytest.approx(1 / 3, abs=1e-6)
    assert unmasked["voiced_recall"] == 0.5
    assert result["uncertainty"] == {
        "periodic_egg_only": {"frames": 1, "estimated_voiced_frames": 1},
        "periodic_speech_only": {"frames": 1, "estimated_voiced_frames": 0},
    }


def test_score_refuses_mismatched_frames() -> None:
    with pytest.raises(ValueError, match="aligned"):
        score(np.zeros(3), np.zeros(4))


def test_high_band_audit_covers_both_supplied_and_egg_band(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    times = np.arange(6) * 0.01
    reference = np.array([270, 270, 135, 135, 200, 270])
    estimate = np.array([270, 135, 270, 270, 200, 270])
    egg = np.array([270, 135, 270, 270, 200, np.nan])
    monkeypatch.setattr(egg_f0, "egg_reference", lambda *_: SimpleNamespace(f0_hz=egg))
    recording = keele_fda.Recording(
        "p", "s", "f", np.zeros(1), np.zeros(1), Track(times, reference)
    )
    result = audit_high_passage(
        recording, AlignedRecording("p", "s", "f", times, reference, estimate)
    )

    assert result["supplied_high"]["octave_error_rate"] == pytest.approx(1 / 3, abs=1e-6)
    assert result["egg_supported_supplied_high"]["frame_count"] == 1
    assert result["egg_high"]["octave_error_rate"] == 0.0
    assert result["audit"]["reference_doubling_candidate"] == {
        "frames": 1,
        "intervals_s": [(0.01, 0.01)],
    }
    assert result["audit"]["reference_halving_candidate"] == {
        "frames": 2,
        "intervals_s": [(0.02, 0.03)],
    }
    assert result["audit"]["supplied_high_egg_ambiguous"]["frames"] == 1
