"""Targeted regression tests for web/app/studio/summary.ts rendering behavior."""

from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path

import pytest

from .ts_source import javascript_source

SUMMARY_JS_PATH = Path("web/app/studio/summary.ts")
WORKER_URL_HOOKS = Path(__file__).parents[1] / "web_golden" / "worker-url.mjs"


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

        // The spectrum-bars host now consumes DOM nodes via
        // replaceChildren(...). We capture the children's textContent
        // into a `renderedBars` string so existing assertions on
        // `spectrumBars` still work without rewriting every test.
        function makeHost() {{
          return {{
            renderedBars: '',
            tileCalls: 0,
            lastTileMetrics: null,
            detailCalls: 0,
            lastDetailMetrics: null,
            replaceChildren(...children) {{
              this.renderedBars = children
                .map((c) => (c && c.textContent) || '')
                .join('');
            }},
          }};
        }}

        const elements = {{
          'spectrum-bars': makeHost(),
          'secondary-metrics': makeHost(),
          'evidence-status': makeHost(),
          'detail-measurements': makeHost(),
        }};

        const document = {{
          getElementById(id) {{
            return elements[id];
          }},
        }};

        // buildSpectrumBar (formerly renderSpectrumBar) used to return an
        // HTML string. Post-#52 it returns a DOM node built via
        // createElement / createElementNS. The stub here returns a
        // node-shaped object whose textContent encodes the same
        // "Label:value" assertion surface so the existing tests stay
        // semantically equivalent.
        function buildSpectrumBar(label, value) {{
          return {{ textContent: `${{label}}:${{value}}` }};
        }}

        function renderTileGrid(container, metrics) {{
          container.tileCalls = (container.tileCalls || 0) + 1;
          container.lastTileMetrics = metrics;
        }}

        function renderEvidenceStatus(container, evidenceStatus) {{
          container.evidenceCalls = (container.evidenceCalls || 0) + 1;
          container.lastEvidenceStatus = evidenceStatus;
        }}

        function renderDetailList(container, metrics) {{
          container.detailCalls = (container.detailCalls || 0) + 1;
          container.lastDetailMetrics = metrics;
        }}

        let vowelChartCalls = 0;
        function renderVowelCharts(result) {{
          vowelChartCalls += 1;
        }}

        function rangePosition() {{
          return 0.5;
        }}

        globalThis.document = document;

        buildSummary({payload_literal});

        console.log(JSON.stringify({{
          spectrumBars: elements['spectrum-bars'].renderedBars,
          tileCalls: elements['secondary-metrics'].tileCalls,
          evidenceCalls: elements['evidence-status'].evidenceCalls,
          detailCalls: elements['detail-measurements'].detailCalls,
        }}));
        """
    )


def _run_build_summary(payload_literal: str) -> dict:
    source = javascript_source(SUMMARY_JS_PATH)
    build_summary_source = _extract_function_source(source, "function buildSummary(input)")
    # PRIMARY_METRIC_TARGETS lives at module scope; pull it in alongside
    # buildSummary so the harness has the same lookup table the production
    # script uses.
    metrics_decl = _extract_statement_source(source, "const PRIMARY_METRIC_TARGETS")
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


def _run_build_summary_capturing_error(payload_literal: str) -> str:
    """Run buildSummary and return the thrown error message.

    Fails loudly via ``pytest.fail`` if buildSummary unexpectedly
    succeeds. The whole purpose of this helper is to capture an error
    that the caller is asserting on — a success-shaped payload almost
    always means the helper extracted a stale function definition or
    the production code stopped throwing, both of which deserve a
    visible diagnostic instead of an opaque downstream assertion.
    """
    source = javascript_source(SUMMARY_JS_PATH)
    build_summary_source = _extract_function_source(source, "function buildSummary(input)")
    metrics_decl = _extract_statement_source(source, "const PRIMARY_METRIC_TARGETS")
    harness = _build_summary_test_harness(
        f"{metrics_decl}\n{build_summary_source}",
        payload_literal,
    )
    # Wrap the harness in try/catch so the node process exits 0 either way
    # and we can compare the thrown message string.
    wrapped = textwrap.dedent(
        f"""
        try {{
          {harness}
        }} catch (err) {{
          console.log(JSON.stringify({{error: err.message}}));
        }}
        """
    )
    completed = subprocess.run(
        ["node", "-e", wrapped],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    payload = json.loads(completed.stdout.strip())
    if "error" not in payload:
        pytest.fail(f"buildSummary did not throw; got success payload {payload}")
    return payload["error"]


@pytest.mark.requires_node
def test_build_summary_renders_metric_registry_driven_spectrum() -> None:
    """Spectrum bars + tile grid + detail list all render from result.metrics.

    Locks in the single-source-of-truth contract: dashboard values come
    from the metric registry payload, not from sibling analysis fields.
    The registry contract is what keeps the dashboard, HTML report, and
    Markdown report from drifting against one another.
    """
    payload = """{
      analysis: { pitch: { mean: 999, median: 126 }, formants: {} },
      ranges: {
        pitch: {},
        formant_dispersion: {},
      },
      metrics: [
        {
          key: 'f0',
          label: 'Fundamental Frequency (F0)',
          category: 'primary',
          value: 126,
          unit: 'Hz',
          formatted_value: '126.0 Hz',
          classification: 'masculine',
          tooltip: '',
          extras: {},
        },
        {
          key: 'formant_dispersion',
          label: 'Formant Dispersion',
          category: 'primary',
          value: 1029,
          unit: 'Hz',
          formatted_value: '1029.0 Hz',
          classification: 'masculine',
          tooltip: '',
          extras: {},
        },
      ],
    }"""

    result = _run_build_summary(payload)

    # Pitch spectrum uses the registry value (126), not the raw
    # analysis.pitch.mean sibling field (999).
    assert "Pitch (F0):126" in result["spectrumBars"]
    assert "999" not in result["spectrumBars"]

    # Dispersion is also driven by the registry.
    assert "Formant Dispersion:1029" in result["spectrumBars"]

    # Tile grid + detail list rendering both invoked exactly once.
    assert result["tileCalls"] == 1
    assert result["evidenceCalls"] == 1
    assert result["detailCalls"] == 1


@pytest.mark.requires_node
def test_render_tile_grid_emits_secondary_metric_tiles_with_tooltips() -> None:
    source = javascript_source(SUMMARY_JS_PATH)
    fn_source = _extract_function_source(source, "function renderTileGrid(container, metrics)")
    counter_decl = "let _tileTooltipCounter = 0;\n"

    script = textwrap.dedent(
        f"""
        {counter_decl}
        {fn_source}

        function makeNode(tag) {{
          return {{
            tag,
            id: '',
            className: '',
            role: '',
            children: [],
            textContent: '',
            attributes: {{}},
            type: '',
            setAttribute(name, value) {{ this.attributes[name] = value; }},
            appendChild(child) {{
              this.children.push(child);
              this.textContent += child.textContent || '';
            }},
            replaceChildren(...children) {{
              this.children = [...children];
              this.textContent = children.map((c) => c.textContent || '').join('');
            }},
          }};
        }}

        const document = {{
          createElement(tag) {{
            return makeNode(tag);
          }},
          createTextNode(text) {{
            return {{ textContent: text }};
          }},
        }};

        globalThis.document = document;

        const container = makeNode('div');
        const metrics = [
          {{
            key: 'hnr_db',
            label: 'HNR (Voice Clarity)',
            category: 'secondary',
            value: 22.0,
            unit: 'dB',
            formatted_value: '22.0 dB',
            classification: '',
            tooltip: 'Higher is cleaner',
            extras: {{}},
          }},
          {{
            key: 'f0',
            label: 'Pitch',
            category: 'primary',
            value: 200,
            unit: 'Hz',
            formatted_value: '200 Hz',
            classification: 'feminine',
            tooltip: 'Pitch tooltip',
            extras: {{}},
          }},
        ];

        renderTileGrid(container, metrics);

        function summarize(node) {{
          return {{
            tag: node.tag,
            className: node.className,
            id: node.id || undefined,
            role: node.role || undefined,
            type: node.type || undefined,
            attributes: node.attributes,
            text: node.textContent,
            children: node.children.map(summarize),
          }};
        }}

        console.log(JSON.stringify({{
          tileCount: container.children.length,
          tiles: container.children.map(summarize),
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
    output = json.loads(completed.stdout.strip())

    # Only the SECONDARY metric (HNR) renders — the primary F0 entry is filtered out.
    assert output["tileCount"] == 1
    tile = output["tiles"][0]
    assert tile["className"] == "metric-tile"

    label = next(c for c in tile["children"] if c["className"] == "metric-tile-label")
    assert label["text"] == "HNR (Voice Clarity)"

    value = next(c for c in tile["children"] if c["className"] == "metric-tile-value")
    assert value["text"] == "22.0 dB"

    info = next(c for c in tile["children"] if c["className"] == "metric-tile-info")
    assert info["type"] == "button"
    assert info["attributes"]["aria-describedby"]

    tooltip = next(c for c in tile["children"] if c["className"] == "metric-tile-tooltip")
    assert tooltip["id"] == info["attributes"]["aria-describedby"]
    assert tooltip["role"] == "tooltip"
    assert tooltip["text"] == "Higher is cleaner"


@pytest.mark.requires_node
def test_render_tile_grid_surfaces_confidence_chip_and_method_footer() -> None:
    """Extras-carrying tiles must surface confidence and method to the user.

    Before this, ``extras.confidence`` and ``extras.method`` were
    serialized over the wire but silently dropped by the tile renderer,
    so switching sibilant methods changed the numbers with no visible
    signal that the method or confidence changed.
    """
    source = javascript_source(SUMMARY_JS_PATH)
    fn_source = _extract_function_source(source, "function renderTileGrid(container, metrics)")
    counter_decl = "let _tileTooltipCounter = 0;\n"

    script = textwrap.dedent(
        f"""
        {counter_decl}
        {fn_source}

        function makeNode(tag) {{
          return {{
            tag,
            id: '',
            className: '',
            role: '',
            children: [],
            textContent: '',
            attributes: {{}},
            type: '',
            setAttribute(name, value) {{ this.attributes[name] = value; }},
            appendChild(child) {{
              this.children.push(child);
              this.textContent += child.textContent || '';
            }},
            replaceChildren(...children) {{
              this.children = [...children];
              this.textContent = children.map((c) => c.textContent || '').join('');
            }},
          }};
        }}

        const document = {{
          createElement(tag) {{ return makeNode(tag); }},
        }};

        globalThis.document = document;

        const container = makeNode('div');
        const metrics = [
          {{
            key: 'sibilant_cog',
            label: 'Sibilant CoG',
            category: 'secondary',
            value: 5356,
            unit: 'Hz',
            formatted_value: '5356 Hz',
            classification: '',
            tooltip: 'High-frequency fricative center',
            extras: {{
              method: 'word_gated',
              confidence: 'high',
              confidence_reasons: ['word_gated'],
              evidence_status: {{
                tier: 'experimental',
                label: 'Experimental',
                description: 'Opt-in tracking cue',
              }},
            }},
          }},
        ];

        renderTileGrid(container, metrics);

        function summarize(node) {{
          return {{
            tag: node.tag,
            className: node.className,
            attributes: node.attributes,
            text: node.textContent,
            children: node.children.map(summarize),
          }};
        }}

        console.log(JSON.stringify(summarize(container.children[0])));
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    tile = json.loads(completed.stdout.strip())

    chip = next(c for c in tile["children"] if c["className"].startswith("metric-tile-confidence"))
    assert "metric-tile-confidence-high" in chip["className"]
    assert chip["text"] == "high"
    assert chip["attributes"]["aria-label"] == "Confidence: high"

    evidence_chip = next(
        c for c in tile["children"] if c["className"].startswith("metric-tile-evidence")
    )
    assert "metric-tile-evidence-experimental" in evidence_chip["className"]
    assert evidence_chip["text"] == "Experimental"
    assert evidence_chip["attributes"]["aria-label"] == "Evidence status: Experimental"

    method_footer = next(c for c in tile["children"] if c["className"] == "metric-tile-method")
    assert method_footer["text"] == "Method: word-gated"


@pytest.mark.requires_node
def test_render_tile_grid_omits_confidence_and_method_when_extras_empty() -> None:
    """Tiles without extras must not sprout empty chips or footers.

    The registry intentionally leaves ``confidence`` out of extras when a
    metric sits at full ``high`` with no caveats; the chip must only
    appear when extras opt in to it.
    """
    source = javascript_source(SUMMARY_JS_PATH)
    fn_source = _extract_function_source(source, "function renderTileGrid(container, metrics)")
    counter_decl = "let _tileTooltipCounter = 0;\n"

    script = textwrap.dedent(
        f"""
        {counter_decl}
        {fn_source}

        function makeNode(tag) {{
          return {{
            tag,
            id: '',
            className: '',
            role: '',
            children: [],
            textContent: '',
            attributes: {{}},
            type: '',
            setAttribute(name, value) {{ this.attributes[name] = value; }},
            appendChild(child) {{
              this.children.push(child);
              this.textContent += child.textContent || '';
            }},
            replaceChildren(...children) {{
              this.children = [...children];
              this.textContent = children.map((c) => c.textContent || '').join('');
            }},
          }};
        }}

        const document = {{
          createElement(tag) {{ return makeNode(tag); }},
        }};

        globalThis.document = document;

        const container = makeNode('div');
        renderTileGrid(container, [
          {{
            key: 'hnr_db',
            label: 'HNR',
            category: 'secondary',
            value: 22,
            unit: 'dB',
            formatted_value: '22.0 dB',
            classification: '',
            tooltip: 't',
            extras: {{}},
          }},
        ]);

        const tile = container.children[0];
        const classNames = tile.children.map((c) => c.className);
        console.log(JSON.stringify(classNames));
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    class_names = json.loads(completed.stdout.strip())
    assert not any(c.startswith("metric-tile-confidence") for c in class_names)
    assert "metric-tile-method" not in class_names


@pytest.mark.requires_node
def test_render_evidence_status_outputs_tier_summary_and_boundary() -> None:
    source = javascript_source(SUMMARY_JS_PATH)
    fn_source = _extract_function_source(
        source,
        "function renderEvidenceStatus(container, evidenceStatus)",
    )

    script = textwrap.dedent(
        f"""
        {fn_source}

        function makeNode(tag) {{
          return {{
            tag,
            id: '',
            className: '',
            hidden: false,
            children: [],
            textContent: '',
            appendChild(child) {{
              this.children.push(child);
              this.textContent += child.textContent || '';
            }},
            append(...children) {{
              for (const child of children) this.appendChild(child);
            }},
            replaceChildren(...children) {{
              this.children = [...children];
              this.textContent = children.map((c) => c.textContent || '').join('');
            }},
          }};
        }}

        const card = makeNode('div');
        const document = {{
          createElement(tag) {{ return makeNode(tag); }},
          getElementById(id) {{ return id === 'evidence-status-card' ? card : null; }},
        }};

        globalThis.document = document;

        const container = makeNode('div');
        renderEvidenceStatus(container, {{
          validation_boundary: 'Acoustic evidence only.',
          tiers: {{
            'externally anchored': {{
              label: 'Externally anchored',
              description: 'External acoustic reference.',
            }},
            'experimental': {{
              label: 'Experimental',
              description: 'Early tracking cue.',
            }},
          }},
          counts: {{
            'externally anchored': 2,
            experimental: 1,
          }},
          metrics: [
            {{ key: 'f0', tier: 'externally anchored' }},
            {{ key: 'speaker_similarity', tier: 'experimental' }},
          ],
        }});

        function summarize(node) {{
          return {{
            tag: node.tag,
            className: node.className,
            hidden: node.hidden,
            text: node.textContent,
            children: node.children.map(summarize),
          }};
        }}

        console.log(JSON.stringify({{
          cardHidden: card.hidden,
          root: summarize(container),
        }}));
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
    )
    output = json.loads(completed.stdout.strip())

    assert output["cardHidden"] is False
    text = output["root"]["text"]
    assert "Acoustic evidence only" in text
    assert "Externally anchored" in text
    assert "2 metrics" in text
    assert "Experimental" in text


@pytest.mark.requires_node
def test_render_tile_grid_shows_empty_message_when_no_secondary_metrics() -> None:
    source = javascript_source(SUMMARY_JS_PATH)
    fn_source = _extract_function_source(source, "function renderTileGrid(container, metrics)")

    script = textwrap.dedent(
        f"""
        let _tileTooltipCounter = 0;
        {fn_source}

        function makeNode(tag) {{
          return {{
            tag,
            id: '',
            className: '',
            role: '',
            children: [],
            textContent: '',
            attributes: {{}},
            type: '',
            setAttribute(name, value) {{ this.attributes[name] = value; }},
            appendChild(child) {{
              this.children.push(child);
              this.textContent += child.textContent || '';
            }},
            replaceChildren(...children) {{
              this.children = [...children];
              this.textContent = children.map((c) => c.textContent || '').join('');
            }},
          }};
        }}

        const document = {{
          createElement(tag) {{
            return makeNode(tag);
          }},
        }};

        globalThis.document = document;

        const container = makeNode('div');
        renderTileGrid(container, []);

        console.log(JSON.stringify({{
          childCount: container.children.length,
          firstChildText: container.children[0] ? container.children[0].textContent : '',
          firstChildClass: container.children[0] ? container.children[0].className : '',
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
    output = json.loads(completed.stdout.strip())
    assert output["childCount"] == 1
    assert output["firstChildClass"] == "tile-grid-empty"
    assert "No secondary metrics" in output["firstChildText"]


def test_render_vowel_charts_shows_only_the_cards_that_have_a_chart() -> None:
    """A vowel chart card is shown when the result carries its SVG and hidden,
    with its old chart removed, when it does not."""
    from .test_compare_dom import _require_runtime

    _require_runtime()
    script = r"""
const assert = require('node:assert/strict');
const { JSDOM } = require('./tests/web_golden/node_modules/jsdom');
const {window} = new JSDOM(`
  <div id="vowel-space-card"><div id="vowel-space-host"></div></div>
  <div id="vowel-bars-card"><div id="vowel-bars-host"></div></div>`);
Object.assign(globalThis, {window, document: window.document, DOMParser: window.DOMParser});
const {renderVowelCharts} = require('./web/app/studio/summary.ts');
const svg = '<svg xmlns="http://www.w3.org/2000/svg"><rect width="1" height="1"/></svg>';
const card = id => document.getElementById(id);
renderVowelCharts({vowel_space_svg: svg, vowel_bars_svg: svg});
assert.equal(card('vowel-space-card').hidden, false);
assert.equal(card('vowel-bars-card').hidden, false);
assert.ok(card('vowel-bars-host').querySelector('rect'));
renderVowelCharts({vowel_space_svg: svg});
assert.equal(card('vowel-space-card').hidden, false);
assert.equal(card('vowel-bars-card').hidden, true);
assert.equal(card('vowel-bars-host').childElementCount, 0);
window.close();
"""
    completed = subprocess.run(
        ["node", "--import", "tsx", "--import", str(WORKER_URL_HOOKS), "-e", script],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr


def test_inject_svg_logs_every_failure_path() -> None:
    """injectSvg must surface SVG parse failures via console.error.

    Locks in the rule that future SVG-contract regressions (HTML-only
    entities, missing xmlns, invalid XML chars) cannot silently render
    the "Chart unavailable" placeholder. The earlier &emsp; / missing-
    xmlns bugs were invisible because:
      1. DOMParser('image/svg+xml') doesn't throw on bad input — it
         returns a <parsererror> document. The check must use
         querySelector('parsererror'), not a try/catch.
      2. The catch arm previously aliased the error to `_err` and
         dropped it on the floor.
    Both failure paths must now log to console.error so a regression is
    one devtools-open away from being diagnosed.
    """
    source = javascript_source(SUMMARY_JS_PATH)
    inject_source = _extract_function_source(source, "function injectSvg(host, svgString)")

    # Both the parser-error path and the thrown-exception path must log.
    assert inject_source.count("console.error") >= 2
    # The parser-error path specifically must check for <parsererror>.
    assert "parsererror" in inject_source


@pytest.mark.requires_node
def test_render_detail_list_emits_dt_dd_pairs_for_detail_metrics() -> None:
    source = javascript_source(SUMMARY_JS_PATH)
    fn_source = _extract_function_source(source, "function renderDetailList(container, metrics)")

    script = textwrap.dedent(
        f"""
        {fn_source}

        function makeNode(tag) {{
          return {{
            tag,
            id: '',
            className: '',
            title: '',
            children: [],
            textContent: '',
            appendChild(child) {{
              this.children.push(child);
              this.textContent += child.textContent || '';
            }},
            replaceChildren(...children) {{
              this.children = [...children];
              this.textContent = children.map((c) => c.textContent || '').join('');
            }},
          }};
        }}

        const document = {{
          createElement(tag) {{
            return makeNode(tag);
          }},
        }};

        globalThis.document = document;

        const container = makeNode('dl');
        const metrics = [
          {{
            key: 'f1_median',
            label: 'F1 median',
            category: 'detail',
            value: 500,
            unit: 'Hz',
            formatted_value: '500.0 Hz',
            tooltip: 'Median first formant',
            extras: {{}},
          }},
          {{
            key: 'f0',
            label: 'F0',
            category: 'primary',
            value: 200,
            unit: 'Hz',
            formatted_value: '200 Hz',
            tooltip: '',
            extras: {{}},
          }},
        ];

        renderDetailList(container, metrics);

        function summarize(node) {{
          return {{ tag: node.tag, text: node.textContent, title: node.title }};
        }}

        console.log(JSON.stringify({{
          children: container.children.map(summarize),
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
    output = json.loads(completed.stdout.strip())

    # Only the DETAIL entry renders; primary F0 is filtered out.
    assert len(output["children"]) == 2
    assert output["children"][0]["tag"] == "dt"
    assert output["children"][0]["text"] == "F1 median"
    assert output["children"][0]["title"] == "Median first formant"
    assert output["children"][1]["tag"] == "dd"
    assert output["children"][1]["text"] == "500.0 Hz"


@pytest.mark.requires_node
def test_build_summary_omits_metrics_missing_from_registry_payload() -> None:
    """Metrics absent from the registry payload are skipped entirely."""
    payload = """{
      analysis: { pitch: { mean: 170 }, formants: {} },
      ranges: {
        pitch: {},
        formant_dispersion: {},
      },
      metrics: [
        {
          key: 'f0',
          label: 'Fundamental Frequency (F0)',
          category: 'primary',
          value: 170,
          unit: 'Hz',
          formatted_value: '170.0 Hz',
          classification: 'feminine',
          tooltip: '',
          extras: {},
        },
      ],
    }"""

    result = _run_build_summary(payload)

    assert "Pitch (F0):170" in result["spectrumBars"]
    assert "Formant Dispersion" not in result["spectrumBars"]


@pytest.mark.requires_node
def test_build_summary_throws_when_metrics_field_missing() -> None:
    """A missing `metrics` field is a hard error, not a silent empty state.

    The dashboard is fully driven by the metric registry payload, so a
    response without `metrics` must surface a visible error rather than
    silently rendering empty placeholder cards.
    """
    payload = """{
      analysis: { pitch: { mean: 170 }, formants: {} },
      ranges: { pitch: {}, formant_dispersion: {} },
    }"""

    error_message = _run_build_summary_capturing_error(payload)

    # The error must name the bad field and include actionable guidance
    # without baking in any one historical cause.
    assert "metrics" in error_message
    assert "restart" in error_message.lower()


@pytest.mark.requires_node
@pytest.mark.parametrize(
    "metrics_literal",
    ["null", "{}"],
    ids=["null", "object"],
)
def test_build_summary_throws_when_metrics_field_is_not_an_array(metrics_literal: str) -> None:
    """Any non-array `metrics` value fails fast with the same error.

    `Array.isArray` is the contract — empty array is valid, anything else
    is a payload bug. Two representative cases stand in for the class:
    ``null`` and the most plausible real-world regression, a serializer
    that emits ``{}`` instead of ``[]`` for an empty list.
    """
    payload = f"""{{
      analysis: {{ pitch: {{ mean: 170 }}, formants: {{}} }},
      ranges: {{ pitch: {{}}, formant_dispersion: {{}} }},
      metrics: {metrics_literal},
    }}"""

    error_message = _run_build_summary_capturing_error(payload)

    assert "metrics" in error_message


@pytest.mark.requires_node
def test_render_tile_grid_renders_learn_more_link_when_docs_url_present() -> None:
    """The "Learn more" slot appears when a tile carries ``docsUrl``.

    When ``docsUrl`` is present on a secondary metric the tile renders a
    link to the corresponding docs page; absent ``docsUrl`` the tile
    must render as before without the link.
    """
    source = javascript_source(SUMMARY_JS_PATH)
    fn_source = _extract_function_source(source, "function renderTileGrid(container, metrics)")

    script = textwrap.dedent(
        f"""
        let _tileTooltipCounter = 0;
        {fn_source}

        function makeNode(tag) {{
          return {{
            tag, className: '', id: '', role: '', type: '', href: '',
            children: [], textContent: '', attributes: {{}},
            setAttribute(name, value) {{ this.attributes[name] = value; }},
            appendChild(child) {{
              this.children.push(child);
              this.textContent += child.textContent || '';
            }},
            replaceChildren(...children) {{
              this.children = [...children];
              this.textContent = children.map((c) => c.textContent || '').join('');
            }},
          }};
        }}

        const document = {{
          createElement(tag) {{ return makeNode(tag); }},
        }};

        globalThis.document = document;

        const container = makeNode('div');
        const metrics = [
          {{
            key: 'hnr_db',
            label: 'HNR',
            category: 'secondary',
            value: 20.0,
            unit: 'dB',
            formatted_value: '20.0 dB',
            classification: '',
            tooltip: '',
            extras: {{}},
            docsUrl: '/docs/hnr',
          }},
          {{
            key: 'pitch_expressiveness',
            label: 'Pitch Expressiveness',
            category: 'secondary',
            value: 3.0,
            unit: 'ST',
            formatted_value: '3.0 ST',
            classification: '',
            tooltip: '',
            extras: {{}},
            // No docsUrl -> no "Learn more" link.
          }},
        ];

        renderTileGrid(container, metrics);

        function summarize(node) {{
          return {{
            tag: node.tag, className: node.className, href: node.href,
            text: node.textContent, children: node.children.map(summarize),
          }};
        }}

        console.log(JSON.stringify({{
          tiles: container.children.map(summarize),
        }}));
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
    )
    output = json.loads(completed.stdout.strip())
    tiles = output["tiles"]
    assert len(tiles) == 2

    # First tile (HNR) has the docs link.
    hnr_children = tiles[0]["children"]
    docs_links = [c for c in hnr_children if c["className"] == "metric-tile-docs-link"]
    assert len(docs_links) == 1
    assert docs_links[0]["href"] == "/docs/hnr"
    assert "Learn more" in docs_links[0]["text"]

    # Second tile (Pitch Expressiveness) has no docs link.
    pe_children = tiles[1]["children"]
    pe_links = [c for c in pe_children if c["className"] == "metric-tile-docs-link"]
    assert pe_links == [], "Tile without docsUrl must not render a docs link."


@pytest.mark.requires_node
def test_build_summary_accepts_empty_metrics_array() -> None:
    """Empty `metrics` is a valid 'no data this recording' state.

    Locks in the contract distinction the throw guard depends on:
    empty array is fine (no bars, no tiles, no detail rows), only
    missing or non-array fails fast. Without this test, every other
    happy-path test uses non-empty `metrics` and a future change to
    ``metrics.length > 0`` would silently regress the contract.
    """
    payload = """{
      analysis: { pitch: { mean: 170 }, formants: {} },
      ranges: { pitch: {}, formant_dispersion: {} },
      metrics: [],
    }"""

    result = _run_build_summary(payload)

    # No metrics means no spectrum bars, but the tile and detail
    # renderers are still invoked exactly once each (they handle the
    # empty case themselves with their own placeholder copy).
    assert result["spectrumBars"] == ""
    assert result["tileCalls"] == 1
    assert result["evidenceCalls"] == 1
    assert result["detailCalls"] == 1


@pytest.mark.requires_node
def test_inject_svg_rejects_active_markup_and_preserves_generated_charts() -> None:
    from tests.test_visualizations.test_vowel_charts import _make_result
    from vocal_analyzer.visualizations.vowel_charts import (
        render_vowel_bars_svg,
        render_vowel_space_svg,
    )

    from .test_compare_dom import _require_runtime

    _require_runtime()
    result = _make_result()
    charts = [render_vowel_space_svg(result), render_vowel_bars_svg(result)]
    script = r"""
const assert = require('node:assert/strict');
const { JSDOM } = require('./tests/web_golden/node_modules/jsdom');
const {window} = new JSDOM('<div id="chart"></div>', {
  url: 'https://example.test', runScripts: 'dangerously',
});
Object.assign(globalThis, {window, document: window.document, DOMParser: window.DOMParser});
const {injectSvg} = require('./web/app/studio/summary.ts');
const host = document.getElementById('chart');
const charts = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const errors = [];
console.error = (...args) => errors.push(args);
for (const svg of charts) {
  injectSvg(host, svg);
  const expected = new DOMParser().parseFromString(svg, 'image/svg+xml').documentElement;
  assert.ok(host.firstElementChild.isEqualNode(expected), 'generated chart is preserved');
  assert.ok(host.querySelector('text'));
  assert.ok(host.querySelector('title'));
}
assert.equal(errors.length, 0);
const wrap = (body, attrs = '') =>
  `<svg xmlns="http://www.w3.org/2000/svg" ${attrs}>${body}</svg>`;
const malicious = [
  '<svg><broken',
  '<svg xmlns="http://www.w3.org/1999/xhtml" onload="alert(1)"/>',
  wrap('', 'onload="window.compromised = true"'),
  wrap('<script>window.compromised = true</script>'),
  wrap('<foreignObject><div xmlns="http://www.w3.org/1999/xhtml">unsafe</div></foreignObject>'),
  wrap('<image href="https://example.test/track"/>'),
  wrap('<use href="https://example.test/active.svg#payload"/>'),
  wrap('<a href="javascript:alert(1)"><text>link</text></a>'),
  wrap('<circle onclick="window.compromised = true"/>'),
  wrap('<circle fill="url(https://example.test/paint.svg#fill)"/>'),
  wrap('<circle stroke="url(#paint)"/>'),
  wrap('<circle style="fill:url(https://example.test/paint.svg#fill)"/>'),
  wrap('', 'style="max-width:400px;background:url(https://example.test/track)"'),
  wrap('<style>@import "https://example.test/stylesheet";</style>'),
  wrap('<animate attributeName="onload" values="alert(1)"/>'),
  wrap('<set attributeName="href" to="javascript:alert(1)"/>'),
  wrap('<circle xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="https://example.test"/>'),
  wrap('<?xml-stylesheet href="https://example.test/style.css"?>'),
  '<!DOCTYPE svg [<!ENTITY label "unsafe">]>' + wrap('<text>&label;</text>'),
];
for (const svg of malicious) {
  injectSvg(host, charts[0]);
  const before = errors.length;
  injectSvg(host, svg);
  assert.equal(host.querySelector('svg'), null, svg);
  assert.equal(host.querySelector('.vowel-chart-fallback').textContent,
    'Chart unavailable for this recording.');
  assert.ok(errors.length > before, 'rejected SVG is reported');
}
assert.equal(window.compromised, undefined);
injectSvg(host, charts[1]);
assert.ok(host.querySelector('rect'), 'a valid chart renders after rejected input');
window.close();
"""
    completed = subprocess.run(
        ["node", "--import", "tsx", "--import", str(WORKER_URL_HOOKS), "-e", script],
        input=json.dumps(charts),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
