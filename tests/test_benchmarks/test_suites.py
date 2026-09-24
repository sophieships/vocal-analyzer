from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks import compare, manifest_private_local, suites


def _write_private_manifest(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "name": "private-local",
                "version": "v1",
                "archives": {
                    "session_pack": {
                        "key": "session_pack",
                        "url": "file:///tmp/session_pack.zip",
                        "format": "zip",
                    }
                },
                "entries": [
                    {
                        "entry_id": "speaker-001-neutral",
                        "dataset": "private_holdout",
                        "archive_key": "session_pack",
                        "source_name": "speaker-001-neutral.wav",
                        "speaker_id": "speaker-001",
                        "language": "en",
                        "bucket": "holdout",
                        "expected_stressor": "real user-like neutral speech",
                    }
                ],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )


def test_manifest_for_subset_returns_public_smoke_entries_only() -> None:
    manifest = suites.manifest_for_subset("public-seed", "smoke")

    assert [entry.entry_id for entry in manifest.entries] == [
        "cmu-bdl-a0001",
        "ravdess-actor01-neutral",
        "emov-sam-neutral-0001",
        "thorsten-4dd341",
    ]


def test_manifest_for_subset_returns_robustness_source_entries() -> None:
    manifest = suites.manifest_for_subset("public-seed", "robustness")

    assert [entry.entry_id for entry in manifest.entries] == [
        "cmu-bdl-a0001",
        "cmu-bdl-a0010",
        "cmu-clb-a0010",
        "cmu-rms-a0010",
        "cmu-slt-a0001",
        "cmu-slt-a0030",
        "ravdess-actor01-neutral",
    ]


def test_subset_choices_include_robustness() -> None:
    assert "robustness" in suites.subset_choices()


def test_latest_blessed_baseline_reads_registry() -> None:
    assert suites.latest_blessed_baseline("gold-standard") == "gold-standard-v0.7-voicing-boundary"
    assert suites.latest_blessed_baseline("pvqd-pilot") == "pvqd-rated-v0.1"
    assert suites.latest_blessed_baseline("public-seed") == "public-seed-v20-voicing-boundary"
    assert (
        suites.latest_blessed_baseline("sustained-vowel") == "sustained-vowel-v17-voicing-boundary"
    )
    assert (
        suites.latest_blessed_baseline("sustained-vowel", corridor="on")
        == "sustained-vowel-corridor-on-v1"
    )


def test_unblessed_suite_returns_none() -> None:
    assert suites.latest_blessed_baseline("public-open") is None


def test_suite_lane_classification() -> None:
    assert suites.suite_lane("public-seed") == "public-extended"
    assert suites.suite_lane("public-open") == "public-open"
    assert suites.suite_lane("sustained-vowel") == "public-open"
    assert suites.suite_lane("gold-standard") == "gold-standard"
    assert suites.suite_lane("pvqd-pilot") == "gold-standard"
    assert suites.suite_lane("private-local") == "private-local"


def test_gold_standard_manifest_contains_ptdb_tug_pitch_anchor() -> None:
    manifest = suites.get_suite_manifest("gold-standard")
    entries = [entry for entry in manifest.entries if entry.dataset == "ptdb_tug"]

    assert manifest.name == "gold-standard"
    assert manifest.version == "v0.5-synthetic-formant-vq-anchor"
    assert [entry.entry_id for entry in entries[:2]] == [
        "ptdb-tug-f01-sa1",
        "ptdb-tug-f01-si455",
    ]
    assert len(manifest.entries) == 49
    assert len(entries) == 24
    assert len({entry.speaker_id for entry in entries if entry.speaker_id.startswith("F")}) == 6
    assert len({entry.speaker_id for entry in entries if entry.speaker_id.startswith("M")}) == 6
    assert all(
        sum(1 for entry in entries if entry.speaker_id == speaker_id) == 2
        for speaker_id in {entry.speaker_id for entry in entries}
    )
    assert {"sa", "si", "sx"} <= {tag for entry in entries for tag in entry.tags}
    archive = manifest.archive("ptdb_tug_speech_data")
    assert archive.format == "ptdb_tug_http"
    assert archive.license_spdx == "ODbL-1.0"
    assert archive.commercial_use is True
    assert archive.redistribution == "attribution"
    assert manifest.metric_tolerances["pitch.median"].allowed_delta(120.0) == 15.0

    for entry in entries:
        assert entry.archive_key == "ptdb_tug_speech_data"
        assert entry.dataset == "ptdb_tug"
        assert entry.bucket == "external_pitch_anchor"
        assert entry.license_note == "PTDB-TUG ODbL-1.0"
        assert {"gold_standard", "pitch_anchor", "ptdb_tug"} <= set(entry.tags)
        assert entry.expected_values is not None
        assert set(entry.expected_values) == {"pitch"}
        assert set(entry.expected_values["pitch"]) == {
            "mean",
            "median",
        }
        assert entry.reference_source is not None
        assert entry.reference_source["kind"] == "laryngograph_f0_track"
        assert entry.reference_source["license_spdx"] == "ODbL-1.0"
        assert str(entry.reference_source["audio_url"]).endswith(f"/{entry.source_name}")
        assert str(entry.reference_source["reference_url"]).endswith(".f0")
        assert entry.reference_source["reference_sha256"]
        assert entry.reference_source["reference_size_bytes"]
        assert entry.reference_source["reference_voiced_fraction"]
        assert entry.reference_source["frame_metric_thresholds"]
        boundary = str(entry.reference_source["validation_boundary"])
        assert "External acoustic pitch reference only" in boundary
        assert "not a perceptual validation claim" in boundary


def test_gold_standard_manifest_contains_spaa_formant_anchor() -> None:
    manifest = suites.get_suite_manifest("gold-standard")
    archive = manifest.archive("spaa_vowels")
    entries = [entry for entry in manifest.entries if entry.dataset == "spaa_vowels"]

    assert archive.format == "zip"
    assert archive.license_spdx == "CC-BY-4.0"
    assert archive.commercial_use is True
    assert archive.redistribution == "attribution"
    assert len(entries) == 10
    assert {entry.bucket for entry in entries} == {"external_formant_anchor"}
    assert {entry.relation_role for entry in entries} == {"a", "e", "i", "o", "u"}

    for entry in entries:
        assert entry.entry_id.startswith("gold-standard-spaa-")
        assert entry.license_note == "CC-BY 4.0 via Zenodo"
        assert {"gold_standard", "formant_anchor", "spaa_vowels"} <= set(entry.tags)
        assert entry.expected_values is not None
        assert set(entry.expected_values) == {"formants"}
        assert set(entry.expected_values["formants"]) == {
            "f1_median",
            "f2_median",
            "f3_median",
        }
        assert entry.reference_source is not None
        assert entry.reference_source["kind"] == "review_pinned_sustained_vowel_formants"
        assert entry.reference_source["license_spdx"] == "CC-BY-4.0"
        assert entry.reference_source["doi"] == "10.5281/zenodo.17611711"
        assert entry.reference_source["source_baseline"] == ("sustained-vowel-v15-clean-provenance")
        assert entry.reference_source["source_git_sha"]
        assert entry.reference_source["source_git_dirty"] is False
        assert entry.reference_source["source_parselmouth_version"] == "0.4.7"
        reproduction_command = str(entry.reference_source["reproduction_command"])
        assert "benchmarks.run --suite sustained-vowel" in reproduction_command
        assert "sustained-vowel-v15-clean-provenance" in reproduction_command
        boundary = str(entry.reference_source["validation_boundary"])
        assert "Licensed acoustic formant reproducibility anchor only" in boundary
        assert "not perceptual" in boundary
        assert "gender-classification" in boundary
        assert "clinical validation" in boundary


def test_gold_standard_manifest_contains_synthetic_formant_and_vq_anchors() -> None:
    manifest = suites.get_suite_manifest("gold-standard")
    archive = manifest.archive("synthetic_formants")
    formant_entries = [entry for entry in manifest.entries if entry.dataset == "synthetic_formants"]
    voice_quality_entries = [
        entry for entry in manifest.entries if entry.dataset == "synthetic_voice_quality"
    ]

    assert archive.format == "synthetic_formants"
    assert archive.license_spdx == "MIT"
    assert archive.commercial_use is True
    assert archive.redistribution == "free"
    assert len(formant_entries) == 12
    assert len(voice_quality_entries) == 3
    assert {entry.bucket for entry in formant_entries} == {"synthetic_formant_anchor"}
    assert {entry.bucket for entry in voice_quality_entries} == {"synthetic_voice_quality_anchor"}
    assert {entry.relation_role for entry in voice_quality_entries} == {
        "clean",
        "breathy",
        "rough",
    }

    for entry in formant_entries:
        assert {"gold_standard", "formant_anchor", "synthetic"} <= set(entry.tags)
        assert entry.expected_values is not None
        assert set(entry.expected_values["formants"]) == {
            "f1_median",
            "f2_median",
            "f3_median",
        }
        assert entry.reference_source is not None
        assert entry.reference_source["kind"] == "project_generated_synthetic_formants"
        assert "synthetic acoustic formant fixture only" in str(
            entry.reference_source["validation_boundary"]
        )

    for entry in voice_quality_entries:
        assert {"gold_standard", "voice_quality_anchor", "synthetic"} <= set(entry.tags)
        assert entry.reference_source is not None
        assert entry.reference_source["kind"] == "project_generated_synthetic_voice_quality"
        assert "not perceptual" in str(entry.reference_source["validation_boundary"])
        assert entry.comparator_metadata is not None
        assert entry.comparator_metadata["comparator"] == "voice_quality_offline"
        assert entry.comparator_metadata["status"] == "ok"
        assert "voice_quality.cpps_db" in entry.comparator_metadata["values"]
        assert "voice_quality.jitter_local_percent" in entry.comparator_metadata["values"]
        assert "voice_quality.shimmer_local_percent" in entry.comparator_metadata["values"]


def test_pvqd_pilot_manifest_contains_natural_speech_anchors() -> None:
    manifest = suites.get_suite_manifest("pvqd-pilot")
    archive = manifest.archive("pvqd_v4")

    assert manifest.name == "pvqd-pilot"
    assert manifest.version == "pvqd-rated-v0.1"
    assert manifest.metric_tolerances == {}
    assert archive.format == "mendeley_public_dataset"
    assert archive.license_spdx == "CC-BY-4.0"
    assert archive.commercial_use is True
    assert archive.redistribution == "attribution"
    assert len(manifest.entries) == 296
    assert {entry.bucket for entry in manifest.entries} == {"pvqd_rated_natural_speech"}
    assert [entry.source_name for entry in manifest.entries[:3]] == [
        "BL01 ENSS.wav",
        "BL02 ENSS.wav",
        "BL03 ENSS.wav",
    ]
    assert manifest.entries[-1].entry_id == "pvqd-st2004-enss"
    assert manifest.entries[-1].source_name == "SJ2004_ENSS.wav"
    assert manifest.entries[-1].reference_source is not None
    assert manifest.entries[-1].reference_source["rating_file_id"] == "ST2004"

    for entry in manifest.entries:
        assert {"pvqd", "natural_speech", "human_rated", "connected_speech"} <= set(entry.tags)
        assert entry.license_note == "PVQD CC-BY-4.0; attribution required"
        assert entry.reference_source is not None
        assert entry.reference_source["kind"] == "mendeley_public_file"
        assert entry.reference_source["dataset_doi"] == "10.17632/9dz247gnyb.4"
        assert entry.reference_source["dataset_version"] == 4
        assert entry.reference_source["file_id"]
        assert entry.reference_source["sha256"]
        assert entry.reference_source["size_bytes"]
        assert entry.reference_source["rating_file_id"]
        assert entry.reference_source["rating_schema_version"] == "pvqd-human-ratings-v1"
        boundary = str(entry.reference_source["validation_boundary"])
        assert "published human CAPE-V/GRBAS ratings" in boundary
        assert "not perceived gender" in boundary
        assert "diagnostic" in boundary
        assert "clinical" in boundary


def test_public_open_contains_only_permissive_archives() -> None:
    manifest = suites.get_suite_manifest("public-open")

    assert manifest.entries
    assert {entry.archive_key for entry in manifest.entries} <= set(manifest.archives)
    assert all(spec.commercial_use is True for spec in manifest.archives.values())
    assert all(
        spec.redistribution in {"free", "attribution"} for spec in manifest.archives.values()
    )


@pytest.mark.parametrize("subset", ["smoke", "robustness"])
def test_manifest_for_subset_rejects_public_only_subset_for_non_public_suite(
    subset: str,
) -> None:
    with pytest.raises(
        ValueError,
        match=f"Subset '{subset}' is only defined for the public-seed suite",
    ):
        suites.manifest_for_subset("sustained-vowel", subset)


def test_manifest_for_subset_reports_missing_robustness_entries(
    monkeypatch,
) -> None:
    monkeypatch.setattr(suites, "PUBLIC_ROBUSTNESS_ENTRY_IDS", ("missing-entry",))

    with pytest.raises(
        ValueError,
        match="Subset 'robustness' references missing public-seed entries: missing-entry",
    ):
        suites.manifest_for_subset("public-seed", "robustness")


def test_load_private_manifest_requires_local_file(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(manifest_private_local, "PRIVATE_LOCAL_DIR", tmp_path / "private_local")

    with pytest.raises(FileNotFoundError, match="Private-local benchmark suite is not configured"):
        manifest_private_local.load_manifest()


def test_load_private_manifest_reads_suite_manifest(monkeypatch, tmp_path: Path) -> None:
    private_dir = tmp_path / "private_local"
    manifest_path = private_dir / "manifest.json"
    monkeypatch.setattr(manifest_private_local, "PRIVATE_LOCAL_DIR", private_dir)
    _write_private_manifest(manifest_path)

    manifest = manifest_private_local.load_manifest()

    assert manifest.name == "private-local"
    assert manifest.version == "v1"
    assert manifest.archive("session_pack").format == "zip"
    assert [entry.entry_id for entry in manifest.entries] == ["speaker-001-neutral"]


def test_load_private_manifest_reads_protocol_v1_example() -> None:
    manifest = manifest_private_local.load_manifest(
        Path("benchmarks/private_local/manifest.example.json")
    )

    assert manifest.entries[0].stage == "pre"
    assert manifest.entries[0].speaker_profile_id == "speaker-001"
    assert manifest.entries[0].recording_conditions == {
        "distance_cm": 20,
        "microphone": "same headset",
        "room": "quiet room",
    }


def test_load_private_manifest_protocol_v1_requires_stage(
    monkeypatch,
    tmp_path: Path,
) -> None:
    private_dir = tmp_path / "private_local"
    manifest_path = private_dir / "manifest.json"
    monkeypatch.setattr(manifest_private_local, "PRIVATE_LOCAL_DIR", private_dir)
    _write_private_manifest(manifest_path)

    payload = json.loads(manifest_path.read_text())
    payload["protocol"] = "v1"
    payload["entries"][0]["speaker_profile_id"] = "speaker-001"
    payload["entries"][0]["recording_conditions"] = {"room": "quiet"}
    manifest_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")

    with pytest.raises(ValueError, match="missing required field\\(s\\): stage"):
        manifest_private_local.load_manifest()


def test_load_private_manifest_rejects_invalid_archive_format(
    monkeypatch,
    tmp_path: Path,
) -> None:
    private_dir = tmp_path / "private_local"
    manifest_path = private_dir / "manifest.json"
    monkeypatch.setattr(manifest_private_local, "PRIVATE_LOCAL_DIR", private_dir)
    _write_private_manifest(manifest_path)

    payload = json.loads(manifest_path.read_text())
    payload["archives"]["session_pack"]["format"] = "rar"
    manifest_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")

    with pytest.raises(ValueError, match="unsupported format"):
        manifest_private_local.load_manifest()


def test_baseline_dir_routes_private_local_to_private_root(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(suites, "PRIVATE_LOCAL_DIR", tmp_path / "private_local")

    assert compare.baseline_dir("private-v1", "private-local") == (
        tmp_path / "private_local" / "baselines" / "private-v1"
    )


def test_baseline_root_rejects_unknown_suite() -> None:
    with pytest.raises(ValueError, match="Unsupported benchmark suite"):
        suites.baseline_root("typo-suite")


def test_registry_key_keeps_the_bare_suite_name_for_corridor_off() -> None:
    # Every historical registry entry and baseline bundle keeps its identity.
    assert suites.registry_key("sustained-vowel") == "sustained-vowel"
    assert suites.registry_key("sustained-vowel", corridor="off") == "sustained-vowel"


def test_registry_key_namespaces_the_corridor_on_leg() -> None:
    assert suites.registry_key("sustained-vowel", corridor="on") == "sustained-vowel:corridor-on"
    assert suites.registry_key("public-seed", corridor="on") == "public-seed:corridor-on"


def test_registry_key_rejects_unknown_corridor_modes() -> None:
    with pytest.raises(ValueError, match="Unsupported corridor mode: sideways"):
        suites.registry_key("sustained-vowel", corridor="sideways")


@pytest.mark.parametrize("corridor", ["off", "on"])
def test_parse_registry_key_inverts_registry_key(corridor: str) -> None:
    key = suites.registry_key("sustained-vowel", corridor=corridor)

    assert suites.parse_registry_key(key) == ("sustained-vowel", corridor)


@pytest.mark.parametrize(
    "key",
    ["sustained-vowel:corridor-off", "sustained-vowel:smoke", "typo-suite:corridor-on"],
)
def test_parse_registry_key_rejects_unknown_suites_and_suffixes(key: str) -> None:
    with pytest.raises(ValueError, match="Unsupported benchmark suite"):
        suites.parse_registry_key(key)


def test_latest_blessed_baseline_returns_none_for_an_unblessed_corridor_leg(
    monkeypatch,
    tmp_path: Path,
) -> None:
    # Uses a fixture registry rather than the committed one: asserting against
    # production would turn the intended follow-up (blessing a corridor-on
    # baseline) into a spurious test failure.
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"gold-standard": "gold-standard-v0.5-clean-provenance"}))
    monkeypatch.setattr(suites, "REGISTRY_PATH", registry)

    assert suites.latest_blessed_baseline("gold-standard", corridor="on") is None
    assert suites.latest_blessed_baseline("gold-standard") == "gold-standard-v0.5-clean-provenance"


def test_history_suite_name_tags_the_corridor_on_leg() -> None:
    assert suites.history_suite_name("public-seed", "all") == "public-seed"
    assert suites.history_suite_name("public-seed", "smoke") == "public-seed:smoke"
    assert (
        suites.history_suite_name("public-seed", "all", corridor="on") == "public-seed:corridor-on"
    )
    assert (
        suites.history_suite_name("public-seed", "smoke", corridor="on")
        == "public-seed:smoke:corridor-on"
    )


def test_corridor_choices_are_off_and_on() -> None:
    assert suites.corridor_choices() == ("off", "on")
