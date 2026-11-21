"""Archive downloads bound each read, retry transient faults and clean up partial files."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import pytest

from benchmarks import archive_cache, download, transfer
from benchmarks.models import ArchiveSpec
from tests.helpers.http_responses import AudioResponse, BrokenResponse


def test_download_archive_cleans_up_partial_temp_file_and_adds_context(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(archive_cache, "DOWNLOADS_DIR", tmp_path)
    monkeypatch.setattr(
        archive_cache,
        "ensure_layout",
        lambda: tmp_path.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(transfer, "ARCHIVE_RETRY_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(
        transfer.urllib.request,
        "urlopen",
        lambda _request, timeout=None: BrokenResponse(),
    )

    spec = ArchiveSpec(
        key="archive",
        url="https://example.test/archive.zip",
        format="zip",
    )

    with pytest.raises(RuntimeError) as exc_info:
        download.download_archive(spec)

    assert "archive" in str(exc_info.value)
    assert "https://example.test/archive.zip" in str(exc_info.value)
    assert "interrupted download" in str(exc_info.value)
    assert list(tmp_path.iterdir()) == []


def test_download_archive_bounds_reads_and_retries_a_stalled_mirror(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A mirror that stalls costs one bounded attempt, not the whole job."""
    payload = b"archive-bytes"
    monkeypatch.setattr(archive_cache, "DOWNLOADS_DIR", tmp_path)
    monkeypatch.setattr(
        archive_cache,
        "ensure_layout",
        lambda: tmp_path.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(transfer, "ARCHIVE_RETRY_DELAY_SECONDS", 0.0)

    timeouts: list[float | None] = []
    attempts = {"count": 0}

    def fake_urlopen(_request: object, timeout: float | None = None) -> object:
        timeouts.append(timeout)
        attempts["count"] += 1
        if attempts["count"] == 1:
            return BrokenResponse()
        return AudioResponse(payload, url="https://example.test/archive.zip")

    monkeypatch.setattr(transfer.urllib.request, "urlopen", fake_urlopen)

    spec = ArchiveSpec(
        key="archive",
        url="https://example.test/archive.zip",
        format="zip",
        expected_digest=hashlib.sha256(payload).hexdigest(),
    )

    with caplog.at_level(logging.WARNING):
        resolved = download.download_archive(spec)

    assert resolved.read_bytes() == payload
    assert attempts["count"] == 2
    assert timeouts == [transfer.ARCHIVE_READ_TIMEOUT_SECONDS] * 2
    assert "Archive download attempt 1/3 for archive failed" in caplog.text
    assert list(tmp_path.iterdir()) == [resolved]


def test_download_archive_retries_a_truncated_body_then_gives_up(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A digest mismatch is a truncated transfer, so it is retried, then raised."""
    monkeypatch.setattr(archive_cache, "DOWNLOADS_DIR", tmp_path)
    monkeypatch.setattr(
        archive_cache,
        "ensure_layout",
        lambda: tmp_path.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(transfer, "ARCHIVE_RETRY_DELAY_SECONDS", 0.0)

    attempts = {"count": 0}

    def fake_urlopen(_request: object, timeout: float | None = None) -> object:
        attempts["count"] += 1
        return AudioResponse(b"truncated", url="https://example.test/archive.zip")

    monkeypatch.setattr(transfer.urllib.request, "urlopen", fake_urlopen)

    spec = ArchiveSpec(
        key="archive",
        url="https://example.test/archive.zip",
        format="zip",
        expected_digest=hashlib.sha256(b"complete").hexdigest(),
    )

    with pytest.raises(ValueError, match="Digest mismatch for archive"):
        download.download_archive(spec)

    assert attempts["count"] == transfer.ARCHIVE_DOWNLOAD_ATTEMPTS
    assert list(tmp_path.iterdir()) == []


def test_download_archive_cache_hit_leaves_other_benchmark_directories_alone(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A verified cached archive is served when the other benchmark directories are read-only."""
    content = b"existing archive"
    monkeypatch.setattr(archive_cache, "DOWNLOADS_DIR", tmp_path)
    spec = ArchiveSpec(
        key="archive",
        url="https://example.test/archive.zip",
        format="zip",
        expected_digest=hashlib.sha256(content).hexdigest(),
    )
    cached = tmp_path / "archive.zip"
    cached.write_bytes(content)

    def readonly_layout() -> None:
        raise PermissionError("benchmark layout is read-only")

    monkeypatch.setattr(archive_cache, "ensure_layout", readonly_layout)

    assert download.download_archive(spec) == cached
    cached.write_bytes(b"tampered archive")
    with pytest.raises(ValueError, match="Digest mismatch for archive"):
        download.download_archive(spec)
