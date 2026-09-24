from __future__ import annotations

import json
from pathlib import Path

from benchmarks import corridor_survey
from benchmarks.manifest_gold_standard import GOLD_STANDARD_MANIFEST
from benchmarks.manifest_public import PUBLIC_SEED_MANIFEST
from benchmarks.validation import synthetic_formants
from vocal_analyzer.engine.formant_analysis import CORRIDOR_CEILINGS_HZ

SPEECH_WAV = Path(__file__).resolve().parents[2] / "spikes" / "fixtures" / "cmu-slt-a0001.wav"


def test_survey_reports_ceilings_and_truth_errors_on_two_fixture_wavs(
    tmp_path: Path,
) -> None:
    anchor_entry = next(
        entry
        for entry in GOLD_STANDARD_MANIFEST.entries
        if entry.entry_id == "synthetic-formant-female_like-low_f0-i"
    )
    anchor_wav = tmp_path / anchor_entry.normalized_name
    synthetic_formants.materialize_entry(
        GOLD_STANDARD_MANIFEST.archive(anchor_entry.archive_key), anchor_entry, anchor_wav
    )
    speech_entry = next(
        entry for entry in PUBLIC_SEED_MANIFEST.entries if entry.entry_id == "cmu-slt-a0001"
    )
    targets = [
        corridor_survey.SurveyTarget("gold-standard", anchor_entry, anchor_wav),
        corridor_survey.SurveyTarget("public-seed", speech_entry, SPEECH_WAV),
    ]

    before = corridor_survey.run_survey(targets)
    anchor_row, speech_row = before["rows"]

    assert before["failures"] == []
    truth = corridor_survey.truth_formants(anchor_entry)
    assert truth is not None
    corridor = anchor_row["corridor"]
    assert corridor["ceiling_hz"] in CORRIDOR_CEILINGS_HZ
    assert corridor["signed_error_hz"] == {
        key: round(corridor[key] - truth[key], 1) for key in corridor_survey.FORMANT_KEYS
    }
    assert "score" in corridor["diagnostics"]
    assert speech_row["truth_hz"] is None
    assert "signed_error_hz" not in speech_row["corridor"]
    assert "synthetic_formants" in before["summary"]["abs_error_sum_hz_by_dataset"]["corridor"]

    # A second survey that chose a different ceiling for the anchor shows up as
    # one change, with its direction judged against the truth.
    after = json.loads(json.dumps(before))
    moved = after["rows"][0]["corridor"]
    moved["ceiling_hz"] = 6500.0 if corridor["ceiling_hz"] != 6500.0 else 4500.0
    moved["abs_error_sum_hz"] = corridor["abs_error_sum_hz"] + 100.0
    comparison = corridor_survey.compare_surveys(before, after)

    assert comparison["entries_compared"] == 2
    assert [change["entry_id"] for change in comparison["changed_ceilings"]] == [
        anchor_entry.entry_id
    ]
    assert comparison["changed_ceilings"][0]["direction"] == "farther"
    assert anchor_entry.entry_id in corridor_survey.render_comparison_markdown(comparison)
    assert speech_entry.entry_id in corridor_survey.render_survey_markdown(before)
