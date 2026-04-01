from __future__ import annotations

from types import MappingProxyType

import pytest

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest


def _entry(*, entry_id: str = "entry-1", archive_key: str = "archive") -> CorpusEntry:
    return CorpusEntry(
        entry_id=entry_id,
        dataset="dataset",
        archive_key=archive_key,
        source_name="sample.wav",
        speaker_id="speaker-1",
        language="en",
        bucket="baseline",
        expected_stressor="none",
    )


def test_suite_manifest_rejects_unknown_archive_key() -> None:
    with pytest.raises(ValueError, match="unknown archive"):
        SuiteManifest(
            name="suite",
            version="v1",
            archives={},
            entries=(_entry(),),
        )


def test_suite_manifest_rejects_archive_key_mismatch() -> None:
    with pytest.raises(ValueError, match=r"does not match spec\.key"):
        SuiteManifest(
            name="suite",
            version="v1",
            archives={
                "archive": ArchiveSpec(
                    key="other",
                    url="https://example.test/archive.zip",
                    format="zip",
                )
            },
            entries=(),
        )


def test_suite_manifest_freezes_archives_mapping() -> None:
    manifest = SuiteManifest(
        name="suite",
        version="v1",
        archives={
            "archive": ArchiveSpec(
                key="archive",
                url="https://example.test/archive.zip",
                format="zip",
            )
        },
        entries=(_entry(),),
    )

    assert isinstance(manifest.archives, MappingProxyType)
    with pytest.raises(TypeError):
        manifest.archives["other"] = ArchiveSpec(  # type: ignore[index]
            key="other",
            url="https://example.test/other.zip",
            format="zip",
        )


def test_corpus_entry_requires_relation_pair() -> None:
    with pytest.raises(ValueError, match="relation_group and relation_role together"):
        CorpusEntry(
            entry_id="entry-1",
            dataset="dataset",
            archive_key="archive",
            source_name="sample.wav",
            speaker_id="speaker-1",
            language="en",
            bucket="baseline",
            expected_stressor="none",
            relation_group="group-only",
        )
