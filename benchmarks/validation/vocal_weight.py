"""Speaker-held-out EGG contact tracking and level-matched phonation contrasts."""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter, defaultdict
from itertools import combinations
from math import log2
from pathlib import Path
from statistics import mean, median

import numpy as np

from benchmarks.validation.munson_dolquist_report import spearman
from benchmarks.validation.openglot_tables import _table
from benchmarks.validation.vocal_weight_measure import Unit, measure
from vocal_analyzer.benchmark_reader.paths import ARTIFACTS_DIR

BOOTSTRAP_DRAWS = 5000
BOOTSTRAP_SEED = 11403
BANDS = ("<160", "160 to <220", "≥220")
RAW = "raw_h1_h2_db"
CORRECTED = "corrected_h1_h2_db"
A3 = "h1_a3_db"
BALANCE = ("spectral_slope_db_per_oct", "alpha_ratio_db", "hammarberg_index_db")
FEATURES = {
    RAW: ("`-(H1-H2)`", -1),
    CORRECTED: ("`-(H1*-H2*)`", -1),
    A3: ("`-(H1*-A3*)`", -1),
    BALANCE[0]: ("Slope", 1),
    BALANCE[1]: ("Alpha", 1),
    BALANCE[2]: ("-Hammarberg", -1),
    "cpps_db": ("CPPS", 1),
    "hnr_db": ("HNR", 1),
}
COMPOSITES = {"Balance": BALANCE, "Balance+A3": (*BALANCE, A3)}
Pair = tuple[Unit, Unit]


def band(f0: float) -> str:
    return BANDS[0 if f0 < 160 else 1 if f0 < 220 else 2]


def level_fit(rows: list[Unit], key: str) -> tuple[float, float]:
    """Fit a common level slope after removing speaker and vowel intercepts."""
    cells = defaultdict(list)
    for row in rows:
        if key in row.values:
            cells[row.speaker, row.vowel].append((row.level, row.values[key]))
    centered = np.vstack([np.subtract(cell, np.mean(cell, axis=0)) for cell in cells.values()])
    level, feature = centered.T
    slope = float(np.linalg.lstsq(level[:, None], feature, rcond=None)[0][0])
    scale = float(np.std(feature - slope * level))
    if scale == 0:
        raise ValueError(f"No residual variation for {key}")
    return slope, scale


def add_composites(rows: list[Unit]) -> None:
    """Apply only slopes and scales from the other speaker fold."""
    folds: list[list[Unit]] = [[], []]
    for row in rows:
        folds[hashlib.sha256(row.speaker.encode()).digest()[0] % 2].append(row)
    for train, test in (folds, folds[::-1]):
        fits = {key: level_fit(train, key) for key in (*BALANCE, A3)}
        for row in test:
            residual = {
                key: FEATURES[key][1] * (row.values[key] - slope * row.level) / scale
                for key, (slope, scale) in fits.items()
                if key in row.values
            }
            for name, keys in COMPOSITES.items():
                if all(k in residual for k in keys):
                    row.values[name] = mean(residual[k] for k in keys)


def matched_pairs(rows: list[Unit], *, same_item: bool) -> list[Pair]:
    """Greedy nearest disjoint matches, without access to the outcome or descriptors."""
    groups = defaultdict(list)
    for row in rows:
        groups[row.speaker, row.vowel, band(row.f0)].append(row)
    pairs = []
    for group in groups.values():
        candidates = []
        for i, j in combinations(range(len(group)), 2):
            a, b = group[i], group[j]
            if (a.item == b.item) != same_item:
                continue
            cents = abs(1200 * log2(a.f0 / b.f0))
            level = abs(a.level - b.level)
            if cents <= 50 and level <= 1:
                candidates.append(((cents / 50) ** 2 + level**2, i, j))
        used: set[int] = set()
        for _, i, j in sorted(candidates):
            if i not in used and j not in used:
                used.update((i, j))
                pairs.append((group[i], group[j]))
    return pairs


def _cell(value: float | None, n: int, speakers: int) -> str:
    return f"{value:.3f} ({n}/{speakers})" if value is not None else "—"


def _tracking(rows: list[Unit], key: str, sign: int) -> str:
    groups = defaultdict(list)
    for row in rows:
        if key in row.values:
            groups[row.speaker, row.vowel].append((row.cq, sign * row.values[key]))
    scores = defaultdict(list)
    n = 0
    for (speaker, _), group in groups.items():
        if len(group) >= 5:
            rho = spearman(*zip(*group, strict=True))
            if rho is not None:
                scores[speaker].append(rho)
                n += len(group)
    return _cell(median(map(mean, scores.values())) if scores else None, n, len(scores))


def pair_scores(pairs: list[Pair], key: str, sign: int) -> dict[str, list[float]]:
    groups = defaultdict(list)
    for a, b in pairs:
        if key in a.values and key in b.values and a.cq != b.cq:
            assert a.cq is not None and b.cq is not None
            product = sign * (a.values[key] - b.values[key]) * (a.cq - b.cq)
            groups[a.speaker].append(0.5 if product == 0 else float(product > 0))
    return groups


def concordance(pairs: list[Pair], key: str, sign: int) -> str:
    groups = pair_scores(pairs, key, sign)
    scores = [mean(g) for g in groups.values()]
    return _cell(mean(scores) if scores else None, sum(map(len, groups.values())), len(groups))


def _interval(draws: np.ndarray) -> str:
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return f"{lo:.3f} to {hi:.3f}"


def _concordance_interval(pairs: list[Pair], key: str) -> str:
    groups = pair_scores(pairs, key, 1)
    if len(groups) < 2:
        return "—"
    scores = [mean(g) for g in groups.values()]
    draws = np.random.default_rng(BOOTSTRAP_SEED).choice(scores, (BOOTSTRAP_DRAWS, len(scores)))
    return _interval(draws.mean(axis=1))


def _real_tables(rows: list[Unit], vowels: bool) -> str:
    add_composites(rows)
    for row in rows:
        row.values.update(level=row.level, pitch=row.f0)
    features = {
        "pitch": ("EGG F0", 1),
        "level": ("RMS level", 1),
        **FEATURES,
        **{name: (name, 1) for name in COMPOSITES},
    }
    strata = [[row for row in rows if band(row.f0) == b] for b in BANDS]
    tables = [
        "### Median within-speaker Spearman rho\n",
        _table(
            ("Cue", *BANDS),
            [
                (name, *(_tracking(group, key, sign) for group in strata))
                for key, (name, sign) in features.items()
            ],
        ),
    ]
    for same in [False, True] if vowels else [False]:
        matches = [matched_pairs(group, same_item=same) for group in strata]
        label = "Within recordings" if same else "Between recordings"
        tables.extend(
            [
                f"### {label} · mean within-speaker concordance\n",
                _table(
                    ("Cue", *BANDS),
                    [
                        (name, *(concordance(pairs, key, sign) for pairs in matches))
                        for key, (name, sign) in features.items()
                    ]
                    + [
                        (f"{name} 95% CI", *(_concordance_interval(p, key) for p in matches))
                        for name, key in (("Alpha", "alpha_ratio_db"), ("Balance+A3", "Balance+A3"))
                    ],
                ),
            ]
        )
    return "\n".join(tables)


def _vowel_correlations(cell: list[Unit]) -> tuple[str, ...]:
    groups = defaultdict(list)
    for i, row in enumerate(cell):
        groups[row.speaker].append(i)
    cq = np.array([r.cq for r in cell])
    raw, corrected = (np.array([-r.values[k] for r in cell]) for k in (RAW, CORRECTED))

    def correlations(indices: np.ndarray) -> tuple[float, float, float] | None:
        a = spearman(cq[indices], raw[indices])
        b = spearman(cq[indices], corrected[indices])
        return None if a is None or b is None else (a, b, a - b)

    point = correlations(np.arange(len(cell)))
    if point is None:
        return ("—",) * 6
    # Resample the same files for both correlations to preserve their covariance.
    speakers = list(groups.values())
    draws = []
    if len(speakers) >= 2:
        rng = np.random.default_rng(BOOTSTRAP_SEED)
        for picked in rng.integers(len(speakers), size=(BOOTSTRAP_DRAWS, len(speakers))):
            indices = np.array([i for j in picked for i in speakers[j]])
            if (sample := correlations(indices)) is not None:
                draws.append(sample)
    samples = np.asarray(draws)
    result = []
    for i, rho in enumerate(point):
        result.extend((f"{rho:.3f}", _interval(samples[:, i]) if draws else "—"))
    return tuple(result)


def _vowel_table(rows: list[Unit]) -> str:
    results = []
    for vowel in "aiu":
        cell = [
            r
            for r in rows
            if r.vowel == vowel and 220 <= r.f0 < 300 and RAW in r.values and CORRECTED in r.values
        ]
        results.append(
            (vowel, len(cell), len({r.speaker for r in cell}), *_vowel_correlations(cell))
        )
    return _table(
        (
            "Vowel",
            "Files",
            "Speakers",
            "Raw rho",
            "95% CI",
            "Corrected rho",
            "95% CI",
            "Raw minus corrected",
            "95% CI",
        ),
        results,
    )


def _synthetic_table(rows: list[Unit]) -> str:
    normal = {(r.vowel, r.f0): r for r in rows if r.item == "normal"}
    results = []
    for label in ("breathy", "creaky", "whispery"):
        for key, (name, sign) in FEATURES.items():
            cells = []
            for b in BANDS:
                deltas = []
                for row in rows:
                    if row.item != label or band(row.f0) != b:
                        continue
                    ref = normal[row.vowel, row.f0]
                    if key in ref.values and key in row.values:
                        deltas.append(sign * (ref.values[key] - row.values[key]))
                cells.append(f"{median(deltas):+.2f} ({len(deltas)})" if deltas else "—")
            results.append((label, name, *cells))
    return _table(("Normal minus", "Cue", *BANDS), results)


def render(rows: list[Unit], inputs: Counter[str]) -> str:
    real = [r for r in rows if r.start is not None]
    inventory = []
    for corpus in ("svd", "ptdb", "arctic"):
        speakers = [s for s in inputs if s.startswith(corpus + ":")]
        units = [r for r in real if r.speaker in speakers]
        inventory.append(
            (
                corpus,
                sum(inputs[s] for s in speakers),
                len(speakers),
                len({(r.speaker, r.item) for r in units}),
                len({r.speaker for r in units}),
                *(sum(band(r.f0) == b for r in units) for b in BANDS),
            )
        )
    parts = [
        "## Recorded inputs and 160 ms excerpts\n",
        _table(("Corpus", "Files", "Speakers", "Kept files", "Kept speakers", *BANDS), inventory),
        "## SVD whole recordings · pooled 220 to <300 Hz\n",
        _vowel_table([r for r in rows if r.start is None and r.cq is not None]),
    ]
    for vowels, name in ((True, "SVD vowels"), (False, "PTDB-TUG and ARCTIC speech")):
        parts.extend(
            [f"## {name}\n", _real_tables([r for r in real if bool(r.vowel) == vowels], vowels)]
        )
    parts.extend(
        [
            "## OPENGLOT I · median paired difference\n",
            _synthetic_table([r for r in rows if r.cq is None]),
        ]
    )
    return "\n".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--output", type=Path, default=ARTIFACTS_DIR / "vocal-weight")
    args = parser.parse_args()
    tables = render(*measure(args.output, args.workers))
    (args.output / "tables.md").write_text(tables, encoding="utf-8")
    print(tables)


if __name__ == "__main__":
    main()
