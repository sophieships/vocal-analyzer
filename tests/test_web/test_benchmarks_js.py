from __future__ import annotations

from pathlib import Path

BENCHMARKS_JS_PATH = Path("src/vocal_analyzer/web/static/benchmarks.js")


def test_benchmark_run_meta_surfaces_subset() -> None:
    source = BENCHMARKS_JS_PATH.read_text()

    # The meta panel is now built with createElement via metaItem(); the
    # subset label + its 'all' fallback still surface, just without raw HTML.
    assert "metaItem('Subset:', data.metadata.subset || 'all')" in source
