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


def _entry(reference: float | None, shifted: dict[str, float | None]) -> dict[str, object]:
    values: dict[str, dict[str, float | None]] = {
        "reference": dict.fromkeys(repeatability.HEADLINE_METRICS, reference)
    }
    for variant in repeatability.VARIANTS:
        measured = shifted.get(variant.variant_id, reference)
        values[variant.variant_id] = dict.fromkeys(repeatability.HEADLINE_METRICS, measured)
    return {"entry_id": "entry", "values": values}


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
