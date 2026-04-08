# Performance benchmark fixtures

Place a recording here named `sample-recording.<format>`.

```bash
uv run python -m benchmarks.perf.setup --source /path/to/your/recording.<format>
```

Supported formats: `.wav`, `.mp3`, `.flac`, `.ogg`, `.aiff`, `.aif`.

A recording of **2+ minutes** is recommended for meaningful scaling measurements.
Longer recordings (5–10 min) give the best linearity data.

This directory is gitignored — audio files are never committed.
