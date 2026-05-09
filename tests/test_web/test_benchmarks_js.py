from __future__ import annotations

from pathlib import Path

BENCHMARKS_JS_PATH = Path("src/vocal_analyzer/web/static/benchmarks.js")


def test_benchmark_run_meta_surfaces_subset() -> None:
    source = BENCHMARKS_JS_PATH.read_text()

    assert "<strong>Subset:</strong>" in source
    assert "data.metadata.subset || 'all'" in source
