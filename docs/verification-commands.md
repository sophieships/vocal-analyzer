# Verification Commands

Last reviewed: 2026-08-20.

Use these commands from the repository root when you want a local replacement
for GitHub Actions.

## Local Command Matrix

| Area | Command | What it verifies |
| --- | --- | --- |
| Lint | `make lint` | Ruff checks for `src`, `tests`, and `benchmarks` |
| Tests with coverage | `make test-coverage` | Non-regression pytest suite with coverage output |
| Baseline audit | `make bench-audit` | Registry-pinned benchmark baseline bundles and provenance |
| OpenAPI artifact | `make check-openapi` | Regenerated OpenAPI matches `docs/api/openapi.json` |
| Main local CI | `make ci` | Local equivalent of `.github/workflows/ci.yml` |
| Benchmark smoke | `make bench-smoke` | Public benchmark smoke subset and baseline comparison |
| Transcription smoke | `make transcription-smoke` | faster-whisper transcription against committed fixture |

## CI Mapping

| Workflow | Local equivalent |
| --- | --- |
| `.github/workflows/ci.yml` | `make ci` |
| `.github/workflows/benchmark-smoke.yml` | `make bench-smoke` |
| `.github/workflows/transcription-smoke.yml` | `make transcription-smoke` |
| `.github/workflows/benchmark-baselines.yml` (weekly) | `make bench-gold`, `make bench-robustness`, `make bench-compare SUITE=sustained-vowel`, `make bench-corridor` |
| `.github/workflows/pvqd-pilot-baseline.yml` (manual dispatch) | `uv run python -m benchmarks.run --suite pvqd-pilot --json` |

The smoke checks may need system `ffmpeg`, matching the GitHub workflows.
