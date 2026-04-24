"""External-reference benchmark suite.

The gold-standard suite carries rows with ``expected_values`` backed by
literature-sourced references (e.g. laryngograph pitch trajectories, canonical
vowel formant tables). Comparison runs emit ``gold_standard_deviation``
findings when measured values drift beyond the manifest's own tolerances.

This module is a skeleton: the suite is registered so the harness CLI and
tests can exercise the ``gold-standard`` lane plumbing, but archive and entry
population is intentionally empty until each candidate corpus clears the
primary-source verification recorded in
``benchmarks/validation/CORPUS_SOURCING.md``.
"""

from __future__ import annotations

from benchmarks.models import SuiteManifest

GOLD_STANDARD_MANIFEST = SuiteManifest(
    name="gold-standard",
    version="v0",
    archives={},
    entries=(),
    metric_tolerances={},
)
