"""Node-driven unit tests for dom-helpers.js — window.vaDom.el.

Exercises every option the shared builder supports (class/text/attrs/style/
title/on/children) against a stub ``document``, so the union that replaced the
four per-surface el() copies (issue #334) keeps each call site's exact prior
semantics. Skips without node.

Also carries a repo-wide grep guard (added once the surfaces are migrated):
``function el(`` must appear only in dom-helpers.js — no surface may
reintroduce a local copy.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

STATIC_DIR = Path("src/vocal_analyzer/web/static")
DOM_HELPERS_JS = STATIC_DIR / "dom-helpers.js"

# A stub document/node so el() runs headless. Each node records everything the
# builder does to it (className, textContent, attributes, title, listeners,
# children) so assertions can read back the exact effect of each option.
HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);

function makeNode(tag) {
  return {
    tag,
    className: '',
    textContent: '',
    title: '',
    attributes: {},
    listeners: {},
    children: [],
    setAttribute(name, value) { this.attributes[name] = value; },
    addEventListener(evt, handler) {
      (this.listeners[evt] = this.listeners[evt] || []).push(handler);
    },
    appendChild(child) { this.children.push(child); return child; },
  };
}

global.document = { createElement(tag) { return makeNode(tag); } };
global.window = {};
vm.runInThisContext(fs.readFileSync(p, 'utf8'), { filename: p });
const el = window.vaDom.el;
assert.strictEqual(typeof el, 'function', 'window.vaDom.el is a function');

// tag
assert.strictEqual(el('div').tag, 'div', 'creates the requested tag');

// class -> className
assert.strictEqual(el('span', { class: 'a b' }).className, 'a b', 'class -> className');

// text -> textContent, coerced via String()
assert.strictEqual(el('span', { text: 'hi' }).textContent, 'hi', 'text set');
assert.strictEqual(el('span', { text: 0 }).textContent, '0', 'text coerced (0)');
assert.strictEqual(el('span', { text: false }).textContent, 'false', 'text coerced (false)');
// null/undefined text is skipped (textContent stays '')
assert.strictEqual(el('span', { text: null }).textContent, '', 'null text skipped');
assert.strictEqual(el('span', {}).textContent, '', 'missing text skipped');

// attrs -> setAttribute per key
const withAttrs = el('a', { attrs: { href: '#x', 'aria-label': 'go' } });
assert.strictEqual(withAttrs.attributes.href, '#x', 'attrs href');
assert.strictEqual(withAttrs.attributes['aria-label'], 'go', 'attrs aria-label');

// style -> setAttribute('style', ...); falsy is skipped — surfaces pass
// `style: undefined` for the "no inline style" case and must not end up
// with a literal style="undefined" on the node
assert.strictEqual(el('div', { style: 'color:red' }).attributes.style, 'color:red', 'style set');
assert.ok(!('style' in el('div', { style: undefined }).attributes), 'undefined style skipped');
assert.ok(!('style' in el('div', {}).attributes), 'missing style skipped');

// title -> node.title property (studio.js set it this way, not via attrs)
const titled = el('span', { title: 'tip' });
assert.strictEqual(titled.title, 'tip', 'title -> property');
assert.ok(!('title' in titled.attributes), 'title is a property, not an attribute');

// on -> addEventListener per event
let clicks = 0;
const btn = el('button', { on: { click: function () { clicks += 1; } } });
assert.strictEqual(btn.listeners.click.length, 1, 'click listener registered');
btn.listeners.click[0]();
assert.strictEqual(clicks, 1, 'listener fires');

// children -> appendChild for each truthy child; falsy children skipped
const kidA = el('i');
const kidB = el('b');
const parent = el('div', { children: [kidA, null, false, undefined, kidB] });
assert.deepStrictEqual(parent.children, [kidA, kidB], 'only truthy children appended');

// everything together, in one call
let toggled = 0;
const combo = el('button', {
  class: 'btn',
  text: 'Go',
  attrs: { type: 'button' },
  style: 'margin:0',
  title: 'action',
  on: { click: function () { toggled += 1; } },
  children: [el('span')],
});
assert.strictEqual(combo.className, 'btn');
assert.strictEqual(combo.textContent, 'Go');
assert.strictEqual(combo.attributes.type, 'button');
assert.strictEqual(combo.attributes.style, 'margin:0');
assert.strictEqual(combo.title, 'action');
assert.strictEqual(combo.children.length, 1);
combo.listeners.click[0]();
assert.strictEqual(toggled, 1);

console.log('ok');
"""


@pytest.mark.requires_node
def test_va_dom_el_covers_every_option(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(DOM_HELPERS_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert result.stdout.strip() == "ok"


def test_el_is_defined_only_in_dom_helpers() -> None:
    """The whole point of #334: one el(), not five. ``function el(`` may appear
    only in dom-helpers.js — every surface aliases the shared builder instead of
    carrying its own copy, so the definitions can't drift."""
    offenders = [
        path.name
        for path in sorted(STATIC_DIR.glob("*.js"))
        if path.name != "dom-helpers.js" and "function el(" in path.read_text()
    ]
    assert not offenders, f"local el() copies still present in: {offenders}"
