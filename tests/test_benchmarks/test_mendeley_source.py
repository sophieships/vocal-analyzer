"""Mendeley public-dataset downloads: identity checks, pinned hashes, retries and dispatch."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import pytest

from benchmarks import archive_members, download, mendeley_source
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from tests.helpers.http_responses import AudioResponse


def _mendeley_manifest(
    *,
    sha256: str | None = None,
    size_bytes: int = 12,
) -> SuiteManifest:
    reference_source = {
        "kind": "mendeley_public_file",
        "dataset": "PVQD",
        "dataset_doi": "10.17632/9dz247gnyb.4",
        "dataset_version": 4,
        "file_id": "file-1",
        "filename": "BL01 ENSS.wav",
        "sha256": sha256 or hashlib.sha256(b"RIFF....WAVE").hexdigest(),
        "size_bytes": size_bytes,
    }
    return SuiteManifest(
        name="pvqd-pilot",
        version="pvqd-pilot-v0.1",
        archives={
            "pvqd": ArchiveSpec(
                key="pvqd",
                url="https://data.mendeley.com/public-api/datasets/9dz247gnyb",
                format="mendeley_public_dataset",
            )
        },
        entries=(
            CorpusEntry(
                entry_id="pvqd-bl01-enss",
                dataset="pvqd",
                archive_key="pvqd",
                source_name="BL01 ENSS.wav",
                speaker_id="bl01-enss",
                language="en",
                bucket="pvqd_natural_speech_pilot",
                expected_stressor="natural connected-speech voice-quality/timbre coverage",
                reference_source=reference_source,
            ),
        ),
    )


def test_mendeley_dataset_download_writes_audio_and_provenance_sidecar(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    audio_bytes = b"RIFF....WAVE"
    manifest = _mendeley_manifest()
    spec = manifest.archive("pvqd")
    entry = manifest.entries[0]

    def fake_fetch_json(url: str) -> object:
        assert url == "https://data.mendeley.com/public-api/datasets/9dz247gnyb"
        return {
            "id": "9dz247gnyb",
            "version": 4,
            "files": [
                {
                    "filename": "BL01 ENSS.wav",
                    "id": "file-1",
                    "status": "COMPLETED",
                    "content_details": {
                        "sha256_hash": hashlib.sha256(audio_bytes).hexdigest(),
                        "size": len(audio_bytes),
                        "content_type": "audio/wav",
                        "download_url": "https://data.mendeley.test/file_downloaded",
                    },
                }
            ],
        }

    def fake_urlopen(request: object) -> AudioResponse:
        assert getattr(request, "full_url", "") == "https://data.mendeley.test/file_downloaded"
        return AudioResponse(
            audio_bytes,
            url="https://cdn.mendeley.test/file_downloaded",
            headers={
                "Content-Type": "audio/wav",
                "Content-Length": str(len(audio_bytes)),
                "ETag": '"mendeley-etag"',
                "Last-Modified": "Thu, 02 Apr 2026 08:00:00 GMT",
            },
        )

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(mendeley_source, "_fetch_json", fake_fetch_json)
    monkeypatch.setattr(mendeley_source.urllib.request, "urlopen", fake_urlopen)

    resolved = mendeley_source._copy_mendeley_entries(spec, manifest, [entry])
    raw_path = tmp_path / "corpus" / manifest.name / "raw" / entry.dataset / f"{entry.entry_id}.wav"
    provenance_path = raw_path.with_suffix(".wav.provenance.json")

    assert resolved == {entry.entry_id: str(raw_path)}
    assert raw_path.read_bytes() == audio_bytes

    provenance = json.loads(provenance_path.read_text())
    assert provenance["source_type"] == "mendeley_public_dataset"
    assert provenance["archive_key"] == "pvqd"
    assert provenance["dataset_api_url"] == spec.url
    assert provenance["dataset_doi"] == "10.17632/9dz247gnyb.4"
    assert provenance["dataset_version"] == 4
    assert provenance["source_name"] == "BL01 ENSS.wav"
    assert provenance["local_filename"] == "pvqd-bl01-enss.wav"
    assert provenance["file"]["id"] == "file-1"
    assert provenance["file"]["requested_url"] == "https://data.mendeley.test/file_downloaded"
    assert provenance["file"]["response_url"] == "https://cdn.mendeley.test/file_downloaded"
    assert provenance["file"]["content_type"] == "audio/wav"
    assert provenance["file"]["content_length"] == str(len(audio_bytes))
    assert provenance["file"]["etag"] == '"mendeley-etag"'
    assert provenance["file"]["last_modified"] == "Thu, 02 Apr 2026 08:00:00 GMT"
    assert provenance["file"]["sha256"] == hashlib.sha256(audio_bytes).hexdigest()
    assert provenance["file"]["size_bytes"] == len(audio_bytes)
    assert provenance["downloaded_at"]


def test_mendeley_dataset_rejects_metadata_identity_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = _mendeley_manifest()
    spec = manifest.archive("pvqd")

    monkeypatch.setattr(
        mendeley_source,
        "_fetch_json",
        lambda _url: {
            "files": [
                {
                    "filename": "BL01 ENSS.wav",
                    "id": "different-file",
                    "status": "COMPLETED",
                    "content_details": {
                        "sha256_hash": manifest.entries[0].reference_source["sha256"],
                        "size": manifest.entries[0].reference_source["size_bytes"],
                        "download_url": "https://data.mendeley.test/file_downloaded",
                    },
                }
            ]
        },
    )

    with pytest.raises(ValueError, match="Mendeley file id mismatch"):
        mendeley_source._copy_mendeley_entries(spec, manifest, list(manifest.entries))


def test_mendeley_dataset_rejects_downloaded_hash_mismatch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = _mendeley_manifest(size_bytes=4)
    spec = manifest.archive("pvqd")

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(
        mendeley_source,
        "_fetch_json",
        lambda _url: {
            "files": [
                {
                    "filename": "BL01 ENSS.wav",
                    "id": "file-1",
                    "status": "COMPLETED",
                    "content_details": {
                        "sha256_hash": manifest.entries[0].reference_source["sha256"],
                        "size": 4,
                        "download_url": "https://data.mendeley.test/file_downloaded",
                    },
                }
            ]
        },
    )
    urlopen_calls: list[object] = []

    def fake_urlopen(request: object) -> AudioResponse:
        urlopen_calls.append(request)
        return AudioResponse(b"nope", url="https://cdn.mendeley.test/nope")

    monkeypatch.setattr(mendeley_source.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(mendeley_source.time, "sleep", lambda _seconds: None)

    with pytest.raises(ValueError, match="Mendeley SHA256 mismatch"):
        mendeley_source._copy_mendeley_entries(spec, manifest, list(manifest.entries))

    # A persistent mismatch is retried before it fails the run.
    assert len(urlopen_calls) == mendeley_source.MENDELEY_DOWNLOAD_ATTEMPTS
    raw_dir = tmp_path / "corpus" / manifest.name / "raw" / "pvqd"
    assert not (raw_dir / "pvqd-bl01-enss.wav").exists()
    assert list(raw_dir.glob("*.tmp")) == []


def test_mendeley_dataset_retries_truncated_download(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    audio_bytes = b"RIFF....WAVE"
    manifest = _mendeley_manifest()
    spec = manifest.archive("pvqd")
    entry = manifest.entries[0]

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(
        mendeley_source,
        "_fetch_json",
        lambda _url: {
            "files": [
                {
                    "filename": "BL01 ENSS.wav",
                    "id": "file-1",
                    "status": "COMPLETED",
                    "content_details": {
                        "sha256_hash": hashlib.sha256(audio_bytes).hexdigest(),
                        "size": len(audio_bytes),
                        "download_url": "https://data.mendeley.test/file_downloaded",
                    },
                }
            ]
        },
    )
    # First transfer drops mid-stream (urllib reports a short body as plain
    # EOF, so it only surfaces as a pinned-hash mismatch); the retry gets the
    # full file.
    responses = iter(
        [
            AudioResponse(audio_bytes[:5], url="https://cdn.mendeley.test/truncated"),
            AudioResponse(audio_bytes, url="https://cdn.mendeley.test/full"),
        ]
    )
    monkeypatch.setattr(mendeley_source.urllib.request, "urlopen", lambda _request: next(responses))
    sleeps: list[float] = []
    monkeypatch.setattr(mendeley_source.time, "sleep", sleeps.append)

    with caplog.at_level(logging.WARNING):
        resolved = mendeley_source._copy_mendeley_entries(spec, manifest, [entry])

    raw_path = tmp_path / "corpus" / manifest.name / "raw" / entry.dataset / f"{entry.entry_id}.wav"
    assert resolved == {entry.entry_id: str(raw_path)}
    assert raw_path.read_bytes() == audio_bytes
    assert sleeps == [mendeley_source.MENDELEY_RETRY_DELAY_SECONDS]
    assert "Mendeley download attempt 1/3" in caplog.text
    assert "retrying" in caplog.text
    assert list(raw_path.parent.glob("*.tmp")) == []


def test_materialize_manifest_uses_mendeley_dataset_adapter(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = _mendeley_manifest()
    calls: list[list[str]] = []

    def fake_copy_mendeley_entries(
        _spec: ArchiveSpec,
        _manifest: SuiteManifest,
        entries: list[CorpusEntry],
    ) -> dict[str, str]:
        calls.append([entry.entry_id for entry in entries])
        raw_path = tmp_path / "corpus" / "pvqd-pilot" / "raw" / "pvqd" / "pvqd-bl01-enss.wav"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_bytes(b"RIFF....WAVE")
        return {"pvqd-bl01-enss": str(raw_path)}

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "_copy_mendeley_entries", fake_copy_mendeley_entries)

    resolved = download.materialize_manifest(manifest)

    assert calls == [["pvqd-bl01-enss"]]
    assert resolved == {
        "pvqd-bl01-enss": str(
            tmp_path / "corpus" / "pvqd-pilot" / "raw" / "pvqd" / "pvqd-bl01-enss.wav"
        )
    }
