"""Benchmark dashboard behavior and its guard against raw-HTML injection."""

from __future__ import annotations

import json
import re
import subprocess
import textwrap
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.models.ranges import FORMANT_DISPERSION_RANGES, PITCH_RANGES

BENCHMARKS_JS_PATH = Path("web/app/benchmarks.ts")

MODULE_SETUP = """
import vm from 'node:vm';
import { bundleModule } from './tests/web_golden/module-entry.mjs';
global.window = {
  location: {origin: 'http://localhost'},
};
vm.runInThisContext((await bundleModule('web/app/benchmarks.ts', 'Benchmarks')).toString());
"""


@pytest.mark.requires_node
def test_run_detail_shows_the_subset_or_all() -> None:
    """Clicking a recent run shows its metadata; a run without a subset
    reads as the full suite."""
    script = textwrap.dedent(
        """
        import { createRequire } from 'node:module';
        import { bundleModule } from './tests/web_golden/module-entry.mjs';
        const { JSDOM } = createRequire(process.cwd() + '/tests/web_golden/')('jsdom');
        const dom = new JSDOM(`<!doctype html><body>
          <p id="bench-history-empty"></p><canvas id="bench-history-chart"></canvas>
          <table><tbody id="bench-runs-body"></tbody></table>
          <section id="bench-run-detail" hidden><div id="bench-run-meta"></div></section>
        </body>`, { url: 'http://localhost/', runScripts: 'dangerously', pretendToBeVisual: true });
        const { window } = dom;
        window.HTMLCanvasElement.prototype.getContext = () =>
          new Proxy({}, { get: () => () => undefined });
        const script = window.document.createElement('script');
        script.textContent = (await bundleModule('web/app/benchmarks.ts', 'Benchmarks')).toString();
        window.document.body.appendChild(script);
        const runs = { full: { metadata: { suite: 'smoke' } },
          subset: { metadata: { suite: 'smoke', subset: 'pvqd' } } };
        const application = {
          getBenchmarkHistory: async () => ({ records: [
            { run_id: 'full', timestamp: '2026-01-01T00:00:00Z', suite: 'smoke' },
            { run_id: 'subset', timestamp: '2026-01-02T00:00:00Z', suite: 'smoke' },
          ] }),
          getBenchmarkTolerances: async () => ({}),
          getBenchmarkRun: async (id) => runs[id],
          getBenchmarkResults: async () => ({ results: [] }),
        };
        window.Benchmarks.createBenchmarkDashboard(() => application).activate();
        const settle = async () => {
          for (let i = 0; i < 5; i++) await new Promise(r => setTimeout(r, 0));
        };
        await settle();
        const meta = [];
        for (const row of window.document.querySelectorAll('#bench-runs-body tr')) {
          row.click();
          await settle();
          meta.push(window.document.getElementById('bench-run-meta').textContent);
        }
        window.close();
        console.log(JSON.stringify(meta));
        """
    )
    newest, oldest = _run_node(script)
    assert "Subset: pvqd" in newest
    assert "Subset: all" in oldest


def _classification_labels() -> set[str]:
    """Every label benchmarks/run.py can write into a result's classifications."""
    labels: set[str] = set()
    for ranges in (PITCH_RANGES, FORMANT_DISPERSION_RANGES):
        for band in (ranges.masculine, ranges.androgynous, ranges.feminine):
            labels.add(ranges.classify(band.low))
    return labels


def _served_stylesheets(client: TestClient) -> str:
    """The CSS the server delivers for the built page's stylesheet links."""
    page = client.get("/")
    assert page.status_code == 200
    hrefs = re.findall(r'<link rel="stylesheet"[^>]* href="([^"]+)"', page.text)
    assert hrefs, "the built page links no stylesheet; run make web-build"
    sheets = []
    for href in hrefs:
        sheet = client.get(href)
        assert sheet.status_code == 200, href
        assert sheet.headers["content-type"].startswith("text/css"), href
        sheets.append(sheet.text)
    return "\n".join(sheets)


def _bundle_color_selectors(css: str) -> set[str]:
    """Class selectors of every compiled-bundle rule that sets a text colour."""
    selectors: set[str] = set()
    for selector_list, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if re.search(r"(^|;)\s*color\s*:", body):
            selectors.update(part.strip() for part in selector_list.split(","))
    return selectors


@pytest.mark.requires_node
@pytest.mark.live_python
def test_every_runtime_classification_class_is_styled(client: TestClient) -> None:
    """benchmarks.ts builds 'bench-class-' + label at runtime, which no class
    scan can see. Every class it emits for the runner's labels must have a
    colour rule in the compiled bundle."""
    labels = sorted(_classification_labels())
    results = [
        {
            "entry_id": f"entry-{label}",
            "classifications": {"pitch": label, "formant_dispersion": label},
            "metric_details": {},
        }
        for label in labels
    ]
    script = textwrap.dedent(
        f"""
        import {{ createRequire }} from 'node:module';
        import {{ bundleModule }} from './tests/web_golden/module-entry.mjs';
        const {{ JSDOM }} = createRequire(process.cwd() + '/tests/web_golden/')('jsdom');
        const dom = new JSDOM(`<!doctype html><body>
          <p id="bench-history-empty"></p><canvas id="bench-history-chart"></canvas>
          <table><tbody id="bench-runs-body"></tbody></table>
          <section id="bench-run-detail" hidden><div id="bench-run-meta"></div>
            <table id="bench-results-table"><thead><tr></tr></thead>
            <tbody id="bench-results-body"></tbody></table></section>
        </body>`, {{
          url: 'http://localhost/', runScripts: 'dangerously', pretendToBeVisual: true,
        }});
        const {{ window }} = dom;
        window.HTMLCanvasElement.prototype.getContext = () =>
          new Proxy({{}}, {{ get: () => () => undefined }});
        const script = window.document.createElement('script');
        script.textContent = (await bundleModule('web/app/benchmarks.ts', 'Benchmarks')).toString();
        window.document.body.appendChild(script);
        const application = {{
          getBenchmarkHistory: async () => ({{ records: [
            {{ run_id: 'run', timestamp: '2026-01-01T00:00:00Z', suite: 'smoke' }},
          ] }}),
          getBenchmarkTolerances: async () => ({{}}),
          getBenchmarkRun: async () => ({{ metadata: {{ suite: 'smoke' }} }}),
          getBenchmarkResults: async () => ({{
            has_baseline: true, results: {json.dumps(results)},
          }}),
        }};
        window.Benchmarks.createBenchmarkDashboard(() => application).activate();
        const settle = async () => {{
          for (let i = 0; i < 5; i++) await new Promise(r => setTimeout(r, 0));
        }};
        await settle();
        window.document.querySelector('#bench-runs-body tr').click();
        await settle();
        const emitted = new Set();
        for (const node of window.document.querySelectorAll('[class]')) {{
          for (const name of node.classList) if (name.startsWith('bench-class-')) emitted.add(name);
        }}
        window.close();
        console.log(JSON.stringify([...emitted]));
        """
    )
    emitted = set(_run_node(script))

    assert {f"bench-class-{label}" for label in labels} <= emitted, (
        "the results table stopped rendering a classification cell per label"
    )
    styled = _bundle_color_selectors(_served_stylesheets(client))
    unstyled = {name for name in emitted if f".{name}" not in styled}
    assert not unstyled, (
        f"benchmarks.ts emits {sorted(unstyled)} but the bundle has no colour rule for "
        "them (web/ui-src/input.css, then 'make web-build')"
    )


# Every API that parses a string as HTML — the whole XSS class the refactor
# removed, not just the one spelling of it. (The document sink is split so this
# guard file itself never carries the flagged token.)
RAW_HTML_SINKS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document" + ".write")


def test_benchmarks_js_never_writes_raw_html() -> None:
    """The dashboard must build DOM with createElement/textContent, never a
    raw-HTML setter (AGENTS.md). Fails if any string-parsed-as-HTML sink is
    reintroduced."""
    source = BENCHMARKS_JS_PATH.read_text()
    for sink in RAW_HTML_SINKS:
        assert sink not in source, f"raw-HTML sink reintroduced: {sink}"


def _run_node(script: str) -> dict:
    completed = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    return json.loads(completed.stdout.strip())


@pytest.mark.requires_node
def test_entry_label_and_short_branch_formatting() -> None:
    script = textwrap.dedent(
        f"""
        {MODULE_SETUP}
        const {{entryLabel, shortBranch}} = Benchmarks;
        console.log(JSON.stringify({{
          controlEntry: entryLabel('control-mixed-vowels'),
          plainEntry: entryLabel('speaker-01'),
          emptyEntry: entryLabel(''),
          featBranch: shortBranch('feat/dom-hygiene'),
          fixBranch: shortBranch('fix/leak'),
          bareBranch: shortBranch('main'),
          emptyBranch: shortBranch(''),
        }}));
        """
    )
    out = _run_node(script)
    assert out["controlEntry"] == "Control: mixed vowels"
    assert out["plainEntry"] == "speaker 01"
    assert out["emptyEntry"] == ""
    assert out["featBranch"] == "dom-hygiene"
    assert out["fixBranch"] == "leak"
    assert out["bareBranch"] == "main"
    assert out["emptyBranch"] == ""


@pytest.mark.requires_node
def test_metric_cell_builds_td_nodes_for_each_status() -> None:
    """metricCell returns a <td> DOM node (not an HTML string) built via the
    shared dom-helpers.ts el(), with the pass/fail/expected copy intact."""
    script = textwrap.dedent(
        f"""
        function makeNode(tag) {{
          return {{
            tag, className: '', textContent: '', title: '',
            attributes: {{}}, children: [],
            setAttribute(n, v) {{ this.attributes[n] = v; }},
            appendChild(c) {{
              this.children.push(c);
              this.textContent += c.textContent || '';
              return c;
            }},
          }};
        }}
        global.document = {{ createElement(t) {{ return makeNode(t); }} }};
        {MODULE_SETUP}
        const {{metricCell}} = Benchmarks;

        function summarize(node) {{
          return {{
            tag: node.tag, className: node.className, text: node.textContent,
            attributes: node.attributes,
            children: node.children.map(summarize),
          }};
        }}

        console.log(JSON.stringify({{
          empty: summarize(metricCell(null)),
          plain: summarize(metricCell({{ value: 12.34 }})),
          pass: summarize(metricCell(
            {{ value: 150, status: 'pass', expected: 148, allowed: 5 }})),
          fail: summarize(metricCell(
            {{ value: 200, status: 'fail', expected: 150, allowed: 5, delta: 50 }})),
        }}));
        """
    )
    out = _run_node(script)

    assert out["empty"]["tag"] == "td"
    assert out["empty"]["text"] == "—"

    assert out["plain"]["tag"] == "td"
    assert out["plain"]["text"] == "12.3"
    assert out["plain"]["children"] == []

    pass_cell = out["pass"]
    assert pass_cell["tag"] == "td"
    assert [c["className"] for c in pass_cell["children"]] == [
        "bench-metric-pass",
        "bench-metric-expected",
    ]
    assert pass_cell["children"][0]["text"] == "150.0"
    assert pass_cell["children"][1]["text"] == "expected 148.0 (±5.0)"

    fail_cell = out["fail"]
    assert [c["className"] for c in fail_cell["children"]] == [
        "bench-metric-fail",
        "bench-metric-expected",
    ]
    assert fail_cell["children"][1]["text"] == "expected 150.0 (±5.0), off by 50.0"


@pytest.mark.requires_node
def test_failed_metric_without_tolerance_renders_from_api_payload() -> None:
    """A failed metric can arrive with allowed null (no tolerance for the metric)
    and with delta null (no baseline value); the payload still parses and the
    cell omits the parts it cannot state."""
    script = textwrap.dedent(
        f"""
        function makeNode(tag) {{
          return {{
            tag, className: '', textContent: '', children: [],
            setAttribute() {{}},
            appendChild(c) {{ this.children.push(c); return c; }},
          }};
        }}
        global.document = {{ createElement(t) {{ return makeNode(t); }} }};
        {MODULE_SETUP}
        vm.runInThisContext((await bundleModule('web/app/benchmark-data.ts', 'Data')).toString());
        const parsed = Data.benchmarkResults({{has_baseline: true, results: [{{
          entry_id: 'cmu-bdl-a0001', classifications: {{}},
          metric_details: {{
            no_tolerance: {{
              value: 200, status: 'fail', expected: 150, allowed: null, delta: 50,
            }},
            no_baseline_value: {{
              value: 200, status: 'fail', expected: null, allowed: null, delta: null,
            }},
          }},
        }}]}});
        const details = parsed.results[0].metric_details;
        const expectedText = key => Benchmarks.metricCell(details[key]).children[1].textContent;
        console.log(JSON.stringify({{
          noTolerance: expectedText('no_tolerance'),
          noBaselineValue: expectedText('no_baseline_value'),
        }}));
        """
    )
    out = _run_node(script)
    assert out["noTolerance"] == "expected 150.0, off by 50.0"
    assert out["noBaselineValue"] == "expected ?"


@pytest.mark.requires_node
def test_benchmark_capability_state_and_typed_payloads() -> None:
    script = textwrap.dedent(
        f"""
        {MODULE_SETUP}
        function makeNode() {{
          return {{ hidden: true, children: [], textContent: '', style: {{}},
            setAttribute() {{}}, addEventListener() {{}},
            appendChild(c) {{ this.children.push(c); }},
            replaceChildren(...children) {{ this.children = children; }},
            classList: {{toggle() {{}}}},
          }};
        }}
        const hosts = Object.fromEntries(['history', 'drilldown'].map(
          key => ['bench-' + key + '-empty', makeNode()]));
        global.document = {{
          getElementById(id) {{ return hosts[id] || null; }},
          querySelector() {{ return null; }}, querySelectorAll() {{ return []; }},
          createElement() {{ return makeNode(); }},
        }};
        global.window.fetch = async () => new Response(JSON.stringify({{
          code: 'CAPABILITY_UNSUPPORTED',
          message: 'Benchmark history is available in the local server.',
        }}), {{status: 501}});
        Benchmarks.createBenchmarkDashboard().activate();
        await new Promise(resolve => setImmediate(resolve));
        vm.runInThisContext((await bundleModule('web/app/benchmark-data.ts', 'Data')).toString());
        const missing = Data.benchmarkResults({{has_baseline: true, results: [{{
          entry_id: 'missing', classifications: {{}},
          metric_details: {{pitch: {{
            value: null, status: 'fail', expected: 200, allowed: 5, delta: null,
          }}}},
        }}]}});
        let malformed = false;
        try {{ Data.benchmarkRecords({{records: [{{pass_count: 'many'}}]}}); }}
        catch {{ malformed = true; }}
        console.log(JSON.stringify({{
          message: hosts['bench-history-empty'].children[0].textContent,
          hidden: hosts['bench-history-empty'].hidden,
          missing: missing.results[0].metric_details.pitch.value,
          malformed,
        }}));
        """
    )
    out = _run_node(script)
    assert out["message"] == "Benchmark history is available in the local server."
    assert out["hidden"] is False
    assert out["missing"] is None
    assert out["malformed"] is True
