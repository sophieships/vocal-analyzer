from __future__ import annotations

import logging
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import get_args

import pytest

from benchmarks import archive_cache, archive_members, download
from benchmarks.archive_formats import ArchiveFormat
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.validation import vctk


def _manifest(*, archive_format: str = "zip") -> SuiteManifest:
    return SuiteManifest(
        name="public_seed",
        version="v1",
        archives={
            "archive": ArchiveSpec(
                key="archive",
                url=f"https://example.test/archive.{archive_format.replace('.', '-')}",
                format=archive_format,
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


def _ptdb_manifest() -> SuiteManifest:
    return SuiteManifest(
        name="gold-standard",
        version="v0.2-pitch-anchor",
        archives={
            "ptdb": ArchiveSpec(
                key="ptdb",
                url="https://example.test/ptdb",
                format="ptdb_tug_http",
            )
        },
        entries=(
            CorpusEntry(
                entry_id="ptdb-tug-f01-si455",
                dataset="ptdb_tug",
                archive_key="ptdb",
                source_name="mic_F01_si455.wav",
                speaker_id="F01",
                language="en",
                bucket="external_pitch_anchor",
                expected_stressor="laryngograph-derived F0 reference",
            ),
        ),
    )


def _synthetic_manifest() -> SuiteManifest:
    return SuiteManifest(
        name="gold-standard",
        version="v0.5-synthetic-formant-vq-anchor",
        archives={
            "synthetic": ArchiveSpec(
                key="synthetic",
                url="generated://vocal-analyzer/synthetic-formants-v1",
                format="synthetic_formants",
            )
        },
        entries=(
            CorpusEntry(
                entry_id="synthetic-formant-male_like-low_f0-a",
                dataset="synthetic_formants",
                archive_key="synthetic",
                source_name="synthetic-formant-male_like-low_f0-a.wav",
                speaker_id="male_like",
                language="und",
                bucket="synthetic_formant_anchor",
                expected_stressor="known KlattGrid formant targets",
            ),
        ),
    )


def test_materialize_manifest_retries_bad_zip_once(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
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
        *,
        destinations: dict[str, Path] | None = None,
    ) -> dict[str, str]:
        calls["copy"] += 1
        if calls["copy"] == 1:
            raise zipfile.BadZipFile("bad zip")
        return {entries[0].entry_id: str(raw_path)}

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "download_archive", fake_download_archive)
    monkeypatch.setattr(download, "_copy_zip_members", fake_copy_zip_members)

    with caplog.at_level(logging.WARNING):
        resolved = download.materialize_manifest(manifest)

    assert resolved == {"entry-1": str(raw_path)}
    assert calls == {"download": 2, "copy": 2}
    assert "Archive recovery retry for archive" in caplog.text
    assert "bad zip" in caplog.text


def test_materialize_manifest_does_not_retry_missing_member(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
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
        *,
        destinations: dict[str, Path] | None = None,
    ) -> dict[str, str]:
        raise FileNotFoundError("missing member")

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "download_archive", fake_download_archive)
    monkeypatch.setattr(download, "_copy_zip_members", fake_copy_zip_members)

    with (
        caplog.at_level(logging.WARNING),
        pytest.raises(FileNotFoundError, match="missing member"),
    ):
        download.materialize_manifest(manifest)

    assert calls["download"] == 1
    assert "Archive recovery retry" not in caplog.text


def test_materialize_manifest_uses_ptdb_tug_http_adapter(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = _ptdb_manifest()
    entry = manifest.entries[0]
    raw_path = tmp_path / "corpus" / manifest.name / "raw" / entry.dataset / f"{entry.entry_id}.wav"
    calls: list[tuple[str, str]] = []

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(
        download.ptdb_tug,
        "is_entry_materialized",
        lambda path: path == raw_path and raw_path.exists(),
    )

    def fake_materialize_entry(
        spec: ArchiveSpec,
        requested_entry: CorpusEntry,
        destination: Path,
        *,
        force: bool = False,
    ) -> None:
        calls.append((spec.key, requested_entry.entry_id))
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"wav-data")

    monkeypatch.setitem(download.PER_ENTRY_MATERIALIZERS, "ptdb_tug_http", fake_materialize_entry)

    resolved = download.materialize_manifest(manifest)

    assert resolved == {entry.entry_id: str(raw_path)}
    assert calls == [("ptdb", entry.entry_id)]


def test_materialize_manifest_uses_synthetic_formant_adapter(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = _synthetic_manifest()
    entry = manifest.entries[0]
    raw_path = tmp_path / "corpus" / manifest.name / "raw" / entry.dataset / f"{entry.entry_id}.wav"
    calls: list[tuple[str, str]] = []

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(
        download.synthetic_formants,
        "is_entry_materialized",
        lambda path: path == raw_path and raw_path.exists(),
    )

    def fake_materialize_entry(
        spec: ArchiveSpec,
        requested_entry: CorpusEntry,
        destination: Path,
        *,
        force: bool = False,
    ) -> None:
        assert force is False
        calls.append((spec.key, requested_entry.entry_id))
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"wav-data")

    monkeypatch.setitem(
        download.PER_ENTRY_MATERIALIZERS, "synthetic_formants", fake_materialize_entry
    )

    resolved = download.materialize_manifest(manifest)

    assert resolved == {entry.entry_id: str(raw_path)}
    assert calls == [("synthetic", entry.entry_id)]


@pytest.mark.parametrize(
    ("archive_format", "mode"),
    [("tar.gz", "r:gz"), ("tar.bz2", "r:bz2")],
)
def test_materialize_entry_uses_batch_tar_helper(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    archive_format: str,
    mode: str,
) -> None:
    manifest = _manifest(archive_format=archive_format)
    entry = manifest.entries[0]
    archive_path = tmp_path / f"archive.{archive_format.replace('.', '-')}"
    raw_path = tmp_path / "corpus" / manifest.name / "raw" / entry.dataset / f"{entry.entry_id}.wav"
    calls: dict[str, object] = {}

    def fake_download_archive(_spec: ArchiveSpec, *, force: bool = False) -> Path:
        archive_path.write_bytes(b"archive-data")
        return archive_path

    def fake_copy_tar_members(
        _archive_file: Path,
        _manifest: SuiteManifest,
        entries: list[CorpusEntry],
        requested_mode: str,
        *,
        destinations: dict[str, Path] | None = None,
    ) -> dict[str, str]:
        calls["entries"] = entries
        calls["mode"] = requested_mode
        calls["destinations"] = destinations
        assert destinations is not None
        destination = destinations[entry.entry_id]
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"wav-data")
        return {entry.entry_id: str(destination)}

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "download_archive", fake_download_archive)
    monkeypatch.setattr(archive_members, "_copy_tar_members", fake_copy_tar_members)

    materialized = download.materialize_entry(manifest, entry)

    assert materialized == raw_path
    assert raw_path.read_bytes() == b"wav-data"
    assert calls["entries"] == [entry]
    assert calls["mode"] == mode
    assert calls["destinations"] == {entry.entry_id: raw_path}


def test_materialize_entry_uses_batch_zip_helper(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = _manifest()
    entry = manifest.entries[0]
    archive_path = tmp_path / "archive.zip"
    raw_path = tmp_path / "corpus" / manifest.name / "raw" / entry.dataset / f"{entry.entry_id}.wav"
    calls: dict[str, object] = {}

    def fake_download_archive(_spec: ArchiveSpec, *, force: bool = False) -> Path:
        archive_path.write_bytes(b"archive-data")
        return archive_path

    def fake_copy_zip_members(
        _archive_file: Path,
        _manifest: SuiteManifest,
        entries: list[CorpusEntry],
        *,
        destinations: dict[str, Path] | None = None,
    ) -> dict[str, str]:
        calls["entries"] = entries
        calls["destinations"] = destinations
        assert destinations is not None
        destination = destinations[entry.entry_id]
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"wav-data")
        return {entry.entry_id: str(destination)}

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "download_archive", fake_download_archive)
    monkeypatch.setattr(archive_members, "_copy_zip_members", fake_copy_zip_members)

    materialized = download.materialize_entry(manifest, entry)

    assert materialized == raw_path
    assert raw_path.read_bytes() == b"wav-data"
    assert calls["entries"] == [entry]
    assert calls["destinations"] == {entry.entry_id: raw_path}


@pytest.mark.parametrize(
    ("error_type", "message"),
    [
        (ValueError, "bad subset"),
        (RuntimeError, "network failure"),
    ],
)
def test_download_main_exits_cleanly_for_expected_errors(
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
    message: str,
) -> None:
    monkeypatch.setattr(
        download,
        "_parse_args",
        lambda: SimpleNamespace(
            suite="public-seed",
            subset="all",
            force=False,
            digests=False,
        ),
    )
    monkeypatch.setattr(
        download,
        "manifest_for_subset",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(error_type(message)),
    )

    with pytest.raises(SystemExit, match=message):
        download.main()


ARCHIVE_DATA_SHA256 = "8a6111c3ca752ed6d5f8e8a6daa3ba4b8c3b0bf55f00a87ac2b285024ef87e5f"
CACHED_ARCHIVE_NAMES = {
    "zip": "archive.zip",
    "tar.gz": "archive.tar.gz",
    "tar.bz2": "archive.tar.bz2",
}


@pytest.mark.parametrize("archive_format", get_args(ArchiveFormat))
def test_digest_report_handles_every_archive_format(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, archive_format: str
) -> None:
    for name in (*CACHED_ARCHIVE_NAMES.values(), "archive.json"):
        (tmp_path / name).write_bytes(b"archive-data")
    monkeypatch.setattr(archive_cache, "DOWNLOADS_DIR", tmp_path)

    rows = download.digest_report(_manifest(archive_format=archive_format))

    if archive_format in CACHED_ARCHIVE_NAMES:
        assert rows == [
            {
                "archive_key": "archive",
                "path": str(tmp_path / CACHED_ARCHIVE_NAMES[archive_format]),
                "algorithm": "sha256",
                "digest": ARCHIVE_DATA_SHA256,
            }
        ]
    else:
        assert rows == []


def test_download_main_prints_an_empty_digest_report_for_vctk(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        download,
        "_parse_args",
        lambda: SimpleNamespace(suite="vctk-continuity", subset="all", force=False, digests=True),
    )
    monkeypatch.setattr(
        download,
        "manifest_for_subset",
        lambda *_args: SuiteManifest(
            name="vctk-continuity", version="v1", archives={"vctk_092": vctk.ARCHIVE}, entries=()
        ),
    )

    download.main()

    assert capsys.readouterr().out == "[]\n"
