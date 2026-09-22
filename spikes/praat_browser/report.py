"""Shared native/browser acoustic report probe, using the production engine."""

import json
import os
import platform
import time
from pathlib import Path

os.environ.setdefault("VOCAL_ANALYZER_DATA_DIR", "/tmp/vocal-praat-spike/data")
os.environ.setdefault("VOCAL_ANALYZER_CONFIG_DIR", "/tmp/vocal-praat-spike/config")

import numpy as np
import parselmouth

from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    analyze_workspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.timeline import extract_timeline_from_workspace
from vocal_analyzer.models.profiles import get_profile, resolve_effective_profile
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.summaries.metric_registry import (
    build_evidence_status,
    build_metric_displays,
    metric_display_to_dict,
)
from vocal_analyzer.visualizations.vowel_charts import (
    render_vowel_bars_svg,
    render_vowel_space_svg,
)


def run_report(path):
    start = time.perf_counter()
    config = AnalysisConfig()
    sound = parselmouth.Sound(str(path))
    workspace = prepare_analysis_workspace(sound, config=config, file_path=Path(path).name)
    result = analyze_workspace(workspace, config=config)
    timeline = extract_timeline_from_workspace(workspace)
    profile = resolve_effective_profile(
        get_profile(result.goal_profile), {}, show_classification=True
    )
    metrics = build_metric_displays(result, goal_profile=profile)
    return {
        "provenance": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "parselmouth": parselmouth.__version__,
            "praat": parselmouth.PRAAT_VERSION,
            "elapsed_seconds": time.perf_counter() - start,
        },
        "analysis": result.to_dict(),
        "timeline": timeline.to_dict(),
        "metrics": [metric_display_to_dict(metric) for metric in metrics],
        "metric_evidence": {key: value.to_dict() for key, value in result.metric_evidence.items()},
        "evidence_status": build_evidence_status(metrics),
        "summary": generate_summary(result, profile=profile, show_classification=True),
        "vowel_space_svg": render_vowel_space_svg(result),
        "vowel_bars_svg": render_vowel_bars_svg(result),
    }


if __name__ == "__main__":
    import sys

    print(json.dumps(run_report(sys.argv[1]), allow_nan=False))
