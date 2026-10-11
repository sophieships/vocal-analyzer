from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import parselmouth
import pytest

from benchmarks import repeatability
from tests.helpers.streaming_audio import vowel_like_harmonic
from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_file


def _entry(reference: float | None, shifted: dict[str, float | None]) -> dict[str, object]:
    values: dict[str, dict[str, float | None]] = {
        "reference": dict.fromkeys(repeatability.HEADLINE_METRICS, reference)
    }
    for variant in repeatability.VARIANTS:
        measured = shifted.get(variant.variant_id, reference)
        values[variant.variant_id] = dict.fromkeys(repeatability.HEADLINE_METRICS, measured)
    return {"entry_id": "entry", "values": values}


def _free_fit(
    medians: dict[str, float | None],
    coefficients: dict[str, float],
    dispersion: float | None,
    canonical: float | None = None,
) -> dict[str, object]:
    return {
        "medians_hz": medians,
        "formant_dispersion_hz": canonical,
        "definitions": {
            "available-free": {"dispersion_hz": dispersion, "coefficients": coefficients}
        },
    }


def test_formant_diagnostics_sample_once_and_preserve_raw_medians(caplog) -> None:
    track = MagicMock()
    track.get_value_at_time.side_effect = [500.04, 1500.08, 6501.0, np.nan] * 2
    voiced = SimpleNamespace(voiced_times=[0.01, 0.02], total_frames=3)
    result = repeatability._formant_values(
        SimpleNamespace(voiced_info=voiced),
        repeatability.PreparedFormantAnalysis(formant=track, formant_ceiling_hz=6500.0),
    )
    assert track.get_value_at_time.call_count == 8
    assert result["medians_hz"] == {"f1": 500.04, "f2": 1500.08, "f3": None, "f4": None}
    assert result["canonical_medians_hz"] == {"f1": 500.0, "f2": 1500.1, "f3": 0.0, "f4": None}
    assert result["valid_frames"] == {"f1": 2, "f2": 2, "f3": 0, "f4": 0}
    assert result["coverage"] == {"f1": 1.0, "f2": 1.0, "f3": 0.0, "f4": 0.0}
    assert result["formant_dispersion_hz"] is None
    assert len(caplog.records) == 1
    assert "Discarded 2 out-of-band" in caplog.text


def test_summarize_reports_absolute_deltas_per_variant_and_pooled() -> None:
    entries = [
        _entry(1167.0, {"mp3-64k": 1188.0}),
        _entry(1100.0, {"mp3-64k": 1090.0, "resample-22k": 1103.0}),
    ]

    summary = repeatability.summarize(entries)["formant_dispersion_hz"]

    mp3 = summary["variants"]["mp3-64k"]
    assert mp3["n"] == 2
    assert mp3["max"] == 21.0
    assert mp3["median"] == 15.5
    pooled = summary["pooled"]
    assert pooled["n"] == 2 * len(repeatability.VARIANTS)
    assert pooled["max"] == 21.0


def test_summarize_counts_unavailable_pairs_without_comparing_them() -> None:
    entries = [
        _entry(None, {}),
        _entry(150.0, {"mp3-128k": None}),
    ]

    summary = repeatability.summarize(entries)["median_f0_hz"]

    assert summary["variants"]["mp3-128k"] == {"n": 0, "unavailable": 2}
    assert summary["variants"]["reanalysis"]["n"] == 1
    assert summary["variants"]["reanalysis"]["unavailable"] == 1
    assert summary["variants"]["reanalysis"]["max"] == 0.0


def test_serialized_report_preserves_primary_results_after_auxiliary_failures(
    tmp_path: Path, sine_170hz: parselmouth.Sound
) -> None:
    source = tmp_path / "source.wav"
    sine_170hz.scale_peak(0.5)
    sine_170hz.save(str(source), "WAV")
    output = tmp_path / "report.json"
    medians = {f"f{i}": (i - 0.5) * 1000 for i in range(1, 5)}
    reference = {
        "median_f0_hz": 160.0,
        "expressiveness_st": 2.0,
        "formant_dispersion_hz": 1000.0,
        "ceiling_hz": 5000.0,
        "medians_hz": medians,
        "definitions": repeatability.definition_matrix(medians),
    }
    variant = copy.deepcopy(reference)
    variant.update(formant_dispersion_hz=1010.0, ceiling_hz=5500.0)
    variant["medians_hz"] = {key: value * 1.01 for key, value in medians.items()}
    variant["definitions"] = repeatability.definition_matrix(variant["medians_hz"])

    def diagnose(path, config):
        if path.name == "rate-39690.wav":
            raise repeatability.AudioTooShortError("scaled acoustic failure")
        measured = variant if path.name == "reanalysis.wav" else reference
        return copy.deepcopy(measured), SimpleNamespace(sound=sine_170hz)

    args = argparse.Namespace(
        workers=1, output=output, no_ceiling_search=False, joint_scale_entry=["entry"]
    )
    manifest = SimpleNamespace(
        name="fixture",
        version="1",
        entries=[SimpleNamespace(entry_id="entry", speaker_id="speaker", dataset="fixture")],
    )
    pool = MagicMock()
    pool.__enter__.return_value.map.side_effect = lambda fn, *iters: map(fn, *iters)
    ffmpeg = SimpleNamespace(run=MagicMock(return_value=SimpleNamespace(stdout="ffmpeg test\n")))
    with (
        patch.object(repeatability, "_parse_args", return_value=args),
        patch.object(repeatability, "manifest_for_subset", return_value=manifest),
        patch.object(repeatability, "normalize_manifest", return_value={"entry": str(source)}),
        patch.object(repeatability, "ProcessPoolExecutor", return_value=pool),
        patch.object(repeatability, "VARIANTS", (repeatability.VARIANTS[0],)),
        patch.object(repeatability, "_diagnose", side_effect=diagnose),
        patch.object(
            repeatability,
            "prepare_formant_analysis",
            side_effect=[parselmouth.PraatError("crossed acoustic failure"), object()],
        ),
        patch.object(repeatability, "_formant_values", return_value=copy.deepcopy(variant)),
        patch.object(repeatability, "subprocess", ffmpeg),
        patch.object(repeatability, "git_metadata", return_value={}),
    ):
        repeatability.main()

    report = json.loads(output.read_text())
    entry = report["entries"][0]
    row = entry["values"]["reanalysis"]
    assert {key: row[key] for key in repeatability.HEADLINE_METRICS} == {
        "formant_dispersion_hz": 1010.0,
        "median_f0_hz": 160.0,
        "expressiveness_st": 2.0,
    }
    assert entry["failures"] == []
    crossed = row["crossed_ceilings"]
    assert crossed["variant_at_reference_ceiling"]["error_type"] == "PraatError"
    assert crossed["reference_at_variant_ceiling"]["formant_dispersion_hz"] == 1010.0
    assert crossed["input_effect_hz"] is None
    assert crossed["selection_effect_hz"] == pytest.approx(10.0)
    assert crossed["interaction_hz"] is None
    assert report["summary"]["formant_dispersion_hz"]["pooled"]["max"] == 10.0
    rows = report["joint_scaling"][0]["rows"]
    assert len(rows) == 6
    assert rows[0]["actual_scale"] == rows[0]["requested_scale"] == 0.9
    assert rows[0]["measured"] is None
    assert rows[0]["error_type"] == "AudioTooShortError"
    assert rows[1]["measured"]["formant_dispersion_hz"] == 1000.0
    assert report["metadata"]["environment"]["numpy_version"] == np.__version__


def test_attribution_splits_shared_formant_drift_from_coefficient_change() -> None:
    reference = _free_fit(
        {"f1": 500.0, "f2": 1500.0, "f3": 2500.0, "f4": None},
        {"f1": -0.5, "f2": 0.0, "f3": 0.5},
        1000.0,
        canonical=1000.0,
    )
    variant = _free_fit(
        {"f1": 510.0, "f2": 1520.0, "f3": 2550.0, "f4": None},
        {"f1": -0.4, "f2": 0.0, "f3": 0.6},
        1326.0,
        canonical=1326.1,
    )

    result = repeatability.attribution(reference, variant)

    assert result["state"] == "complete"
    assert result["formant_contributions_hz"] == pytest.approx({"f1": -4.5, "f2": 0.0, "f3": 27.5})
    assert result["support_change_hz"] == pytest.approx(303.0)
    assert result["unrounded_delta_hz"] == pytest.approx(326.0)
    assert sum(result["formant_contributions_hz"].values()) + result[
        "support_change_hz"
    ] == pytest.approx(result["unrounded_delta_hz"])
    assert result["canonical_delta_hz"] == pytest.approx(326.1)
    assert result["rounding_residual_hz"] == pytest.approx(0.1)


def test_attribution_assigns_a_gained_formant_entirely_to_support_change() -> None:
    reference = _free_fit(
        {"f1": 500.0, "f2": 1500.0, "f3": 2500.0, "f4": None},
        {"f1": -0.5, "f2": 0.0, "f3": 0.5},
        1000.0,
    )
    variant = _free_fit(
        {"f1": 520.0, "f2": 1500.0, "f3": 2500.0, "f4": 3600.0},
        {"f1": -0.3, "f2": -0.1, "f3": 0.1, "f4": 0.3},
        1024.0,
        canonical=1024.0,
    )

    result = repeatability.attribution(reference, variant)

    assert result["formant_contributions_hz"] == pytest.approx({"f1": -8.0, "f2": 0.0, "f3": 0.0})
    assert result["support_change_hz"] == pytest.approx(32.0)
    assert result["unrounded_delta_hz"] == pytest.approx(24.0)
    assert result["canonical_delta_hz"] is None
    assert result["rounding_residual_hz"] is None


def test_attribution_is_unavailable_when_either_fit_has_no_dispersion() -> None:
    reference = _free_fit({"f1": 500.0}, {"f1": 1.0}, 1000.0)
    variant = _free_fit({"f1": None}, {}, None)

    assert repeatability.attribution(reference, variant) == {"state": "unavailable"}
    assert repeatability.attribution(variant, reference) == {"state": "unavailable"}


def _at_dispersion(dispersion: float, ceiling: float) -> dict[str, object]:
    return {
        "ceiling_hz": ceiling,
        "definitions": {"available-free": {"dispersion_hz": dispersion}},
    }


def test_crossed_ceilings_separates_input_selection_and_interaction_effects() -> None:
    reference = _at_dispersion(1000.0, 5000.0)
    variant = _at_dispersion(1045.0, 5500.0)
    reference_workspace = SimpleNamespace(sound="reference sound")
    variant_workspace = SimpleNamespace(sound="variant sound")
    variant_at_reference = _at_dispersion(1010.0, 5000.0)
    reference_at_variant = _at_dispersion(1030.0, 5500.0)

    with (
        patch.object(
            repeatability,
            "prepare_formant_analysis",
            side_effect=["variant fit", "reference fit"],
        ) as prepare,
        patch.object(
            repeatability,
            "_formant_values",
            side_effect=[variant_at_reference, reference_at_variant],
        ) as values,
    ):
        result = repeatability._crossed_ceilings(
            reference, variant, reference_workspace, variant_workspace
        )

    assert prepare.call_args_list == [
        (("variant sound",), {"max_formant": 5000.0}),
        (("reference sound",), {"max_formant": 5500.0}),
    ]
    assert values.call_args_list == [
        ((variant_workspace, "variant fit"),),
        ((reference_workspace, "reference fit"),),
    ]
    assert result["variant_at_reference_ceiling"] is variant_at_reference
    assert result["reference_at_variant_ceiling"] is reference_at_variant
    assert result["input_effect_hz"] == pytest.approx(10.0)
    assert result["selection_effect_hz"] == pytest.approx(30.0)
    assert result["interaction_hz"] == pytest.approx(5.0)


def test_measure_entry_reports_an_unusable_reference_for_every_variant(tmp_path: Path) -> None:
    with patch.object(
        repeatability,
        "_diagnose",
        side_effect=repeatability.UnusableAudioError("no voiced audio"),
    ):
        result = repeatability.measure_entry("entry", tmp_path / "reference.wav", AnalysisConfig())

    empty = {"median_f0_hz": None, "formant_dispersion_hz": None, "expressiveness_st": None}
    assert result == {
        "entry_id": "entry",
        "values": {
            "reference": empty,
            "reanalysis": empty,
            "mp3-128k": empty,
            "mp3-64k": empty,
            "resample-48k": empty,
            "resample-22k": empty,
            "resample-16k": empty,
        },
        "failures": [
            {
                "variant_id": "reference",
                "error_type": "UnusableAudioError",
                "error": "no voiced audio",
            }
        ],
    }


def test_measure_entry_keeps_attribution_for_variants_beside_a_failed_one(
    tmp_path: Path,
) -> None:
    source = tmp_path / "reference.wav"
    source.write_bytes(b"pcm")
    reference = _free_fit({"f1": 500.0}, {"f1": 1.0}, 500.0) | {"ceiling_hz": 5000.0}
    variant = _free_fit({"f1": 512.0}, {"f1": 1.0}, 512.0) | {"ceiling_hz": 5000.0}

    def diagnose(path: Path, config: AnalysisConfig):
        if path.name == "broken.wav":
            raise parselmouth.PraatError("decoder failed")
        return copy.deepcopy(variant if path.name == "ok.wav" else reference), None

    variants = (
        repeatability.Variant("broken", ".wav", repeatability._copy_reference),
        repeatability.Variant("ok", ".wav", repeatability._copy_reference),
    )
    with (
        patch.object(repeatability, "VARIANTS", variants),
        patch.object(repeatability, "_diagnose", side_effect=diagnose),
    ):
        result = repeatability.measure_entry("entry", source, AnalysisConfig())

    assert result["failures"] == [
        {"variant_id": "broken", "error_type": "PraatError", "error": "decoder failed"}
    ]
    assert result["values"]["broken"] == {
        "median_f0_hz": None,
        "formant_dispersion_hz": None,
        "expressiveness_st": None,
    }
    ok = result["values"]["ok"]
    assert ok["attribution"]["formant_contributions_hz"] == pytest.approx({"f1": 12.0})
    assert ok["attribution"]["unrounded_delta_hz"] == pytest.approx(12.0)
    assert "crossed_ceilings" not in ok


def test_joint_scaling_returns_no_rows_when_the_reference_fails(tmp_path: Path) -> None:
    with patch.object(
        repeatability,
        "_diagnose",
        side_effect=repeatability.AudioTooShortError("too short"),
    ):
        result = repeatability.joint_scaling("entry", tmp_path / "reference.wav", AnalysisConfig())

    assert result == {
        "entry_id": "entry",
        "reference": None,
        "rows": [],
        "error_type": "AudioTooShortError",
        "error": "too short",
    }


@pytest.fixture
def vowel_wav(tmp_path: Path) -> Path:
    fixture = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=44_100,
        duration_s=1.5,
        formants_hz=(550.0, 1650.0, 2750.0, 3850.0),
        bandwidth_hz=120.0,
    )
    path = tmp_path / "vowel.wav"
    sound = parselmouth.Sound(fixture.samples.astype(float), sampling_frequency=44_100)
    sound.save(str(path), "WAV")
    return path


@pytest.mark.parametrize(
    ("optimize", "expected_state"),
    [(True, "corridor-plausible"), (False, "heuristic-disabled")],
)
def test_diagnose_reports_the_ceiling_and_medians_of_the_analysis_it_wraps(
    vowel_wav: Path, optimize: bool, expected_state: str
) -> None:
    config = AnalysisConfig(optimize_formant_ceiling=optimize)

    result, workspace = repeatability._diagnose(vowel_wav, config)

    analysis = analyze_file(vowel_wav, config)
    assert result["selection_state"] == expected_state
    assert (result["selection"] is not None) is optimize
    assert result["ceiling_hz"] == analysis.formants.formant_ceiling_hz
    assert result["formant_dispersion_hz"] == analysis.formants.formant_dispersion_hz
    assert result["formant_dispersion_hz"] is not None
    assert result["median_f0_hz"] == analysis.pitch.median
    assert result["expressiveness_st"] == analysis.pitch.std_dev_semitones
    assert result["input_sample_rate_hz"] == 44_100.0
    assert result["interval_seconds"] == [0.0, pytest.approx(1.5)]
    assert workspace.selected_formant_ceiling_hz == result["ceiling_hz"]


def _diagnostics_entry(
    reference: dict[str, tuple[float | None, list[int]]],
    variant: dict[str, tuple[float | None, list[int]]],
    **extra: object,
) -> dict[str, object]:
    def definitions(fits: dict[str, tuple[float | None, list[int]]]) -> dict[str, object]:
        return {
            name: {"dispersion_hz": dispersion, "support": support}
            for name, (dispersion, support) in fits.items()
        }

    return {
        "values": {
            "reference": {"definitions": definitions(reference)},
            "reanalysis": {"definitions": definitions(variant)} | extra,
        }
    }


def test_summarize_diagnostics_pools_paired_deltas_support_and_attribution() -> None:
    entries = [
        _diagnostics_entry(
            {"available-free": (1000.0, [1, 2, 3, 4]), "f123-free": (990.0, [1, 2, 3])},
            {"available-free": (1010.0, [1, 2, 3]), "f123-free": (1020.0, [1, 2, 3])},
            attribution={
                "formant_contributions_hz": {"f1": 4.0, "f2": 6.0},
                "support_change_hz": 0.0,
                "rounding_residual_hz": 0.05,
            },
            crossed_ceilings={
                "input_effect_hz": 6.0,
                "selection_effect_hz": -2.0,
                "interaction_hz": None,
            },
        ),
        _diagnostics_entry(
            {"available-free": (1100.0, [1, 2, 3, 4])},
            {"available-free": (None, [1, 2])},
            attribution={"state": "unavailable"},
        ),
        _diagnostics_entry(
            {"available-free": (1200.0, [1, 2, 3, 4])},
            {"available-free": (1194.0, [1, 2, 3, 4])},
            attribution={
                "formant_contributions_hz": {"f1": -2.0, "f2": -1.0},
                "support_change_hz": -3.0,
                "rounding_residual_hz": None,
            },
        ),
    ]

    with patch.object(repeatability, "VARIANTS", (repeatability.VARIANTS[0],)):
        summary = repeatability.summarize_diagnostics(entries)

    free = summary["definitions"]["available-free"]["reanalysis"]
    assert free["absolute_delta_hz"] == pytest.approx(
        {"n": 2, "median": 8.0, "p90": 9.6, "p95": 9.8, "max": 10.0}
    )
    assert free["mean_signed_delta_hz"] == pytest.approx(2.0)
    assert free["mean_bias_from_current_definition_hz"] == pytest.approx(0.0)
    assert free["unavailable_pairs"] == 1
    assert free["support_counts"] == {"1,2,3": 1, "1,2,3,4": 1}
    f123 = summary["definitions"]["f123-free"]["reanalysis"]
    assert f123["mean_signed_delta_hz"] == pytest.approx(30.0)
    assert f123["mean_bias_from_current_definition_hz"] == pytest.approx(10.0)
    assert f123["unavailable_pairs"] == 2
    assert f123["support_counts"] == {"1,2,3": 1}
    assert summary["definitions"]["f123-origin"]["reanalysis"]["absolute_delta_hz"] == {"n": 0}
    assert summary["ceiling_switch_pairs"] == 1
    effects = summary["attribution"]
    assert {key: value["mean_signed_hz"] for key, value in effects.items()} == pytest.approx(
        {
            "f1": 1.0,
            "f2": 2.5,
            "support_change_hz": -1.5,
            "rounding_residual_hz": 0.05,
            "input_effect_hz": 6.0,
            "selection_effect_hz": -2.0,
        }
    )
    assert effects["f1"]["absolute_hz"] == pytest.approx(
        {"n": 2, "median": 3.0, "p90": 3.8, "p95": 3.9, "max": 4.0}
    )
