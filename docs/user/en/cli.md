---
title: Command line
slug: cli
category: reference
versions: installed
---

# Command line

Run `uv run vocal-analyzer --help` (or `docker compose exec vocal-analyzer vocal-analyzer --help`) and `<command> --help` for options.

## Where results go

`vocal-analyzer analyze` saves each result and audio copy in the data folder **Recordings** uses. Use `--no-save` to skip saving or `--no-save-audio` to save measurements without audio.

`--format md` and `--format html` write `<name>_analysis.md` or `.html` next to the input file unless you pass `-o`. `--format json` prints to stdout; add `--no-save` when redirecting to a file so no confirmation line is appended.

## The settings file

`config.toml` in the config folder holds shared CLI and web defaults (`preferences.json` holds display preferences). Run `vocal-analyzer config show` to print its path and values. `show_classification` affects CLI output only. `errored_job_retention_days` (default `14`; `0` disables) sets how many days failed web analyses and their audio are kept.

## Environment variables

| Variable | Effect |
|---|---|
| `VOCAL_ANALYZER_DATA_DIR` | Data folder path |
| `VOCAL_ANALYZER_CONFIG_DIR` | Config folder path |
| `VOCAL_ANALYZER_MODEL_CACHE` | Neural model cache path |
| `VOCAL_WEB_SECRET` | Access key for writes and live Practice |
| `VOCAL_ALLOWED_HOSTS` | Extra allowed `Host` names |
| `VOCAL_ANALYZER_ANALYSIS_WORKERS` | Background worker count (default `2`) |
| `VOCAL_PORT` | Port for Docker, the login service and the `make` targets (default `8642`) |

The login service and Docker ignore the `VOCAL_ANALYZER_*` variables in this table.
