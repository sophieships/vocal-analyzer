"""Held-out no-change strata for the resonance scale, as ``benchmarks.no_change`` groups.

LibriSpeech test-clean speakers, none of whom the templates were trained on. Each speaker's
utterances with at least ``MIN_FRAMES`` usable voiced frames are shuffled with one seeded
generator over all speakers, the first ``UTTERANCES`` are kept, and they are cut into
consecutive runs of k. Each run is written end to end as one WAV; one speaker's runs of
one k form a group, and each k is a stratum.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from benchmarks.no_change import concatenate
from benchmarks.resonance_scale.frames import SpeakerFrames, speaker_frames
from vocal_analyzer.benchmark_reader.paths import CACHE_DIR

SPLIT = "test-clean"
MIN_FRAMES = 100
UTTERANCES = 24
RUN_LENGTHS = (2, 4, 8)


def runs(
    speakers: dict[str, SpeakerFrames], ks: Sequence[int], seed: int
) -> dict[int, dict[str, list[tuple[Path, ...]]]]:
    """Per k and speaker, the disjoint runs of k utterances."""
    rng = np.random.default_rng(seed)
    out: dict[int, dict[str, list[tuple[Path, ...]]]] = {k: {} for k in ks}
    for name, speaker in speakers.items():
        counts = np.bincount(speaker.file_index, minlength=len(speaker.files))
        pick = rng.permutation(np.flatnonzero(counts >= MIN_FRAMES))[:UTTERANCES]
        for k in ks:
            out[k][name] = [
                tuple(speaker.files[i] for i in pick[start : start + k])
                for start in range(0, len(pick) - k + 1, k)
            ]
    return out


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--output", type=Path, required=True, help="Groups JSON to write.")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--cache-dir", type=Path, default=CACHE_DIR / "no_change")
    args = parser.parse_args(argv)
    by_k = runs(speaker_frames(SPLIT, workers=args.workers), RUN_LENGTHS, args.seed)
    strata = [
        {
            "name": f"librispeech_{SPLIT.replace('-', '_')}_k{k}",
            "ordered": False,
            "groups": [
                {
                    "group_id": f"{speaker}-k{k}",
                    "speaker_id": speaker,
                    "members": [str(concatenate(run, args.cache_dir).resolve()) for run in members],
                }
                for speaker, members in by_speaker.items()
            ],
        }
        for k, by_speaker in by_k.items()
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"strata": strata}, indent=1))
    print(f"wrote {args.output}: {sum(len(s) for s in by_k.values())} groups")


if __name__ == "__main__":
    main()
