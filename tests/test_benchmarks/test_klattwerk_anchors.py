from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from benchmarks import download, normalize
from benchmarks.compare import _comparison_tolerances, expected_value_findings, relation_checks
from benchmarks.models import BenchmarkResultRow
from benchmarks.suites import get_suite_manifest, manifest_for_subset
from benchmarks.validation import klattwerk_anchors as anchors
from benchmarks.validation.synthetic_formants import provenance_path


def test_missing_instrument_refuses_suite(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(anchors, "find_spec", lambda name: None)
    with pytest.raises(RuntimeError, match="klattwerk not installed: uv sync --group anchors"):
        get_suite_manifest("klattwerk-anchors")


def test_catalogue_covers_back_vowels_and_matching_front_controls() -> None:
    pytest.importorskip("klattwerk")
    from klattwerk.spec.loader import load_voice_spec

    manifest = get_suite_manifest("klattwerk-anchors")
    assert len({row.entry_id for row in manifest.entries}) == 96
    for row in anchors.anchors():
        document = load_voice_spec(json.dumps(anchors.build_spec(row)))
        assert document.tract.oral_formants[3].frequency_hz.values[0] == row.formants_hz[3]
        assert row.safe_domain == (row.formants_hz[0] >= max(250, 2.5 * row.f0_hz))
        assert ("safe_domain" in row.tags) == row.safe_domain
    smoke = manifest_for_subset("klattwerk-anchors", "smoke")
    assert len(smoke.entries) == 6
    assert all("back_vowel" in row.tags for row in smoke.entries)
    assert {"safe_domain", "stress"} <= {tag for row in smoke.entries for tag in row.tags}


def test_dispatch_rerenders_identical_bytes_and_repairs_corrupt_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("klattwerk")
    manifest = manifest_for_subset("klattwerk-anchors", "smoke")
    entry = manifest.entries[0]
    destination = tmp_path / entry.source_name
    monkeypatch.setattr(download, "_raw_entry_path", lambda manifest, entry: destination)
    download.materialize_entry(manifest, entry)
    original = destination.read_bytes()
    provenance = json.loads(provenance_path(destination).read_text())
    assert provenance["audio"]["sha256"] == hashlib.sha256(original).hexdigest()
    assert provenance["reference_source"]["spec_sha256"] == entry.reference_source["spec_sha256"]
    assert provenance["reference_source"]["validation_boundary"]
    download.materialize_entry(manifest, entry, force=True)
    assert destination.read_bytes() == original
    destination.write_bytes(b"corrupt")
    download.materialize_entry(manifest, entry)
    assert destination.read_bytes() == original
    monkeypatch.setattr(normalize, "NORMALIZED_DIR", tmp_path / "normalized")
    normalized = normalize.normalize_entry(manifest, entry, destination)
    assert json.loads(provenance_path(normalized).read_text()) == provenance


def _row(vowel: str, *, stress: bool) -> BenchmarkResultRow:
    return {  # type: ignore[typeddict-item]
        "entry_id": f"anchor-{vowel}",
        "dataset": "klattwerk_anchors",
        "metadata": {
            "tags": ["stress" if stress else "safe_domain"],
            "relation_group": "klattwerk-masc-120",
            "relation_role": vowel,
            "expected_values": {"formants": {"f1_median": 400, "f4_median": 3500}},
        },
        "result": {"formants": {"f1_median": 1000, "f2_median": 1200}},
    }


def test_exact_target_criteria_and_relations_warn_for_stress() -> None:
    pytest.importorskip("klattwerk")
    tolerances = _comparison_tolerances("klattwerk-anchors")
    for stress in (False, True):
        failures, warnings = expected_value_findings(_row("u", stress=stress), tolerances)
        selected = warnings if stress else failures
        assert len(selected) == 1
        assert selected[0]["metric"] == "formants.f1_median"
        assert selected[0]["allowed"] == 80
        assert not (failures if stress else warnings)
        relations = relation_checks([_row(vowel, stress=stress) for vowel in ("a", "i", "u")])
        assert len(relations) == 3
        assert all(row["severity"] == ("warn" if stress else "fail") for row in relations)
