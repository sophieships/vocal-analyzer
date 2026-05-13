# Verification Commands

Last reviewed: 2026-05-13.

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

The smoke checks may need system `ffmpeg`, matching the GitHub workflows.
