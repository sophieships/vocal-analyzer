"""Paired speaker comparisons on the target's masked EGG grid."""

from collections import Counter
from collections.abc import Iterator

import numpy as np

from benchmarks.validation.avid_report import bootstrap
from benchmarks.validation.pitch_frame_metrics import pitch_errors
from benchmarks.validation.prob_pitch import Clip

DENOMINATORS = {
    "combined": "frames",
    "missed": "voiced",
    "false": "unvoiced",
    "gross": "mutual",
    "octave": "mutual",
}
Scores = dict[str, dict[str, Counter[str]]]


def subsets(clip: Clip) -> Iterator[tuple[str, np.ndarray]]:
    ref = clip.reference
    yield "all", np.isfinite(ref.hz)
    for name, track in (("low", clip.low), ("high", clip.high)):
        if track is not None:
            yield name, np.isin(ref.times_s, track.times_s)
    # Ambiguous labels break the unvoiced run, even if the next frame is voiced.
    unvoiced = np.convolve(ref.hz == 0, np.ones(10, dtype=int), mode="full")
    after_pause = np.r_[False, unvoiced[: len(ref.hz) - 1] == 10]
    yield "attack", after_pause & (ref.hz > 0)


def counts(ref: np.ndarray, hz: np.ndarray, praat: np.ndarray) -> Counter[str]:
    voiced = ref > 0
    detected = hz > 0
    mutual = voiced & detected
    gross, octave = pitch_errors(ref[mutual], hz[mutual])
    missed = int((voiced & ~detected).sum())
    false = int((~voiced & detected).sum())
    both = detected & (praat > 0)
    disagree, _ = pitch_errors(praat[both], hz[both])
    return Counter(
        frames=len(ref),
        voiced=int(voiced.sum()),
        unvoiced=int((~voiced).sum()),
        mutual=int(mutual.sum()),
        missed=missed,
        false=false,
        gross=int(gross.sum()),
        octave=int(octave.sum()),
        combined=missed + false + int(gross.sum()),
        praat_voicing_disagreements=int((detected != (praat > 0)).sum()),
        praat_pitch_disagreements=int(disagree.sum()),
        praat_mutual=int(both.sum()),
    )


def paired(speakers: Scores, method: str, metric: str) -> dict:
    denominator = DENOMINATORS[metric]
    pairs = [(row[method], row["praat"]) for row in speakers.values()]
    eligible = [(a, b) for a, b in pairs if a[denominator] and b[denominator]]
    if not eligible:
        return {"speakers": 0}
    x, y = np.array([[100 * r[metric] / r[denominator] for r in pair] for pair in eligible]).T
    deltas = x - y
    return {
        "speakers": len(eligible),
        "method_pct": float(x.mean()),
        "praat_pct": float(y.mean()),
        "difference_pp": float(deltas.mean()),
        "interval_pp": bootstrap(deltas.tolist()),
        "better": int((deltas < 0).sum()),
        "worse": int((deltas > 0).sum()),
    }


def summarize(speakers: Scores) -> dict:
    totals: dict[str, Counter[str]] = {}
    for row in speakers.values():
        for name, values in row.items():
            totals.setdefault(name, Counter()).update(values)
    return {
        "counts": totals,
        "paired": {
            name: {metric: paired(speakers, name, metric) for metric in DENOMINATORS}
            for name in totals
            if name != "praat"
        },
    }
