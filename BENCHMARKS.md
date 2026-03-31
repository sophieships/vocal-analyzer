# Local Benchmark Workflow

The benchmark harness is intentionally local-first. It downloads a public seed
corpus, normalizes the public corpus inputs, generates deterministic edge controls,
runs the analyzer in batch, and writes structured artifacts plus an append-only
history log.

## Layout

- `benchmarks/manifest_public.py`: public seed corpus definition
- `benchmarks/download.py`: archive download and raw-file extraction
- `benchmarks/normalize.py`: mono 44.1 kHz normalization for public corpus files
- `benchmarks/controls.py`: deterministic derived controls
- `benchmarks/run.py`: batch benchmark runner and artifact emission
- `benchmarks/compare.py`: stability checks, baseline blessing, and baseline comparison
- `benchmarks/history.py`: append-only run history summary

Local-only working data:

- `benchmarks/.cache/downloads/`
- `benchmarks/.cache/corpus/`
- `benchmarks/.cache/normalized/`
- `benchmarks/.artifacts/runs/<timestamp>-<shortsha>/`
- `benchmarks/.artifacts/history/history.jsonl`

Committed public baselines:

- `benchmarks/baselines/public/<baseline-name>/`

## Commands

Download and extract the public seed corpus:

```bash
uv run python -m benchmarks.download
```

Print computed archive digests for downloaded archives:

```bash
uv run python -m benchmarks.download --digests
```

Normalize the public corpus for deterministic analysis:

```bash
uv run python -m benchmarks.normalize
```

Generate deterministic edge controls:

```bash
uv run python -m benchmarks.controls
```

Run the public benchmark suite and emit artifacts:

```bash
uv run python -m benchmarks.run
```

Run the exact same suite twice and check local stability:

```bash
uv run python -m benchmarks.compare stability
```

Bless a run as the public baseline:

```bash
uv run python -m benchmarks.compare bless \
  benchmarks/.artifacts/runs/<timestamp>-<shortsha> \
  public-seed-v1
```

Compare a run against the blessed baseline:

```bash
uv run python -m benchmarks.compare against-baseline \
  benchmarks/.artifacts/runs/<timestamp>-<shortsha> \
  public-seed-v1
```

Review recent benchmark history:

```bash
uv run python -m benchmarks.history --limit 10
```

Run the opt-in pytest wrappers:

```bash
VOCAL_ANALYZER_RUN_REGRESSION=1 uv run pytest -m regression
```

## Artifact Contents

Every benchmark run writes:

- `metadata.json`
- `results.json`
- `comparison.json` (placeholder until `compare against-baseline` is run)
- `summary.md`

The local history log appends one JSON line per run with the timestamp, git
revision, branch, dirty state, environment, pass/warn/fail counts, and artifact
directory.

## Baseline Policy

- Public baselines are committed under `benchmarks/baselines/public/`.
- Raw downloads, normalized audio, derived controls, and local history are not
  committed.
- Re-blessing a baseline should happen in a dedicated reviewable commit.
- Comparison output should be reviewed before changing tolerances or baselines.

## Current Scope

V1 includes:

- public seed corpus
- deterministic derived controls
- exact same-machine stability checks
- baseline comparison
- grouped relation checks
- local run history

Still planned after V1:

- sustained-vowel anchors
- private in-domain holdout evaluation
- minimal hosted CI smoke benchmark
