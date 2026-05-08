from __future__ import annotations

import json
from pathlib import Path

from benchmarks.manifest_gold_standard import GOLD_STANDARD_MANIFEST

EXPECTED_FORMANT_FIXTURE = (
    Path(__file__).parents[1] / "fixtures" / "spaa_formant_expected_values.fixture"
)
SUSTAINED_VOWEL_CLEAN_RESULTS = Path(
    "benchmarks/baselines/public/sustained-vowel-v15-clean-provenance/results.json"
)


def test_spaa_manifest_expected_values_match_committed_fixture() -> None:
    fixture = json.loads(EXPECTED_FORMANT_FIXTURE.read_text())
    by_source_id = {
        entry.entry_id.removeprefix("gold-standard-"): entry
        for entry in GOLD_STANDARD_MANIFEST.entries
        if entry.dataset == "spaa_vowels"
    }

    assert set(by_source_id) == set(fixture)
    for source_id, expected in fixture.items():
        entry = by_source_id[source_id]
        reference_source = entry.reference_source

        assert entry.expected_values == expected["expected_values"]
        assert reference_source is not None
        for key, expected_value in expected["reference_source"].items():
            assert reference_source[key] == expected_value


def test_spaa_expected_values_match_clean_sustained_vowel_results() -> None:
    rows = json.loads(SUSTAINED_VOWEL_CLEAN_RESULTS.read_text())
    by_source_id = {
        entry.entry_id.removeprefix("gold-standard-"): entry
        for entry in GOLD_STANDARD_MANIFEST.entries
        if entry.dataset == "spaa_vowels"
    }

    assert len(rows) == len(by_source_id)
    for row in rows:
        entry = by_source_id[row["entry_id"]]
        expected = entry.expected_values["formants"]
        whole_recording = row["result"]["formants"]["whole_recording"]

        assert expected == {
            "f1_median": whole_recording["f1_median"],
            "f2_median": whole_recording["f2_median"],
            "f3_median": whole_recording["f3_median"],
        }
