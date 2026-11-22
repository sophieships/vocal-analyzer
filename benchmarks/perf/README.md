# Performance Benchmarks

The performance harness measures analysis speed and memory, separate from the accuracy harness.

Install a voice recording as the fixture (2+ minutes recommended). The setup helper accepts
`.aif`, `.aiff`, `.flac`, `.mp3`, `.ogg` and `.wav`, and saves it as `sample-recording.<ext>`
under `benchmarks/perf/fixtures/` (gitignored):

```bash
uv run python -m benchmarks.perf.setup --source /path/to/recording.wav
uv run python -m benchmarks.perf.run [--runs 10] [--fixture /alt/path.wav]
uv run python -m benchmarks.perf.run --fixture spikes/fixtures/cmu-slt-a0001.wav --runs 5 \
  --include-cli --include-web --include-transcription --whisper-model tiny
uv run python -m benchmarks.perf.history [--limit 20]
uv run python -m benchmarks.perf.history --compare <prefix-a> <prefix-b>   # warn >15%, fail >30%
```

It measures:

- **Import time**: in-process reimport of parselmouth and vocal\_analyzer.
- **Analysis time**: per formant mode (whole, per\_vowel, both) after warmup, with median, min,
  max and std over N runs.
- **Memory**: peak process RSS and analysis-only tracemalloc allocations.
- **Scaling**: analysis of time slices to check that time grows linearly with duration; fewer than
  two usable slices is inconclusive and reported as linear.
- **Web-equivalent pipeline** (`--include-web`): load audio, optional Whisper transcription,
  acoustic analysis, timeline extraction, transcript segment formants, and display/summary/chart
  preparation.
- **CLI subprocesses** (`--include-cli`): `uv run vocal-analyzer analyze <fixture> --format json
  --no-save` and, with the `transcribe` extra, `vocal-analyzer transcribe`. Missing Whisper
  dependencies are reported as `skipped`.

Timings measure live computation and never use persisted job or result caches. Results go to
`benchmarks/.artifacts/perf/runs/<timestamp>-<shortsha>/{results.json,summary.md}` and the
append-only `benchmarks/.artifacts/perf/history.jsonl`.
