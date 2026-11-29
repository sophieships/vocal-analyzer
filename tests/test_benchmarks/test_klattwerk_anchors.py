from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from benchmarks import download, normalize, validation_report
from benchmarks.suites import get_suite_manifest, manifest_for_subset
from benchmarks.validation import klattwerk_anchors as anchors
from benchmarks.validation.synthetic_formants import provenance_path
from vocal_analyzer.benchmark_reader.findings import expected_value_findings
from vocal_analyzer.benchmark_reader.models import BenchmarkResultRow
from vocal_analyzer.benchmark_reader.relations import relation_checks
from vocal_analyzer.benchmark_reader.tolerances import comparison_tolerances


def test_missing_instrument_refuses_suite(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(anchors, "find_spec", lambda name: None)
    with pytest.raises(RuntimeError, match="klattwerk not installed: uv sync --group anchors"):
        get_suite_manifest("klattwerk-anchors")


@pytest.mark.parametrize(
    ("version", "direct_url", "message"),
    [
        ("0.1.0", None, "klattwerk 0.2.1 required"),
        (anchors.VERSION, None, "klattwerk Git revision"),
        (anchors.VERSION, "{}", "klattwerk Git revision"),
        (anchors.VERSION, '{"vcs_info":{"commit_id":"other"}}', "klattwerk Git revision"),
    ],
)
def test_instrument_identity_refuses_unpinned_install(
    monkeypatch: pytest.MonkeyPatch, version: str, direct_url: str | None, message: str
) -> None:
    instrument = pytest.importorskip("klattwerk")
    monkeypatch.setattr(instrument, "__version__", version)
    monkeypatch.setattr(
        anchors, "distribution", lambda name: SimpleNamespace(read_text=lambda file: direct_url)
    )
    with pytest.raises(RuntimeError, match=message):
        anchors.require_klattwerk()


@pytest.mark.parametrize(
    "f1, f0, safe", [(249, 90, False), (250, 90, True), (499, 200, False), (500, 200, True)]
)
def test_safe_domain_boundary(f1: float, f0: float, safe: bool) -> None:
    assert anchors.safe_domain(f1, f0) is safe


def test_catalog_covers_back_vowels_and_matching_front_controls() -> None:
    pytest.importorskip("klattwerk")
    from klattwerk.spec.loader import load_voice_spec

    manifest = get_suite_manifest("klattwerk-anchors")
    assert {row.entry_id for row in manifest.entries} == {row.entry_id for row in anchors.anchors()}
    for row in anchors.anchors():
        document = load_voice_spec(json.dumps(anchors.build_spec(row)))
        assert document.tract.oral_formants[3].frequency_hz.values[0] == row.formants_hz[3]
        assert ("safe_domain" in row.tags) == row.safe_domain
    smoke = manifest_for_subset("klattwerk-anchors", "smoke")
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
    provenance_path(destination).write_text("{malformed")
    download.materialize_entry(manifest, entry, force=True)
    assert destination.read_bytes() == original
    assert json.loads(provenance_path(destination).read_text()) == provenance
    destination.write_bytes(b"corrupt")
    download.materialize_entry(manifest, entry)
    assert destination.read_bytes() == original
    monkeypatch.setattr(normalize, "NORMALIZED_DIR", tmp_path / "normalized")
    normalized = normalize.normalize_entry(manifest, entry, destination)
    normalized_provenance = json.loads(provenance_path(normalized).read_text())
    normalization = normalized_provenance.pop("normalization")
    assert normalized_provenance == provenance
    assert normalization["raw_sha256"] == hashlib.sha256(original).hexdigest()
    assert normalization["sha256"] == hashlib.sha256(normalized.read_bytes()).hexdigest()


def test_normalized_anchor_cache_preserves_analysis_metadata_and_repairs_stale_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("klattwerk")
    from vocal_analyzer.engine.audio import load_audio, validate_audio

    manifest = manifest_for_subset("klattwerk-anchors", "smoke")
    entry = manifest.entries[0]
    raw = tmp_path / entry.source_name
    monkeypatch.setattr(download, "_raw_entry_path", lambda manifest, entry: raw)
    monkeypatch.setattr(normalize, "NORMALIZED_DIR", tmp_path / "normalized")
    download.materialize_entry(manifest, entry)
    normalized = normalize.normalize_entry(manifest, entry, raw)
    os.utime(normalized, (1_600_000_000, 1_600_000_000))
    first_info = validate_audio(load_audio(normalized), normalized).to_dict()
    original = normalized.read_bytes()
    download.materialize_entry(manifest, entry, force=True)
    normalize.normalize_entry(manifest, entry, raw)
    assert validate_audio(load_audio(normalized), normalized).to_dict() == first_info

    stale = json.loads(provenance_path(normalized).read_text())
    stale["reference_source"]["spec_sha256"] = "stale"
    provenance_path(normalized).write_text(json.dumps(stale))
    normalize.normalize_entry(manifest, entry, raw)
    assert normalized.stat().st_mtime != 1_600_000_000
    assert (
        json.loads(provenance_path(normalized).read_text())["reference_source"]
        == (json.loads(provenance_path(raw).read_text())["reference_source"])
    )
    normalized.write_bytes(b"corrupt")
    normalize.normalize_entry(manifest, entry, raw)
    assert normalized.read_bytes() == original

    sound = load_audio(raw)
    sound.scale_peak(0.25)
    sound.save(str(raw), normalize.parselmouth.SoundFileFormat.WAV)
    normalize.normalize_entry(manifest, entry, raw)
    assert normalized.read_bytes() != original
    updated = json.loads(provenance_path(normalized).read_text())["normalization"]
    assert updated["raw_sha256"] == hashlib.sha256(raw.read_bytes()).hexdigest()
    assert updated["sha256"] == hashlib.sha256(normalized.read_bytes()).hexdigest()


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
        "result": {"formants": {"f1_median": 1000, "f2_median": 1200, "f4_median": 5000}},
    }


def test_exact_target_criteria_and_relations_warn_for_stress() -> None:
    tolerances = comparison_tolerances("klattwerk-anchors")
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


def test_comparison_and_report_preserve_safe_stress_and_diagnostic_results() -> None:
    rows = [_row("u", stress=stress) for stress in (False, True)]
    aggregate = validation_report._expected_value_aggregate(rows, "klattwerk-anchors")
    f1 = aggregate["metrics"]["formants.f1_median"]
    assert f1["fail_count"] == f1["warn_count"] == 1
    assert f1["expected_count"] == f1["measured_count"] == 2
    assert f1["mae"] == 600
    for domain, row in zip(("safe", "stress"), rows, strict=True):
        failures, warnings = expected_value_findings(
            row, comparison_tolerances("klattwerk-anchors")
        )
        group = aggregate["domains"][domain]
        assert group["row_count"] == 1
        metric = group["metrics"]["formants.f1_median"]
        assert metric["expected_count"] == metric["measured_count"] == 1
        assert metric["fail_count"] == len(failures)
        assert metric["warn_count"] == len(warnings)
        assert metric["mae"] == 600
        f4 = group["metrics"]["formants.f4_median"]
        assert f4["measured_count"] == f4["unchecked_count"] == 1
        assert f4["pass_count"] == f4["fail_count"] == f4["warn_count"] == 0
        assert f4["mae"] == 1500
        assert [finding["metric"] for finding in failures + warnings] == ["formants.f1_median"]

    rows[0]["result"]["formants"] = {}
    rows[1]["result"]["formants"] = {}
    aggregate = validation_report._expected_value_aggregate(rows, "klattwerk-anchors")
    f1 = aggregate["metrics"]["formants.f1_median"]
    assert f1["missing_count"] == 2
    assert f1["fail_count"] == f1["warn_count"] == 1
    f4 = aggregate["metrics"]["formants.f4_median"]
    assert f4["missing_count"] == 2
    assert f4["fail_count"] == f4["warn_count"] == 0
