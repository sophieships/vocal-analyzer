"""The summary names every measurement whose confidence is below high, with its reason."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vocal_analyzer.models.profiles import builtin_goal_profiles
from vocal_analyzer.summaries.presentation import present_report

SPEECH = json.loads(Path("tests/fixtures/web/speech_report.json").read_text())


@pytest.mark.parametrize(("level", "named"), [("high", False), ("moderate", True), ("low", True)])
def test_the_summary_names_resonance_confidence_below_high(level, named):
    evidence = {"resonance": {"confidence": level, "reasons": ["low_snr"]}}

    summary = present_report(
        {"analysis": {**SPEECH["analysis"], "metric_evidence": evidence}},
        profile=builtin_goal_profiles()["feminine_reference"],
        show_classification=True,
    )["summary"]

    assert (f"Resonance ({level} confidence: low SNR)" in summary) is named
