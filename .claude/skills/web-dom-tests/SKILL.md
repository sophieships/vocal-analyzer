---
name: web-dom-tests
description: "DOM-golden and jsdom render-test workflow for the web UI. Use when editing web/app/ or src/vocal_analyzer/web/static/index.html."
---

## jsdom render tests

The web UI's rendered DOM is covered by pytest modules under `tests/test_web/`
that drive Node harnesses in `tests/web_golden/`. Each test module's docstring
says what its harness drives and what it does not cover.

Setup once per clone:

```bash
make web-golden-install   # installs jsdom under tests/web_golden/node_modules
```

After that they run in `make test` and `make verify`.

`tests/test_web/test_dom_golden.py` diffs the analyzer render against the
committed snapshot `tests/fixtures/web/analyzer_golden.html`. When the rendered
structure changes intentionally, regenerate it and review the diff before
committing:

```bash
make web-golden-update
```

If the golden fails without an intentional UI change, fix the rendering code;
the diff is a regression, and re-blessing the snapshot hides it. The other DOM
tests assert targeted structure and have no snapshot to regenerate.
