"""Tests for benchmarks.perf.setup fixture installation behavior."""

from __future__ import annotations

import pytest

import benchmarks.perf.setup as perf_setup


class TestSetupFixture:
    def test_copies_wav_to_default_fixture(self, tmp_path, monkeypatch):
        source = tmp_path / "input.wav"
        source.write_bytes(b"wav-bytes")
        destination = tmp_path / "fixtures" / "sample-recording.wav"

        monkeypatch.setattr(perf_setup, "DEFAULT_FIXTURE", destination)
        monkeypatch.setattr(
            perf_setup,
            "ensure_perf_layout",
            lambda: destination.parent.mkdir(parents=True, exist_ok=True),
        )

        copied = perf_setup.setup_fixture(source)

        assert copied == destination
        assert destination.read_bytes() == b"wav-bytes"

    def test_rejects_non_wav_source(self, tmp_path, monkeypatch):
        source = tmp_path / "input.mp3"
        source.write_bytes(b"mp3-bytes")
        monkeypatch.setattr(perf_setup, "DEFAULT_FIXTURE", tmp_path / "sample-recording.wav")
        monkeypatch.setattr(perf_setup, "ensure_perf_layout", lambda: None)

        with pytest.raises(ValueError) as excinfo:
            perf_setup.setup_fixture(source)

        message = str(excinfo.value)
        assert "Unsupported format '.mp3'" in message
        assert ".wav" in message
