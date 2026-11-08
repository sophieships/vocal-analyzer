from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from benchmarks import archive_members, download, transfer
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from tests.helpers.http_responses import AudioResponse


def _manifest(sha256: str) -> SuiteManifest:
    return SuiteManifest(
        name="pinned",
        version="v1",
        archives={
            "files": ArchiveSpec(
                key="files", url="https://example.test/project/", format="pinned_http_files"
            )
        },
        entries=(
            CorpusEntry(
                entry_id="row-1",
                dataset="pinned",
                archive_key="files",
                source_name="row_1.wav",
                speaker_id="s1",
                language="en",
                bucket="pinned",
                expected_stressor="none",
                reference_source={
                    "kind": "pinned_http_file",
                    "url": "https://example.test/download/abc/",
                    "sha256": sha256,
                },
            ),
        ),
    )


def test_pinned_file_lands_at_the_raw_path_from_its_own_url(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    requested: list[str] = []

    def fake_urlopen(request, timeout: float | None = None) -> AudioResponse:
        requested.append(request.full_url)
        return AudioResponse(b"RIFF-audio", url=request.full_url)

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path)
    monkeypatch.setattr(transfer.urllib.request, "urlopen", fake_urlopen)

    resolved = download.materialize_manifest(_manifest(hashlib.sha256(b"RIFF-audio").hexdigest()))

    path = tmp_path / "pinned" / "raw" / "pinned" / "row-1.wav"
    assert resolved == {"row-1": str(path)}
    assert path.read_bytes() == b"RIFF-audio"
    assert requested == ["https://example.test/download/abc/"]


def test_pinned_file_with_another_hash_is_retried_then_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    attempts = {"count": 0}

    def fake_urlopen(request, timeout: float | None = None) -> AudioResponse:
        attempts["count"] += 1
        return AudioResponse(b"changed upstream", url=request.full_url)

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path)
    monkeypatch.setattr(transfer, "ARCHIVE_RETRY_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(transfer.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(ValueError, match="Digest mismatch for row-1"):
        download.materialize_manifest(_manifest(hashlib.sha256(b"RIFF-audio").hexdigest()))

    assert attempts["count"] == 3
    assert not (tmp_path / "pinned" / "raw" / "pinned" / "row-1.wav").exists()
