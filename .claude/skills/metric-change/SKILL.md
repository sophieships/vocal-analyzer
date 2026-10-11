---
name: metric-change
description: "Checklist for changing any vocal metric: engine, models, summaries, benchmarks. Use when editing src/vocal_analyzer/engine/, models/, or summaries/."
---

## Metric Change Checklist

Metric changes are rarely isolated. Before calling one done, check whether the
change needs updates in these places:

- extraction or orchestration in `src/vocal_analyzer/engine/`
- dataclasses, `to_dict`, and `from_dict` compatibility in
  `src/vocal_analyzer/models/results.py`
- range/profile policy in `src/vocal_analyzer/models/ranges.py` or
  `profiles.py`
- metric display in `src/vocal_analyzer/summaries/metric_registry.py`
- interpretation text in `src/vocal_analyzer/summaries/interpreter.py`
- CLI, JSON, Markdown, HTML, and web API output expectations
- docs registry pointers in `src/vocal_analyzer/web/docs_registry.py`
- user docs under `docs/user/en/` and regenerated output via `make docs`
- a method-version bump in `src/vocal_analyzer/engine/method_versions.py` when the
  change moves stored numbers (`docs/design/measurement-methods.md` says when)
- focused tests plus benchmark normalization/comparison behavior
