"""Scoring and rendering of the long-take study from run files on disk."""

from __future__ import annotations

import json
from pathlib import Path

from benchmarks.phone_aligner import long_take_report

# A 40 s take is read in two model calls starting at frames 0 and 500; the join between them
# is at frame (0 + 1,499 + 500) // 2 = 999, which is 0.0025 + 999 * 0.02 = 19.9825 s.
TAKE = {
    "kind": "accuracy",
    "speakers": ["1089"],
    "duration_s": 40.0,
    "parts": [{"words": ["cat", "be"]}, {"words": ["the"]}],
}
RUN = {"model_calls": 2, "seconds": 3.5, "model_seconds": 2.0, "trellis_seconds": 0.5}


def _write(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload))


def _write_take(out_dir: Path, per_utterance: list, chunked: list) -> None:
    _write(
        out_dir / "take0-per-utterance.json",
        {**RUN, "peak_rss_bytes": 1e9, "phones": per_utterance},
    )
    _write(out_dir / "take0-chunked.json", {**RUN, "peak_rss_bytes": 2e9, "phones": chunked})


def test_a_take_is_scored_for_all_vowels_and_for_those_near_the_join(tmp_path: Path) -> None:
    per_utterance = [
        ["K", 4.9, 5.0, 0],
        ["AE1", 5.0, 5.1, 0],
        ["IY1", 19.95, 20.05, 1],
        ["AH0", 30.0, 30.06, 2],
    ]
    chunked = [
        ["AE1", 5.0215, 5.1, 0],
        ["IY1", 20.05, 20.1, 1],
    ]
    _write_take(tmp_path, per_utterance, chunked)

    scored = long_take_report.score_take(tmp_path, 0, TAKE)

    assert (scored["duration_s"], scored["utterances"], scored["joins"]) == (40.0, 2, 1)
    assert scored["runs"]["chunked"]["peak_rss_bytes"] == 2e9
    assert "phones" not in scored["runs"]["chunked"]
    everything = scored["all"]
    assert (everything["vowels"], everything["missing"]) == (3, 1)
    assert everything["onset"] == {"median_ms": 60.8, "p90_ms": 92.2, "within_20ms": 0.0}
    assert everything["offset"] == {"median_ms": 25.0, "p90_ms": 45.0, "within_20ms": 0.5}
    assert everything["no_overlap"] == [
        {
            "word_index": 1,
            "word": "be",
            "per_utterance": [19.95, 20.05],
            "chunked": [20.05, 20.1],
            "nearest_join_s": 0.02,
        }
    ]
    near = scored["near_join"]
    assert (near["vowels"], near["missing"], len(near["no_overlap"])) == (1, 0, 1)
    assert near["onset"]["median_ms"] == 100.0


def test_a_take_without_matching_vowels_has_no_summary(tmp_path: Path) -> None:
    _write_take(tmp_path, [["AE1", 5.0, 5.1, 0]], [])

    scored = long_take_report.score_take(tmp_path, 0, TAKE)

    assert scored["all"]["missing"] == 1
    assert scored["all"]["onset"] == {"median_ms": None, "p90_ms": None, "within_20ms": None}
    assert scored["near_join"]["vowels"] == 0


def test_the_report_scores_accuracy_takes_and_lists_resource_takes(tmp_path: Path) -> None:
    resource_take = {"kind": "resources", "speakers": ["2"], "duration_s": 600.004, "parts": [{}]}
    _write(tmp_path / long_take_report.TAKES_FILE, {"takes": [TAKE, resource_take]})
    _write_take(tmp_path, [["AE1", 5.0, 5.1, 0]], [["AE1", 5.0, 5.1, 0]])
    _write(
        tmp_path / "take1-chunked.json",
        {**RUN, "model_calls": 21, "peak_rss_bytes": 3.5e9, "phones": []},
    )
    margin = {
        "calls": 4,
        "step_frames": 300,
        "bins": [
            {"from_frames": 0, "to_frames": 50, "pairs": 10, "differs": 0.25},
            {"from_frames": 50, "to_frames": None, "pairs": 30, "differs": None},
        ],
    }
    _write(tmp_path / "take0-margin.json", margin)

    path = long_take_report.report(tmp_path, "int8", 2)

    saved = json.loads((tmp_path / "long-takes-report.json").read_text())
    assert (saved["ctc_variant"], saved["threads"]) == ("int8", 2)
    assert saved["resources"][0]["duration_s"] == 600.0
    assert saved["margin"] == {"0": margin}
    lines = path.read_text().splitlines()
    assert "| 40.0 s, all | 1 | 0.0 / 0.0 ms / 100.0 % | 0.0 / 0.0 ms / 100.0 % | 0 | 0 |" in lines
    assert "| 40.0 s, near join | 0 | None / None ms / - | None / None ms / - | 0 | 0 |" in lines
    assert "| 600.0 s | chunked | 21 | 3.5 s | 2.0 s | 0.5 s | 3,500 MB |" in lines
    assert "Margin, take 0: 4 calls every 300 frames" in lines
    assert "| 0-50 | 10 | 25.0 % |" in lines
    assert "| 50+ | 30 | - |" in lines
