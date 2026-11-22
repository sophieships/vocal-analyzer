from __future__ import annotations

import pytest

from benchmarks.manifest_gold_standard import PITCH_ANCHORS
from benchmarks.validation import ptdb_tug_rows


def test_select_utterances_keeps_required_and_spreads_the_rest() -> None:
    available = ["sa1", "sa2", *(f"si{n}" for n in range(10, 18)), "sx3", "sx4"]

    chosen = ptdb_tug_rows.select_utterances(available, ("sa1", "sa2", "si15"), count=6)

    # Nine prompts remain (si10-si14, si16, si17, sx3, sx4); three are taken at indices 0, 3, 6.
    assert chosen == ["sa1", "sa2", "si10", "si13", "si15", "si17"]


def test_select_utterances_refuses_a_required_prompt_the_listing_lacks() -> None:
    with pytest.raises(ValueError, match="si99"):
        ptdb_tug_rows.select_utterances(["sa1", "sa2"], ("sa1", "si99"), count=2)


def test_expansion_rows_contain_every_gold_standard_row() -> None:
    entries = {entry.entry_id: entry for entry in ptdb_tug_rows.expansion_manifest().entries}

    for anchor in PITCH_ANCHORS:
        entry = entries[f"ptdb-tug-{anchor.speaker_id.lower()}-{anchor.utterance_id}"]
        assert "gold_standard_row" in entry.tags
        assert entry.reference_source["reference_sha256"] == anchor.reference_sha256
