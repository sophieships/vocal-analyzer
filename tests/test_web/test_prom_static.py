"""Static/browser-asset coverage for the PROM dashboard."""

from __future__ import annotations

import json
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web.app import create_app

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_prom_dashboard_static_asset_is_served() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/prom-dashboard.js")

    assert response.status_code == 200
    assert "window.PromDashboard" in response.text


def test_prom_tab_and_scripts_are_wired_before_app() -> None:
    html = (STATIC_DIR / "index.html").read_text()
    app_js = (STATIC_DIR / "app.js").read_text()
    api_client = (STATIC_DIR / "api-client.js").read_text()
    prom_js = (STATIC_DIR / "prom-dashboard.js").read_text()

    assert 'id="tab-prom"' in html
    assert 'id="prom-view"' in html
    assert 'id="prom-response-grid"' in html
    assert 'src="prom-dashboard.js"' in html
    assert html.index('src="prom-dashboard.js"') < html.index('src="app.js"')
    assert "const promView = document.getElementById('prom-view')" in app_js
    assert "window.PromDashboard.activate()" in app_js
    assert "Failed to parse PROM JSON response" in prom_js
    assert "getPromInstrument: () => url('/prom/tvq-mtf')" in api_client
    assert "createPromResponse: () => url('/prom/tvq-mtf/responses')" in api_client
    assert "getPromTrends: () => url('/prom/tvq-mtf/trends')" in api_client


def test_prom_styles_include_responsive_grid_guards() -> None:
    css = (STATIC_DIR / "app.css").read_text()

    assert ".prom-layout" in css
    assert "grid-template-columns: minmax(360px, 0.9fr) minmax(420px, 1.1fr)" in css
    assert "@media (max-width: 620px)" in css
    assert ".prom-response-grid" in css


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required")
def test_prom_dashboard_activation_renders_instrument_and_trends() -> None:
    source = (STATIC_DIR / "prom-dashboard.js").read_text()
    script = textwrap.dedent(
        f"""
        const elements = new Map();
        function makeElement(id) {{
          const classes = new Set();
          return {{
            id,
            name: '',
            value: '',
            textContent: '',
            innerHTML: '',
            disabled: false,
            children: [],
            className: '',
            classList: {{
              toggle(name, enabled) {{
                if (enabled) classes.add(name);
                else classes.delete(name);
              }},
            }},
            appendChild(child) {{
              this.children.push(child);
            }},
            addEventListener() {{}},
          }};
        }}

        [
          'prom-tvq-form',
          'prom-response-grid',
          'prom-notes',
          'prom-save-btn',
          'prom-summary',
          'prom-status',
          'prom-score-range',
          'prom-latest-score',
          'prom-response-count',
          'prom-paired-count',
          'prom-responses-body',
          'prom-correlations-body',
          'prom-boundary',
        ].forEach((id) => elements.set(id, makeElement(id)));
        elements.get('prom-tvq-form').elements = {{}};

        globalThis.window = globalThis;
        globalThis.document = {{
          getElementById(id) {{
            return elements.get(id) || null;
          }},
          createElement(tagName) {{
            return makeElement(tagName);
          }},
        }};
        globalThis.apiClient = {{
          getPromInstrument() {{
            return '/api/v1/prom/tvq-mtf';
          }},
          getPromTrends() {{
            return '/api/v1/prom/tvq-mtf/trends';
          }},
        }};
        globalThis.fetch = async (url) => {{
          if (url.endsWith('/prom/tvq-mtf')) {{
            return {{
              ok: true,
              json: async () => ({{
                item_count: 30,
                item_score_min: 1,
                item_score_max: 4,
                total_score_min: 30,
                total_score_max: 120,
                response_labels: {{
                  '1': 'never or rarely',
                  '2': 'sometimes',
                  '3': 'often',
                  '4': 'usually or always',
                }},
              }}),
            }};
          }}
          return {{
            ok: true,
            json: async () => ({{
              boundary: 'descriptive_correlation_only_not_causal_or_diagnostic',
              response_count: 1,
              paired_count: 1,
              responses: [{{
                created_at: '2026-06-02T12:00:00+00:00',
                score: {{ total: 60, mean: 2 }},
                notes: 'practice',
              }}],
              correlations: [{{
                metric: 'pitch_median_hz',
                n: 2,
                pearson_r: -0.5,
              }}],
            }}),
          }};
        }};

        {source}

        window.PromDashboard.activate();
        await new Promise((resolve) => setTimeout(resolve, 0));
        await new Promise((resolve) => setTimeout(resolve, 0));

        console.log(JSON.stringify({{
          gridCount: elements.get('prom-response-grid').children.length,
          summary: elements.get('prom-summary').textContent,
          scoreRange: elements.get('prom-score-range').textContent,
          latestScore: elements.get('prom-latest-score').textContent,
          responseCount: elements.get('prom-response-count').textContent,
          pairedCount: elements.get('prom-paired-count').textContent,
          responseRows: elements.get('prom-responses-body').children.length,
          correlationRows: elements.get('prom-correlations-body').children.length,
          boundary: elements.get('prom-boundary').textContent,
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
    result = json.loads(completed.stdout)

    assert result["gridCount"] == 30
    assert result["summary"] == "30 items · lower score means less voice-related impact"
    assert result["scoreRange"] == "30-120"
    assert result["latestScore"] == "60"
    assert result["responseCount"] == "1"
    assert result["pairedCount"] == "1"
    assert result["responseRows"] == 1
    assert result["correlationRows"] == 1
    assert result["boundary"] == "Descriptive only · not causal or diagnostic"
