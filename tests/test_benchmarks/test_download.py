from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from benchmarks import download
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest


class _BrokenResponse:
    def __init__(self) -> None:
        self._calls = 0

    def __enter__(self) -> _BrokenResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def read(self, _size: int = -1) -> bytes:
        if self._calls == 0:
            self._calls += 1
            return b"partial-data"
        raise OSError("interrupted download")


def _manifest() -> SuiteManifest:
    return SuiteManifest(
        name="public_seed",
        version="v1",
        archives={
            "archive": ArchiveSpec(
                key="archive",
                url="https://example.test/archive.zip",
                format="zip",
            )
        },
        entries=(
            CorpusEntry(
                entry_id="entry-1",
                dataset="dataset",
                archive_key="archive",
                source_name="sample.wav",
                speaker_id="speaker-1",
                language="en",
                bucket="regression_baseline",
                expected_stressor="none",
            ),
        ),
    )


def test_download_archive_cleans_up_partial_temp_file(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(download, "DOWNLOADS_DIR", tmp_path)
    monkeypatch.setattr(
        download,
        "ensure_layout",
        lambda: tmp_path.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(download.urllib.request, "urlopen", lambda _request: _BrokenResponse())

    spec = ArchiveSpec(
        key="archive",
        url="https://example.test/archive.zip",
        format="zip",
    )

    with pytest.raises(OSError, match="interrupted download"):
        download.download_archive(spec)

    assert list(tmp_path.iterdir()) == []


def test_materialize_manifest_retries_bad_zip_once(monkeypatch, tmp_path: Path) -> None:
    manifest = _manifest()
    archive_path = tmp_path / "archive.zip"
    raw_path = tmp_path / "corpus" / "entry-1.wav"
    calls = {"download": 0, "copy": 0}

    def fake_download_archive(_spec: ArchiveSpec, *, force: bool = False) -> Path:
        calls["download"] += 1
        archive_path.write_bytes(b"zip-data")
        return archive_path

    def fake_copy_zip_members(
        _archive_file: Path,
        _manifest: SuiteManifest,
        entries: list[CorpusEntry],
    ) -> dict[str, str]:
        calls["copy"] += 1
        if calls["copy"] == 1:
            raise zipfile.BadZipFile("bad zip")
        return {entries[0].entry_id: str(raw_path)}

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "download_archive", fake_download_archive)
    monkeypatch.setattr(download, "_copy_zip_members", fake_copy_zip_members)

    resolved = download.materialize_manifest(manifest)

    assert resolved == {"entry-1": str(raw_path)}
    assert calls == {"download": 2, "copy": 2}


def test_materialize_manifest_does_not_retry_missing_member(monkeypatch, tmp_path: Path) -> None:
    manifest = _manifest()
    archive_path = tmp_path / "archive.zip"
    calls = {"download": 0}

    def fake_download_archive(_spec: ArchiveSpec, *, force: bool = False) -> Path:
        calls["download"] += 1
        archive_path.write_bytes(b"zip-data")
        return archive_path

    def fake_copy_zip_members(
        _archive_file: Path,
        _manifest: SuiteManifest,
        _entries: list[CorpusEntry],
    ) -> dict[str, str]:
        raise FileNotFoundError("missing member")

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "download_archive", fake_download_archive)
    monkeypatch.setattr(download, "_copy_zip_members", fake_copy_zip_members)

    with pytest.raises(FileNotFoundError, match="missing member"):
        download.materialize_manifest(manifest)

    assert calls["download"] == 1


def test_member_name_matches_handles_case_and_index_quirks() -> None:
    assert download._member_name_matches("ARCTIC_A0001.WAV", "arctic_a0001.wav") is True
    assert download._member_name_matches("Neutral_1-15_0001.wav", "neutral_9-99_0001.wav") is True
    assert download._member_name_matches("Neutral_1-15_0002.wav", "neutral_9-99_0001.wav") is False
