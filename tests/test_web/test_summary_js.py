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


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_build_summary_keeps_zero_dispersion_visible() -> None:
    source = SUMMARY_JS_PATH.read_text()
    build_summary_source = _extract_function_source(source, "function buildSummary(result)")

    script = textwrap.dedent(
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

        function classify() {{
          return 'androgynous';
        }}

        function rangePosition() {{
          return 0.5;
        }}

        globalThis.document = document;

        buildSummary({{
          analysis: {{
            pitch: {{ mean: 170.0 }},
            formants: {{ formant_dispersion_hz: 0 }},
            spectral_tilt: 4.8,
          }},
          ranges: {{
            pitch: {{}},
            formant_dispersion: {{}},
            spectral_tilt: {{}},
          }},
          insights: [],
        }});

        console.log(JSON.stringify({{
          gaugeRow: elements['gauge-row'].innerHTML,
          spectrumBars: elements['spectrum-bars'].innerHTML,
          radar: elements['radar-container'].innerHTML,
        }}));
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout.strip())

    assert "Formant Dispersion:0" in result["gaugeRow"]
    assert "Spectral Tilt (H1-H2):4.8" in result["gaugeRow"]
    assert "Formant Dispersion:0" in result["spectrumBars"]
    assert "Spectral Tilt (H1-H2):4.8" in result["spectrumBars"]
    assert "Dispersion" in result["radar"]
    assert "Tilt" in result["radar"]
