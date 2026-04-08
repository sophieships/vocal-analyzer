"""Tests for benchmarks.perf.setup fixture installation behavior."""

from __future__ import annotations

import argparse

import pytest

import benchmarks.perf.setup as perf_setup


class TestSetupFixture:
    def test_rejects_missing_source_file(self, tmp_path):
        source = tmp_path / "missing.wav"

        with pytest.raises(FileNotFoundError, match="Source file not found"):
            perf_setup.setup_fixture(source)

    def test_copies_mp3_to_extension_preserving_fixture(self, tmp_path, monkeypatch):
        source = tmp_path / "input.mp3"
        source.write_bytes(b"mp3-bytes")
        destination = tmp_path / "fixtures" / "sample-recording.mp3"

        monkeypatch.setattr(perf_setup, "DEFAULT_FIXTURE", destination.with_suffix(".wav"))
        monkeypatch.setattr(
            perf_setup,
            "ensure_perf_layout",
            lambda: destination.parent.mkdir(parents=True, exist_ok=True),
        )

        copied = perf_setup.setup_fixture(source)

        assert copied == destination
        assert destination.read_bytes() == b"mp3-bytes"

    def test_rejects_unsupported_source_extension(self, tmp_path, monkeypatch):
        source = tmp_path / "input.txt"
        source.write_bytes(b"text")
        monkeypatch.setattr(perf_setup, "DEFAULT_FIXTURE", tmp_path / "sample-recording.wav")
        monkeypatch.setattr(perf_setup, "ensure_perf_layout", lambda: None)

        with pytest.raises(ValueError) as excinfo:
            perf_setup.setup_fixture(source)

        message = str(excinfo.value)
        assert "Unsupported format '.txt'" in message
        assert ".wav" in message
        assert ".mp3" in message


class TestPrintFixtureInfo:
    def test_rejects_corrupt_installed_fixture(self, tmp_path, monkeypatch):
        fixture = tmp_path / "sample-recording.wav"
        fixture.write_bytes(b"not-a-real-wav")

        def boom(_path):
            raise RuntimeError("praat load failed")

        monkeypatch.setattr(perf_setup.parselmouth, "Sound", boom)

        with pytest.raises(ValueError, match="Failed to load fixture audio"):
            perf_setup.print_fixture_info(fixture)


class TestMain:
    def test_removes_copied_fixture_when_validation_fails(self, tmp_path, monkeypatch):
        source = tmp_path / "input.wav"
        source.write_bytes(b"wav-bytes")
        destination = tmp_path / "fixtures" / "sample-recording.wav"

        monkeypatch.setattr(
            perf_setup,
            "_parse_args",
            lambda: argparse.Namespace(source=source),
        )
        monkeypatch.setattr(perf_setup, "DEFAULT_FIXTURE", destination)
        monkeypatch.setattr(
            perf_setup,
            "ensure_perf_layout",
            lambda: destination.parent.mkdir(parents=True, exist_ok=True),
        )
        monkeypatch.setattr(
            perf_setup,
            "print_fixture_info",
            lambda _path: (_ for _ in ()).throw(ValueError("Failed to load fixture audio")),
        )

        with pytest.raises(SystemExit, match="Failed to load fixture audio"):
            perf_setup.main()

        assert destination.exists() is False
