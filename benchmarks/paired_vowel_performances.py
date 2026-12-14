"""Compare the original calibrated replay and direct pairs on separate SVD performances."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from itertools import combinations_with_replacement
from pathlib import Path

from benchmarks import contrast_replay as cr
from benchmarks.paired_vowels import score_pair, score_readings, session
from benchmarks.validation.svd_repeats import TASKS, recordings


def compare(metadata: Path) -> dict[str, object]:
    groups, audio, duplicates = recordings(metadata, cr.RATE)
    totals: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    with cr.comparison_process() as baseline, session(cr.RATE, 9) as measure:
        for sessions in groups:
            for task in TASKS:
                glide = audio[sessions[0], f"{task[0]}_lhl"]
                for left, right in combinations_with_replacement(sessions, 2):
                    keys = (left, task), (right, task)
                    a, b = (audio[key] for key in keys)
                    copy = left == right
                    label = "exact_copy" if copy else "separate"
                    pair = cr.Pair(label, task[0], glide, a, b)
                    shifts = [
                        math.log1p(row["shiftPct"] / 100) if row["shiftPct"] is not None else None
                        for row in cr.replay_pair(baseline, pair)
                    ]
                    forward, reverse = measure(a, b), measure(b, a)
                    scopes = ["all", task[0]]
                    if duplicates.isdisjoint(keys):
                        scopes.append("unique_labels")
                    for scope in scopes:
                        group = totals[f"{label}/{scope}"]
                        truth = False if copy else None
                        score_readings(group["calibrated"], *shifts, changed=truth)
                        score_pair(group, forward, reverse, changed=truth)
    return {
        "speakers": len(groups),
        "sessions": sum(map(len, groups)),
        "duplicated_labels": len(duplicates),
        "counts": totals,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata", type=Path)
    print(json.dumps(compare(parser.parse_args().metadata), indent=2, sort_keys=True))
