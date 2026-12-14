"""Reconstruct public study selections from source metadata and print aggregates only."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import tarfile
from itertools import combinations
from pathlib import Path

from benchmarks.archive_cache import download_archive
from benchmarks.manifest_public import ARCHIVES, CMU_JMK_ARCHIVE
from benchmarks.transfer import hash_file
from benchmarks.validation import arctic_egg, prob_pitch, ptdb_tug_rows, pvqd, svd_cohorts
from benchmarks.validation.svd_cohorts import digest
from vocal_analyzer.perception.validation import grouped_k_fold_indices

# Within one corpus a recording is identified by the original speaker and prompt.
# Microphone and EGG channels, edits and playback orders all share this key.
Sources = set[tuple[str, str]]


def comparison(groups: dict[str, Sources]) -> dict[str, object]:
    speakers = {name: {s for s, _ in rows} for name, rows in groups.items()}
    return {
        "groups": {
            name: {
                "speakers": len(speakers[name]),
                "sources": len(rows),
                "sha256": digest(f"{s}/{p}" for s, p in rows),
            }
            for name, rows in groups.items()
        },
        "overlap": {
            f"{a}/{b}": {
                "speakers": len(speakers[a] & speakers[b]),
                "sources": len(groups[a] & groups[b]),
            }
            for a, b in combinations(groups, 2)
        },
    }


def _prompts(selection: dict[str, str]) -> Sources:
    return {(speaker, prompt) for speaker, ids in selection.items() for prompt in ids.split()}


def _arctic() -> dict[str, Sources]:
    train: Sources = set()
    dev: Sources = set()
    evaluation: Sources = set()
    masking: Sources = set()
    for voice in ("bdl", "clb", "jmk", "slt", "rms"):
        spec = CMU_JMK_ARCHIVE if voice == "jmk" else ARCHIVES[f"cmu_{voice}"]
        path = download_archive(spec)
        root = f"cmu_us_{voice}_arctic"
        with tarfile.open(path, "r:bz2") as archive:
            prompts = archive.extractfile(f"{root}/etc/txt.done.data")
            if prompts is None:
                raise ValueError("Missing ARCTIC prompt list")
            ids = [line.decode().split()[1] for line in prompts]
            if voice in ("slt", "rms"):
                evaluation.update((voice, p) for p in ids[:40])
                masking.update((voice, p) for p in ids[60:80])
                continue
            dev.update((voice, p) for p in ids[40:60])
            labels = (
                Path(name).stem
                for name in archive.getnames()
                if name.startswith(f"{root}/lab/arctic_") and name.endswith(".lab")
            )
            # Preserve the original aligner's ranking and lower prompt bound.
            ranked = sorted(
                (p for p in labels if p >= "arctic_a0101"),
                key=lambda p: hashlib.sha256(f"dec12/{voice}/{p}".encode()).digest(),
            )
            train.update((voice, p) for p in ranked[:300])
    return {
        "train": train,
        "dev": dev,
        "evaluation": evaluation,
        "masking": masking,
        "pitch": {(a.speaker_id, a.utterance_id) for a in arctic_egg.ANCHORS},
    }


def _pvqd() -> dict[str, object]:
    anchors = pvqd.load_rated_natural_speech_anchors()
    ids = [a.rating_file_id for a in anchors]
    if not all(ids) or len(set(ids)) != len(ids):
        raise ValueError("Missing or repeated PVQD rating file")
    folds = grouped_k_fold_indices(ids, n_splits=5, random_seed=0)
    tests = [[str(ids[i]) for i in test] for _, test in folds]
    for train, test in folds:
        if {anchors[i].sha256 for i in train} & {anchors[i].sha256 for i in test}:
            raise ValueError("Identical PVQD audio in training and test files")
    return {
        "manifest_sha256": hash_file(pvqd.PVQD_RATED_MANIFEST_PATH, "sha256"),
        "file_ids": len(ids),
        "unique_audio_digests": len({a.sha256 for a in anchors}),
        "test_files": [len(test) for test in tests],
        "unique_test_files": len({key for test in tests for key in test}),
        "fold_sha256": [digest(test) for test in tests],
        "speakers": None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "metadata", type=Path, help="Folder containing voice_data.csv and data.tail"
    )
    metadata = parser.parse_args().metadata
    with Path(__file__).with_name("vocal_weight_prompts.csv").open() as handle:
        weight = list(csv.DictReader(handle))
    groups = {
        "ptdb": {
            "dev": _prompts(prob_pitch.PTDB_PROMPTS),
            "holdout": _prompts(prob_pitch.PTDB_HOLDOUT),
            "extra": _prompts({"F01": "sx9 sx13 sx15", "M01": "sx7 sx12 sx33"}),
            "expansion": {(r.speaker_id, r.utterance_id) for r in ptdb_tug_rows.load_rows()},
        },
        "arctic": _arctic(),
    }
    for corpus, selections in groups.items():
        selections["weight"] = _prompts(
            {row["speaker"]: row["prompts"] for row in weight if row["corpus"] == corpus}
        )
    with svd_cohorts.data_archive(metadata / "data.tail") as archive:
        svd = svd_cohorts.allocation(metadata / "voice_data.csv", archive)
    report = {
        **{corpus: comparison(data) for corpus, data in groups.items()},
        "pvqd": _pvqd(),
        "svd": svd.report,
    }
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
