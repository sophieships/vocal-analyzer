from __future__ import annotations

from types import MappingProxyType
from typing import get_args

import pytest

from benchmarks.controls import DerivedControl
from benchmarks.manifest_public import ARCHIVES as PUBLIC_ARCHIVES
from benchmarks.models import (
    VALID_ARCHIVE_FORMATS,
    VALID_CONTROL_FORMATS,
    ArchiveFormat,
    ArchiveSpec,
    ControlFormat,
    CorpusEntry,
    SuiteManifest,
)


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


def test_archive_spec_rejects_invalid_format() -> None:
    with pytest.raises(ValueError, match="unsupported format"):
        ArchiveSpec(
            key="archive",
            url="https://example.test/archive.bin",
            format="bin",  # type: ignore[arg-type]
        )


def test_archive_spec_accepts_optional_license_metadata() -> None:
    spec = ArchiveSpec(
        key="archive",
        url="https://example.test/archive.zip",
        format="zip",
        license_spdx="CC-BY-4.0",
        commercial_use=True,
        redistribution="attribution",
    )

    assert spec.license_spdx == "CC-BY-4.0"
    assert spec.commercial_use is True
    assert spec.redistribution == "attribution"


def test_public_archives_declare_license_metadata() -> None:
    assert PUBLIC_ARCHIVES
    for spec in PUBLIC_ARCHIVES.values():
        assert spec.license_spdx is not None
        assert spec.commercial_use is not None
        assert spec.redistribution is not None


def test_suite_manifest_rejects_duplicate_entry_ids() -> None:
    with pytest.raises(ValueError, match="duplicate entry_id"):
        SuiteManifest(
            name="suite",
            version="v1",
            archives={
                "archive": ArchiveSpec(
                    key="archive",
                    url="https://example.test/archive.zip",
                    format="zip",
                )
            },
            entries=(_entry(entry_id="duplicate"), _entry(entry_id="duplicate")),
        )


def test_corpus_entry_rejects_empty_tag() -> None:
    with pytest.raises(ValueError, match="non-empty strings"):
        CorpusEntry(
            entry_id="entry-1",
            dataset="dataset",
            archive_key="archive",
            source_name="sample.wav",
            speaker_id="speaker-1",
            language="en",
            bucket="baseline",
            expected_stressor="none",
            tags=("",),
        )


def test_corpus_entry_rejects_non_string_tag() -> None:
    with pytest.raises(ValueError, match="non-empty strings"):
        CorpusEntry(
            entry_id="entry-1",
            dataset="dataset",
            archive_key="archive",
            source_name="sample.wav",
            speaker_id="speaker-1",
            language="en",
            bucket="baseline",
            expected_stressor="none",
            tags=("ok", 1),  # type: ignore[arg-type]
        )


def test_corpus_entry_accepts_validation_extensions() -> None:
    entry = CorpusEntry(
        entry_id="entry-1",
        dataset="dataset",
        archive_key="archive",
        source_name="sample.wav",
        speaker_id="speaker-1",
        language="en",
        bucket="baseline",
        expected_stressor="none",
        stage="mid",
        speaker_profile_id="speaker-1",
        recording_conditions={"room": "quiet"},
        expected_values={"pitch": {"median": 120.0}},
        reference_source={"kind": "published_reference"},
        comparator_metadata={"method": "pyin"},
        expected_warnings=("sample_rate_low", "low_snr"),
    )

    assert entry.stage == "mid"
    assert entry.expected_values == {"pitch": {"median": 120.0}}
    assert entry.expected_warnings == frozenset({"sample_rate_low", "low_snr"})


def test_corpus_entry_default_expected_warnings_is_empty_frozenset() -> None:
    """The un-opted state: no expected_warnings declared -> empty frozenset."""
    entry = CorpusEntry(
        entry_id="entry-1",
        dataset="dataset",
        archive_key="archive",
        source_name="sample.wav",
        speaker_id="speaker-1",
        language="en",
        bucket="baseline",
        expected_stressor="none",
    )

    assert entry.expected_warnings == frozenset()


def test_corpus_entry_rejects_empty_expected_warning() -> None:
    with pytest.raises(ValueError, match="expected_warnings must be non-empty strings"):
        CorpusEntry(
            entry_id="entry-1",
            dataset="dataset",
            archive_key="archive",
            source_name="sample.wav",
            speaker_id="speaker-1",
            language="en",
            bucket="baseline",
            expected_stressor="none",
            expected_warnings=("",),
        )


def test_corpus_entry_rejects_non_string_expected_warning() -> None:
    with pytest.raises(ValueError, match="expected_warnings must be non-empty strings"):
        CorpusEntry(
            entry_id="entry-1",
            dataset="dataset",
            archive_key="archive",
            source_name="sample.wav",
            speaker_id="speaker-1",
            language="en",
            bucket="baseline",
            expected_stressor="none",
            expected_warnings=("ok", 1),  # type: ignore[arg-type]
        )


def test_derived_control_rejects_invalid_format() -> None:
    with pytest.raises(ValueError, match="unsupported format"):
        DerivedControl(
            control_id="control",
            base_entry_id="entry-1",
            output_name="control.flac",
            format="flac",  # type: ignore[arg-type]
            description="bad format",
        )


def test_derived_control_rejects_suffix_mismatch() -> None:
    with pytest.raises(ValueError, match=r"must end with '.mp3'"):
        DerivedControl(
            control_id="control",
            base_entry_id="entry-1",
            output_name="control.wav",
            format="mp3",
            description="bad suffix",
        )


def test_archive_format_literal_matches_allowed_formats() -> None:
    assert set(get_args(ArchiveFormat)) == set(VALID_ARCHIVE_FORMATS)


def test_control_format_literal_matches_allowed_formats() -> None:
    assert set(get_args(ControlFormat)) == set(VALID_CONTROL_FORMATS)


class TestComparisonFindingVariants:
    """Guard the ComparisonFinding union arity only.

    The individual variants are TypedDicts with no runtime validation; their
    shape is enforced by the typecheck gate, so per-variant construction tests
    would be runtime no-ops. Only the union arity is worth a runtime tripwire.
    """

    def test_union_covers_all_variants(self) -> None:
        from benchmarks.models import ComparisonFinding

        variant_types = get_args(ComparisonFinding)
        assert len(variant_types) == 14
