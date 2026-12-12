"""Cached-corpus and packet timing behavior of the probabilistic pitch benchmark."""

from pathlib import Path

import parselmouth
import pytest

from benchmarks.validation import prob_pitch


def test_incomplete_ptdb_pairs_skip_the_corpus(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(prob_pitch, "CORPUS_DIR", tmp_path)
    root = tmp_path / "ptdb-egg-weight"
    root.mkdir()
    (root / "mic_F02_sa2.wav").touch()
    prob_pitch._report("PTDB-TUG", prob_pitch._ptdb({"F02": "sa2"}), 1)
    assert "skipped (0/1 complete inputs)" in capsys.readouterr().out


def test_stream_waits_for_lookahead_and_flushes_the_last_frames(
    short_sine: parselmouth.Sound,
) -> None:
    audio = short_sine.resample(16000).values[0]
    packets = list(prob_pitch._packets(audio, 16000))
    arrival, _, frames = next(packet for packet in packets if packet[2])
    assert arrival == pytest.approx(0.160)
    assert frames[0]["time_s"] == pytest.approx(0.025)
    assert frames[0]["f0_hz"] == pytest.approx(200, abs=0.1)
    assert packets[-1][2][-1]["time_s"] == pytest.approx(0.475)
    assert sum(len(batch) for _, _, batch in packets) == 46
