"""Regression tests for benchmarks.js.

Mirrors test_summary_js.py: a static guard that the dashboard never writes
innerHTML (issue #329 — one missed esc() on API-sourced text was an XSS), plus
node-run behavioral tests of the pure formatting helpers and the DOM-building
metricCell(), which now returns a <td> node instead of an HTML string.
"""

from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path

import pytest

STATIC_DIR = Path("src/vocal_analyzer/web/static")
BENCHMARKS_JS_PATH = STATIC_DIR / "benchmarks.js"
DOM_HELPERS_JS_PATH = STATIC_DIR / "dom-helpers.js"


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


def test_benchmark_run_meta_surfaces_subset() -> None:
    source = BENCHMARKS_JS_PATH.read_text()

    # The meta panel is now built with createElement via metaItem(); the
    # subset label + its 'all' fallback still surface, just without raw HTML.
    assert "metaItem('Subset:', data.metadata.subset || 'all')" in source


# Every API that parses a string as HTML — the whole XSS class the refactor
# removed, not just the one spelling of it. Kept in sync with the equivalent
# guard in test_summary_js.py. (The document sink is split so this guard file
# itself never carries the flagged token.)
RAW_HTML_SINKS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document" + ".write")


def test_benchmarks_js_never_writes_raw_html() -> None:
    """The dashboard must build DOM with createElement/textContent, never a
    raw-HTML setter (CLAUDE.md). Fails if any string-parsed-as-HTML sink is
    reintroduced — the whole file is now free of them, reads included."""
    source = BENCHMARKS_JS_PATH.read_text()
    for sink in RAW_HTML_SINKS:
        assert sink not in source, f"raw-HTML sink reintroduced: {sink}"
    assert "esc(" not in source, "esc() is dead once no string-HTML remains"


def _run_node(script: str) -> dict:
    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    return json.loads(completed.stdout.strip())


@pytest.mark.requires_node
def test_entry_label_and_short_branch_formatting() -> None:
    source = BENCHMARKS_JS_PATH.read_text()
    entry_label = _extract_function_source(source, "function entryLabel(entryId)")
    short_branch = _extract_function_source(source, "function shortBranch(branch)")

    script = textwrap.dedent(
        f"""
        {entry_label}
        {short_branch}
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
    shared vaDom.el, with the pass/fail/expected copy intact."""
    dom_helpers = DOM_HELPERS_JS_PATH.read_text()
    metric_cell = _extract_function_source(
        BENCHMARKS_JS_PATH.read_text(), "function metricCell(detail)"
    )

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
        global.window = {{}};
        {dom_helpers}
        var el = window.vaDom.el;
        {metric_cell}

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
