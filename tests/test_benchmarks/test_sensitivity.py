from __future__ import annotations

import hashlib
import json
import multiprocessing
import sys
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from benchmarks.sensitivity_report import pair_metrics, summarize
from benchmarks.validation.klattwerk_anchors import REVISION, anchors


def test_row_dispatch_crosses_process_boundary_without_acoustic_measurement(tmp_path: Path) -> None:
    pytest.importorskip("klattwerk_analysis")
    from benchmarks.manifest_klattwerk_anchors import build_manifest
    from benchmarks.sensitivity import measure_row

    row = {
        "entry_id": "missing-saved-input",
        "population": "existing-anchor",
        "raw_path": str(tmp_path / "absent.wav"),
        "spec_sha256": "mock-spec",
    }
    filters = {"mock-spec": {"path": "saved-filter.json", "sha256": "mock-filter"}}
    worker = partial(
        measure_row, output=tmp_path, manifest=build_manifest(), filters=filters, descriptors={}
    )
    with ProcessPoolExecutor(
        max_workers=1, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        (result,) = pool.map(worker, [row])

    assert result["entry_id"] == row["entry_id"]
    assert result["failures"]["saved_input"]["error_type"] == "FileNotFoundError"
    assert result["qualification"]["filter"] == filters["mock-spec"]
    assert (tmp_path / "rows" / row["entry_id"] / "row.json").is_file()


def test_family_seed_preserves_source_while_scaling_all_sections(tmp_path: Path) -> None:
    pytest.importorskip("klattwerk")
    from benchmarks.manifest_sensitivity import development_manifest, registered_manifest
    from benchmarks.reporting import write_json

    _, rows, _ = development_manifest()
    plan = tmp_path / "plan.json"
    write_json(
        plan,
        {
            "klattwerk_revision": REVISION,
            "counts": {"families": 12, "primary": 372, "repeated_identity": 36},
            "rows": rows,
        },
    )
    _, registered, _ = registered_manifest(plan)
    bases = {f"a1-dev-{a.tract}-{a.vowel}": a for a in anchors() if a.f0_hz == 120}
    sources, renders = {}, {}
    for row in registered:
        base = bases[row["family"]]
        spec = row["resolved_spec"]
        assert spec["render"]["seed"] == int.from_bytes(
            hashlib.sha256(row["family"].encode()).digest()[:4]
        )
        sections = spec["tract"]["oral_formants"]
        for field, nominal in (
            ("frequency_hz", base.formants_hz),
            ("bandwidth_hz", base.bandwidths_hz),
        ):
            expected = [value * row["scale"] for value in nominal]
            assert [section[field]["points"][0][1] for section in sections] == expected
        assert spec["source"] == sources.setdefault((row["family"], row["f0_hz"]), spec["source"])
        assert spec["render"] == renders.setdefault(row["family"], spec["render"])


def test_peaks_use_plateau_midpoint_and_absolute_half_power_crossings() -> None:
    pytest.importorskip("scipy")
    from benchmarks.validation.klattwerk_reference import peak_diagnostics

    frequency = np.arange(50.0, 120.0, 10.0)
    level = np.array([-10.0, -4.0, 0.0, 0.0, -4.0, -1.0, 0.0])
    (peak,) = peak_diagnostics(frequency, level)
    half = 10 * np.log10(2)
    assert peak["frequency_hz"] == 70
    assert peak["crossings"]["left"]["frequency_hz"] == pytest.approx(70 - 10 * half / 4)
    assert peak["crossings"]["right"]["frequency_hz"] == pytest.approx(80 + 10 * half / 4)
    (missing,) = peak_diagnostics(frequency[:4], np.array([-1.0, 0.0, -1.0, -2.0]))
    assert missing["width_hz"] is None
    assert missing["missing_sides"] == ["left", "right"]


def test_assignments_keep_cardinalities_and_exact_ties_without_relabeling() -> None:
    pytest.importorskip("scipy")
    from benchmarks.validation.klattwerk_reference import ordered_assignments

    poles = [500.0, 1500.0, 2500.0, 3500.0, 4500.0]
    result = ordered_assignments(poles, poles)["cardinalities"]
    assert result["1"]["margin_hz"] == 0
    assert result["5"]["best"]["signed_residuals_hz"] == [0.0] * 5
    assert result["5"]["second"] is None
    assert result["5"]["margin_hz"] is None
    reversed_slots = ordered_assignments([1500.0, 500.0, None, None, None], poles)
    assert reversed_slots["cardinalities"]["2"]["state"] == "unresolved"
    assert reversed_slots["cardinalities"]["1"]["best"]["slots"] == [1]


def test_recovery_retains_support_changes_and_zero_missing_denominators() -> None:
    base = {
        "medians_hz": {"f1": 500.0, "f2": 1500.0, "f3": 2500.0, "f4": 3500.0},
        "formant_dispersion_hz": 1000.0,
        "ceiling_hz": 5500.0,
        "median_f0_hz": 165.0,
    }
    scaled = {
        **base,
        "medians_hz": {k: v * 1.17 for k, v in base["medians_hz"].items()},
        "formant_dispersion_hz": 1170.0,
    }
    pair = pair_metrics(base, scaled, 1.17)
    assert pair["definitions"]["available-free"]["relative_recovery_error"] == pytest.approx(0)
    assert pair["definitions"]["available-free"]["support_stratum"] == "full-support"
    scaled["medians_hz"]["f4"] = None
    changed = pair_metrics(base, scaled, 1.17)["definitions"]["available-free"]
    assert changed["support_stratum"] == "changed-support"
    zero = {**base, "medians_hz": dict.fromkeys(base["medians_hz"], 500.0)}
    assert (
        pair_metrics(zero, scaled, 1.17)["definitions"]["f123-free"]["denominator_status"] == "zero"
    )
    assert pair_metrics(None, scaled, 1.17)["state"] == "unavailable"


def test_crops_preserve_native_samples_and_checker_configuration(
    tmp_path: Path, monkeypatch
) -> None:
    checker = pytest.importorskip("klattwerk_analysis")
    from klattwerk_analysis.formants import FormantsResult
    from klattwerk_analysis.result import inconclusive

    from benchmarks.validation import klattwerk_reference as reference

    samples = np.arange(57600, dtype=float) / 57600
    sound = SimpleNamespace(
        n_channels=1, sampling_frequency=48000, n_samples=57600, values=samples[np.newaxis, :]
    )
    monkeypatch.setattr(reference.parselmouth, "Sound", lambda path: sound)
    seen = []

    def estimate(crop, rate, **kwargs):
        seen.append((crop.copy(), rate, kwargs))
        slots = tuple(inconclusive("hz", "test", "missing") for _ in range(5))
        return FormantsResult(slots, slots, "inconclusive", {})

    monkeypatch.setattr(checker, "estimate_formants", estimate)
    path = tmp_path / "placeholder.wav"
    path.write_bytes(b"placeholder")
    row = reference.crop_diagnostics(path, "raw", [500.0, 1500.0, 2500.0, 3500.0, 4500.0])
    crop, rate, settings = seen[0]
    np.testing.assert_array_equal(crop, samples[9600:48000])
    assert rate == 48000
    assert settings == {"n_formants": 5, "ceiling_hz": 6500.0, "f0_hz": None}
    assert row["input"]["crop_sha256"] == hashlib.sha256(crop.astype("<f8").tobytes()).hexdigest()
    assert row["nominal_slot_signed_error_hz"] == [None] * 5
    assert row["uncertainty_status"] == "unavailable"


def test_coefficient_inversion_recovers_declared_poles() -> None:
    pytest.importorskip("klattwerk")
    from benchmarks.validation.klattwerk_reference import filter_diagnostics

    poles = [500.0, 1500.0, 2500.0, 3500.0, 4500.0]
    bandwidths = [60.0, 90.0, 150.0, 200.0, 250.0]
    result = filter_diagnostics(poles, bandwidths, 120.0)
    assert max(abs(s["frequency_residual_hz"]) for s in result["sections"]) < 1e-9
    assert max(abs(s["bandwidth_residual_hz"]) for s in result["sections"]) < 1e-9


def test_registry_mismatch_stops_before_loading_measurement_inputs(
    tmp_path: Path, monkeypatch
) -> None:
    pytest.importorskip("klattwerk_analysis")
    from benchmarks import sensitivity

    registry = tmp_path / "registry.json"
    registry.write_text(
        json.dumps({"published_review": "https://example.test/review", "identity": {}})
    )
    monkeypatch.setattr(sensitivity, "executable_identity", lambda: {"changed": True})
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sensitivity",
            "--registry",
            str(registry),
            "--plan",
            str(tmp_path / "absent-plan.json"),
            "--anchor-inputs",
            str(tmp_path / "absent-inputs.json"),
            "--output",
            str(tmp_path / "run"),
        ],
    )
    with pytest.raises(ValueError, match="differs from published registry"):
        sensitivity.main()
    assert not (tmp_path / "run").exists()


@pytest.mark.parametrize("population", ["development", "existing-anchor"])
@pytest.mark.parametrize("filter_failed", [False, True])
def test_early_row_failure_retains_precomputed_filter(
    tmp_path: Path, monkeypatch, population: str, filter_failed: bool
) -> None:
    pytest.importorskip("klattwerk_analysis")
    from benchmarks import sensitivity
    from benchmarks.manifest_klattwerk_anchors import build_manifest

    manifest = build_manifest()
    row = {
        "entry_id": manifest.entries[0].entry_id,
        "population": population,
        "spec_sha256": "mock-spec",
        "raw_path": str(tmp_path / "missing.wav"),
    }
    record = (
        {"error_type": "ValueError", "error": "mock filter failure"}
        if filter_failed
        else {"path": "filter.json", "sha256": "filter-hash"}
    )

    def fail_render(*args, **kwargs):
        raise RuntimeError("mock render failure")

    monkeypatch.setattr(sensitivity, "materialize_entry", fail_render)
    result = sensitivity.measure_row(
        row, tmp_path, manifest, {"mock-spec": record}, {a.entry_id: a for a in anchors()}
    )
    stage = "materialization" if population == "development" else "saved_input"
    assert stage in result["failures"]
    assert result["failures" if filter_failed else "qualification"]["filter"] == record
    assert json.loads((tmp_path / "rows" / row["entry_id"] / "row.json").read_text()) == result


def test_failed_pairs_retain_family_counts_for_every_definition_and_formant() -> None:
    from benchmarks.manifest_sensitivity import F0_SWEEP, SCALE_F0, SCALES
    from benchmarks.repeatability import DEFINITIONS

    measured = {
        "medians_hz": dict(zip(("f1", "f2", "f3", "f4"), (500, 1500, 2500, 3500), strict=True)),
        "formant_dispersion_hz": 1000,
        "nominal_errors_hz": dict.fromkeys(("f1", "f2", "f3", "f4"), 999),
        "definitions": {"stale": "discard"},
        "ceiling_hz": 5500,
        "median_f0_hz": 165,
    }
    entries = []
    recipes = [("f0-sweep", f0, 1.0) for f0 in F0_SWEEP]
    recipes += [("filter-scale", f0, scale) for f0 in SCALE_F0 for scale in SCALES]
    sections = [{"frequency_hz": {"points": [[0, f]]}} for f in (500, 1500, 2500, 3500, 4500)]
    for family in ("failed", "partial", "available"):
        for i, (lane, f0, scale) in enumerate(recipes):
            entries.append(
                {
                    "entry_id": f"{family}-{i}",
                    "population": "development",
                    "family": family,
                    "lane": lane,
                    "f0_hz": f0,
                    "scale": scale,
                    "safe_domain": f0 < 180,
                    "spec_sha256": f"mock-{i}",
                    "resolved_spec": {"tract": {"oral_formants": sections}},
                    "qualification": {},
                    "failures": {},
                    "values": {
                        "native": None
                        if family == "failed" or (family == "partial" and i == 0)
                        else measured
                    },
                }
            )
    result = summarize(entries)
    assert result["unavailable_pairs"] == 31
    nominal = [s for s in result["nominal_error_summaries"] if s["analysis_lane"] == "native"]
    assert all(s["signed_hz"]["families"]["available"]["mean"] == 0 for s in nominal)
    for definition in (*DEFINITIONS, "f1", "f2", "f3", "f4"):
        missing = [
            s
            for s in result["family_summaries"]
            if s["definition"] == definition and s["support_stratum"] == "unavailable"
        ]
        for family, expected in (("failed", 30), ("partial", 1)):
            for metric in ("delta_hz", "absolute_delta_hz", "ratio", "relative_recovery_error"):
                counts = [
                    s["metrics"][metric]["families"][family]
                    for s in missing
                    if family in s["metrics"][metric]["families"]
                ]
                assert sum(c["unavailable"] for c in counts) == expected
                assert all(c["n"] == 0 for c in counts)
        assert all(
            s["metrics"]["delta_hz"]["equal_family_mean_distribution"]["n"] == 0 for s in missing
        )
    available = [s for s in result["family_summaries"] if s["support_stratum"] == "full-support"]
    assert all(
        s["metrics"]["delta_hz"]["equal_family_mean_distribution"]["mean"] == 0 for s in available
    )


@pytest.mark.parametrize(
    "defect, message",
    [
        (None, None),
        ("empty", "every declared lane"),
        ("unknown", "unknown lanes"),
        ("duplicate", "duplicate or unknown lanes"),
        ("repeated", "Duplicate external lane"),
        ("no-failure", "explicit failure"),
        ("unknown-failure", "explicit failure"),
        ("unavailable-value", "unavailable lane"),
        ("wrong-input", "different input"),
    ],
)
def test_external_join_requires_registered_lanes_and_explicit_failures(
    monkeypatch, defect, message
) -> None:
    pytest.importorskip("klattwerk_analysis")
    from benchmarks import sensitivity

    inventory = sensitivity.external_lane_inventory(
        {
            "external_lanes": {
                "external": {"status": "unavailable", "reason": "frozen missing runtime"},
            }
        }
    )
    entries = [
        {
            "entry_id": str(i),
            "population": "development",
            "values": {},
            "failures": {},
            "normalized_sha256": "input-hash",
        }
        for i in range(372)
    ]
    external = {
        "metadata": {"analysis_lanes": ["external"]},
        "entries": [
            {
                "entry_id": str(i),
                "values": {"external": None},
                "failures": {
                    "external": {"error_type": "Unavailable", "error": "frozen missing runtime"}
                },
            }
            for i in range(372)
        ],
    }
    monkeypatch.setattr(sensitivity, "add_nominal_errors", lambda row: None)
    if defect == "empty":
        for row in external["entries"]:
            row.update(values={}, failures={})
    elif defect == "unknown":
        external["metadata"]["analysis_lanes"] = ["unknown"]
    elif defect == "duplicate":
        external["metadata"]["analysis_lanes"].append("external")
    elif defect == "repeated":
        entries[0]["values"]["external"] = None
    elif defect == "no-failure":
        external["entries"][0]["failures"] = {}
    elif defect == "unknown-failure":
        external["entries"][0]["failures"]["unknown"] = {"error_type": "Error", "error": "unknown"}
    elif defect in ("unavailable-value", "wrong-input"):
        external["entries"][0].update(
            values={"external": {"audio_sha256": "different"}}, failures={}
        )
        if defect == "wrong-input":
            inventory["external"]["status"] = "available"
    before = deepcopy(entries)
    if defect:
        with pytest.raises(ValueError, match=message):
            sensitivity.merge_external(entries, external, inventory)
        assert entries == before
    else:
        sensitivity.merge_external(entries, external, inventory)
        assert all(
            r["values"] == {"external": None} and "external" in r["failures"] for r in entries
        )


def test_offline_report_rejects_unjoined_registered_lanes(tmp_path: Path, monkeypatch) -> None:
    pytest.importorskip("klattwerk_analysis")
    from benchmarks import sensitivity

    saved = tmp_path / "saved.json"
    saved.write_text(
        json.dumps(
            {
                "metadata": {
                    "registry": {
                        "external_lanes": {
                            "external": {"status": "available"},
                        }
                    }
                },
                "entries": [{"population": "development", "values": {"current-native-on": None}}],
            }
        )
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["sensitivity", "--report-from", str(saved), "--output", str(tmp_path / "report")],
    )
    with pytest.raises(ValueError, match="missing registered external lanes"):
        sensitivity.main()
    assert not (tmp_path / "report").exists()


def test_offline_report_preserves_existing_output(tmp_path: Path, monkeypatch) -> None:
    pytest.importorskip("klattwerk_analysis")
    from benchmarks import sensitivity

    output = tmp_path / "report"
    output.mkdir()
    saved = output / "results.json"
    original = b'{"frozen": "original evidence"}\n'
    saved.write_bytes(original)
    monkeypatch.setattr(
        sys, "argv", ["sensitivity", "--report-from", str(saved), "--output", str(output)]
    )
    with pytest.raises(FileExistsError, match="new output directory"):
        sensitivity.main()
    assert saved.read_bytes() == original


def test_identity_hashes_loaded_runtime_resource_bytes(tmp_path: Path, monkeypatch) -> None:
    pytest.importorskip("klattwerk_analysis")
    from klattwerk.model import resample
    from klattwerk.spec import schema

    from benchmarks.sensitivity import executable_identity

    monkeypatch.setattr(resample, "_ARTIFACT_DIR", tmp_path / "decimator")
    monkeypatch.setattr(schema, "_SCHEMA_DIR", tmp_path / "schemas")
    for name in ("decimator", "schemas"):
        directory = tmp_path / name
        directory.mkdir()
        (directory / "resource").write_bytes(b"first")
    before = executable_identity()["instrument_resource_sha256"]
    (tmp_path / "decimator" / "resource").write_bytes(b"changed")
    after = executable_identity()["instrument_resource_sha256"]
    assert before["schemas"] == after["schemas"]
    assert before["decimator"]["resource"] == hashlib.sha256(b"first").hexdigest()
    assert after["decimator"]["resource"] == hashlib.sha256(b"changed").hexdigest()
