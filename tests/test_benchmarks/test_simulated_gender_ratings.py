from __future__ import annotations

import json
import subprocess
import sys

from benchmarks.perception.simulated_gender_ratings import (
    SIMULATED_GENDER_RATING_SCHEMA_VERSION,
    generate_simulated_gender_rating_table,
    run_simulated_gender_rating_dry_run,
)
from vocal_analyzer.perception.validation import (
    RATER_GROUP_CIS,
    RATER_GROUP_TRANS_NONBINARY,
)


def test_simulated_gender_rating_table_contains_repeated_rater_rows() -> None:
    table = generate_simulated_gender_rating_table(
        n_speakers=12,
        raters_per_group=2,
        random_seed=3,
    )

    assert table.features.shape[0] == table.targets.shape[0]
    assert table.feature_names == (
        "pitch_median_hz",
        "formant_dispersion_hz",
        "voice_cpps_db",
        "pitch_std_semitones",
    )
    assert set(table.rater_groups) == {RATER_GROUP_CIS, RATER_GROUP_TRANS_NONBINARY}
    assert len(table.speaker_ids) > 12 * 2 * 2


def test_simulated_gender_rating_dry_run_scores_groups_and_reliability() -> None:
    report = run_simulated_gender_rating_dry_run(
        n_speakers=18,
        raters_per_group=3,
        n_splits=3,
        bootstrap_iterations=10,
        random_seed=5,
    )
    payload = report.to_dict()

    assert payload["schema_version"] == SIMULATED_GENDER_RATING_SCHEMA_VERSION
    assert payload["synthetic"] is True
    assert payload["evidence_status"] == "synthetic_dry_run_only"
    assert set(payload["rater_groups"]) == {RATER_GROUP_CIS, RATER_GROUP_TRANS_NONBINARY}
    assert report.validation.pooled.score.macro_mae < 7.5
    assert {
        score.rater_group for score in report.validation.rater_group_scores
    } == {
        RATER_GROUP_CIS,
        RATER_GROUP_TRANS_NONBINARY,
    }
    assert not report.validation.skipped_groups
    assert report.reliability.krippendorff_alpha > 0.75
    assert report.reliability.icc_2_1 > 0.75
    assert report.reliability.intra_rater_pair_count > 0
    assert report.reliability.intra_rater_mean_abs_diff < 2.5


def test_simulated_gender_rating_module_cli_outputs_json() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "benchmarks.perception.simulated_gender_ratings",
            "--n-speakers",
            "12",
            "--raters-per-group",
            "2",
            "--n-splits",
            "3",
            "--bootstrap-iterations",
            "5",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(proc.stdout)

    assert payload["schema_version"] == SIMULATED_GENDER_RATING_SCHEMA_VERSION
    assert payload["synthetic"] is True
    assert payload["speaker_count"] == 12
