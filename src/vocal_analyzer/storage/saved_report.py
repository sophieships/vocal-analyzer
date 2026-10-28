"""Read a saved analysis report through the current analysis model."""

from __future__ import annotations

from typing import Any

from vocal_analyzer.models.results import AnalysisResult


def read_report(stored: dict[str, Any]) -> tuple[dict[str, Any], AnalysisResult | None]:
    """A stored report with its analysis as the model writes it today, and that analysis.

    A result saved under an older format (such as ``preferred_metric = "residual_h1"``)
    reaches clients in the current contract. A report without an analysis comes back as it is.
    """
    analysis_payload = stored.get("analysis")
    if not isinstance(analysis_payload, dict):
        return stored, None
    result = AnalysisResult.from_dict(analysis_payload)
    return {**stored, "analysis": result.to_dict()}, result
