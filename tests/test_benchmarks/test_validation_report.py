from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from benchmarks import validation_report


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _run_dir(tmp_path: Path, *, suite: str = "gold-standard", comparison: bool = True) -> Path:
    run_dir = tmp_path / "run"
    _write_json(
        run_dir / "metadata.json",
        {
            "timestamp": "2026-05-07T10:00:00+00:00",
            "suite": suite,
            "subset": "all",
            "baseline_version": "v0.3-formant-anchor",
            "git": {
                "sha": "abc123",
                "short_sha": "abc123",
                "branch": "feature",
                "dirty": False,
            },
            "environment": {
                "machine": "test",
                "platform": "test",
                "python_version": "3.14",
                "parselmouth_version": "0.4.7",
            },
            "artifact_dir": str(run_dir),
        },
    )
    _write_json(
        run_dir / "results.json",
        [
            {
                "entry_id": "gold-standard-spaa-female-a",
                "dataset": "spaa_vowels",
                "bucket": "external_formant_anchor",
                "speaker_id": "spaa-female",
                "source_kind": "public",
                "analysis_path": "/tmp/a.wav",
                "analysis_modes": ["whole_recording"],
                "metadata": {
                    "expected_warnings": ["low_snr"],
                    "expected_values": {
                        "formants": {
                            "f1_median": 1049.1,
                            "f2_median": 1389.8,
                            "f3_median": 2771.6,
                        }
                    },
                    "reference_source": {
                        "validation_boundary": (
                            "Licensed acoustic formant reproducibility anchor only; "
                            "not perceptual, listener, gender-classification, or "
                            "clinical validation."
                        )
                    },
                },
                "result": {
                    "pitch": {"median": 120.0},
                    "pitch_reference": {
                        "method": "ptdb_tug_ref_frame_metrics_v1",
                        "time_step_s": 0.01,
                        "gross_pitch_error_threshold": 0.2,
                        "alignment": "center_trim_to_shorter_track",
                        "effective_floor_hz": 75.0,
                        "effective_ceiling_hz": 600.0,
                        "metrics": {
                            "vuv_agreement": 0.95,
                            "gross_pitch_error_rate": 0.02,
                            "fine_pitch_mae_hz": 3.5,
                        },
                    },
                    "formants": {
                        "available_modes": ["whole_recording"],
                        "f1_median": 1200.0,
                        "f2_median": 1389.8,
                        "f3_median": 2771.6,
                        "whole_recording": {
                            "f1_median": 1200.0,
                        },
                    },
                    "harmonicity": {"mean_hnr_db": 12.0},
                    "metric_evidence": {
                        "voice_quality": {"confidence": "low", "reasons": ["low_snr"]}
                    },
                    "speaker_similarity": {"score": 0.81},
                    "timestamp": "2026-05-07T10:00:00+00:00",
                },
                "classifications": {},
                "summary": "summary",
                "insight_count": 3,
            },
            {
                "entry_id": "synthetic-vq-clean-a",
                "dataset": "synthetic_voice_quality",
                "bucket": "synthetic_voice_quality_anchor",
                "speaker_id": "synthetic-vq",
                "source_kind": "public",
                "analysis_path": "/tmp/vq.wav",
                "analysis_modes": ["whole_recording"],
                "metadata": {
                    "tags": ["gold_standard", "voice_quality_anchor", "synthetic"],
                    "comparator_metadata": {
                        "comparator": "voice_quality_offline",
                        "status": "ok",
                        "values": {
                            "voice_quality.cpps_db": 23.31,
                            "voice_quality.jitter_local_percent": 0.4,
                            "voice_quality.shimmer_local_percent": 3.0,
                            "voice_quality.alpha_ratio_db": -7.0,
                        },
                    },
                    "reference_source": {
                        "validation_boundary": (
                            "Project-generated acoustic voice-quality seeded-noise "
                            "fixture only; not perceptual or clinical validation."
                        )
                    },
                },
                "result": {
                    "pitch": {"median": 120.0},
                    "formants": {
                        "available_modes": ["whole_recording"],
                        "f1_median": 800.0,
                        "f2_median": 1200.0,
                        "f3_median": 2300.0,
                    },
                    "harmonicity": {"mean_hnr_db": 72.6},
                    "voice_quality": {
                        "cpps_db": 23.35,
                        "residual_h1_db": 0.0,
                        "corrected_h1_h2_db": -0.4,
                        "raw_h1_h2_db": 1.32,
                        "h1_a3_db": -8.0,
                        "alpha_ratio_db": -7.07,
                        "hammarberg_index_db": 5.5,
                        "spectral_slope_db_per_oct": -6.25,
                        "jitter_local_percent": 0.42,
                        "shimmer_local_percent": 3.25,
                    },
                    "metric_evidence": {
                        "voice_quality": {"confidence": "high", "reasons": []}
                    },
                    "timestamp": "2026-05-07T10:00:00+00:00",
                },
                "classifications": {},
                "summary": "summary",
                "insight_count": 3,
            }
        ],
    )
    _write_json(run_dir / "failures.json", [])
    if comparison:
        _write_json(
            run_dir / "comparison.json",
            {
                "baseline_name": "gold-standard-v0",
                "run_dir": str(run_dir),
                "total_files": 1,
                "failures": [
                    {
                        "entry_id": "gold-standard-spaa-female-a",
                        "kind": "gold_standard_deviation",
                        "metric": "formants.f1_median",
                        "expected": 1049.1,
                        "actual": 1200.0,
                        "delta": 150.9,
                        "allowed": 80.0,
                    },
                    {
                        "entry_id": "gold-standard-spaa-female-a",
                        "kind": "metric_delta",
                        "metric": "pitch.median",
                        "expected": 118.0,
                        "actual": 120.0,
                        "delta": 2.0,
                        "allowed": 5.0,
                    },
                ],
                "warnings": [],
                "info": [{"entry_id": "other", "kind": "missing_in_current_run"}],
                "passed": False,
                "summary": {"failure_count": 2, "warning_count": 0, "info_count": 1},
            },
        )
    return run_dir


def test_build_validation_report_schema(tmp_path: Path) -> None:
    report = validation_report.build_validation_report(_run_dir(tmp_path))

    assert report["schema_version"] == "validation-report-v2"
    assert report["suite"] == "gold-standard"
    assert report["license_lane"] == "gold-standard"
    assert report["comparison_status"] == "compared"
    assert report["counts"]["comparison_failures"] == 2
    assert report["counts"]["comparison_info"] == 1
    assert report["expected_value_deviations"][0]["kind"] == "gold_standard_deviation"
    assert report["baseline_drift"][0]["kind"] == "metric_delta"
    assert report["evidence_tiers"]["formants.f1_median"] == "externally anchored"
    assert report["evidence_tiers"]["formants.whole_recording.f1_median"] == "externally anchored"
    assert report["evidence_tiers"]["pitch.median"] == "continuity-tested"
    assert report["pitch_reference_aggregate"]["fine_pitch_mae_hz"]["n"] == 1
    assert (
        report["pitch_reference_aggregate"]["gross_pitch_error_rate"]["mean"] == 0.02
    )
    assert report["evidence_tiers"]["speaker_similarity.score"] == "experimental"
    assert "not claim perceptual" in report["validation_boundary"]
    assert "pathology" in report["validation_boundary"]
    assert "diagnostic" in report["validation_boundary"]
    assert "validation_scope" in report
    assert "No perceptual-correlation" in report["non_claims"][0]
    assert any("pathology" in claim for claim in report["non_claims"])
    assert any("clinical diagnosis" in claim for claim in report["non_claims"])
    assert report["corpus_provenance"]
    aggregate = report["expected_value_aggregate"]
    assert aggregate["row_count"] == 1
    assert aggregate["metric_count"] == 3
    assert aggregate["metrics"]["formants.f1_median"]["bias"] == 150.9
    assert aggregate["metrics"]["formants.f1_median"]["mae"] == 150.9
    assert aggregate["metrics"]["formants.f1_median"]["fail_count"] == 1
    assert aggregate["metrics"]["formants.f2_median"]["pass_count"] == 1
    assert (
        aggregate["metrics"]["formants.f1_median"]["limits_of_agreement"]["status"]
        == "insufficient_n"
    )
    assert (
        aggregate["metrics"]["formants.f1_median"]["limits_of_agreement"]["minimum_n"]
        == 10
    )
    assert report["voice_quality_aggregate"]["row_count"] == 1
    assert (
        report["voice_quality_aggregate"]["metrics"]["voice_quality.cpps_db"]["mean"]
        == 23.35
    )
    assert (
        report["voice_quality_aggregate"]["metrics"]["voice_quality.h1_a3_db"][
            "missing_rate"
        ]
        == 0.0
    )
    assert (
        report["voice_quality_aggregate"]["metrics"][
            "voice_quality.hammarberg_index_db"
        ]["mean"]
        == 5.5
    )
    assert (
        report["voice_quality_aggregate"]["metrics"][
            "voice_quality.spectral_slope_db_per_oct"
        ]["evidence_tier"]
        == "descriptive only"
    )
    assert (
        report["voice_quality_aggregate"]["metrics"][
            "voice_quality.jitter_local_percent"
        ]["mean"]
        == 0.42
    )
    comparator = report["voice_quality_aggregate"]["comparator_agreement"][
        "voice_quality_offline"
    ]
    assert comparator["row_count"] == 1
    assert comparator["status_counts"] == {"ok": 1}
    assert comparator["metrics"]["voice_quality.cpps_db"]["bias"] == 0.04
    assert comparator["metrics"]["voice_quality.cpps_db"]["mae"] == 0.04
    assert comparator["metrics"]["voice_quality.cpps_db"]["pass_count"] == 1
    assert comparator["metrics"]["voice_quality.alpha_ratio_db"]["unchecked_count"] == 1
    assert comparator["issue_counts"] == {}
    assert report["voice_quality_aggregate"]["confidence_counts"] == {"high": 1}
    assert report["warning_expectation_summary"]["checked_rows"] == 1
    assert report["warning_expectation_summary"]["passing_rows"] == 1
    assert report["warning_expectation_summary"]["expected_reason_counts"] == {
        "low_snr": 1
    }


def test_build_validation_report_supports_robustness_subset_schema(tmp_path: Path) -> None:
    run_dir = _run_dir(tmp_path, suite="public-seed")
    metadata = json.loads((run_dir / "metadata.json").read_text())
    metadata["subset"] = "robustness"
    _write_json(run_dir / "metadata.json", metadata)
    rows = json.loads((run_dir / "results.json").read_text())
    rows[0]["entry_id"] = "control-noise-cmu-rms-a0010"
    rows[0]["dataset"] = "derived_controls"
    rows[0]["bucket"] = "edge_controls"
    rows[0]["source_kind"] = "derived"
    rows[0]["metadata"].update(
        {
            "control_id": "control-noise-cmu-rms-a0010",
            "base_entry_id": "clean-source",
            "stressor_family": "noise",
            "stressor_sweep": "background-noise",
            "stressor_severity": "mild",
            "stressor_parameters": {"noise_sigma": 0.01},
            "expected_warnings": ["low_snr"],
        }
    )
    rows[0]["result"]["metric_evidence"] = {
        "voice_quality": {"confidence": "low", "reasons": ["low_snr"]}
    }
    rows[1]["entry_id"] = "clean-source"
    rows[1]["metadata"] = {"tags": []}
    rows[1]["result"]["pitch"]["median"] = 100.0
    _write_json(run_dir / "results.json", rows[:2])

    report = validation_report.build_validation_report(run_dir)

    assert report["schema_version"] == "validation-report-v2"
    assert report["run_metadata"]["subset"] == "robustness"
    assert report["warning_expectation_summary"]["checked_rows"] == 1
    assert report["warning_expectation_summary"]["passing_rows"] == 1
    stressor = report["stressor_aggregate"]
    assert stressor["row_count"] == 1
    noise = stressor["families"]["noise"]
    assert noise["warning_contract"]["recall"] == 1.0
    assert noise["warning_contract"]["precision"] == 1.0
    assert noise["confidence_downgrade"]["downgrade_rate"] == 1.0
    assert noise["metric_missing_rates"]["overall"]["checked_count"] > 0
    assert noise["drift_vs_clean"]["clean_matched_rows"] == 1
    assert noise["drift_vs_clean"]["metrics"]["pitch.median"]["bias"] == 20.0
    assert "noise/mild" in stressor["family_severities"]
    rendered = validation_report.render_markdown(report)
    assert "## Synthetic Stressor Aggregates" in rendered
    assert "`noise`" in rendered


def test_stressor_aggregate_covers_partial_contracts_and_missing_metrics() -> None:
    rows = [
        {
            "entry_id": "clean-source",
            "metadata": {},
            "result": {"pitch": {"mean": 100.0, "median": 100.0}},
        },
        {
            "entry_id": "control-noise",
            "metadata": {
                "base_entry_id": "clean-source",
                "stressor_family": "noise",
                "stressor_severity": "severe",
                "expected_warnings": ["low_snr", "clipping_detected"],
            },
            "result": {
                "pitch": {"mean": 111.0},
                "metric_evidence": {
                    "voice_quality": {
                        "confidence": "moderate",
                        "reasons": ["low_snr", "unexpected_reason"],
                    }
                },
            },
        },
        {
            "entry_id": "malformed-clean",
            "metadata": "not a mapping",
            "result": {"pitch": {"mean": 1.0}},
        },
    ]

    aggregate = validation_report._stressor_aggregate(rows)

    noise = aggregate["families"]["noise"]
    warning_contract = noise["warning_contract"]
    assert warning_contract["recall"] == 0.5
    assert warning_contract["precision"] == 0.5
    assert warning_contract["missing_reason_count"] == 1
    assert warning_contract["unexpected_reason_count"] == 1
    assert noise["metric_missing_rates"]["metrics"]["pitch.median"]["missing_rate"] == 1.0
    assert noise["confidence_downgrade"]["downgrade_rate"] == 1.0
    assert noise["drift_vs_clean"]["clean_matched_rows"] == 1
    assert noise["drift_vs_clean"]["metrics"]["pitch.mean"]["bias"] == 11.0


def test_expected_value_aggregate_covers_unchecked_missing_and_limits() -> None:
    rows = [
        {
            "entry_id": f"pitch-row-{index}",
            "metadata": {"expected_values": {"pitch": {"median": 100.0}}},
            "result": {"pitch": {"median": 100.0 + index}},
        }
        for index in range(10)
    ]
    rows.append(
        {
            "entry_id": "custom-unchecked",
            "metadata": {
                "expected_values": {
                    "custom": {"foo": 1.0},
                    "formants": {"f4_median": 4000.0},
                }
            },
            "result": {"custom": {"foo": 2.0}, "formants": {}},
        }
    )

    aggregate = validation_report._expected_value_aggregate(rows, "gold-standard")

    pitch = aggregate["metrics"]["pitch.median"]
    assert pitch["limits_of_agreement"]["method"] == "mean_difference_plus_minus_1.96_sd"
    assert pitch["limits_of_agreement"]["n"] == 10
    assert pitch["bias"] == 4.5
    assert pitch["mae"] == 4.5
    custom = aggregate["metrics"]["custom.foo"]
    assert custom["unchecked_count"] == 1
    assert custom["measured_count"] == 1
    missing = aggregate["metrics"]["formants.f4_median"]
    assert missing["missing_count"] == 1
    assert missing["measured_count"] == 0
    assert "bias" not in missing


def test_build_validation_report_without_comparison_file(tmp_path: Path) -> None:
    report = validation_report.build_validation_report(_run_dir(tmp_path, comparison=False))

    assert report["comparison_status"] == "not_compared"
    assert report["counts"]["comparison_failures"] == 0
    assert report["counts"]["comparison_warnings"] == 0
    assert report["counts"]["comparison_info"] == 0
    assert report["expected_value_deviations"] == []
    assert report["baseline_drift"] == []


def test_voice_quality_comparator_agreement_reports_malformed_values(
    tmp_path: Path,
) -> None:
    rows = json.loads((_run_dir(tmp_path) / "results.json").read_text())
    voice_row = rows[1]
    malformed_row = deepcopy(voice_row)
    malformed_row["entry_id"] = "synthetic-vq-malformed"
    malformed_row["metadata"]["comparator_metadata"] = "not a mapping"
    skipped_row = deepcopy(voice_row)
    skipped_row["entry_id"] = "synthetic-vq-skipped"
    skipped_row["metadata"]["comparator_metadata"] = {
        "comparator": "voice_quality_offline",
        "status": "error",
        "values": {"voice_quality.cpps_db": 23.0},
    }
    nonfinite_row = deepcopy(voice_row)
    nonfinite_row["entry_id"] = "synthetic-vq-nonfinite"
    nonfinite_row["metadata"]["comparator_metadata"] = {
        "comparator": "voice_quality_offline",
        "status": "ok",
        "values": {
            "voice_quality.cpps_db": float("nan"),
            "voice_quality.jitter_local_percent": float("inf"),
            "voice_quality.shimmer_local_percent": True,
            "voice_quality.alpha_ratio_db": "bad",
            7: 1.0,
        },
    }

    aggregate = validation_report._voice_quality_comparator_agreement(
        [malformed_row, skipped_row, nonfinite_row]
    )

    assert aggregate["<malformed>"]["status_counts"] == {"malformed": 1}
    assert aggregate["<malformed>"]["issue_counts"] == {"malformed_metadata": 1}
    offline = aggregate["voice_quality_offline"]
    assert offline["status_counts"] == {"error": 1, "ok": 1}
    assert offline["metrics"] == {}
    assert offline["issue_counts"] == {
        "bool_value": 1,
        "non_finite_value": 2,
        "non_numeric_value": 1,
        "non_ok_status": 1,
        "non_string_metric_path": 1,
    }


def test_voice_quality_aggregate_empty_without_anchor_rows(tmp_path: Path) -> None:
    run_dir = _run_dir(tmp_path)
    rows = json.loads((run_dir / "results.json").read_text())
    rows = [row for row in rows if row["dataset"] != "synthetic_voice_quality"]
    _write_json(run_dir / "results.json", rows)

    report = validation_report.build_validation_report(run_dir)

    assert report["voice_quality_aggregate"] == {}


def test_build_validation_report_rejects_unsupported_suite(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="supported benchmark suite"):
        validation_report.build_validation_report(_run_dir(tmp_path, suite="unknown-suite"))


def test_render_validation_report_markdown(tmp_path: Path) -> None:
    report = validation_report.build_validation_report(_run_dir(tmp_path))

    rendered = validation_report.render_markdown(report)

    assert "# Validation Report" in rendered
    assert "## Corpus Provenance" in rendered
    assert "## Validation Scope" in rendered
    assert "## Non-Claims" in rendered
    assert "Comparison status: compared" in rendered
    assert "gold_standard_deviation" in rendered
    assert "formants.f1_median" in rendered
    assert "## Expected-Value Aggregate Statistics" in rendered
    assert "## Pitch REF Frame Metrics" in rendered
    assert "## Voice-Quality Acoustic Metrics" in rendered
    assert "## Voice-Quality Comparator Agreement" in rendered
    assert "## Warning Expectations" in rendered
    assert "voice_quality.cpps_db" in rendered
    assert "voice_quality.jitter_local_percent" in rendered
    assert "voice_quality.hammarberg_index_db" in rendered
    assert "voice_quality_offline" in rendered
    assert "tier=descriptive only" in rendered
    assert "externally anchored" in rendered
    assert "not perceptual" in rendered


def test_write_validation_report_outputs_json_and_markdown(tmp_path: Path) -> None:
    run_dir = _run_dir(tmp_path)

    validation_report.write_validation_report(run_dir)

    assert (run_dir / "validation-report.json").exists()
    assert (run_dir / "validation-report.md").exists()


def test_main_writes_requested_outputs(tmp_path: Path) -> None:
    run_dir = _run_dir(tmp_path)
    json_path = tmp_path / "custom-report.json"
    markdown_path = tmp_path / "custom-report.md"

    validation_report.main(
        [
            str(run_dir),
            "--json",
            str(json_path),
            "--markdown",
            str(markdown_path),
        ]
    )

    assert json.loads(json_path.read_text())["schema_version"] == "validation-report-v2"
    assert "# Validation Report" in markdown_path.read_text()
