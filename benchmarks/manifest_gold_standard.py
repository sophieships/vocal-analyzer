"""External-reference benchmark suite.

The gold-standard suite carries rows with ``expected_values`` backed by
literature-sourced references (e.g. laryngograph pitch trajectories, canonical
vowel formant tables). Comparison runs emit ``gold_standard_deviation``
findings when measured values drift beyond the manifest's own tolerances.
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
