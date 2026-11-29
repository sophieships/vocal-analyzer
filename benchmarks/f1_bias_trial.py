"""Compare a Burg pre-emphasis trial against its blessed baseline."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import parselmouth

from benchmarks.baseline_delta import render_delta
from benchmarks.run import run_suite
from vocal_analyzer.benchmark_reader.baselines import baseline_root, latest_blessed_baseline


@contextmanager
def burg_pre_emphasis(pre_emphasis_hz: float) -> Iterator[None]:
    """Make every Burg analysis that leaves pre-emphasis unset use ``pre_emphasis_hz``.

    Praat's 50 Hz default is what production relies on; the analyzer never
    passes ``pre_emphasis_from``. Patching the Parselmouth method changes every
    Burg call in this process, which is what changing the default would do.
    """
    original = parselmouth.Sound.to_formant_burg

    def to_formant_burg(self: parselmouth.Sound, *args: Any, **kwargs: Any) -> Any:
        # pre_emphasis_from is the fifth positional parameter.
        if len(args) < 5:
            kwargs.setdefault("pre_emphasis_from", pre_emphasis_hz)
        return original(self, *args, **kwargs)

    parselmouth.Sound.to_formant_burg = to_formant_burg
    try:
        yield
    finally:
        parselmouth.Sound.to_formant_burg = original


def pre_emphasis_trial(pre_emphasis_hz: float, suite: str, corridor: str) -> Path:
    """Run one registry leg at ``pre_emphasis_hz`` and write its shift against the baseline.

    The override goes into the run's ``metadata.json`` as ``analysis_override``,
    which blessing refuses. Writes ``baseline-delta.md`` into the run directory
    and returns it.
    """
    baseline = latest_blessed_baseline(suite, corridor=corridor)
    if baseline is None:
        raise SystemExit(f"No blessed baseline for {suite} corridor={corridor}.")
    with burg_pre_emphasis(pre_emphasis_hz):
        run_dir = run_suite(
            suite,
            subset="all",
            corridor=corridor,
            analysis_override={"pre_emphasis_from_hz": pre_emphasis_hz},
        )
    baseline_rows = json.loads((baseline_root(suite) / baseline / "results.json").read_text())
    run_rows = json.loads((run_dir / "results.json").read_text())
    (run_dir / "baseline-delta.md").write_text(
        render_delta(
            baseline_rows,
            run_rows,
            from_name=baseline,
            to_name=f"{suite} corridor={corridor} at {pre_emphasis_hz:g} Hz pre-emphasis",
        )
    )
    return run_dir
