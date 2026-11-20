from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from benchmarks.validation import munson_dolquist as md
from benchmarks.validation import munson_dolquist_report as report


def _stimulus(
    stem: str,
    *,
    f0: float | None = None,
    shares_man: float | None = None,
) -> md.Stimulus:
    speaker, sentence, condition = md.parse_stem(stem)
    shares = (
        None
        if shares_man is None
        else {
            group: {
                "man": shares_man,
                "woman": 100 - shares_man,
                "other_gender": 0.0,
                "not_confident": 0.0,
            }
            for group in md.LISTENER_GROUPS
        }
    )
    return md.Stimulus(
        filename=f"{stem}.wav",
        url="https://osf.io/download/x/",
        sha256="00" * 32,
        size_bytes=1,
        speaker=speaker,
        sentence=sentence,
        condition=condition,
        acoustics=None if f0 is None else {"f0_hz": f0, "avtl_cm": None},
        listener_shares=shares,
    )


def test_spearman_matches_the_hand_worked_value() -> None:
    # Ranks 1,2,3,4 against 1,3,2,4: sum d^2 = 2, rho = 1 - 6*2/(4*15) = 0.8.
    assert report.spearman([10, 20, 30, 40], [1, 3, 2, 4]) == pytest.approx(0.8)


def test_spearman_gives_tied_values_their_mean_rank() -> None:
    # x ranks 1,2.5,2.5,4; y ranks 1,2,3,4: Pearson of the ranks is 0.9487.
    assert report.spearman([1, 2, 2, 3], [1, 2, 3, 4]) == pytest.approx(0.94868, abs=1e-4)


def test_spread_reports_count_quartiles_and_range() -> None:
    assert report.spread([1.0, 2.0, 3.0, 4.0, 5.0]) == {
        "n": 5,
        "median": 3.0,
        "p25": 2.0,
        "p75": 4.0,
        "min": 1.0,
        "max": 5.0,
    }


def test_perturbation_pairs_one_speakers_sentence_across_conditions() -> None:
    stimuli = [
        _stimulus("POV_001_sent02_X", f0=120.0),
        _stimulus("POV_001_sent02_A", f0=108.0),
        _stimulus("POV_002_sent05_X", f0=200.0),
        _stimulus("POV_002_sent05_A", f0=184.0),
        _stimulus("POV_003_sent07_A", f0=100.0),
    ]
    rows = {
        "POV_001_sent02_X": {"pitch": {"median": 100.0}},
        "POV_001_sent02_A": {"pitch": {"median": 90.0}},
        "POV_002_sent05_X": {"pitch": {"median": 200.0}},
        "POV_002_sent05_A": {"pitch": {"median": 184.0}},
        "POV_003_sent07_A": {"pitch": {"median": 50.0}},
    }

    table = report.perturbation_table(stimuli, rows)

    lowered = next(item for item in table if item["contrast"] == "f0_lowered/original")
    assert lowered["pairs"] == 2
    assert lowered["speakers"] == 2
    pitch = lowered["ratios"]["pitch.median"]
    assert (pitch["n"], pitch["min"], pitch["max"]) == (2, 0.9, 0.92)
    assert lowered["ratios"]["workbook.f0_hz"]["min"] == 0.9
    assert lowered["ratios"]["formants.vtl_cm"]["n"] == 0


def test_formant_contrast_pairs_b_with_y_which_shares_its_raised_f0() -> None:
    stimuli = [
        _stimulus("POV_001_sent02_Y", f0=110.0),
        _stimulus("POV_001_sent02_B", f0=110.0),
        _stimulus("POV_002_sent05_Z", f0=100.0),
        _stimulus("POV_002_sent05_B", f0=110.0),
    ]
    rows = {
        "POV_001_sent02_Y": {"formants": {"formant_dispersion_hz": 1000.0}},
        "POV_001_sent02_B": {"formants": {"formant_dispersion_hz": 1050.0}},
        "POV_002_sent05_Z": {"formants": {"formant_dispersion_hz": 950.0}},
        "POV_002_sent05_B": {"formants": {"formant_dispersion_hz": 1050.0}},
    }

    table = report.perturbation_table(stimuli, rows)

    formants = next(item for item in table if item["contrast"] == "f0_formants_raised/f0_raised")
    assert formants["pairs"] == 1
    assert formants["ratios"]["formants.formant_dispersion_hz"]["median"] == 1.05
    assert formants["ratios"]["workbook.f0_hz"]["median"] == 1.0
    assert sum(item["pairs"] for item in table) == 1


def test_comparator_differences_only_use_rows_where_both_sides_exist() -> None:
    stimuli = [
        _stimulus("POV_001_sent01_X", f0=130.0, shares_man=60.0),
        _stimulus("POV_002_sent01_X", f0=None, shares_man=60.0),
        _stimulus("POV_003_sent01_X", f0=150.0, shares_man=60.0),
    ]
    rows = {
        "POV_001_sent01_X": {"pitch": {"median": 120.0}},
        "POV_002_sent01_X": {"pitch": {"median": 999.0}},
        "POV_003_sent01_X": {"pitch": {"median": 156.0}},
    }

    table = report.comparator_table(stimuli, rows)

    median = next(item for item in table if item["metric"] == "pitch.median")
    assert median["difference"]["n"] == 2
    assert (median["difference"]["min"], median["difference"]["max"]) == (-10.0, 6.0)
    assert median["speakers_paired"] == 2


def test_workbook_only_value_is_reported_without_a_paired_analyzer_reading() -> None:
    stimulus = _stimulus("POV_001_sent01_X", shares_man=42.0)
    stimulus = replace(stimulus, acoustics={"vot_ms": 35.0})

    table = report.comparator_table([stimulus], {})

    vot = next(item for item in table if item["workbook"] == "vot_ms")
    assert vot["metric"] is None
    assert vot["workbook_available"]["median"] == 35.0
    assert vot["difference"]["n"] == 0


def test_association_is_negative_when_higher_pitch_draws_fewer_man_answers() -> None:
    stimuli = [
        _stimulus(f"POV_{i:03d}_sent01_X", f0=100.0 + i, shares_man=90.0 - i) for i in range(1, 7)
    ]
    rows = {s.stem: {"pitch": {"median": 100.0 + index}} for index, s in enumerate(stimuli)}

    table = report.association_table(stimuli, rows, bootstrap_iterations=20)

    cell = next(
        item
        for item in table
        if item["predictor"] == "ours.pitch.median"
        and item["group"] == "CHF"
        and item["answer"] == "man"
    )
    assert (cell["n"], cell["speakers"], cell["spearman"]) == (6, 6, -1.0)


def test_sibilant_report_materializes_one_batch(monkeypatch: pytest.MonkeyPatch) -> None:
    stimuli = [_stimulus("POV_123_sent01_X"), _stimulus("POV_123_sent02_X")]
    batches = []

    def materialize(manifest):
        batches.append(manifest.entries)
        return {entry.entry_id: entry.source_name for entry in manifest.entries}

    monkeypatch.setattr(report, "materialize_manifest", materialize, raising=False)
    monkeypatch.setattr(
        report,
        "materialize_entry",
        lambda *args: pytest.fail("requested individual WAV"),
        raising=False,
    )
    monkeypatch.setattr(
        report.parselmouth, "Sound", lambda path: SimpleNamespace(sampling_frequency=44_100)
    )
    monkeypatch.setattr(report, "sibilant_band_moments", lambda sound: None)

    assert report.sibilant_table(stimuli, {})["source_rates_hz"] == {44_100: 2}
    assert [len(batch) for batch in batches] == [2]


def test_band_report_explains_the_two_analysis_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        report,
        "sibilant_table",
        lambda *args: {
            "rows_with_segments": 1,
            "speakers_with_segments": 1,
            "rows_matching_run_cog": 1,
            "workbook_m1_above_8k": 0,
        },
    )
    rendered = report.render_markdown(report.build_report([], []))

    assert "change both the sample rate and frequency window" in rendered
