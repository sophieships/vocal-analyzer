"""Canonical metric evidence cannot drift across registry, reports and docs."""

import ast
import re
from pathlib import Path

from benchmarks.validation_report import _evidence_tiers
from vocal_analyzer.summaries import metric_registry
from vocal_analyzer.summaries.evidence_tiers import DISPLAY_METRIC_PATHS, EVIDENCE_TIERS


def test_registry_and_report_share_canonical_tiers() -> None:
    tree = ast.parse(Path(metric_registry.__file__).read_text())
    keys = {
        keyword.value.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        for keyword in node.keywords
        if keyword.arg == "key" and isinstance(keyword.value, ast.Constant)
    }
    assert keys <= EVIDENCE_TIERS.keys()
    assert set(EVIDENCE_TIERS) == set(DISPLAY_METRIC_PATHS)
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


def test_docs_canonical_tier_index() -> None:
    text = Path("docs/validation.md").read_text()
    rows = re.findall(r"^\| `([^`]+)` \| ([^|]+) \|$", text, re.MULTILINE)
    assert len(rows) == len(EVIDENCE_TIERS)
    assert dict(rows) == EVIDENCE_TIERS

    for heading, section in re.findall(r"### ([^\n]+)\n(.*?)(?=\n##|\Z)", text, re.DOTALL):
        for key in re.findall(r"^\| `([^`]+)` \|", section, re.MULTILINE):
            assert EVIDENCE_TIERS[key] == heading[0].lower() + heading[1:]
