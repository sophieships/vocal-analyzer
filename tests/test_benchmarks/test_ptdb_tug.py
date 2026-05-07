from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from benchmarks.manifest_gold_standard import GOLD_STANDARD_MANIFEST
from benchmarks.validation import ptdb_tug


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


def test_manifest_expected_values_match_reference_parser_constants() -> None:
    by_id = {entry.entry_id: entry for entry in GOLD_STANDARD_MANIFEST.entries}

    female_payload = "\n".join(["0.0", "189.0", "190.252983093", "195.0"]) + "\n"
    parsed = ptdb_tug.reference_pitch_values(female_payload)

    assert by_id["ptdb-tug-f01-si455"].expected_values is not None
    assert (
        by_id["ptdb-tug-f01-si455"].expected_values["pitch"]["median"]
        == parsed["pitch"]["median"]
    )


def test_materialize_entry_downloads_mic_and_reference_sidecar(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    entry = GOLD_STANDARD_MANIFEST.entries[0]
    spec = GOLD_STANDARD_MANIFEST.archive(entry.archive_key)
    destination = tmp_path / "ptdb-tug-f01-si455.wav"
    audio_payload = b"RIFF fake wav"
    reference_payload = b"0\n190.0\n192.0\n"
    seen_urls: list[str] = []

    def fake_urlopen(request):
        url = request.full_url
        seen_urls.append(url)
        payload = reference_payload if url.endswith(".f0") else audio_payload
        return _Response(payload, url)

    monkeypatch.setattr(ptdb_tug.urllib.request, "urlopen", fake_urlopen)

    ptdb_tug.materialize_entry(spec, entry, destination)

    reference_path = ptdb_tug.reference_sidecar_path(destination)
    provenance_path = ptdb_tug.provenance_path(destination)
    provenance = json.loads(provenance_path.read_text())

    assert destination.read_bytes() == audio_payload
    assert reference_path.read_bytes() == reference_payload
    assert seen_urls == [
        ptdb_tug.audio_url("F01", "si455"),
        ptdb_tug.reference_url("F01", "si455"),
    ]
    assert provenance["audio"]["sha256"] == hashlib.sha256(audio_payload).hexdigest()
    assert provenance["reference"]["sha256"] == hashlib.sha256(
        reference_payload
    ).hexdigest()
    assert provenance["license_spdx"] == "ODbL-1.0"
