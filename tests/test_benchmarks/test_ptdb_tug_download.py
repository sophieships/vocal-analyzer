from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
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
    assert provenance["reference"]["sha256"] == hashlib.sha256(reference_payload).hexdigest()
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


def test_materialize_entry_downloads_egg_sidecar_when_the_row_asks(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    entry = GOLD_STANDARD_MANIFEST.entries[0]
    spec = GOLD_STANDARD_MANIFEST.archive(entry.archive_key)
    destination = tmp_path / f"{entry.entry_id}.wav"
    reference_payload = b"0\n190.0 1.0 300.0 0.9\n"
    egg_payload = b"RIFF fake egg"
    seen_urls: list[str] = []

    def fake_urlopen(request, timeout: float = 30):
        url = request.full_url
        seen_urls.append(url)
        if url.endswith(".f0"):
            return _Response(reference_payload, url)
        return _Response(egg_payload if "/LAR/" in url else b"RIFF fake mic", url)

    monkeypatch.setattr(ptdb_tug.urllib.request, "urlopen", fake_urlopen)
    entry = replace(
        entry,
        reference_source={
            **entry.reference_source,
            "egg_url": ptdb_tug.egg_url("F01", "sa1"),
            "reference_sha256": hashlib.sha256(reference_payload).hexdigest(),
            "reference_size_bytes": len(reference_payload),
        },
    )
    ptdb_tug.materialize_entry(spec, entry, destination)

    provenance = json.loads(ptdb_tug.provenance_path(destination).read_text())
    assert seen_urls[-1] == (
        "https://www2.spsc.tugraz.at/databases/PTDB-TUG/SPEECH%20DATA/FEMALE/LAR/F01/lar_F01_sa1.wav"
    )
    assert ptdb_tug.egg_sidecar_path(destination).read_bytes() == egg_payload
    assert provenance["egg"]["sha256"] == hashlib.sha256(egg_payload).hexdigest()
    assert ptdb_tug.is_entry_materialized(destination)
