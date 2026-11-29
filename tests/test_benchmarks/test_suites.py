from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from benchmarks import manifest_private_local, suites
from benchmarks.models import suite_lane
from vocal_analyzer.benchmark_reader import baselines
from vocal_analyzer.benchmark_reader.baselines import baseline_dir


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


def test_suite_lane_classification(tmp_path: Path) -> None:
    manifest_path = tmp_path / "private" / "manifest.json"
    _write_private_manifest(manifest_path)
    private = manifest_private_local.load_manifest(manifest_path)

    def lane(suite_name: str) -> str:
        return suite_lane(suite_name, suites.get_suite_manifest(suite_name))

    assert lane("public-seed") == "public-extended"
    assert lane("public-open") == "public-open"
    assert lane("sustained-vowel") == "public-open"
    assert lane("gold-standard") == "gold-standard"
    assert lane("pvqd-pilot") == "gold-standard"
    assert suite_lane("private-local", private) == "private-local"


def test_ptdb_pitch_anchor_is_balanced_across_speakers_and_sexes() -> None:
    manifest = suites.get_suite_manifest("gold-standard")
    entries = [entry for entry in manifest.entries if entry.dataset == "ptdb_tug"]
    per_speaker = Counter(entry.speaker_id for entry in entries)

    assert entries
    assert len(set(per_speaker.values())) == 1
    assert sum(speaker.startswith("F") for speaker in per_speaker) == sum(
        speaker.startswith("M") for speaker in per_speaker
    )


def test_gold_standard_expected_values_cite_a_scoped_reference() -> None:
    manifest = suites.get_suite_manifest("gold-standard")

    for entry in manifest.entries:
        if entry.expected_values is None:
            continue
        assert entry.reference_source is not None, entry.entry_id
        assert entry.reference_source["validation_boundary"], entry.entry_id


def test_voice_quality_relation_groups_hold_clean_breathy_and_rough_roles() -> None:
    manifest = suites.get_suite_manifest("gold-standard")
    roles: dict[str, list[str]] = {}
    for entry in manifest.entries:
        if entry.dataset == "synthetic_voice_quality":
            assert entry.relation_group is not None
            assert entry.relation_role is not None
            roles.setdefault(entry.relation_group, []).append(entry.relation_role)

    assert roles
    assert all(sorted(group) == ["breathy", "clean", "rough"] for group in roles.values())


def test_pvqd_entries_pin_download_digest_and_rating_join() -> None:
    manifest = suites.get_suite_manifest("pvqd-pilot")

    assert manifest.entries
    for entry in manifest.entries:
        reference = entry.reference_source
        assert reference is not None, entry.entry_id
        assert isinstance(reference["sha256"], str), entry.entry_id
        assert isinstance(reference["size_bytes"], int), entry.entry_id
        assert reference["rating_file_id"], entry.entry_id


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
    monkeypatch.setattr(baselines, "PRIVATE_LOCAL_DIR", tmp_path / "private_local")

    assert baseline_dir("private-v1", "private-local") == (
        tmp_path / "private_local" / "baselines" / "private-v1"
    )


def test_baseline_root_rejects_unknown_suite() -> None:
    with pytest.raises(ValueError, match="Unsupported benchmark suite"):
        baselines.baseline_root("typo-suite")


def test_registry_key_keeps_the_bare_suite_name_for_corridor_off() -> None:
    # Every historical registry entry and baseline bundle keeps its identity.
    assert baselines.registry_key("sustained-vowel") == "sustained-vowel"
    assert baselines.registry_key("sustained-vowel", corridor="off") == "sustained-vowel"


def test_registry_key_namespaces_the_corridor_on_leg() -> None:
    assert baselines.registry_key("sustained-vowel", corridor="on") == "sustained-vowel:corridor-on"
    assert baselines.registry_key("public-seed", corridor="on") == "public-seed:corridor-on"


def test_registry_key_rejects_unknown_corridor_modes() -> None:
    with pytest.raises(ValueError, match="Unsupported corridor mode: sideways"):
        baselines.registry_key("sustained-vowel", corridor="sideways")


@pytest.mark.parametrize("corridor", ["off", "on"])
def test_parse_registry_key_inverts_registry_key(corridor: str) -> None:
    key = baselines.registry_key("sustained-vowel", corridor=corridor)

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
    monkeypatch.setattr(baselines, "REGISTRY_PATH", registry)

    assert baselines.latest_blessed_baseline("gold-standard", corridor="on") is None
    assert (
        baselines.latest_blessed_baseline("gold-standard") == "gold-standard-v0.5-clean-provenance"
    )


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
