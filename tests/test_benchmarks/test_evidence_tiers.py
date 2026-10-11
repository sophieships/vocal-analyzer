"""Canonical metric evidence cannot drift between the display registry and reports."""

from benchmarks.validation_report import _evidence_tiers
from vocal_analyzer.summaries import metric_registry
from vocal_analyzer.summaries.evidence_tiers import DISPLAY_METRIC_PATHS, EVIDENCE_TIERS


def test_every_registered_metric_has_an_evidence_tier() -> None:
    for key in metric_registry.known_metric_keys():
        assert metric_registry.evidence_status_for_metric(key) is not None, key


def test_registry_and_report_share_canonical_tiers() -> None:
    report = _evidence_tiers([])
    for key, tier in EVIDENCE_TIERS.items():
        assert metric_registry.evidence_status_for_metric(key)["tier"] == tier
        assert all(report[path] == tier for path in DISPLAY_METRIC_PATHS[key])
    # Arbitrary expected-value fixtures and tolerances cannot promote evidence.
    report = _evidence_tiers(
        [
            {
                "result": {"unknown": 1},
                "metadata": {"expected_values": {"unknown": 1, "voice_quality": {"cpps_db": 20}}},
            }
        ]
    )
    assert report["unknown"] == "descriptive only"
    assert report["voice_quality.cpps_db"] == "continuity-tested"
