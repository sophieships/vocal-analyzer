from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from benchmarks import compare
from benchmarks.manifest_gold_standard import GOLD_STANDARD_MANIFEST
from benchmarks.models import SuiteManifest
from benchmarks.tolerances import MetricTolerance


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _run_metadata(*, suite: str = "public-seed", dirty: bool = False) -> dict[str, object]:
    return {
        "artifact_dir": "/tmp/run",
        "suite": suite,
        "git": {
            "branch": "main",
            "dirty": dirty,
            "sha": "0" * 40,
            "short_sha": "0000000",
        },
    }


def _row(
    entry_id: str,
    *,
    analysis_path: str | None = None,
    audio_path: str | None = None,
    timestamp: str = "2026-03-30T23:10:25.817812+00:00",
    pitch_mean: float = 120.0,
    pitch_median: float = 118.0,
    pitch_min: float = 90.0,
    pitch_max: float = 180.0,
    pitch_std: float = 20.0,
    pitch_std_semitones: float | None = 3.2,
    pitch_range: float = 90.0,
    percentage_voiced: float = 0.8,
    f1: float = 600.0,
    f2: float = 1500.0,
    f3: float = 2500.0,
    f4: float | None = 3500.0,
    formant_ceiling_hz: float | None = 5250.0,
    formant_dispersion_hz: float | None = 1125.0,
    vtl_cm: float | None = 15.56,
    hnr: float = 15.0,
    intensity_mean_db: float | None = 70.0,
    spectral_tilt: float | None = 2.5,
    include_sibilants: bool = False,
    pitch_label: str = "androgynous",
    formant_dispersion_label: str = "androgynous",
    include_per_vowel: bool = False,
    per_vowel_f1: float | None = None,
    per_vowel_f2: float | None = None,
    per_vowel_f3: float | None = None,
    tags: tuple[str, ...] = (),
    relation_group: str | None = None,
    relation_role: str | None = None,
) -> dict[str, object]:
    formants: dict[str, object] = {
        "f1_median": f1,
        "f2_median": f2,
        "f3_median": f3,
        "num_voiced_frames": 100,
        "available_modes": ["whole_recording"],
        "whole_recording": {
            "f1_median": f1,
            "f2_median": f2,
            "f3_median": f3,
            "num_voiced_frames": 100,
        },
    }
    classifications = {
        "pitch": pitch_label,
    }
    if f4 is not None:
        formants["f4_median"] = f4
        formants["whole_recording"]["f4_median"] = f4
    if formant_ceiling_hz is not None:
        formants["formant_ceiling_hz"] = formant_ceiling_hz
        formants["whole_recording"]["formant_ceiling_hz"] = formant_ceiling_hz
    if formant_dispersion_hz is not None:
        formants["formant_dispersion_hz"] = formant_dispersion_hz
        formants["whole_recording"]["formant_dispersion_hz"] = formant_dispersion_hz
        classifications["formant_dispersion"] = formant_dispersion_label
    if vtl_cm is not None:
        formants["vtl_cm"] = vtl_cm
        formants["whole_recording"]["vtl_cm"] = vtl_cm
    if include_per_vowel:
        formants["available_modes"] = ["whole_recording", "per_vowel"]
        formants["per_vowel"] = {
            "aggregate": {
                "f1_median": per_vowel_f1 if per_vowel_f1 is not None else f1,
                "f2_median": per_vowel_f2 if per_vowel_f2 is not None else f2,
                "f3_median": per_vowel_f3 if per_vowel_f3 is not None else f3,
            },
        }

    pitch_payload = {
        "mean": pitch_mean,
        "median": pitch_median,
        "min": pitch_min,
        "max": pitch_max,
        "std_dev": pitch_std,
        "range": pitch_range,
        "percentage_voiced": percentage_voiced,
    }
    if pitch_std_semitones is not None:
        pitch_payload["std_dev_semitones"] = pitch_std_semitones
    return {
        "entry_id": entry_id,
        "dataset": "public_seed",
        "bucket": "regression_baseline",
        "speaker_id": "speaker-1",
        "source_kind": "public",
        "analysis_path": analysis_path or f"/tmp/{entry_id}.wav",
        "analysis_modes": formants["available_modes"],
        "metadata": {
            "tags": list(tags),
            "relation_group": relation_group,
            "relation_role": relation_role,
        },
        "result": {
            "audio_info": {
                "duration_seconds": 1.0,
                "file_path": audio_path or f"/tmp/{entry_id}.wav",
                "num_channels": 1,
                "sample_rate": 44_100,
            },
            "formants": formants,
            "harmonicity": {
                "mean_hnr_db": hnr,
            },
            **(
                {"intensity": {"mean_db": intensity_mean_db}}
                if intensity_mean_db is not None
                else {}
            ),
            "pitch": pitch_payload,
            **(
                {
                    "voice_quality": {
                        "raw_h1_h2_db": spectral_tilt,
                        "corrected_h1_h2_db": round(spectral_tilt - 0.5, 2),
                        "h1_a3_db": round(spectral_tilt - 1.0, 2),
                        "preferred_metric": "h1_a3",
                    }
                }
                if spectral_tilt is not None
                else {}
            ),
            **({"spectral_tilt": spectral_tilt} if spectral_tilt is not None else {}),
            **(
                {
                    "sibilants": {
                        "center_of_gravity_hz": 7200.0,
                        "spread_hz": 900.0,
                        "skewness": 0.3,
                        "kurtosis": 2.8,
                        "segment_count": 4,
                        "total_duration_s": 0.32,
                        "method": "energy",
                    }
                }
                if include_sibilants
                else {}
            ),
            "timestamp": timestamp,
        },
        "classifications": classifications,
        "summary": "summary",
        "insight_count": 1,
    }


def test_bless_run_sanitizes_paths_and_remains_comparable(
    tmp_path: Path,
    monkeypatch,
) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_json(
        run_dir / "metadata.json",
        {
            "artifact_dir": "~/repos/vocal-analyzer/benchmarks/.artifacts/runs/example",
            "suite": "public-seed",
            "timestamp": "2026-03-30T23:10:25.817812+00:00",
            "git": {
                "branch": "feat",
                "dirty": False,
                "sha": "a" * 40,
                "short_sha": "abc1234",
            },
            "environment": {
                "machine": "mac.lan",
                "python_version": "3.14.2",
                "parselmouth_version": "0.4.7",
            },
        },
    )
    _write_json(
        run_dir / "results.json",
        [
            _row(
                "entry-1",
                analysis_path="~/repos/vocal-analyzer/benchmarks/.cache/normalized/entry-1.wav",
                audio_path="~/repos/vocal-analyzer/benchmarks/.cache/normalized/entry-1.wav",
                tags=("baseline",),
            )
        ],
    )
    leaked_path = "~/repos/vocal-analyzer/benchmarks/.artifacts/runs/example"
    (run_dir / "summary.md").write_text(
        f"# summary\n- Machine: mac.lan\n- Run directory: {leaked_path}\n"
    )
    _write_json(
        run_dir / "comparison.json",
        {
            "baseline_name": "public-seed-v0",
            "run_dir": leaked_path,
            "passed": True,
            "failures": [],
            "warnings": [],
            "summary": {"failure_count": 0, "warning_count": 0},
            "total_files": 1,
        },
    )
    _write_json(
        run_dir / "validation-report.json",
        {
            "schema_version": "validation-report-v2",
            "run_dir": leaked_path,
            "run_metadata": {
                "suite": "public-seed",
                "artifact_dir": leaked_path,
                "environment": {"machine": "mac.lan", "platform": "macOS"},
            },
        },
    )
    (run_dir / "validation-report.md").write_text(
        f"# Validation Report\n- Run directory: `{leaked_path}`\n- Machine: mac.lan\n"
    )

    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    destination = compare.bless_run(run_dir, "public-seed-v1")

    metadata = json.loads((destination / "metadata.json").read_text())
    results = json.loads((destination / "results.json").read_text())
    assert metadata["artifact_dir"] == "<artifact-dir>"
    assert metadata["environment"]["machine"] == "<machine>"
    assert results[0]["analysis_path"] == "<normalized>"
    assert results[0]["result"]["audio_info"]["file_path"] == "<audio-path>"
    assert results[0]["result"]["timestamp"] == "<timestamp>"

    # Review artifacts must be scrubbed of local paths and host identifiers
    # because the blessed bundle is committed and redistributed in the wheel.
    report = json.loads((destination / "validation-report.json").read_text())
    assert report["run_metadata"]["artifact_dir"] == "<artifact-dir>"
    assert report["run_metadata"]["environment"]["machine"] == "<machine>"
    assert not Path(report["run_dir"]).is_absolute()
    blessed_comparison = json.loads((destination / "comparison.json").read_text())
    assert not Path(blessed_comparison["run_dir"]).is_absolute()
    for artifact_name in ("summary.md", "validation-report.md"):
        text = (destination / artifact_name).read_text()
        assert "/Users/" not in text
        assert "mac.lan" not in text

    comparison = compare.compare_to_baseline(run_dir, "public-seed-v1")
    assert comparison["passed"] is True


def test_compare_exact_rows_ignores_non_semantic_fields_and_detects_extra_second_rows() -> None:
    first = [_row("entry-1", analysis_path="/tmp/first.wav", audio_path="/tmp/first.wav")]
    second = [_row("entry-1", analysis_path="/tmp/second.wav", audio_path="/tmp/second.wav")]
    assert compare.compare_exact_rows(first, second) == []

    second.append(_row("entry-2"))
    assert compare.compare_exact_rows(first, second) == [
        {"entry_id": "entry-2", "reason": "missing_in_first_run"}
    ]


def test_compare_exact_rows_detects_payload_mismatch() -> None:
    first = [_row("entry-1", pitch_mean=120.0)]
    second = [_row("entry-1", pitch_mean=999.0)]
    mismatches = compare.compare_exact_rows(first, second)
    assert len(mismatches) == 1
    assert mismatches[0] == {"entry_id": "entry-1", "reason": "payload_mismatch"}


def test_compare_to_baseline_reports_metric_delta_classification_flip_and_missing_baseline(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    baseline_row = _row("entry-1", tags=("baseline",), pitch_label="androgynous")
    current_row = _row(
        "entry-1",
        tags=("baseline",),
        pitch_mean=130.0,
        pitch_label="feminine",
    )
    extra_row = _row("entry-2")

    _write_json(baseline / "results.json", [compare._normalized_result_payload(baseline_row)])
    _write_json(tmp_path / "run" / "results.json", [current_row, extra_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert result["summary"]["failure_count"] == 2
    assert result["summary"]["warning_count"] == 1
    assert {failure["kind"] for failure in result["failures"]} == {
        "metric_delta",
        "classification_flip",
    }
    assert result["warnings"] == [{"entry_id": "entry-2", "kind": "missing_baseline"}]


def test_compare_to_baseline_skips_optional_null_metrics(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    baseline_row = _row("entry-1")
    current_row = _row("entry-1")
    baseline_row["result"]["spectral_tilt"] = None
    current_row["result"]["spectral_tilt"] = None
    baseline_row["result"]["voice_quality"] = None
    current_row["result"]["voice_quality"] = None

    _write_json(baseline / "results.json", [compare._normalized_result_payload(baseline_row)])
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert result["passed"] is True
    assert result["summary"] == {"failure_count": 0, "warning_count": 0}


def test_compare_to_baseline_demotes_missing_subset_rows_to_info(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    _write_json(
        baseline / "results.json",
        [
            compare._normalized_result_payload(_row("entry-1")),
            compare._normalized_result_payload(_row("entry-2")),
        ],
    )
    _write_json(tmp_path / "run" / "results.json", [_row("entry-1")])

    result = compare.compare_to_baseline(
        tmp_path / "run",
        "public-seed-v1",
        subset="smoke",
    )

    assert result["passed"] is True
    assert result["warnings"] == []
    assert result["info"] == [{"entry_id": "entry-2", "kind": "missing_in_current_run"}]
    assert result["summary"] == {
        "failure_count": 0,
        "warning_count": 0,
        "info_count": 1,
    }


def test_smoke_compare_fails_on_injected_metric_drift(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Regression guard: the CI smoke-compare path must catch metric drift.

    The pitch.mean tolerance is 5 Hz absolute + 1% relative, so mutating the
    measured value from 120 -> 140 (delta = 20) must surface as a
    metric_delta failure with the correct metric path.
    """
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1", pitch_mean=120.0))],
    )
    _write_json(
        tmp_path / "run" / "results.json",
        [_row("entry-1", pitch_mean=140.0)],
    )

    result = compare.compare_to_baseline(
        tmp_path / "run",
        "public-seed-v1",
        subset="smoke",
    )

    assert result["passed"] is False
    metric_deltas = [f for f in result["failures"] if f["kind"] == "metric_delta"]
    assert any(f["metric"] == "pitch.mean" for f in metric_deltas), metric_deltas
    assert all(f["entry_id"] == "entry-1" for f in metric_deltas)


def test_smoke_compare_passes_cleanly_when_metrics_match(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Positive control for the injected-drift test: unchanged inputs pass."""
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1", pitch_mean=120.0))],
    )
    _write_json(
        tmp_path / "run" / "results.json",
        [_row("entry-1", pitch_mean=120.0)],
    )

    result = compare.compare_to_baseline(
        tmp_path / "run",
        "public-seed-v1",
        subset="smoke",
    )

    assert result["passed"] is True
    assert result["failures"] == []


@pytest.mark.parametrize("actual", [None, 2.0])
def test_expected_value_without_tolerance_still_requires_metric(actual: float | None) -> None:
    row = _row("entry-1")
    row["metadata"]["expected_values"] = {"custom": {"foo": 1.0}}
    row["result"]["custom"] = {} if actual is None else {"foo": actual}

    failures, warnings = compare.expected_value_findings(row, {})

    assert warnings == []
    assert failures == (
        [{"entry_id": "entry-1", "kind": "missing_metric", "metric": "custom.foo"}]
        if actual is None
        else []
    )


def test_gold_standard_expected_value_drift_emits_gold_standard_deviation(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("gold-standard-v0", "gold-standard")
    baseline.mkdir(parents=True)
    anchor = GOLD_STANDARD_MANIFEST.entries[0]
    expected_pitch = anchor.expected_values["pitch"]

    baseline_row = _row(
        anchor.entry_id,
        pitch_mean=expected_pitch["mean"],
        pitch_median=expected_pitch["median"],
    )
    current_row = _row(
        anchor.entry_id,
        pitch_mean=expected_pitch["mean"],
        pitch_median=expected_pitch["median"] + 100.0,
    )
    current_row["metadata"]["expected_values"] = anchor.expected_values
    current_row["metadata"]["reference_source"] = anchor.reference_source

    _write_json(baseline / "results.json", [compare._normalized_result_payload(baseline_row)])
    _write_json(tmp_path / "run" / "results.json", [current_row])
    _write_json(tmp_path / "run" / "metadata.json", {"suite": "gold-standard"})

    result = compare.compare_to_baseline(
        tmp_path / "run",
        "gold-standard-v0",
        suite_name="gold-standard",
    )

    assert any(
        finding["kind"] == "gold_standard_deviation"
        and finding["entry_id"] == anchor.entry_id
        and finding["metric"] == "pitch.median"
        for finding in result["failures"]
    )


def test_gold_standard_expected_value_within_tolerance_does_not_emit_deviation(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("gold-standard-v0", "gold-standard")
    baseline.mkdir(parents=True)
    anchor = GOLD_STANDARD_MANIFEST.entries[0]
    expected_pitch = anchor.expected_values["pitch"]

    baseline_row = _row(
        anchor.entry_id,
        pitch_mean=expected_pitch["mean"],
        pitch_median=expected_pitch["median"],
    )
    current_row = _row(
        anchor.entry_id,
        pitch_mean=expected_pitch["mean"],
        pitch_median=expected_pitch["median"] + 5.0,
    )
    current_row["metadata"]["expected_values"] = anchor.expected_values
    current_row["metadata"]["reference_source"] = anchor.reference_source

    _write_json(baseline / "results.json", [compare._normalized_result_payload(baseline_row)])
    _write_json(tmp_path / "run" / "results.json", [current_row])
    _write_json(tmp_path / "run" / "metadata.json", {"suite": "gold-standard"})

    result = compare.compare_to_baseline(
        tmp_path / "run",
        "gold-standard-v0",
        suite_name="gold-standard",
    )

    assert not any(finding["kind"] == "gold_standard_deviation" for finding in result["failures"])


def test_gold_standard_pitch_reference_threshold_drift_emits_deviation(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("gold-standard-v0", "gold-standard")
    baseline.mkdir(parents=True)
    anchor = next(
        entry for entry in GOLD_STANDARD_MANIFEST.entries if entry.bucket == "external_pitch_anchor"
    )
    baseline_row = _row(anchor.entry_id)
    current_row = _row(anchor.entry_id)
    current_row["metadata"]["reference_source"] = anchor.reference_source
    current_row["result"]["pitch_reference"] = {
        "method": "ptdb_tug_ref_frame_metrics_v1",
        "time_step_s": 0.01,
        "gross_pitch_error_threshold": 0.2,
        "alignment": "center_trim_to_shorter_track",
        "effective_floor_hz": 75.0,
        "effective_ceiling_hz": 600.0,
        "metrics": {
            "vuv_agreement": 0.5,
            "gross_pitch_error_rate": 0.0,
            "fine_pitch_mae_hz": 1.0,
            "fine_pitch_rmse_hz": 1.0,
            "fine_pitch_abs_bias_hz": 0.0,
            "octave_error_rate": 0.0,
            "missing_rate": 0.0,
            "false_voiced_rate": 0.0,
        },
    }

    _write_json(baseline / "results.json", [compare._normalized_result_payload(baseline_row)])
    _write_json(tmp_path / "run" / "results.json", [current_row])
    _write_json(tmp_path / "run" / "metadata.json", {"suite": "gold-standard"})

    result = compare.compare_to_baseline(
        tmp_path / "run",
        "gold-standard-v0",
        suite_name="gold-standard",
    )

    assert any(
        finding["kind"] == "gold_standard_deviation"
        and finding["metric"] == "pitch_reference.vuv_agreement"
        for finding in result["failures"]
    )


def test_synthetic_voice_quality_relation_checks_cpps_and_hnr_direction() -> None:
    clean = _row(
        "synthetic-vq-clean-a",
        hnr=72.6,
        spectral_tilt=None,
        relation_group="synthetic-vq-a-noise",
        relation_role="clean",
    )
    clean["result"]["voice_quality"] = {"cpps_db": 23.35}
    breathy = _row(
        "synthetic-vq-breathy-a",
        hnr=25.6,
        spectral_tilt=None,
        relation_group="synthetic-vq-a-noise",
        relation_role="breathy",
    )
    breathy["result"]["voice_quality"] = {"cpps_db": 18.48}
    rough = _row(
        "synthetic-vq-rough-a",
        hnr=17.1,
        spectral_tilt=None,
        relation_group="synthetic-vq-a-noise",
        relation_role="rough",
    )
    rough["result"]["voice_quality"] = {"cpps_db": 15.75}

    assert compare.relation_checks([clean, breathy, rough]) == []

    rough["result"]["voice_quality"]["cpps_db"] = 24.0

    findings = compare.relation_checks([clean, breathy, rough])

    assert any(
        finding["kind"] == "relation"
        and finding["severity"] == "fail"
        and "voice_quality.cpps_db" in finding["message"]
        for finding in findings
    )


def test_synthetic_voice_quality_relation_warns_on_breathy_rough_order() -> None:
    clean = _row(
        "synthetic-vq-clean-a",
        hnr=72.6,
        spectral_tilt=None,
        relation_group="synthetic-vq-a-noise",
        relation_role="clean",
    )
    clean["result"]["voice_quality"] = {"cpps_db": 23.35}
    breathy = _row(
        "synthetic-vq-breathy-a",
        hnr=25.6,
        spectral_tilt=None,
        relation_group="synthetic-vq-a-noise",
        relation_role="breathy",
    )
    breathy["result"]["voice_quality"] = {"cpps_db": 18.48}
    rough = _row(
        "synthetic-vq-rough-a",
        hnr=17.1,
        spectral_tilt=None,
        relation_group="synthetic-vq-a-noise",
        relation_role="rough",
    )
    rough["result"]["voice_quality"] = {"cpps_db": 19.0}

    findings = compare.relation_checks([clean, breathy, rough])

    assert any(
        finding["kind"] == "relation"
        and finding["severity"] == "warn"
        and "breathy synthetic vowel should keep CPPS above rough variant" in finding["message"]
        for finding in findings
    )


def test_synthetic_voice_quality_relation_skips_duplicate_roles() -> None:
    first = _row(
        "synthetic-vq-clean-a",
        spectral_tilt=None,
        relation_group="synthetic-vq-a-noise",
        relation_role="clean",
    )
    second = _row(
        "synthetic-vq-clean-a-copy",
        spectral_tilt=None,
        relation_group="synthetic-vq-a-noise",
        relation_role="clean",
    )

    findings = compare.relation_checks([first, second])

    assert findings == [
        {
            "severity": "warn",
            "kind": "relation_skipped",
            "group": "synthetic-vq-a-noise",
            "message": (
                "skipped synthetic voice-quality relation because duplicate "
                "role rows were present: clean"
            ),
        }
    ]


def test_gold_standard_formant_expected_value_drift_emits_deviation(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("gold-standard-v0", "gold-standard")
    baseline.mkdir(parents=True)
    anchor = next(
        entry
        for entry in GOLD_STANDARD_MANIFEST.entries
        if entry.bucket == "external_formant_anchor"
    )
    expected_formants = anchor.expected_values["formants"]

    baseline_row = _row(
        anchor.entry_id,
        f1=expected_formants["f1_median"],
        f2=expected_formants["f2_median"],
        f3=expected_formants["f3_median"],
    )
    current_row = _row(
        anchor.entry_id,
        f1=expected_formants["f1_median"] + 250.0,
        f2=expected_formants["f2_median"],
        f3=expected_formants["f3_median"],
    )
    current_row["metadata"]["expected_values"] = anchor.expected_values
    current_row["metadata"]["reference_source"] = anchor.reference_source

    _write_json(baseline / "results.json", [compare._normalized_result_payload(baseline_row)])
    _write_json(tmp_path / "run" / "results.json", [current_row])
    _write_json(tmp_path / "run" / "metadata.json", {"suite": "gold-standard"})

    result = compare.compare_to_baseline(
        tmp_path / "run",
        "gold-standard-v0",
        suite_name="gold-standard",
    )

    assert any(
        finding["kind"] == "gold_standard_deviation"
        and finding["entry_id"] == anchor.entry_id
        and finding["metric"] == "formants.f1_median"
        for finding in result["failures"]
    )


def test_compare_to_baseline_emits_comparator_delta_warning(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1", pitch_median=150.0)
    current_row["metadata"]["comparator_metadata"] = {
        "comparator": "pyin",
        "status": "ok",
        "values": {"pitch.median": 120.0},
    }

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1", pitch_median=150.0))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert result["passed"] is True  # comparator_delta is a warning, not a failure
    matching = [finding for finding in result["warnings"] if finding["kind"] == "comparator_delta"]
    assert len(matching) == 1
    assert matching[0]["comparator"] == "pyin"
    assert matching[0]["metric"] == "pitch.median"
    assert matching[0]["expected"] == 120.0
    assert matching[0]["actual"] == 150.0
    # delta and allowed must reflect the actual computation, not a placeholder
    # (a regression that wrote `delta: expected` would pass without these).
    assert matching[0]["delta"] == pytest.approx(30.0)
    assert matching[0]["allowed"] > 0
    assert matching[0]["delta"] > matching[0]["allowed"]


def test_compare_to_baseline_ignores_malformed_comparator_metadata(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1", pitch_median=150.0)
    current_row["metadata"]["comparator_metadata"] = {"not_a_values_map": True}

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1", pitch_median=150.0))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert result["passed"] is True
    assert not any(finding["kind"] == "comparator_delta" for finding in result["warnings"])
    assert result["info"] == [
        {
            "entry_id": "entry-1",
            "kind": "comparator_skipped",
            "reason": "missing_status",
        }
    ]


@pytest.mark.parametrize(
    ("comparator_metadata", "label"),
    [
        ("a string, not a mapping", "scalar_instead_of_mapping"),
        ({"status": "ok", "values": {"pitch.median": 120.0}}, "missing_comparator"),
        ({"comparator": "pyin", "status": "ok"}, "missing_values"),
        (
            {"comparator": 7, "status": "ok", "values": {"pitch.median": 120.0}},
            "non_string_comparator",
        ),
        (
            {"comparator": "pyin", "status": "ok", "values": "not a mapping"},
            "non_mapping_values",
        ),
    ],
)
def test_compare_to_baseline_skips_every_malformed_comparator_shape(
    comparator_metadata: object,
    label: str,
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1", pitch_median=150.0)
    current_row["metadata"]["comparator_metadata"] = comparator_metadata

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1", pitch_median=150.0))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert result["passed"] is True, label
    assert not any(finding["kind"] == "comparator_delta" for finding in result["warnings"]), label
    assert any(finding["kind"] == "comparator_skipped" for finding in result.get("info", [])), label


def test_compare_to_baseline_silently_ignores_bool_reported_value(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # bool passes isinstance(_, int); compare.py rejects it explicitly and
    # emits no finding at all (compare.py:562-563).
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1", pitch_median=150.0)
    current_row["metadata"]["comparator_metadata"] = {
        "comparator": "pyin",
        "status": "ok",
        "values": {"pitch.median": True},
    }

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1", pitch_median=150.0))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert result["passed"] is True
    assert not any(f["kind"] == "comparator_delta" for f in result["warnings"])
    assert not any(f["kind"] == "comparator_skipped" for f in result.get("info", []))


def test_compare_to_baseline_emits_no_finding_when_comparator_within_tolerance(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Positive control: reported value within tolerance must not fire."""
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1", pitch_median=150.0)
    # pitch.median tolerance is 5 Hz absolute + 1% relative -> at 150 Hz,
    # allowed delta is 5 Hz. Reported 148 Hz is within tolerance.
    current_row["metadata"]["comparator_metadata"] = {
        "comparator": "pyin",
        "status": "ok",
        "values": {"pitch.median": 148.0},
    }

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1", pitch_median=150.0))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert not any(finding["kind"] == "comparator_delta" for finding in result["warnings"])


@pytest.mark.parametrize(
    "status_field",
    [
        pytest.param({"status": "skipped"}, id="skipped"),
        pytest.param({"status": "error"}, id="error"),
        pytest.param({"status": "unknown_future_status"}, id="unrecognized"),
        pytest.param({}, id="missing"),
    ],
)
def test_compare_to_baseline_skips_non_ok_comparator_status(
    tmp_path: Path,
    monkeypatch,
    status_field: dict[str, str],
) -> None:
    """Anything other than status="ok" — including missing status — must
    never contribute comparator_delta findings, even with drift values
    present that would otherwise fire."""
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1", pitch_median=150.0)
    current_row["metadata"]["comparator_metadata"] = {
        "comparator": "pyin",
        "reason": "dep_missing",
        "values": {"pitch.median": 120.0},  # drift value that would otherwise fire
        **status_field,
    }

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1", pitch_median=150.0))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert not any(finding["kind"] == "comparator_delta" for finding in result["warnings"])
    skipped = [finding for finding in result["info"] if finding["kind"] == "comparator_skipped"]
    assert skipped
    assert skipped[0]["comparator"] == "pyin"


def test_compare_to_baseline_skips_non_finite_comparator_values(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """NaN and infinity in reported values must be ignored, not serialized."""
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1", pitch_median=150.0)
    current_row["metadata"]["comparator_metadata"] = {
        "comparator": "pyin",
        "status": "ok",
        "values": {
            "pitch.median": float("nan"),
            "pitch.mean": float("inf"),
        },
    }

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1", pitch_median=150.0))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert not any(finding["kind"] == "comparator_delta" for finding in result["warnings"])


def test_expected_warning_findings_fire_on_missing_reason(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A declared expected warning that the analyzer never fired -> failure."""
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1")
    current_row["metadata"]["expected_warnings"] = ["sample_rate_low"]
    current_row["result"]["metric_evidence"] = {
        "pitch": {"confidence": "high", "reasons": []},
    }

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1"))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert result["passed"] is False
    matching = [f for f in result["failures"] if f["kind"] == "expected_warning_missing"]
    assert len(matching) == 1
    assert matching[0]["reason_code"] == "sample_rate_low"


def test_expected_warning_findings_run_without_baseline_row(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("new-control")
    current_row["metadata"]["expected_warnings"] = ["low_snr"]
    current_row["result"]["metric_evidence"] = {
        "voice_quality": {"confidence": "high", "reasons": []},
    }

    _write_json(baseline / "results.json", [compare._normalized_result_payload(_row("entry-1"))])
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(
        tmp_path / "run",
        "public-seed-v1",
        subset="robustness",
    )

    assert result["passed"] is False
    assert any(f["kind"] == "missing_baseline" for f in result["warnings"])
    matching = [f for f in result["failures"] if f["kind"] == "expected_warning_missing"]
    assert len(matching) == 1
    assert matching[0]["entry_id"] == "new-control"
    assert matching[0]["reason_code"] == "low_snr"


def test_expected_warning_findings_fire_on_unexpected_reason(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """An analyzer-emitted reason not in expected_warnings -> failure."""
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1")
    current_row["metadata"]["expected_warnings"] = ["sample_rate_low"]
    current_row["result"]["metric_evidence"] = {
        "resonance": {"confidence": "moderate", "reasons": ["sample_rate_low", "low_snr"]},
    }

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1"))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert result["passed"] is False
    unexpected = [f for f in result["failures"] if f["kind"] == "unexpected_warning_fired"]
    assert len(unexpected) == 1
    assert unexpected[0]["reason_code"] == "low_snr"


def test_expected_warning_findings_are_per_row_independent(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Two rows with different expected_warnings must not cross-contaminate."""
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    row_a = _row("entry-a")
    row_a["metadata"]["expected_warnings"] = ["sample_rate_low"]
    row_a["result"]["metric_evidence"] = {
        "resonance": {"confidence": "moderate", "reasons": ["sample_rate_low"]},
    }
    # Row B declares a DIFFERENT reason and emits it — should also be clean.
    row_b = _row("entry-b")
    row_b["metadata"]["expected_warnings"] = ["low_snr"]
    row_b["result"]["metric_evidence"] = {
        "voice_quality": {"confidence": "low", "reasons": ["low_snr"]},
    }

    _write_json(
        baseline / "results.json",
        [
            compare._normalized_result_payload(_row("entry-a")),
            compare._normalized_result_payload(_row("entry-b")),
        ],
    )
    _write_json(tmp_path / "run" / "results.json", [row_a, row_b])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    warning_findings = [
        f
        for f in result["failures"]
        if f["kind"] in {"expected_warning_missing", "unexpected_warning_fired"}
    ]
    assert warning_findings == [], warning_findings


@pytest.mark.parametrize(
    ("evidence_payload", "label"),
    [
        ("not a mapping", "evidence_scalar"),
        ({"pitch": "not a mapping"}, "entry_scalar"),
        ({"pitch": {"confidence": "high", "reasons": "not a list"}}, "reasons_scalar"),
        (
            {"pitch": {"confidence": "high", "reasons": ["", 42, "real_reason"]}},
            "reasons_filtered",
        ),
    ],
)
def test_expected_warning_handles_malformed_metric_evidence(
    evidence_payload: object,
    label: str,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Each defensive branch in _collect_metric_evidence_reasons stays closed."""
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1")
    current_row["metadata"]["expected_warnings"] = ["real_reason"]
    current_row["result"]["metric_evidence"] = evidence_payload

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1"))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    # The "reasons_filtered" case should find "real_reason" among the reasons
    # (empty string and non-string filtered out) and produce no findings.
    # The other malformed shapes contribute no reasons, so "real_reason" is
    # reported as missing — a single finding, not a crash.
    findings = [
        f
        for f in result["failures"]
        if f["kind"] in {"expected_warning_missing", "unexpected_warning_fired"}
    ]
    if label == "reasons_filtered":
        assert findings == [], (label, findings)
    else:
        assert len(findings) == 1, (label, findings)
        assert findings[0]["kind"] == "expected_warning_missing", (label, findings)
        assert findings[0]["reason_code"] == "real_reason", (label, findings)


def test_expected_warning_findings_pass_when_sets_match(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Positive control: declared and emitted warning sets match -> no findings."""
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1")
    current_row["metadata"]["expected_warnings"] = ["sample_rate_low"]
    current_row["result"]["metric_evidence"] = {
        "resonance": {"confidence": "moderate", "reasons": ["sample_rate_low"]},
    }

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1"))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert not any(
        f["kind"] in {"expected_warning_missing", "unexpected_warning_fired"}
        for f in result["failures"]
    )


def test_expected_warning_lane_inactive_without_declared_list(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Rows that don't opt into the lane must never surface these findings."""
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1")
    # No expected_warnings declared; the analyzer emitted a reason.
    current_row["result"]["metric_evidence"] = {
        "resonance": {"confidence": "moderate", "reasons": ["low_snr"]},
    }

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1"))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert not any(
        f["kind"] in {"expected_warning_missing", "unexpected_warning_fired"}
        for f in result["failures"]
    )


def test_compare_to_baseline_ignores_comparator_values_for_unknown_metric_path(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A metric path not present on the row is skipped, not emitted as a finding."""
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1", pitch_median=150.0)
    current_row["metadata"]["comparator_metadata"] = {
        "comparator": "pyin",
        "status": "ok",
        "values": {"pitch.does_not_exist": 120.0},
    }

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1", pitch_median=150.0))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert not any(finding["kind"] == "comparator_delta" for finding in result["warnings"])


def test_compare_to_baseline_ignores_comparator_value_without_tolerance(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    monkeypatch.setattr(
        "benchmarks.suites.get_suite_manifest",
        lambda _suite_name: SuiteManifest(
            name="public-seed",
            version="v1",
            archives={},
            entries=(),
            metric_tolerances={},
        ),
    )
    monkeypatch.setattr(compare, "METRIC_TOLERANCES", {})
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    current_row = _row("entry-1", pitch_median=150.0)
    current_row["metadata"]["comparator_metadata"] = {
        "comparator": "pyin",
        "status": "ok",
        "values": {"pitch.median": 120.0},
    }

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1", pitch_median=150.0))],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert not any(finding["kind"] == "comparator_delta" for finding in result["warnings"])


def test_manifest_metric_tolerance_overrides_global(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    monkeypatch.setattr(
        "benchmarks.suites.get_suite_manifest",
        lambda _suite_name: SuiteManifest(
            name="public-seed",
            version="v1",
            archives={},
            entries=(),
            metric_tolerances={"pitch.mean": MetricTolerance(absolute=20.0)},
        ),
    )
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1", pitch_mean=120.0))],
    )
    _write_json(tmp_path / "run" / "results.json", [_row("entry-1", pitch_mean=135.0)])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert result["passed"] is True


@pytest.mark.parametrize(
    ("pt085_mean", "pt085_median", "bl01_mean", "expected_failures"),
    [
        pytest.param(271.3, 105.0, 120.0, [], id="only-pt085-mean-moves"),
        pytest.param(
            271.3,
            115.0,
            120.0,
            [("pvqd-pt085-enss", "pitch.median")],
            id="pt085-median-still-checked",
        ),
        pytest.param(
            258.1,
            105.0,
            135.0,
            [("pvqd-bl01-enss", "pitch.mean")],
            id="other-entry-mean-still-checked",
        ),
    ],
)
def test_pvqd_pt085_pitch_mean_is_exempt_from_baseline_delta(
    tmp_path: Path,
    monkeypatch,
    pt085_mean: float,
    pt085_median: float,
    bl01_mean: float,
    expected_failures: list[tuple[str, str]],
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("pvqd-v1", "pvqd-pilot")
    baseline.mkdir(parents=True)
    _write_json(
        baseline / "results.json",
        [
            compare._normalized_result_payload(
                _row("pvqd-pt085-enss", pitch_mean=258.1, pitch_median=105.0)
            ),
            compare._normalized_result_payload(_row("pvqd-bl01-enss", pitch_mean=120.0)),
        ],
    )
    _write_json(
        tmp_path / "run" / "results.json",
        [
            _row("pvqd-pt085-enss", pitch_mean=pt085_mean, pitch_median=pt085_median),
            _row("pvqd-bl01-enss", pitch_mean=bl01_mean),
        ],
    )

    result = compare.compare_to_baseline(tmp_path / "run", "pvqd-v1", suite_name="pvqd-pilot")

    assert [(f["entry_id"], f["metric"]) for f in result["failures"]] == expected_failures
    assert result["passed"] is (expected_failures == [])


def test_relation_checks_emits_expected_failures_and_warnings() -> None:
    rows = [
        _row(
            "ravdess-neutral",
            relation_group="ravdess-actor01-emotion",
            relation_role="neutral",
            pitch_std_semitones=3.0,
        ),
        _row(
            "ravdess-happy",
            relation_group="ravdess-actor01-emotion",
            relation_role="happy_high",
            pitch_std_semitones=2.0,
        ),
        _row(
            "emov-neutral",
            relation_group="emov-bea-emotion",
            relation_role="neutral",
            pitch_std_semitones=3.0,
        ),
        _row(
            "emov-amused",
            relation_group="emov-bea-emotion",
            relation_role="amused",
            pitch_std_semitones=2.0,
        ),
    ]

    findings = compare.relation_checks(rows)

    assert any(
        finding["severity"] == "fail" and finding["group"] == "ravdess-actor01-emotion"
        for finding in findings
    )
    assert any(
        finding["severity"] == "warn" and finding["group"] == "emov-bea-emotion"
        for finding in findings
    )


def test_relation_checks_falls_back_to_hz_pitch_variability_for_legacy_rows() -> None:
    rows = [
        _row(
            "ravdess-neutral",
            relation_group="ravdess-actor01-emotion",
            relation_role="neutral",
            pitch_std=20.0,
            pitch_std_semitones=None,
        ),
        _row(
            "ravdess-happy",
            relation_group="ravdess-actor01-emotion",
            relation_role="happy_high",
            pitch_std=10.0,
            pitch_std_semitones=None,
        ),
    ]

    findings = compare.relation_checks(rows)

    assert findings == [
        {
            "severity": "fail",
            "kind": "relation",
            "group": "ravdess-actor01-emotion",
            "message": "happy delivery should increase pitch variability over neutral",
        }
    ]


def test_relation_checks_warns_and_skips_mixed_pitch_variability_units(caplog) -> None:
    rows = [
        _row(
            "ravdess-neutral",
            relation_group="ravdess-actor01-emotion",
            relation_role="neutral",
            pitch_std=20.0,
            pitch_std_semitones=None,
        ),
        _row(
            "ravdess-happy",
            relation_group="ravdess-actor01-emotion",
            relation_role="happy_high",
            pitch_std=10.0,
            pitch_std_semitones=2.0,
        ),
    ]

    caplog.set_level("WARNING")
    findings = compare.relation_checks(rows)

    assert findings == [
        {
            "severity": "warn",
            "kind": "relation_skipped",
            "group": "ravdess-actor01-emotion",
            "message": (
                "skipped happy_high vs neutral pitch variability check because entries use "
                "mixed units (semitones vs Hz)"
            ),
        }
    ]
    assert "Skipping happy_high pitch variability relation" in caplog.text


def test_relation_checks_cmu_uses_all_repeatability_rows() -> None:
    """All CMU repeatability rows must participate in the drift check."""
    rows = [
        _row(
            "cmu-bdl-a0001",
            relation_group="cmu-bdl-repeatability",
            relation_role="baseline",
            pitch_median=120.0,
        ),
        _row(
            "cmu-bdl-a0010",
            relation_group="cmu-bdl-repeatability",
            relation_role="repeatability",
            pitch_median=125.0,
        ),
        _row(
            "cmu-bdl-a0030",
            relation_group="cmu-bdl-repeatability",
            relation_role="repeatability",
            pitch_median=130.0,
        ),
        _row(
            "cmu-bdl-a0050",
            relation_group="cmu-bdl-repeatability",
            relation_role="repeatability",
            pitch_median=160.0,
        ),
    ]
    findings = compare.relation_checks(rows)
    assert len(findings) == 1
    assert findings[0]["severity"] == "warn"
    assert findings[0]["group"] == "cmu-bdl-repeatability"


def test_relation_checks_cmu_within_threshold_no_finding() -> None:
    rows = [
        _row(
            "cmu-bdl-a0001",
            relation_group="cmu-bdl-repeatability",
            relation_role="baseline",
            pitch_median=120.0,
        ),
        _row(
            "cmu-bdl-a0010",
            relation_group="cmu-bdl-repeatability",
            relation_role="repeatability",
            pitch_median=125.0,
        ),
        _row(
            "cmu-bdl-a0030",
            relation_group="cmu-bdl-repeatability",
            relation_role="repeatability",
            pitch_median=130.0,
        ),
        _row(
            "cmu-bdl-a0050",
            relation_group="cmu-bdl-repeatability",
            relation_role="repeatability",
            pitch_median=150.0,
        ),
    ]
    findings = compare.relation_checks(rows)
    assert findings == []


def test_relation_checks_thorsten_mixed_classifications() -> None:
    rows = [
        _row(
            "thorsten-1",
            relation_group="thorsten-neutral-length",
            relation_role="baseline",
            pitch_label="masculine",
        ),
        _row(
            "thorsten-2",
            relation_group="thorsten-neutral-length",
            relation_role="short",
            pitch_label="androgynous",
        ),
    ]
    findings = compare.relation_checks(rows)
    assert len(findings) == 1
    assert findings[0]["severity"] == "warn"
    assert "pitch classification" in findings[0]["message"]


def test_relation_checks_thorsten_uniform_no_finding() -> None:
    rows = [
        _row(
            "thorsten-1",
            relation_group="thorsten-neutral-length",
            relation_role="baseline",
            pitch_label="masculine",
        ),
        _row(
            "thorsten-2",
            relation_group="thorsten-neutral-length",
            relation_role="short",
            pitch_label="masculine",
        ),
    ]
    findings = compare.relation_checks(rows)
    assert findings == []


def test_relation_checks_emits_sustained_vowel_anchor_failures() -> None:
    findings = compare.relation_checks(
        [
            _row(
                "spaa-a",
                f1=300.0,
                f2=1200.0,
                relation_group="sustained-vowel-female",
                relation_role="a",
            ),
            _row(
                "spaa-e",
                f1=450.0,
                f2=1100.0,
                relation_group="sustained-vowel-female",
                relation_role="e",
            ),
            _row(
                "spaa-i",
                f1=500.0,
                f2=1000.0,
                relation_group="sustained-vowel-female",
                relation_role="i",
            ),
            _row(
                "spaa-o",
                f1=430.0,
                f2=1400.0,
                relation_group="sustained-vowel-female",
                relation_role="o",
            ),
            _row(
                "spaa-u",
                f1=420.0,
                f2=1300.0,
                relation_group="sustained-vowel-female",
                relation_role="u",
            ),
        ]
    )

    assert len(findings) == 4
    assert {finding["severity"] for finding in findings} == {"fail"}


def test_bless_run_refuses_overwrite_without_force(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_json(run_dir / "metadata.json", _run_metadata())
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    compare.bless_run(run_dir, "test-baseline")

    with pytest.raises(FileExistsError, match="already exists"):
        compare.bless_run(run_dir, "test-baseline")


def test_bless_run_overwrites_with_force(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_json(run_dir / "metadata.json", _run_metadata())
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    compare.bless_run(run_dir, "test-baseline")
    destination = compare.bless_run(run_dir, "test-baseline", force=True)
    assert (destination / "results.json").exists()


def test_bless_run_rejects_dirty_public_baseline_metadata(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_json(run_dir / "metadata.json", _run_metadata(dirty=True))
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    with pytest.raises(ValueError, match="dirty run metadata"):
        compare.bless_run(run_dir, "test-baseline")

    assert not (tmp_path / "baselines" / "test-baseline").exists()


def test_bless_run_rejects_missing_git_provenance(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_json(run_dir / "metadata.json", {"artifact_dir": "/tmp/run", "suite": "public-seed"})
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    with pytest.raises(ValueError, match="missing git provenance"):
        compare.bless_run(run_dir, "test-baseline")


def test_bless_run_rejects_incomplete_git_provenance(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    metadata = _run_metadata()
    git = metadata["git"]
    assert isinstance(git, dict)
    git["sha"] = ""
    _write_json(run_dir / "metadata.json", metadata)
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    with pytest.raises(ValueError, match=r"git\.sha"):
        compare.bless_run(run_dir, "test-baseline")


def test_bless_run_rejects_no_git_fallback_provenance(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    metadata = _run_metadata()
    metadata["git"] = {
        "branch": "no-git",
        "dirty": False,
        "sha": "<unknown>",
        "short_sha": "nogit",
    }
    _write_json(run_dir / "metadata.json", metadata)
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    with pytest.raises(ValueError, match="full git SHA"):
        compare.bless_run(run_dir, "test-baseline")


def test_bless_run_rejects_no_git_short_sha_fallback(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    metadata = _run_metadata()
    git = metadata["git"]
    assert isinstance(git, dict)
    git["short_sha"] = "nogit"
    _write_json(run_dir / "metadata.json", metadata)
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    with pytest.raises(ValueError, match=r"git\.short_sha"):
        compare.bless_run(run_dir, "test-baseline")


def test_bless_run_rejects_no_git_branch_fallback(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    metadata = _run_metadata()
    git = metadata["git"]
    assert isinstance(git, dict)
    git["branch"] = "no-git"
    _write_json(run_dir / "metadata.json", metadata)
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    with pytest.raises(ValueError, match=r"git\.branch"):
        compare.bless_run(run_dir, "test-baseline")


def test_bless_run_rejects_malformed_dirty_flag(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    metadata = _run_metadata()
    git = metadata["git"]
    assert isinstance(git, dict)
    git["dirty"] = "false"
    _write_json(run_dir / "metadata.json", metadata)
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    with pytest.raises(ValueError, match=r"git\.dirty must be a boolean"):
        compare.bless_run(run_dir, "test-baseline")


def test_bless_run_rejects_a_run_with_an_analysis_override(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    metadata = _run_metadata()
    metadata["analysis_override"] = {"pre_emphasis_from_hz": 400.0}
    _write_json(run_dir / "metadata.json", metadata)
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    with pytest.raises(ValueError, match="changed analysis settings in-process"):
        compare.bless_run(run_dir, "test-baseline")
    assert not (tmp_path / "baselines" / "test-baseline").exists()


def test_bless_run_rejects_dirty_public_baseline_even_with_private_escape_hatch(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_json(run_dir / "metadata.json", _run_metadata(dirty=True))
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    with pytest.raises(ValueError, match="dirty run metadata"):
        compare.bless_run(
            run_dir,
            "test-baseline",
            allow_dirty_private_local=True,
        )


def test_bless_run_rejects_malformed_git_before_private_dirty_escape_hatch(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda suite_name: tmp_path / suite_name)

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    metadata = _run_metadata(suite="private-local", dirty=True)
    git = metadata["git"]
    assert isinstance(git, dict)
    git["sha"] = "<unknown>"
    _write_json(run_dir / "metadata.json", metadata)
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    with pytest.raises(ValueError, match="full git SHA"):
        compare.bless_run(
            run_dir,
            "private-baseline",
            allow_dirty_private_local=True,
        )


def test_bless_run_allows_dirty_private_local_only_with_escape_hatch(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda suite_name: tmp_path / suite_name)

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_json(run_dir / "metadata.json", _run_metadata(suite="private-local", dirty=True))
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    with pytest.raises(ValueError, match="--allow-dirty-private-local"):
        compare.bless_run(run_dir, "private-baseline")

    destination = compare.bless_run(
        run_dir,
        "private-baseline",
        allow_dirty_private_local=True,
    )

    assert destination == tmp_path / "private-local" / "private-baseline"
    metadata = json.loads((destination / "metadata.json").read_text())
    assert metadata["git"]["dirty"] is True


def test_compare_to_baseline_raises_on_empty_baseline(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    _write_json(baseline / "results.json", [])
    _write_json(tmp_path / "run" / "results.json", [_row("entry-1")])

    with pytest.raises(ValueError, match="empty baseline"):
        compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")


def test_compare_to_baseline_raises_on_empty_current_run(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    _write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_row("entry-1"))],
    )
    _write_json(tmp_path / "run" / "results.json", [])

    with pytest.raises(ValueError, match="empty run"):
        compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")


def test_compare_to_baseline_detects_missing_in_current_run(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    baseline_row_1 = _row("entry-1", tags=("baseline",))
    baseline_row_2 = _row("entry-2", tags=("baseline",))
    current_row_1 = _row("entry-1", tags=("baseline",))

    _write_json(
        baseline / "results.json",
        [
            compare._normalized_result_payload(baseline_row_1),
            compare._normalized_result_payload(baseline_row_2),
        ],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row_1])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")
    missing = [w for w in result["warnings"] if w["kind"] == "missing_in_current_run"]
    assert len(missing) == 1
    assert missing[0]["entry_id"] == "entry-2"


def test_compare_to_baseline_handles_new_classification_metric(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    baseline_row = _row("entry-1", tags=("baseline",))
    baseline_normalized = compare._normalized_result_payload(baseline_row)
    del baseline_normalized["classifications"]["formant_dispersion"]

    current_row = _row("entry-1", tags=("baseline",))

    _write_json(baseline / "results.json", [baseline_normalized])
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")
    new_class = [w for w in result["warnings"] if w["kind"] == "new_classification"]
    assert len(new_class) == 1
    assert new_class[0]["metric"] == "formant_dispersion"
    assert new_class[0]["actual"] == "androgynous"


def test_normalized_payload_strips_vowel_segment_data() -> None:
    """Vowel segment detail should not appear in stability comparison payloads."""
    row = _row("entry-1", include_per_vowel=True)
    row["result"]["formants"]["per_vowel"]["vowel_segments"] = [
        {
            "start_time": 0.1,
            "end_time": 0.2,
            "duration": 0.1,
            "f1": 500.0,
            "f2": 1600.0,
            "f3": 2800.0,
            "stability_score": 0.85,
            "vowel_class": "open",
        },
    ]
    row["result"]["formants"]["per_vowel"]["vowel_summaries"] = [
        # Legacy normalized payloads may still carry the removed `classification` field.
        {
            "vowel_class": "open",
            "count": 1,
            "f1_median": 500.0,
            "f2_median": 1600.0,
            "f3_median": 2800.0,
            "f1_std": 10.0,
            "f2_std": 15.0,
            "classification": "androgynous",
        },
    ]
    normalized = compare._normalized_result_payload(row)
    assert "vowel_segments" not in normalized["result"]["formants"]["per_vowel"]
    assert "vowel_summaries" not in normalized["result"]["formants"]["per_vowel"]
    # Core formant values should still be present
    assert normalized["result"]["formants"]["f1_median"] == 600.0
    assert normalized["result"]["formants"]["per_vowel"]["aggregate"]["f1_median"] == 600.0


def test_normalized_payload_keeps_sibilants_aggregate_only() -> None:
    """Sibilant benchmark rows should contain aggregate metrics only."""
    row = _row("entry-1", include_sibilants=True)

    normalized = compare._normalized_result_payload(row)

    assert normalized["result"]["sibilants"] == {
        "center_of_gravity_hz": 7200.0,
        "spread_hz": 900.0,
        "skewness": 0.3,
        "kurtosis": 2.8,
        "segment_count": 4,
        "total_duration_s": 0.32,
        "method": "energy",
    }
    assert "segments" not in normalized["result"]["sibilants"]
    assert "frames" not in normalized["result"]["sibilants"]


def test_legacy_payload_without_speaker_similarity_deserializes_cleanly() -> None:
    """Benchmark baselines written before speaker_similarity existed must
    still rehydrate through AnalysisResult.from_dict as ``None``."""
    from vocal_analyzer.models.results import AnalysisResult

    row = _row("entry-1")
    # The legacy benchmark payload has no speaker_similarity key. from_dict
    # must deserialize it to None without raising.
    restored = AnalysisResult.from_dict(row["result"])

    assert restored.speaker_similarity is None


def test_normalized_payload_strips_speaker_similarity() -> None:
    """speaker_similarity is a descriptive-only per-user cue and must
    be stripped during exact-row normalization, mirroring how the
    helper already strips metric_evidence and f0_tilt_coherence.

    Different developer machines may or may not have a matching
    enrollment on disk; keeping this field in the compare payload
    would turn benchmarks into an enrollment-presence test instead
    of a stability test.
    """
    row = _row("entry-1")
    row["result"]["speaker_similarity"] = {
        "cosine_similarity": 0.842,
        "reference_name": "my_target",
        "embedding_model_name": "wespeaker_voxceleb_resnet34",
        "embedding_model_version": "LM",
        "reference_model_name": "wespeaker_voxceleb_resnet34",
        "reference_model_version": "LM",
    }

    normalized = compare._normalized_result_payload(row)

    assert "speaker_similarity" not in normalized["result"]


def test_exact_rows_match_despite_different_evidence_payloads() -> None:
    """Evidence records should not affect exact-stability compare."""
    first = _row("entry-1", include_per_vowel=True)
    second = _row("entry-1", include_per_vowel=True)
    first["result"]["metric_evidence"] = {
        "pitch": {"confidence": "high", "reasons": []},
    }
    second["result"]["metric_evidence"] = {
        "pitch": {"confidence": "low", "reasons": ["low_snr"]},
    }
    first["result"]["formants"]["per_vowel"]["evidence"] = {
        "segment_count": 5,
        "vowel_class_count": 2,
        "language_model": "english_heuristic",
    }
    second["result"]["formants"]["per_vowel"]["evidence"] = {
        "segment_count": 9,
        "vowel_class_count": 4,
        "language_model": "english_heuristic",
    }
    assert compare.compare_exact_rows([first], [second]) == []


def test_exact_rows_match_despite_different_segment_data() -> None:
    """Rows differing only in vowel segment data should compare as equal."""
    first = _row("entry-1", include_per_vowel=True)
    second = _row("entry-1", include_per_vowel=True)
    second["result"]["formants"]["per_vowel"]["vowel_segments"] = [
        {
            "start_time": 0.1,
            "end_time": 0.2,
            "duration": 0.1,
            "f1": 500.0,
            "f2": 1600.0,
            "f3": 2800.0,
            "stability_score": 0.85,
            "vowel_class": "open",
        },
    ]
    assert compare.compare_exact_rows([first], [second]) == []


def test_compare_to_baseline_allows_legacy_baseline_rows_missing_new_science_metrics(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    baseline_row = _row("entry-1", tags=("baseline",))
    for metric_name in ("formant_dispersion",):
        baseline_row["classifications"].pop(metric_name)
    baseline_row["result"]["pitch"].pop("std_dev_semitones")
    baseline_row["result"]["formants"].pop("formant_dispersion_hz")
    baseline_row["result"]["formants"]["whole_recording"].pop("formant_dispersion_hz")
    baseline_row["result"]["formants"].pop("vtl_cm")
    baseline_row["result"]["formants"]["whole_recording"].pop("vtl_cm")
    baseline_row["result"].pop("spectral_tilt")
    baseline_row["result"].pop("voice_quality")
    current_row = _row("entry-1", tags=("baseline",))

    _write_json(baseline / "results.json", [compare._normalized_result_payload(baseline_row)])
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")
    assert result["passed"] is True
    assert {warning["metric"] for warning in result["warnings"]} == {
        "formant_dispersion",
    }


def test_compare_to_baseline_allows_legacy_rows_missing_sibilants(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    baseline_row = _row("entry-1", tags=("baseline",))
    current_row = _row("entry-1", tags=("baseline",), include_sibilants=True)

    _write_json(baseline / "results.json", [compare._normalized_result_payload(baseline_row)])
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")
    assert result["passed"] is True
    assert result["summary"] == {"failure_count": 0, "warning_count": 0}


def test_compare_to_baseline_reports_missing_metric_when_current_run_lacks_one(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    baseline_row = _row("entry-1", tags=("baseline",))
    current_row = _row("entry-1", tags=("baseline",))
    del current_row["result"]["voice_quality"]

    _write_json(baseline / "results.json", [compare._normalized_result_payload(baseline_row)])
    _write_json(tmp_path / "run" / "results.json", [current_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert result["passed"] is False
    missing = [failure for failure in result["failures"] if failure["kind"] == "missing_metric"]
    assert len(missing) == 3
    assert {item["metric"] for item in missing} == {
        "voice_quality.raw_h1_h2_db",
        "voice_quality.corrected_h1_h2_db",
        "voice_quality.h1_a3_db",
    }


def test_get_metric_includes_entry_id_and_path_context() -> None:
    row = _row("entry-1")
    del row["result"]["formants"]["formant_dispersion_hz"]

    with pytest.raises(ValueError, match="entry-1"):
        compare._get_metric(row, "formants.formant_dispersion_hz")


def test_compare_to_baseline_reports_run_failure_when_failure_artifact_present(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    baseline_row = _row("entry-1", tags=("baseline",))

    _write_json(baseline / "results.json", [compare._normalized_result_payload(baseline_row)])
    _write_json(tmp_path / "run" / "results.json", [])
    _write_json(
        tmp_path / "run" / "failures.json",
        [
            {
                "entry_id": "entry-1",
                "error_type": "ValueError",
                "error": "bad audio",
            }
        ],
    )

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert result["passed"] is False
    assert result["failures"] == [
        {
            "entry_id": "entry-1",
            "kind": "run_failure",
            "error_type": "ValueError",
            "error": "bad audio",
        }
    ]
    assert result["warnings"] == []


def test_compare_to_baseline_fails_when_all_baseline_entries_crash(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    _write_json(
        baseline / "results.json",
        [
            compare._normalized_result_payload(_row("entry-1", tags=("baseline",))),
            compare._normalized_result_payload(_row("entry-2", tags=("baseline",))),
        ],
    )
    _write_json(tmp_path / "run" / "results.json", [])
    _write_json(
        tmp_path / "run" / "failures.json",
        [
            {"entry_id": "entry-1", "error_type": "ValueError", "error": "bad audio"},
            {"entry_id": "entry-2", "error_type": "KeyError", "error": "missing key"},
        ],
    )

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")

    assert result["passed"] is False
    assert result["summary"]["failure_count"] == 2
    assert {failure["kind"] for failure in result["failures"]} == {"run_failure"}


def test_pass_count_deduplicates_by_entry_id(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """One file with multiple failures should count as one failed file, not many."""
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    baseline_row = _row("entry-1", tags=("baseline",), pitch_label="androgynous")
    current_row = _row(
        "entry-1",
        tags=("baseline",),
        pitch_mean=130.0,
        pitch_label="feminine",
    )
    passing_row = _row("entry-2", tags=("baseline",))

    _write_json(
        baseline / "results.json",
        [
            compare._normalized_result_payload(baseline_row),
            compare._normalized_result_payload(_row("entry-2", tags=("baseline",))),
        ],
    )
    _write_json(tmp_path / "run" / "results.json", [current_row, passing_row])

    result = compare.compare_to_baseline(tmp_path / "run", "public-seed-v1")
    assert result["summary"]["failure_count"] == 2  # metric_delta + classification_flip
    failed_files = len({f["entry_id"] for f in result["failures"] if "entry_id" in f})
    assert failed_files == 1  # but only one file failed
    pass_count = result["total_files"] - failed_files
    assert pass_count == 1  # entry-2 passed


def test_suite_from_run_dir_rejects_invalid_metadata_suite(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_json(run_dir / "metadata.json", {"suite": None})

    with pytest.raises(ValueError, match="valid string 'suite' field"):
        compare._suite_from_run_dir(run_dir, None)


def test_suite_from_run_dir_rejects_non_object_metadata(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_json(run_dir / "metadata.json", ["public-seed"])

    with pytest.raises(ValueError, match="must contain a JSON object"):
        compare._suite_from_run_dir(run_dir, None)


def test_suite_from_run_dir_rejects_explicit_suite_mismatch(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_json(run_dir / "metadata.json", {"suite": "gold-standard"})

    with pytest.raises(ValueError, match="does not match run metadata"):
        compare._suite_from_run_dir(run_dir, "public-seed")


def test_parse_args_leaves_suite_unset_for_bless(monkeypatch) -> None:
    monkeypatch.setattr(sys, "argv", ["compare", "bless", "run-dir", "baseline-name"])

    args = compare._parse_args()

    assert args.command == "bless"
    assert args.suite is None
    assert args.allow_dirty_private_local is False


def test_parse_args_accepts_private_dirty_escape_hatch(monkeypatch) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compare",
            "bless",
            "run-dir",
            "baseline-name",
            "--suite",
            "private-local",
            "--allow-dirty-private-local",
        ],
    )

    args = compare._parse_args()

    assert args.command == "bless"
    assert args.suite == "private-local"
    assert args.allow_dirty_private_local is True


def test_parse_args_leaves_suite_unset_for_against_baseline(monkeypatch) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["compare", "against-baseline", "run-dir", "baseline-name"],
    )

    args = compare._parse_args()

    assert args.command == "against-baseline"
    assert args.suite is None


def test_bless_run_infers_suite_from_metadata_when_omitted(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda suite_name: tmp_path / suite_name)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_json(run_dir / "metadata.json", _run_metadata(suite="sustained-vowel"))
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")

    destination = compare.bless_run(run_dir, "sustained-vowel-v1")

    assert destination == tmp_path / "sustained-vowel" / "sustained-vowel-v1"


def test_compare_main_exits_cleanly_for_existing_baseline(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        compare,
        "_parse_args",
        lambda: type(
            "Args",
            (),
            {
                "command": "bless",
                "run_dir": str(tmp_path / "run"),
                "baseline_name": "public-seed-v1",
                "force": False,
                "suite": None,
                "allow_dirty_private_local": False,
            },
        )(),
    )
    monkeypatch.setattr(
        compare,
        "bless_run",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(FileExistsError("already exists")),
    )

    with pytest.raises(SystemExit, match="already exists"):
        compare.main()


def test_compare_main_forwards_private_dirty_escape_hatch(
    monkeypatch,
    tmp_path: Path,
    capsys,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda suite_name: tmp_path / suite_name)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    _write_json(run_dir / "metadata.json", _run_metadata(suite="private-local", dirty=True))
    _write_json(run_dir / "results.json", [_row("entry-1")])
    (run_dir / "summary.md").write_text("# summary\n")
    monkeypatch.setattr(
        compare,
        "_parse_args",
        lambda: type(
            "Args",
            (),
            {
                "command": "bless",
                "run_dir": str(run_dir),
                "baseline_name": "private-baseline",
                "force": False,
                "suite": "private-local",
                "allow_dirty_private_local": True,
            },
        )(),
    )

    compare.main()

    captured = capsys.readouterr()
    destination = tmp_path / "private-local" / "private-baseline"
    assert str(destination) in captured.out
    assert (destination / "metadata.json").exists()


def test_compare_main_exits_cleanly_for_value_error(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        compare,
        "_parse_args",
        lambda: type(
            "Args",
            (),
            {
                "command": "against-baseline",
                "run_dir": str(tmp_path / "run"),
                "baseline_name": "public-seed-v1",
                "suite": None,
            },
        )(),
    )
    monkeypatch.setattr(
        compare,
        "compare_to_baseline",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("bad suite")),
    )

    with pytest.raises(SystemExit, match="bad suite"):
        compare.main()


def test_compare_main_exits_cleanly_for_runtime_error(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        compare,
        "_parse_args",
        lambda: type(
            "Args",
            (),
            {
                "command": "against-baseline",
                "run_dir": str(tmp_path / "run"),
                "baseline_name": "public-seed-v1",
                "suite": None,
            },
        )(),
    )
    monkeypatch.setattr(
        compare,
        "compare_to_baseline",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("network failure")),
    )

    with pytest.raises(SystemExit, match="network failure"):
        compare.main()


def test_normalized_result_payload_tolerates_missing_nested_dicts() -> None:
    row = _row("entry-1")
    del row["result"]["audio_info"]
    del row["result"]["formants"]

    normalized = compare._normalized_result_payload(row)

    assert normalized["analysis_path"] == "<normalized>"
    assert normalized["result"]["timestamp"] == "<timestamp>"
    assert "audio_info" not in normalized["result"]
    assert "formants" not in normalized["result"]


def test_normalized_result_payload_tolerates_non_dict_result() -> None:
    row = _row("entry-1")
    row["result"] = "corrupted"

    normalized = compare._normalized_result_payload(row)

    assert normalized["analysis_path"] == "<normalized>"
    assert normalized["result"] == "corrupted"


def test_suite_from_run_dir_warns_on_missing_metadata(
    tmp_path: Path,
    caplog,
) -> None:
    caplog.set_level("WARNING")
    result = compare._suite_from_run_dir(tmp_path, None)

    assert result == "public-seed"
    assert "falling back to suite 'public-seed'" in caplog.text


def test_relation_checks_sustained_vowel_correct_ordering_produces_no_findings() -> None:
    findings = compare.relation_checks(
        [
            _row(
                "spaa-a",
                f1=800.0,
                f2=1300.0,
                relation_group="sustained-vowel-female",
                relation_role="a",
            ),
            _row(
                "spaa-e",
                f1=450.0,
                f2=2100.0,
                relation_group="sustained-vowel-female",
                relation_role="e",
            ),
            _row(
                "spaa-i",
                f1=300.0,
                f2=2300.0,
                relation_group="sustained-vowel-female",
                relation_role="i",
            ),
            _row(
                "spaa-o",
                f1=400.0,
                f2=800.0,
                relation_group="sustained-vowel-female",
                relation_role="o",
            ),
            _row(
                "spaa-u",
                f1=350.0,
                f2=700.0,
                relation_group="sustained-vowel-female",
                relation_role="u",
            ),
        ]
    )

    assert findings == []


def test_corridor_from_metadata_dir_rejects_an_unknown_mode(tmp_path: Path) -> None:
    _write_json(tmp_path / "metadata.json", {"suite": "sustained-vowel", "corridor": "sideways"})

    with pytest.raises(ValueError, match="Unsupported corridor mode: sideways"):
        compare.corridor_from_metadata_dir(tmp_path)


def _corridor_compare_fixture(tmp_path: Path, monkeypatch, *, run: str, baseline: str) -> Path:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline_dir = compare.baseline_dir("sustained-vowel-v1", "sustained-vowel")
    baseline_dir.mkdir(parents=True)
    row = _row("entry-1")
    _write_json(baseline_dir / "results.json", [compare._normalized_result_payload(row)])
    _write_json(baseline_dir / "metadata.json", {"suite": "sustained-vowel", "corridor": baseline})
    run_dir = tmp_path / "run"
    _write_json(run_dir / "results.json", [row])
    _write_json(run_dir / "metadata.json", {"suite": "sustained-vowel", "corridor": run})
    return run_dir


def test_compare_to_baseline_rejects_a_corridor_on_run_against_a_corridor_off_baseline(
    tmp_path: Path,
    monkeypatch,
) -> None:
    run_dir = _corridor_compare_fixture(tmp_path, monkeypatch, run="on", baseline="off")

    with pytest.raises(ValueError, match="Corridor mismatch"):
        compare.compare_to_baseline(run_dir, "sustained-vowel-v1", suite_name="sustained-vowel")


def test_compare_to_baseline_rejects_a_corridor_off_run_against_a_corridor_on_baseline(
    tmp_path: Path,
    monkeypatch,
) -> None:
    run_dir = _corridor_compare_fixture(tmp_path, monkeypatch, run="off", baseline="on")

    with pytest.raises(ValueError, match="Corridor mismatch"):
        compare.compare_to_baseline(run_dir, "sustained-vowel-v1", suite_name="sustained-vowel")


def test_compare_to_baseline_accepts_a_matching_corridor_on_leg(
    tmp_path: Path,
    monkeypatch,
) -> None:
    run_dir = _corridor_compare_fixture(tmp_path, monkeypatch, run="on", baseline="on")

    result = compare.compare_to_baseline(
        run_dir,
        "sustained-vowel-v1",
        suite_name="sustained-vowel",
    )

    assert result["passed"] is True


def test_compare_to_baseline_reports_a_missing_baseline_as_missing_not_corridor_off(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # A nonexistent baseline has no metadata.json, so an early corridor check
    # would call it "corridor-off" and blame a leg mismatch for a typo'd name.
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    run_dir = tmp_path / "run"
    _write_json(run_dir / "results.json", [_row("entry-1")])
    _write_json(run_dir / "metadata.json", {"suite": "sustained-vowel", "corridor": "on"})

    with pytest.raises(FileNotFoundError):
        compare.compare_to_baseline(run_dir, "does-not-exist", suite_name="sustained-vowel")


def test_bless_run_refuses_to_convert_a_baseline_to_the_other_corridor_leg(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # `--force` re-blesses one leg; it must never silently replace a corridor-off
    # continuity baseline with corridor-on numbers.
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    destination = compare.baseline_dir("sustained-vowel-v15", "sustained-vowel")
    destination.mkdir(parents=True)
    _write_json(destination / "results.json", [_row("entry-1")])
    _write_json(destination / "metadata.json", {"suite": "sustained-vowel", "corridor": "off"})

    run_dir = tmp_path / "run"
    _write_json(run_dir / "results.json", [_row("entry-1")])
    _write_json(
        run_dir / "metadata.json",
        {**_run_metadata(suite="sustained-vowel"), "corridor": "on"},
    )

    with pytest.raises(ValueError, match="refusing to bless a corridor-on run"):
        compare.bless_run(
            run_dir,
            "sustained-vowel-v15",
            force=True,
            suite_name="sustained-vowel",
        )


def test_bless_run_still_allows_reblessing_the_same_corridor_leg(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    destination = compare.baseline_dir("sustained-vowel-corridor-on-v1", "sustained-vowel")
    destination.mkdir(parents=True)
    _write_json(destination / "results.json", [_row("entry-1")])
    _write_json(destination / "metadata.json", {"suite": "sustained-vowel", "corridor": "on"})

    run_dir = tmp_path / "run"
    _write_json(run_dir / "results.json", [_row("entry-1")])
    _write_json(run_dir / "summary.md", "summary")
    _write_json(
        run_dir / "metadata.json",
        {**_run_metadata(suite="sustained-vowel"), "corridor": "on"},
    )

    blessed = compare.bless_run(
        run_dir,
        "sustained-vowel-corridor-on-v1",
        force=True,
        suite_name="sustained-vowel",
    )

    assert json.loads((blessed / "metadata.json").read_text())["corridor"] == "on"


def test_bless_run_preserves_the_corridor_mode_in_the_blessed_bundle(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # The blessed bundle is what a future compare reads to decide which leg it is.
    # If blessing dropped the field it would read back as "off" and the cross-leg
    # guard would degrade to always-pass.
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    run_dir = tmp_path / "run"
    _write_json(run_dir / "results.json", [_row("entry-1")])
    _write_json(run_dir / "summary.md", "summary")
    _write_json(
        run_dir / "metadata.json",
        {**_run_metadata(suite="sustained-vowel"), "corridor": "on"},
    )

    blessed = compare.bless_run(run_dir, "sv-corridor-on-v1", suite_name="sustained-vowel")

    assert compare.corridor_from_metadata_dir(blessed) == "on"


def test_compare_to_baseline_accepts_a_legacy_baseline_against_a_fresh_corridor_off_run(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # The real day-one case: a bundle blessed before the corridor field existed
    # vs. a fresh run that records `corridor: "off"`.
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("sustained-vowel-v15", "sustained-vowel")
    baseline.mkdir(parents=True)
    row = _row("entry-1")
    _write_json(baseline / "results.json", [compare._normalized_result_payload(row)])
    _write_json(baseline / "metadata.json", {"suite": "sustained-vowel", "subset": "all"})

    run_dir = tmp_path / "run"
    _write_json(run_dir / "results.json", [row])
    _write_json(run_dir / "metadata.json", {"suite": "sustained-vowel", "corridor": "off"})

    result = compare.compare_to_baseline(
        run_dir,
        "sustained-vowel-v15",
        suite_name="sustained-vowel",
    )

    assert result["passed"] is True


def test_exact_stability_check_rejects_a_bad_corridor_before_running_any_suite(
    monkeypatch,
) -> None:
    calls: list[object] = []
    monkeypatch.setattr(compare, "run_suite", lambda *a, **k: calls.append(k) or Path("/tmp/x"))

    with pytest.raises(ValueError, match="Unsupported corridor mode"):
        compare.exact_stability_check("sustained-vowel", corridor="sideways")

    assert calls == []


def test_exact_stability_check_threads_the_corridor_into_both_runs(
    tmp_path: Path,
    monkeypatch,
) -> None:
    # Passing it to only one run would compare an on-run against an off-run and
    # report the difference as nondeterminism.
    seen: list[str] = []

    def fake_run_suite(suite_name, *, subset="all", corridor="off"):
        seen.append(corridor)
        run_dir = tmp_path / f"run-{len(seen)}"
        _write_json(run_dir / "results.json", [_row("entry-1")])
        return run_dir

    monkeypatch.setattr(compare, "run_suite", fake_run_suite)

    result = compare.exact_stability_check("sustained-vowel", corridor="on")

    assert seen == ["on", "on"]
    assert result["corridor"] == "on"


@pytest.mark.parametrize("pitch_mean, drifts", [(120, False), (900, True)])
def test_method_version_mismatch_warns_and_still_checks_drift(
    tmp_path, monkeypatch, pitch_mean, drifts
):
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("methods")
    current = _row("entry-1", pitch_mean=pitch_mean)
    current["result"]["analysis_method_version"] = {
        "pitch.mean": "2",
        "formants.per_vowel.aggregate.f1_median": "4",
    }
    _write_json(baseline / "results.json", [_row("entry-1")])
    _write_json(tmp_path / "run" / "results.json", [current])
    result = compare.compare_to_baseline(tmp_path / "run", "methods")
    assert [
        warning["reason"]
        for warning in result["warnings"]
        if warning.get("comparator") == "analysis_method_version"
    ] == ["Analysis method version mismatch: pitch.mean"]
    assert any(f.get("metric") == "pitch.mean" for f in result["failures"]) is drifts


def test_method_version_change_outside_compared_metrics_does_not_warn(tmp_path, monkeypatch):
    monkeypatch.setattr(compare, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = compare.baseline_dir("methods")
    current = _row("entry-1")
    # Segment count has no tolerance, and the row carries no sibilant measurements.
    current["result"]["analysis_method_version"] = {
        "formants.per_vowel.evidence.segment_count": "3",
        "center_of_gravity_hz": "3",
    }
    _write_json(baseline / "results.json", [_row("entry-1")])
    _write_json(tmp_path / "run" / "results.json", [current])

    result = compare.compare_to_baseline(tmp_path / "run", "methods")

    assert [
        warning
        for warning in result["warnings"]
        if warning.get("comparator") == "analysis_method_version"
    ] == []
