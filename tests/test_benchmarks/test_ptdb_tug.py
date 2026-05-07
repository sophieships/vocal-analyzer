from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from benchmarks.manifest_gold_standard import GOLD_STANDARD_MANIFEST
from benchmarks.validation import ptdb_tug

EXPECTED_PITCH_FIXTURE = (
    Path(__file__).parents[1] / "fixtures" / "ptdb_tug_expected_pitch.fixture"
)


class _Response:
    def __init__(self, payload: bytes, url: str) -> None:
        self._payload = payload
        self._url = url
        self.headers = {
            "Content-Type": "application/octet-stream",
            "Content-Length": str(len(payload)),
            "ETag": '"abc123"',
            "Last-Modified": "Thu, 01 Jan 2026 00:00:00 GMT",
        }

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def read(self) -> bytes:
        return self._payload

    def geturl(self) -> str:
        return self._url


def test_reference_pitch_values_parses_voiced_frames_only() -> None:
    payload = "\n".join(["0", "100.0", "-1.0", "120.0 0.9", "140.0", ""]) + "\n"

    values = ptdb_tug.reference_pitch_values(payload)

    assert values == {
        "pitch": {
            "mean": 120.0,
            "median": 120.0,
            "percentage_voiced": 3 / 5,
        }
    }


def test_reference_pitch_values_rejects_malformed_ref_text() -> None:
    with pytest.raises(ValueError, match="Malformed PTDB-TUG REF F0 value"):
        ptdb_tug.reference_pitch_values("100.0\nnot-a-number\n")


def test_reference_pitch_values_rejects_all_unvoiced_ref_text() -> None:
    with pytest.raises(ValueError, match="contains no voiced frames"):
        ptdb_tug.reference_pitch_values("0\n-1\n0.0\n")


def test_parse_reference_track_preserves_unvoiced_frames() -> None:
    assert ptdb_tug.parse_reference_track("0\n100.0\n-1\n120.0\n") == [
        0.0,
        100.0,
        -1.0,
        120.0,
    ]


def test_pitch_reference_metrics_cover_frame_error_classes() -> None:
    reference = [0.0, 100.0, 100.0, 100.0, 100.0, 0.0]
    estimated = np.array([0.0, 100.0, 125.0, 200.0, 0.0, 130.0])

    metrics = ptdb_tug.pitch_reference_metrics(reference, estimated)

    assert metrics["frame_count"] == 6
    assert metrics["reference_voiced_frames"] == 4
    assert metrics["estimated_voiced_frames"] == 4
    assert metrics["mutually_voiced_frames"] == 3
    assert metrics["vuv_agreement"] == pytest.approx(4 / 6)
    assert metrics["missing_rate"] == pytest.approx(1 / 4)
    assert metrics["false_voiced_rate"] == pytest.approx(1 / 2)
    assert metrics["gross_pitch_error_rate"] == pytest.approx(2 / 3)
    assert metrics["octave_error_rate"] == pytest.approx(1 / 3)
    assert metrics["fine_pitch_mae_hz"] == 0.0


def test_speaker_partition_rejects_unknown_prefix() -> None:
    with pytest.raises(ValueError, match="Unsupported PTDB-TUG speaker id"):
        ptdb_tug.speaker_partition("X01")


def test_fetch_bytes_adds_ptdb_url_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_urlopen(request, timeout: float = 30):
        raise ptdb_tug.urllib.error.URLError("offline")

    monkeypatch.setattr(ptdb_tug.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(RuntimeError, match=re.escape("https://example.test/ref.f0")):
        ptdb_tug._fetch_bytes("https://example.test/ref.f0")


def test_fetch_bytes_adds_context_to_read_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_urlopen(request, timeout: float = 30):
        raise TimeoutError("timed out")

    monkeypatch.setattr(ptdb_tug.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(RuntimeError, match=re.escape("https://example.test/mic.wav")):
        ptdb_tug._fetch_bytes("https://example.test/mic.wav")


def test_manifest_expected_values_match_committed_reference_fixture() -> None:
    fixture = json.loads(EXPECTED_PITCH_FIXTURE.read_text())
    by_id = {
        entry.entry_id: entry
        for entry in GOLD_STANDARD_MANIFEST.entries
        if entry.dataset == "ptdb_tug"
    }

    assert set(by_id) == set(fixture)
    for entry_id, expected in fixture.items():
        entry = by_id[entry_id]

        assert entry.expected_values == expected["expected_values"]
        assert entry.reference_source is not None
        assert entry.reference_source["reference_url"] == expected["reference_url"]
        assert entry.reference_source["reference_sha256"] == expected["reference_sha256"]
        assert (
            entry.reference_source["reference_size_bytes"]
            == expected["reference_size_bytes"]
        )


def test_materialize_entry_downloads_mic_and_reference_sidecar(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    entry = GOLD_STANDARD_MANIFEST.entries[0]
    spec = GOLD_STANDARD_MANIFEST.archive(entry.archive_key)
    destination = tmp_path / f"{entry.entry_id}.wav"
    audio_payload = b"RIFF fake wav"
    reference_payload = b"0\n190.0\n192.0\n"
    seen_urls: list[str] = []

    def fake_urlopen(request, timeout: float = 30):
        assert timeout == 30
        url = request.full_url
        seen_urls.append(url)
        payload = reference_payload if url.endswith(".f0") else audio_payload
        return _Response(payload, url)

    monkeypatch.setattr(ptdb_tug.urllib.request, "urlopen", fake_urlopen)
    entry = replace(
        entry,
        reference_source={
            **entry.reference_source,
            "reference_sha256": hashlib.sha256(reference_payload).hexdigest(),
            "reference_size_bytes": len(reference_payload),
        },
    )

    ptdb_tug.materialize_entry(spec, entry, destination)

    reference_path = ptdb_tug.reference_sidecar_path(destination)
    provenance_path = ptdb_tug.provenance_path(destination)
    provenance = json.loads(provenance_path.read_text())

    assert destination.read_bytes() == audio_payload
    assert reference_path.read_bytes() == reference_payload
    assert seen_urls == [
        ptdb_tug.audio_url("F01", "sa1"),
        ptdb_tug.reference_url("F01", "sa1"),
    ]
    assert provenance["audio"]["sha256"] == hashlib.sha256(audio_payload).hexdigest()
    assert provenance["reference"]["sha256"] == hashlib.sha256(
        reference_payload
    ).hexdigest()
    assert provenance["license_spdx"] == "ODbL-1.0"


def test_materialize_entry_rejects_reference_identity_mismatch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    entry = GOLD_STANDARD_MANIFEST.entries[0]
    spec = GOLD_STANDARD_MANIFEST.archive(entry.archive_key)
    destination = tmp_path / "ptdb-tug-f01-si455.wav"
    audio_payload = b"RIFF fake wav"
    reference_payload = b"0\n190.0\n192.0\n"

    def fake_urlopen(request, timeout: float = 30):
        payload = reference_payload if request.full_url.endswith(".f0") else audio_payload
        return _Response(payload, request.full_url)

    monkeypatch.setattr(ptdb_tug.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(ValueError, match="PTDB-TUG REF identity mismatch"):
        ptdb_tug.materialize_entry(spec, entry, destination)

    assert not destination.exists()
    assert not ptdb_tug.reference_sidecar_path(destination).exists()
    assert not ptdb_tug.provenance_path(destination).exists()
