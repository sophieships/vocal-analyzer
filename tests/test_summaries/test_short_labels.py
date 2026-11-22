"""Short labels in the metric display payload that the Studio cells render."""

from __future__ import annotations

from vocal_analyzer.summaries.metric_registry import (
    MetricCategory,
    MetricDisplay,
    metric_display_to_dict,
)


def test_display_payload_carries_the_short_label_for_a_listed_key() -> None:
    display = MetricDisplay(
        key="formant_dispersion",
        label="Resonance",
        category=MetricCategory.PRIMARY,
        value=1100.0,
        unit="Hz",
    )

    payload = metric_display_to_dict(display)

    assert payload["label"] == "Resonance"
    assert payload["short_label"] == "Formant dispersion"


def test_display_payload_falls_back_to_the_full_label_for_an_unlisted_key() -> None:
    display = MetricDisplay(
        key="intensity",
        label="Loudness (intensity)",
        category=MetricCategory.SECONDARY,
    )

    assert metric_display_to_dict(display)["short_label"] == "Loudness (intensity)"
