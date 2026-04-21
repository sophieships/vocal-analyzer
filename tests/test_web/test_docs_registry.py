"""Drift test: every emittable metric key has a docs pointer.

This is the seam that keeps the ``/docs`` site honest against new metrics.
Adding a metric to ``summaries/metric_registry.py`` without a matching
``METRIC_DOCS`` entry fails this test, pointing the author at the gap.
"""

from __future__ import annotations

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_sound
from vocal_analyzer.summaries.metric_registry import build_metric_displays
from vocal_analyzer.web.docs_registry import METRIC_DOCS, docs_href


def _analyze_synthetic() -> list[str]:
    """Return every metric key emitted by one realistic analysis run.

    Uses an in-repo synthetic sine tone instead of a fixture file so the
    test survives in a minimal checkout. The sine is the 200 Hz fixture
    used across the rest of the test suite (see ``tests/conftest.py``).
    """
    sr = 44100
    duration = 3.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 200 * t)
    sound = parselmouth.Sound(samples, sampling_frequency=sr)
    result = analyze_sound(sound, config=AnalysisConfig())
    displays = build_metric_displays(result)
    return [m.key for m in displays]


def test_every_metric_has_a_docs_pointer() -> None:
    emitted_keys = _analyze_synthetic()
    missing = [
        key for key in emitted_keys
        if not key.startswith("warning_") and key not in METRIC_DOCS
    ]
    assert not missing, (
        "Metric registry emitted keys with no docs pointer: "
        f"{sorted(set(missing))}. Add them to "
        "src/vocal_analyzer/web/docs_registry.py."
    )


def test_docs_registry_has_no_empty_references() -> None:
    """A blank value would produce a broken ``/docs/`` URL."""
    blanks = [key for key, ref in METRIC_DOCS.items() if not ref]
    assert not blanks, f"Metric docs pointers must not be empty: {blanks}"


def test_docs_registry_references_use_expected_shape() -> None:
    """Values must be ``<slug>`` or ``<slug>#<anchor>`` — never absolute URLs."""
    for key, ref in METRIC_DOCS.items():
        assert not ref.startswith("/"), (
            f"METRIC_DOCS[{key!r}] should be a slug, not an absolute URL: {ref!r}"
        )
        assert not ref.startswith("http"), (
            f"METRIC_DOCS[{key!r}] should be a slug, not an external URL: {ref!r}"
        )
        slug = ref.split("#", 1)[0]
        assert slug, f"METRIC_DOCS[{key!r}] has an empty slug: {ref!r}"


def test_docs_href_builds_absolute_url() -> None:
    href = docs_href("f0")
    assert href is not None
    assert href.startswith("/docs/")


def test_docs_href_returns_none_for_unknown_key() -> None:
    assert docs_href("definitely-not-a-real-metric") is None


def test_metric_docs_is_immutable() -> None:
    """Expose the registry as read-only so downstream code can't mutate it."""
    with pytest.raises(TypeError):
        METRIC_DOCS["new_key"] = "x"  # type: ignore[index]
