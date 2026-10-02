from __future__ import annotations

import hashlib
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from benchmarks.sensitivity_report import pair_metrics
from benchmarks.validation.klattwerk_anchors import anchors, build_spec
from benchmarks.validation.klattwerk_reference import ordered_assignments, peak_diagnostics


def test_row_dispatch_crosses_process_boundary_without_acoustic_measurement(tmp_path: Path) -> None:
    pytest.importorskip("klattwerk_analysis")
    from benchmarks.manifest_klattwerk_anchors import build_manifest
    from benchmarks.sensitivity import measure_row

    row = {
        "entry_id": "missing-saved-input",
        "population": "existing-anchor",
        "raw_path": str(tmp_path / "absent.wav"),
    }
    worker = partial(measure_row, output=tmp_path, manifest=build_manifest(), filters={})
    with ProcessPoolExecutor(
        max_workers=1, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        (result,) = pool.map(worker, [row])

    assert result["entry_id"] == row["entry_id"]
    assert result["failures"]["saved_input"]["error_type"] == "FileNotFoundError"
    assert result["qualification"] == {}
    assert (tmp_path / "rows" / row["entry_id"] / "row.json").is_file()


def test_family_seed_preserves_source_while_scaling_all_sections() -> None:
    pytest.importorskip("klattwerk")
    base = next(a for a in anchors() if a.f0_hz == 120)
    fixed = replace(base, seed=1234)
    shifted = replace(
        fixed,
        entry_id="shifted",
        formants_hz=tuple(f * 0.83 for f in fixed.formants_hz),
        bandwidths_hz=tuple(b * 0.83 for b in fixed.bandwidths_hz),
    )
    a, b = build_spec(fixed), build_spec(shifted)
    assert a["source"] == b["source"]
    assert a["render"] == b["render"]
    assert [s["frequency_hz"] for s in b["tract"]["oral_formants"]] == list(shifted.formants_hz)
    assert [s["bandwidth_hz"] for s in b["tract"]["oral_formants"]] == list(shifted.bandwidths_hz)


def test_peaks_use_plateau_midpoint_and_absolute_half_power_crossings() -> None:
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


def test_coefficient_inversion_and_existing_cascade_transfer_agree() -> None:
    pytest.importorskip("klattwerk")
    from klattwerk.model.resonator import cascade, cascade_response

    from benchmarks.validation.klattwerk_reference import filter_diagnostics

    poles = [500.0, 1500.0, 2500.0, 3500.0, 4500.0]
    bandwidths = [60.0, 90.0, 150.0, 200.0, 250.0]
    result = filter_diagnostics(poles, bandwidths, 120.0)
    assert max(abs(s["frequency_residual_hz"]) for s in result["sections"]) < 1e-9
    assert max(abs(s["bandwidth_residual_hz"]) for s in result["sections"]) < 1e-9
    impulse = np.zeros(32768)
    impulse[0] = 1
    response = cascade(impulse, np.array(poles), np.array(bandwidths), 48000)
    analytic = cascade_response(
        np.array(poles), np.array(bandwidths), 48000, np.fft.rfftfreq(len(impulse), 1 / 48000)
    )
    np.testing.assert_allclose(np.fft.rfft(response), analytic, atol=1e-9)


def test_registry_mismatch_stops_before_loading_measurement_inputs(
    tmp_path: Path, monkeypatch
) -> None:
    pytest.importorskip("klattwerk_analysis")
    import json
    import sys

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
