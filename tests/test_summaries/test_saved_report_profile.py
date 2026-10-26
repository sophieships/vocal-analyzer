"""The one rule both runtimes use to pick a saved report's profile (ADR 0007, point 4)."""

from __future__ import annotations

from dataclasses import replace

from tests.helpers.web_api import _FakeAnalysisResult
from vocal_analyzer.models.profiles import BandOverride
from vocal_analyzer.summaries.presentation import saved_report_profile

# A feminine snapshot analysed under a 180-240 Hz pitch override.
FEMININE_SNAPSHOT = {
    "key": "feminine_reference",
    "target_bands": {
        "pitch": {"low": 180.0, "high": 240.0},
        "resonance": {"low": 1175.0, "high": 1300.0},
        "expressiveness": {"low": 3.0, "high": 6.0},
    },
    "target_directions": {"pitch": "up", "resonance": "up", "expressiveness": "center"},
    "overrides": {"pitch": {"low": 180.0, "high": 240.0}},
}
RESONANCE_1200_1400 = {"resonance": BandOverride(low=1200.0, high=1400.0)}


def _report(*, snapshot: dict | None, goal_profile: str = "feminine_reference") -> dict:
    analysis = replace(_FakeAnalysisResult()._result, goal_profile=goal_profile).to_dict()
    if snapshot is None:
        return {"analysis": analysis}
    return {"analysis": analysis, "provenance": {"profile": snapshot}}


def _bands(profile) -> dict[str, tuple[float, float]]:
    return {metric: (band.low, band.high) for metric, band in profile.target_bands.items()}


def test_the_stored_snapshot_wins_over_the_current_profile_and_overrides():
    profile, presented = saved_report_profile(
        _report(snapshot=FEMININE_SNAPSHOT),
        basis="analysis",
        current_key="androgynous_reference",
        overrides=RESONANCE_1200_1400,
    )

    assert _bands(profile) == {
        "pitch": (180.0, 240.0),
        "resonance": (1175.0, 1300.0),
        "expressiveness": (3.0, 6.0),
    }
    assert dict(profile.target_directions) == {
        "pitch": "up", "resonance": "up", "expressiveness": "center",
    }
    assert presented == {
        "key": "feminine_reference",
        "display_name": "Feminine reference",
        "basis": "analysis",
        "matches_current": False,
        "current_key": "androgynous_reference",
        "current_display_name": "Androgynous reference",
    }


def test_the_current_basis_uses_the_current_profile_and_overrides():
    profile, presented = saved_report_profile(
        _report(snapshot=FEMININE_SNAPSHOT),
        basis="current",
        current_key="androgynous_reference",
        overrides=RESONANCE_1200_1400,
    )

    assert _bands(profile) == {
        "pitch": (145.0, 175.0),
        "resonance": (1200.0, 1400.0),
        "expressiveness": (3.0, 6.0),
    }
    assert presented["key"] == "androgynous_reference"
    assert presented["matches_current"] is True


def test_a_report_without_a_snapshot_takes_its_analysed_profile_with_current_overrides():
    profile, presented = saved_report_profile(
        _report(snapshot=None, goal_profile="masculine_reference"),
        basis="analysis",
        current_key="androgynous_reference",
        overrides=RESONANCE_1200_1400,
    )

    assert _bands(profile) == {
        "pitch": (90.0, 155.0),
        "resonance": (1200.0, 1400.0),
        "expressiveness": (3.0, 6.0),
    }
    # Web payloads always carry the reference classification (AGENTS.md).
    assert profile.classify_metrics == frozenset({"pitch", "resonance"})
    assert presented["key"] == "masculine_reference"
    assert presented["matches_current"] is False


def test_a_snapshot_equal_to_the_current_profile_matches_it():
    _, presented = saved_report_profile(
        _report(snapshot=FEMININE_SNAPSHOT),
        basis="analysis",
        current_key="feminine_reference",
        overrides={"pitch": BandOverride(low=180.0, high=240.0)},
    )

    assert presented["matches_current"] is True
