---
name: web-dom-tests
description: "DOM-golden and jsdom render-test workflow for the web UI. Use when editing src/vocal_analyzer/web/static/ or web templates."
---

## DOM Golden Test for the Analyzer Dashboard

`tests/test_web/test_dom_golden.py` pins the rendered structure of the analyzer
success path. It loads `src/vocal_analyzer/web/static/index.html` into jsdom,
drives `window._renderResultPayload` with `tests/fixtures/web/analyzer_result.json`,
and diffs the normalized DOM against `tests/fixtures/web/analyzer_golden.html`.

The test catches structural regressions in the success-path render — missing
cards, dropped tiles, changed class names, altered visible text, wrong hidden
flags — and wiring regressions in `renderResultPayload` itself. It does not
cover canvas-rendered timeline pixels or pixel-level visual changes.

Setup once per clone:

```bash
make web-golden-install   # installs jsdom under tests/web_golden/node_modules
```

When the analyzer's rendered structure changes intentionally:

```bash
make web-golden-update    # regenerates tests/fixtures/web/analyzer_golden.html
```

Always review the golden diff before committing it. If the test fails without
an intentional UI change, treat the diff as a regression to fix in the
rendering code, not a snapshot to re-bless.

## DOM Render Tests for Home and Practice

`tests/test_web/test_home_practice_dom.py` covers the pure-DOM-from-data
renderers the analyzer golden never exercises: `home.js`'s recordings list
(the cap, the empty early-out, and the `percent_in_target` practice-row meta
branch), the other Home blocks rendered via `D.renderLayout`, and `practice.js`'s
post-Stop session summary (`finishSession`). Live-mic streaming is out of scope —
only the post-stop DOM is driven, via the `window._practiceTestHooks` hook.

The harness (`tests/web_golden/home_render.mjs`) is a scenario-driven sibling of
the analyzer golden: it boots the same shell into jsdom, seeds the boot-time
fetch bodies from a JSON scenario under `tests/fixtures/web/home_practice/`, and
serializes the chosen surface (`#home-view` or `#practice-view`). Unlike the
analyzer golden, the assertions are targeted structural checks (counted rows,
present/absent markers) rather than a committed snapshot, so the tests stay
pinned to each branch outcome without a re-bless on every incidental class tweak.

These tests use the same jsdom install as the analyzer golden (see
`make web-golden-install` above). They then run as part of the normal pytest
suite (`make test` / `make verify`); there is no separate snapshot to
regenerate. To run only them:

```bash
uv run pytest tests/test_web/test_home_practice_dom.py
```

## The Practice saved-analysis SSE watcher harness

A third jsdom harness, `tests/web_golden/practice_watcher.mjs`
(`tests/test_web/test_practice_watcher_js.py`), is event-driven rather than
DOM-serializing: it forces the Practice saved-analysis SSE stream to exhaust
its reconnects and asserts the user-visible saved-note text for each terminal
probe outcome.
