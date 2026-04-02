# Performance benchmark fixtures

Place a WAV recording here named `sample-recording.wav`.

```bash
uv run python -m benchmarks.perf.setup --source /path/to/your/recording.wav
```

A recording of **2+ minutes** is recommended for meaningful scaling measurements.
Longer recordings (5–10 min) give the best linearity data.

This directory is gitignored — audio files are never committed.
