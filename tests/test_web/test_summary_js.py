"""Targeted regression tests for summary.js rendering behavior."""

from __future__ import annotations

import json
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

SUMMARY_JS_PATH = Path("src/vocal_analyzer/web/static/summary.js")


def _extract_function_source(source: str, signature: str) -> str:
    start = source.index(signature)
    brace_start = source.index("{", start)
    depth = 0

    for idx in range(brace_start, len(source)):
        char = source[idx]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[start : idx + 1]

    raise ValueError(f"Could not extract function body for: {signature}")


def _extract_statement_source(source: str, prefix: str) -> str:
    """Extract a top-level `const NAME = ...;` style statement.

    Walks balanced ``{}`` and ``[]`` brackets so that statements containing
    array or object literals (e.g. ``const SUMMARY_METRICS = [{...}, {...}];``)
    are returned in full, terminating at the first top-level ``;``.
    """
    start = source.index(prefix)
    depth = 0
    for idx in range(start, len(source)):
        char = source[idx]
        if char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
        elif char == ";" and depth == 0:
            return source[start : idx + 1]
    raise ValueError(f"Could not extract statement starting with: {prefix}")


def _build_summary_test_harness(build_summary_source: str, payload_literal: str) -> str:
    """Wrap buildSummary in a node-friendly stub harness for assertion."""
    return textwrap.dedent(
        f"""
        {build_summary_source}

        const elements = {{
          'gauge-row': {{ innerHTML: '' }},
          'spectrum-bars': {{ innerHTML: '' }},
          'radar-container': {{ innerHTML: '' }},
          'insights-list': {{ textContent: '' }},
        }};

        const document = {{
          getElementById(id) {{
            return elements[id];
          }},
        }};

        function renderGauge(label, value) {{
          return `<div>${{label}}:${{value}}</div>`;
        }}

        function renderSpectrumBar(label, value) {{
          return `<div>${{label}}:${{value}}</div>`;
        }}

        function renderRadar(metrics) {{
          return JSON.stringify(metrics);
        }}

        function renderInsights(container, insights) {{
          container.textContent = String(insights.length);
        }}

        function rangePosition() {{
          return 0.5;
        }}

        globalThis.document = document;

        buildSummary({payload_literal});

        console.log(JSON.stringify({{
          gaugeRow: elements['gauge-row'].innerHTML,
          spectrumBars: elements['spectrum-bars'].innerHTML,
          radar: elements['radar-container'].innerHTML,
        }}));
        """
    )


def _run_build_summary(payload_literal: str) -> dict:
    source = SUMMARY_JS_PATH.read_text()
    build_summary_source = _extract_function_source(source, "function buildSummary(result)")
    # SUMMARY_METRICS lives at module scope; pull it in alongside buildSummary.
    metrics_decl = _extract_statement_source(source, "const SUMMARY_METRICS")
    script = _build_summary_test_harness(
        f"{metrics_decl}\n{build_summary_source}",
        payload_literal,
    )
    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    return json.loads(completed.stdout.strip())


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_build_summary_renders_insights_driven_metrics() -> None:
    """Gauges, spectrum bars, and radar all render from the insights array.

    This locks in the single-source-of-truth contract: the gauge value must
    equal the value the coaching insight is built from. Driving the gauge
    from a sibling field like ``analysis.pitch.mean`` would let the gauge
    silently disagree with the coaching text — see the median-vs-mean bug
    fixed in this commit.
    """
    payload = """{
      analysis: { pitch: { mean: 999, median: 126 }, formants: {} },
      ranges: {
        pitch: {},
        formant_dispersion: {},
      },
      insights: [
        {
          metric_name: 'Fundamental Frequency (F0)',
          value: 126,
          classification: 'masculine',
          explanation: '',
          suggestion: '',
        },
        {
          metric_name: 'Formant Dispersion',
          value: 1029,
          classification: 'masculine',
          explanation: '',
          suggestion: '',
        },
      ],
    }"""

    result = _run_build_summary(payload)

    # Pitch gauge / spectrum / radar all use the insight value (126), not the
    # raw analysis.pitch.mean sibling field (999).
    assert "Pitch (F0):126" in result["gaugeRow"]
    assert "Pitch (F0):126" in result["spectrumBars"]
    assert "999" not in result["gaugeRow"]
    assert "999" not in result["spectrumBars"]
    assert "999" not in result["radar"]
    assert '"label":"Pitch"' in result["radar"]
    assert '"cls":"masculine"' in result["radar"]

    # Dispersion is also driven by its insight.
    assert "Formant Dispersion:1029" in result["gaugeRow"]
    assert "Formant Dispersion:1029" in result["spectrumBars"]
    assert '"label":"Dispersion"' in result["radar"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_build_summary_omits_metrics_without_an_insight() -> None:
    """Metrics whose insight is missing or unclassified are skipped entirely."""
    payload = """{
      analysis: { pitch: { mean: 170 }, formants: {} },
      ranges: {
        pitch: {},
        formant_dispersion: {},
      },
      insights: [
        {
          metric_name: 'Fundamental Frequency (F0)',
          value: 170,
          classification: 'feminine',
          explanation: '',
          suggestion: '',
        },
      ],
    }"""

    result = _run_build_summary(payload)

    assert "Pitch (F0):170" in result["gaugeRow"]
    assert "Formant Dispersion" not in result["gaugeRow"]
    assert "Formant Dispersion" not in result["spectrumBars"]
    assert "Dispersion" not in result["radar"]
