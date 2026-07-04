"""Leaf vowel-class label lookup shared by the engine and CLI renderers.

The vowel-class centre table and its label lookup are pure ``dict`` data with
no acoustic dependencies, so they live here in a stdlib-only leaf module. That
lets lightweight renderers (``cli/display.py``) call :func:`vowel_class_label`
without importing :mod:`vocal_analyzer.engine.vowel_segments`, which pulls
parselmouth and numpy for the detection pipeline. ``vowel_segments`` re-exports
these names, so existing importers keep working.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, TypedDict, cast

if TYPE_CHECKING:
    from vocal_analyzer.models.results import VowelClassName


class _VowelClassSpec(TypedDict):
    f1_center: float
    f2_center: float
    label: str


# --- Approximate vowel space cluster centers inspired by Hillenbrand et al. (1995) ---
# English-inspired heuristic: the class centres below reflect American
# English vowel space averages and are used for grouping detected segments
# into broad classes, not for clinical assessment. Speakers of other
# languages (or dialects with markedly different vowel inventories) may be
# grouped into these labels imperfectly; downstream renderers surface the
# per-vowel aggregate as descriptive-only for that reason. Gender-neutral
# midpoints are used because this is a classification heuristic, not a
# perception-range comparison.
VOWEL_CLASSES: dict[VowelClassName, _VowelClassSpec] = {
    "close-front": {"f1_center": 360, "f2_center": 2500, "label": "close-front (ee, ih)"},
    "mid-front": {"f1_center": 530, "f2_center": 2050, "label": "mid-front (eh, ay)"},
    "open": {"f1_center": 720, "f2_center": 1250, "label": "open (ah, aa)"},
    "mid-back": {"f1_center": 470, "f2_center": 1000, "label": "mid-back (aw, oh)"},
    "close-back": {"f1_center": 380, "f2_center": 950, "label": "close-back (oo, uh)"},
    "mid-central": {"f1_center": 580, "f2_center": 1400, "label": "mid-central (uh, er)"},
}


def vowel_class_label(vowel_class: str) -> str:
    """Return the human-readable label for a vowel class, or the code itself.

    Accepts a plain ``str`` (the value carried on summaries/segments) and falls
    back to the raw code for any class not in :data:`VOWEL_CLASSES`, so renderers
    never need to know the ``VowelClassName`` literal set.
    """
    # VOWEL_CLASSES is keyed by the VowelClassName literal; viewing it as a
    # str-keyed mapping lets a plain-str lookup type-check without narrowing.
    specs = cast("Mapping[str, _VowelClassSpec]", VOWEL_CLASSES)
    spec = specs.get(vowel_class)
    return spec["label"] if spec is not None else vowel_class
