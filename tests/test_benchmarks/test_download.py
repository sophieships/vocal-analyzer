from __future__ import annotations

import hashlib
import json
import logging
import zipfile
from pathlib import Path
from types import SimpleNamespace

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


class _AudioResponse:
    def __init__(
        self,
        payload: bytes,
        *,
        url: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._payload = payload
        self._cursor = 0
        self._url = url
        self.headers = headers or {}

    def __enter__(self) -> _AudioResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            size = len(self._payload) - self._cursor
        chunk = self._payload[self._cursor : self._cursor + size]
        self._cursor += len(chunk)
        return chunk

    def geturl(self) -> str:
        return self._url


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


def _hf_manifest() -> SuiteManifest:
    return SuiteManifest(
        name="public_seed",
        version="v1",
        archives={
            "thorsten": ArchiveSpec(
                key="thorsten",
                url=(
                    "https://datasets-server.huggingface.co/rows"
                    "?dataset=Thorsten-Voice%2FTV-44kHz-Full"
                    "&config=TV-2021.02-Neutral"
                    "&split=train"
                ),
                format="hf_rows",
            )
        },
        entries=(
            CorpusEntry(
                entry_id="entry-1",
                dataset="thorsten_voice",
                archive_key="thorsten",
                source_name="sample-row.wav",
                speaker_id="thorsten",
                language="de",
                bucket="regression_baseline",
                expected_stressor="none",
            ),
        ),
    )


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


def test_download_archive_cleans_up_partial_temp_file_and_adds_context(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(download, "DOWNLOADS_DIR", tmp_path)
    monkeypatch.setattr(
        download,
        "ensure_layout",
        lambda: tmp_path.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(download, "ARCHIVE_RETRY_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(
        download.urllib.request,
        "urlopen",
        lambda _request, timeout=None: _BrokenResponse(),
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
    monkeypatch.setattr(download, "DOWNLOADS_DIR", tmp_path)
    monkeypatch.setattr(
        download,
        "ensure_layout",
        lambda: tmp_path.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(download, "ARCHIVE_RETRY_DELAY_SECONDS", 0.0)

    timeouts: list[float | None] = []
    attempts = {"count": 0}

    def fake_urlopen(_request: object, timeout: float | None = None) -> object:
        timeouts.append(timeout)
        attempts["count"] += 1
        if attempts["count"] == 1:
            return _BrokenResponse()
        return _AudioResponse(payload, url="https://example.test/archive.zip")

    monkeypatch.setattr(download.urllib.request, "urlopen", fake_urlopen)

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
    assert timeouts == [download.ARCHIVE_READ_TIMEOUT_SECONDS] * 2
    assert "Archive download attempt 1/3 for archive failed" in caplog.text
    assert list(tmp_path.iterdir()) == [resolved]


def test_download_archive_retries_a_truncated_body_then_gives_up(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A digest mismatch is a truncated transfer, so it is retried, then raised."""
    monkeypatch.setattr(download, "DOWNLOADS_DIR", tmp_path)
    monkeypatch.setattr(
        download,
        "ensure_layout",
        lambda: tmp_path.mkdir(parents=True, exist_ok=True),
    )
    monkeypatch.setattr(download, "ARCHIVE_RETRY_DELAY_SECONDS", 0.0)

    attempts = {"count": 0}

    def fake_urlopen(_request: object, timeout: float | None = None) -> object:
        attempts["count"] += 1
        return _AudioResponse(b"truncated", url="https://example.test/archive.zip")

    monkeypatch.setattr(download.urllib.request, "urlopen", fake_urlopen)

    spec = ArchiveSpec(
        key="archive",
        url="https://example.test/archive.zip",
        format="zip",
        expected_digest=hashlib.sha256(b"complete").hexdigest(),
    )

    with pytest.raises(ValueError, match="Digest mismatch for archive"):
        download.download_archive(spec)

    assert attempts["count"] == download.ARCHIVE_DOWNLOAD_ATTEMPTS
    assert list(tmp_path.iterdir()) == []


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

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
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

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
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

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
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

    monkeypatch.setattr(download.ptdb_tug, "materialize_entry", fake_materialize_entry)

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

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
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

    monkeypatch.setattr(
        download.synthetic_formants,
        "materialize_entry",
        fake_materialize_entry,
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

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "download_archive", fake_download_archive)
    monkeypatch.setattr(download, "_copy_tar_members", fake_copy_tar_members)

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

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "download_archive", fake_download_archive)
    monkeypatch.setattr(download, "_copy_zip_members", fake_copy_zip_members)

    materialized = download.materialize_entry(manifest, entry)

    assert materialized == raw_path
    assert raw_path.read_bytes() == b"wav-data"
    assert calls["entries"] == [entry]
    assert calls["destinations"] == {entry.entry_id: raw_path}


def test_hf_rows_requires_rows_list_with_context(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = _hf_manifest()
    spec = manifest.archive("thorsten")

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "_fetch_json", lambda _url: {"rows": {}})

    with pytest.raises(ValueError) as exc_info:
        download._copy_hf_rows_entries(spec, manifest, list(manifest.entries))

    message = str(exc_info.value)
    assert "dataset=Thorsten-Voice/TV-44kHz-Full" in message
    assert "config=TV-2021.02-Neutral" in message
    assert "offset=0" in message
    assert "rows to be a list" in message


@pytest.mark.parametrize(
    ("row_payload", "expected_fragment"),
    [
        (
            {"row_idx": 0, "row": {"id": 123, "audio": [{"src": "https://audio.test/sample.wav"}]}},
            "row.id",
        ),
        (
            {"row_idx": 0, "row": {"id": "sample-row", "audio": "bad-audio"}},
            "row.audio",
        ),
        (
            {"row_idx": 0, "row": {"id": "sample-row", "audio": [{"src": None}]}},
            "row.audio[0].src",
        ),
    ],
)
def test_hf_rows_rejects_invalid_row_fields_with_actionable_errors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    row_payload: dict[str, object],
    expected_fragment: str,
) -> None:
    manifest = _hf_manifest()
    spec = manifest.archive("thorsten")

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "_fetch_json", lambda _url: {"rows": [row_payload]})

    with pytest.raises(ValueError) as exc_info:
        download._copy_hf_rows_entries(spec, manifest, list(manifest.entries))

    message = str(exc_info.value)
    assert expected_fragment in message
    assert "dataset=Thorsten-Voice/TV-44kHz-Full" in message
    assert "config=TV-2021.02-Neutral" in message
    assert "offset=0" in message
    assert "row_idx=0" in message


@pytest.mark.parametrize(
    "audio_src",
    ["file:///tmp/sample.wav", "ftp://audio.test/sample.wav", "audio.test/sample.wav"],
)
def test_hf_rows_rejects_non_http_audio_urls(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    audio_src: str,
) -> None:
    manifest = _hf_manifest()
    spec = manifest.archive("thorsten")

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(
        download,
        "_fetch_json",
        lambda _url: {
            "rows": [
                {
                    "row_idx": 0,
                    "row": {
                        "id": "sample-row",
                        "audio": [{"src": audio_src}],
                    },
                }
            ]
        },
    )

    with pytest.raises(ValueError) as exc_info:
        download._copy_hf_rows_entries(spec, manifest, list(manifest.entries))

    message = str(exc_info.value)
    assert "row.audio[0].src" in message
    assert "http or https" in message
    assert audio_src in message


def test_hf_rows_download_writes_audio_and_provenance_sidecar(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = _hf_manifest()
    spec = manifest.archive("thorsten")
    entry = manifest.entries[0]
    audio_bytes = b"RIFF....WAVE"

    def fake_fetch_json(_url: str) -> object:
        return {
            "rows": [
                {
                    "row_idx": 7,
                    "row": {
                        "id": "sample-row",
                        "audio": [
                            {
                                "src": "https://audio.test/sample.wav",
                                "type": "audio/wav",
                            }
                        ],
                    },
                }
            ]
        }

    def fake_urlopen(request: object) -> _AudioResponse:
        assert getattr(request, "full_url", "") == "https://audio.test/sample.wav"
        return _AudioResponse(
            audio_bytes,
            url="https://cdn.test/cached/sample.wav",
            headers={
                "Content-Type": "audio/wav",
                "Content-Length": str(len(audio_bytes)),
                "ETag": '"etag-123"',
                "Last-Modified": "Wed, 01 Apr 2026 07:05:22 GMT",
            },
        )

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "_fetch_json", fake_fetch_json)
    monkeypatch.setattr(download.urllib.request, "urlopen", fake_urlopen)

    resolved = download._copy_hf_rows_entries(spec, manifest, [entry])
    raw_path = tmp_path / "corpus" / manifest.name / "raw" / entry.dataset / f"{entry.entry_id}.wav"
    provenance_path = raw_path.with_suffix(".wav.provenance.json")

    assert resolved == {entry.entry_id: str(raw_path)}
    assert raw_path.read_bytes() == audio_bytes

    provenance = json.loads(provenance_path.read_text())
    assert provenance["source_type"] == "huggingface_rows"
    assert provenance["archive_key"] == "thorsten"
    assert provenance["dataset"] == "Thorsten-Voice/TV-44kHz-Full"
    assert provenance["config"] == "TV-2021.02-Neutral"
    assert provenance["split"] == "train"
    assert provenance["offset"] == 0
    assert provenance["row_idx"] == 7
    assert provenance["row_id"] == "sample-row"
    assert provenance["source_name"] == "sample-row.wav"
    assert provenance["local_filename"] == "entry-1.wav"
    assert provenance["audio"]["requested_url"] == "https://audio.test/sample.wav"
    assert provenance["audio"]["response_url"] == "https://cdn.test/cached/sample.wav"
    assert provenance["audio"]["content_type"] == "audio/wav"
    assert provenance["audio"]["content_length"] == str(len(audio_bytes))
    assert provenance["audio"]["etag"] == '"etag-123"'
    assert provenance["audio"]["last_modified"] == "Wed, 01 Apr 2026 07:05:22 GMT"
    assert provenance["audio"]["size_bytes"] == len(audio_bytes)
    assert provenance["audio"]["sha256"] == hashlib.sha256(audio_bytes).hexdigest()
    assert provenance["downloaded_at"]


def test_hf_rows_aborts_repeated_pages_without_progress(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = SuiteManifest(
        name="public_seed",
        version="v1",
        archives=_hf_manifest().archives,
        entries=(
            CorpusEntry(
                entry_id="entry-2",
                dataset="thorsten_voice",
                archive_key="thorsten",
                source_name="missing-row.wav",
                speaker_id="thorsten",
                language="de",
                bucket="regression_baseline",
                expected_stressor="none",
            ),
        ),
    )
    spec = manifest.archive("thorsten")
    calls = {"count": 0}

    def fake_fetch_json(_url: str) -> object:
        calls["count"] += 1
        return {
            "rows": [
                {
                    "row_idx": 0,
                    "row": {
                        "id": "sample-row",
                        "audio": [{"src": "https://audio.test/sample.wav"}],
                    },
                }
            ]
        }

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "_fetch_json", fake_fetch_json)

    with pytest.raises(
        RuntimeError,
        match=r"received repeated page marker .* twice in a row",
    ):
        download._copy_hf_rows_entries(spec, manifest, list(manifest.entries), batch_size=1)

    assert calls["count"] == 2


def test_hf_rows_aborts_three_cycle_pages_without_meaningful_progress(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = SuiteManifest(
        name="public_seed",
        version="v1",
        archives=_hf_manifest().archives,
        entries=(
            CorpusEntry(
                entry_id="entry-2",
                dataset="thorsten_voice",
                archive_key="thorsten",
                source_name="missing-row.wav",
                speaker_id="thorsten",
                language="de",
                bucket="regression_baseline",
                expected_stressor="none",
            ),
        ),
    )
    spec = manifest.archive("thorsten")
    page_markers = ["sample-row-a", "sample-row-b", "sample-row-a", "sample-row-b", "sample-row-a"]
    calls = {"count": 0}

    def fake_fetch_json(_url: str) -> object:
        row_id = page_markers[calls["count"]]
        calls["count"] += 1
        return {
            "rows": [
                {
                    "row_idx": 0,
                    "row": {
                        "id": row_id,
                        "audio": [{"src": f"https://audio.test/{row_id}.wav"}],
                    },
                }
            ]
        }

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "_fetch_json", fake_fetch_json)

    with pytest.raises(
        RuntimeError,
        match=r"page markers repeated without meaningful progress 3 times",
    ):
        download._copy_hf_rows_entries(spec, manifest, list(manifest.entries), batch_size=1)

    assert calls["count"] == 5


def test_hf_rows_download_succeeds_when_provenance_sidecar_write_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    manifest = _hf_manifest()
    spec = manifest.archive("thorsten")
    entry = manifest.entries[0]
    audio_bytes = b"RIFF....WAVE"

    def fake_fetch_json(_url: str) -> object:
        return {
            "rows": [
                {
                    "row_idx": 7,
                    "row": {
                        "id": "sample-row",
                        "audio": [{"src": "https://audio.test/sample.wav"}],
                    },
                }
            ]
        }

    def fake_urlopen(_request: object) -> _AudioResponse:
        return _AudioResponse(audio_bytes, url="https://cdn.test/cached/sample.wav")

    def fail_write_json_atomic(path: Path, payload: dict[str, object]) -> None:
        assert path.name == "entry-1.wav.provenance.json"
        assert payload["row_id"] == "sample-row"
        raise OSError("disk full")

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "_fetch_json", fake_fetch_json)
    monkeypatch.setattr(download.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(download, "_write_json_atomic", fail_write_json_atomic)

    with caplog.at_level(logging.WARNING):
        resolved = download._copy_hf_rows_entries(spec, manifest, [entry])

    raw_path = tmp_path / "corpus" / manifest.name / "raw" / entry.dataset / f"{entry.entry_id}.wav"
    provenance_path = raw_path.with_suffix(".wav.provenance.json")

    assert resolved == {entry.entry_id: str(raw_path)}
    assert raw_path.read_bytes() == audio_bytes
    assert provenance_path.exists() is False
    assert "Failed to write Hugging Face provenance sidecar" in caplog.text
    assert str(provenance_path) in caplog.text
    assert "disk full" in caplog.text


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

    def fake_urlopen(request: object) -> _AudioResponse:
        assert getattr(request, "full_url", "") == "https://data.mendeley.test/file_downloaded"
        return _AudioResponse(
            audio_bytes,
            url="https://cdn.mendeley.test/file_downloaded",
            headers={
                "Content-Type": "audio/wav",
                "Content-Length": str(len(audio_bytes)),
                "ETag": '"mendeley-etag"',
                "Last-Modified": "Thu, 02 Apr 2026 08:00:00 GMT",
            },
        )

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "_fetch_json", fake_fetch_json)
    monkeypatch.setattr(download.urllib.request, "urlopen", fake_urlopen)

    resolved = download._copy_mendeley_entries(spec, manifest, [entry])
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
        download,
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
        download._copy_mendeley_entries(spec, manifest, list(manifest.entries))


def test_mendeley_dataset_rejects_downloaded_hash_mismatch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = _mendeley_manifest(size_bytes=4)
    spec = manifest.archive("pvqd")

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(
        download,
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

    def fake_urlopen(request: object) -> _AudioResponse:
        urlopen_calls.append(request)
        return _AudioResponse(b"nope", url="https://cdn.mendeley.test/nope")

    monkeypatch.setattr(download.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(download.time, "sleep", lambda _seconds: None)

    with pytest.raises(ValueError, match="Mendeley SHA256 mismatch"):
        download._copy_mendeley_entries(spec, manifest, list(manifest.entries))

    # A persistent mismatch is retried before it fails the run.
    assert len(urlopen_calls) == download.MENDELEY_DOWNLOAD_ATTEMPTS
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

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(
        download,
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
            _AudioResponse(audio_bytes[:5], url="https://cdn.mendeley.test/truncated"),
            _AudioResponse(audio_bytes, url="https://cdn.mendeley.test/full"),
        ]
    )
    monkeypatch.setattr(download.urllib.request, "urlopen", lambda _request: next(responses))
    sleeps: list[float] = []
    monkeypatch.setattr(download.time, "sleep", sleeps.append)

    with caplog.at_level(logging.WARNING):
        resolved = download._copy_mendeley_entries(spec, manifest, [entry])

    raw_path = tmp_path / "corpus" / manifest.name / "raw" / entry.dataset / f"{entry.entry_id}.wav"
    assert resolved == {entry.entry_id: str(raw_path)}
    assert raw_path.read_bytes() == audio_bytes
    assert sleeps == [download.MENDELEY_RETRY_DELAY_SECONDS]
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

    monkeypatch.setattr(download, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(download, "_copy_mendeley_entries", fake_copy_mendeley_entries)

    resolved = download.materialize_manifest(manifest)

    assert calls == [["pvqd-bl01-enss"]]
    assert resolved == {
        "pvqd-bl01-enss": str(
            tmp_path / "corpus" / "pvqd-pilot" / "raw" / "pvqd" / "pvqd-bl01-enss.wav"
        )
    }


def test_write_json_atomic_cleans_up_temp_file_when_replace_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    path = tmp_path / "provenance.json"
    original_error = OSError("permission denied")

    def fake_replace(self: Path, target: Path) -> None:
        assert self.parent == tmp_path
        assert target == path
        raise original_error

    monkeypatch.setattr(type(path), "replace", fake_replace)

    with pytest.raises(OSError) as exc_info:
        download._write_json_atomic(path, {"source_type": "huggingface_rows"})

    assert exc_info.value is original_error
    assert path.exists() is False
    assert list(tmp_path.glob("*.tmp")) == []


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


def test_member_name_matches_handles_case_and_index_quirks() -> None:
    assert download._member_name_matches("ARCTIC_A0001.WAV", "arctic_a0001.wav") is True
    assert download._member_name_matches("Neutral_1-15_0001.wav", "neutral_9-99_0001.wav") is True
    assert download._member_name_matches("Neutral_1-15_0002.wav", "neutral_9-99_0001.wav") is False
