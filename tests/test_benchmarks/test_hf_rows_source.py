"""Tests for the Hugging Face rows downloader."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import pytest

from benchmarks import archive_members, hf_rows_source
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from tests.helpers.http_responses import AudioResponse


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


def test_hf_rows_requires_rows_list_with_context(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    manifest = _hf_manifest()
    spec = manifest.archive("thorsten")

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(hf_rows_source, "_fetch_json", lambda _url: {"rows": {}})

    with pytest.raises(ValueError) as exc_info:
        hf_rows_source._copy_hf_rows_entries(spec, manifest, list(manifest.entries))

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

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(hf_rows_source, "_fetch_json", lambda _url: {"rows": [row_payload]})

    with pytest.raises(ValueError) as exc_info:
        hf_rows_source._copy_hf_rows_entries(spec, manifest, list(manifest.entries))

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

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(
        hf_rows_source,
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
        hf_rows_source._copy_hf_rows_entries(spec, manifest, list(manifest.entries))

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

    def fake_urlopen(request: object) -> AudioResponse:
        assert getattr(request, "full_url", "") == "https://audio.test/sample.wav"
        return AudioResponse(
            audio_bytes,
            url="https://cdn.test/cached/sample.wav",
            headers={
                "Content-Type": "audio/wav",
                "Content-Length": str(len(audio_bytes)),
                "ETag": '"etag-123"',
                "Last-Modified": "Wed, 01 Apr 2026 07:05:22 GMT",
            },
        )

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(hf_rows_source, "_fetch_json", fake_fetch_json)
    monkeypatch.setattr(hf_rows_source.urllib.request, "urlopen", fake_urlopen)

    resolved = hf_rows_source._copy_hf_rows_entries(spec, manifest, [entry])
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

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(hf_rows_source, "_fetch_json", fake_fetch_json)

    with pytest.raises(
        RuntimeError,
        match=r"received repeated page marker .* twice in a row",
    ):
        hf_rows_source._copy_hf_rows_entries(spec, manifest, list(manifest.entries), batch_size=1)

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

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(hf_rows_source, "_fetch_json", fake_fetch_json)

    with pytest.raises(
        RuntimeError,
        match=r"page markers repeated without meaningful progress 3 times",
    ):
        hf_rows_source._copy_hf_rows_entries(spec, manifest, list(manifest.entries), batch_size=1)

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

    def fake_urlopen(_request: object) -> AudioResponse:
        return AudioResponse(audio_bytes, url="https://cdn.test/cached/sample.wav")

    def fail_write_json_atomic(path: Path, payload: dict[str, object]) -> None:
        assert path.name == "entry-1.wav.provenance.json"
        assert payload["row_id"] == "sample-row"
        raise OSError("disk full")

    monkeypatch.setattr(archive_members, "CORPUS_DIR", tmp_path / "corpus")
    monkeypatch.setattr(hf_rows_source, "_fetch_json", fake_fetch_json)
    monkeypatch.setattr(hf_rows_source.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(hf_rows_source, "_write_json_atomic", fail_write_json_atomic)

    with caplog.at_level(logging.WARNING):
        resolved = hf_rows_source._copy_hf_rows_entries(spec, manifest, [entry])

    raw_path = tmp_path / "corpus" / manifest.name / "raw" / entry.dataset / f"{entry.entry_id}.wav"
    provenance_path = raw_path.with_suffix(".wav.provenance.json")

    assert resolved == {entry.entry_id: str(raw_path)}
    assert raw_path.read_bytes() == audio_bytes
    assert provenance_path.exists() is False
    assert "Failed to write Hugging Face provenance sidecar" in caplog.text
    assert str(provenance_path) in caplog.text
    assert "disk full" in caplog.text
