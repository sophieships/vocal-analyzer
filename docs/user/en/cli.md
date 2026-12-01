---
title: Command line and config file
slug: cli
category: how-to
versions: installed
---

# Command line and config file

The installed app has a command-line tool, `vocal-analyzer`. In a native install, run it from the repository folder as `uv run vocal-analyzer …`; in Docker, as `docker compose exec vocal-analyzer vocal-analyzer …`. Add `--help` after any command for its options.

| Command | What it does |
|---|---|
| `analyze <file>` | Analyze a recording and print the result |
| `history`, `compare` | List saved recordings; compare two of them, or the last two |
| `transcribe <file>` | Transcribe a recording and show formants per word ([Transcription](/docs/transcription)) |
| `enroll-reference`, `list-references` | Manage speaker-similarity references ([Install and run](/docs/install#speaker-similarity-model)) |
| `config show`, `config set` | Read and change the config file |
| `serve` | Start the web server (`make dev-serve` runs it for you) |
| `doctor` | Report which optional features are installed |
| `warm-whisper` | Download a transcription model ahead of first use |
| `migrate` | Upgrade stored records in place (`--dry-run` shows the plan). `--rebuild-index` rebuilds the recordings index from the saved recordings; stop the server first, because the rebuild refuses to run while a server uses the same data folder. A rebuild stopped partway puts the original index back and finishes when you run it again |

## Analyze from the command line

`vocal-analyzer analyze` saves each analysis, with a copy of the audio, in the same library that **Recordings** shows, so it appears there and in `vocal-analyzer history`. `--no-save` skips saving and `--no-save-audio` saves the result without the audio. `--format md` or `html` also writes a report file, which is a separate copy, next to the recording or at `--output <file>`. `--format json` prints to the terminal and rejects `--output`; to keep a file, redirect it and add `--no-save`, because a saved analysis prints a line after the JSON. `--format json` prints the saved report: `analysis` holds the results and `provenance` records the sha256 of the file you gave, the settings (with the `--max-formant` ceiling, or `null` for the automatic search, and whether preprocessing ran), your profile with your band edits, and the app version and revision that produced it. `--provenance` prints that `provenance` object as JSON after the table or the saved-file line.

Every analysis uses the saved analysis defaults from Settings → **Analysis defaults**. These options change them for one run:

- `--pitch-floor`, `--pitch-ceiling`: the pitch range in Hz.
- `--formant-mode whole|per_vowel|both`: `per_vowel` is available only here, because it leaves out the whole-recording formants that history and comparisons use.
- `--sibilant-method energy|word_gated|off`: `word_gated` needs transcription.
- `--max-formant`: a fixed formant ceiling in Hz instead of the automatic search.
- `--no-preprocess`: analyze at the file's own sample rate instead of downsampling to 16 kHz first.
- `--goal-profile`: the reference bands to show. Without it, the saved goal applies. While no goal is chosen there are no bands, and the command prints one line naming `vocal-analyzer config set goal-profile <profile>`.
- `--speaker-reference <name>`: compare with an enrolled reference and print the [speaker similarity](/docs/speaker-similarity).

When `show_classification` is `false`, the command line leaves the band labels out of its own output.

## The config file

`config.toml` holds the settings the web app and the command line share. `vocal-analyzer config show` prints its location and the current values; a missing file means the defaults apply. It sits in the config folder ([Where your data lives](/docs/installed-data)). Settings in the web app write to the same file. Layouts and other display preferences are kept separately in `preferences.json` in the same folder.

| Key | Default | Set with |
|---|---|---|
| `whisper_model` | `small` | `config set whisper-model` or Settings → **Analysis defaults** → **Transcription** |
| `whisper_backend` | `auto` | `config set whisper-backend` or Settings → **Analysis defaults** → **Transcription** |
| `goal_profile` | `custom_tracking_only`; the web app's first-time setup asks for a choice while the key is missing | `config set goal-profile`, Settings or the first-time setup |
| `show_classification` | `true` | `config set show-classification` |
| `errored_job_retention_days` | `14` | `config set errored-job-retention-days` |
| `pitch_floor`, `pitch_ceiling` | `75`, `600` | Settings → **Analysis defaults** |
| `formant_mode` | `both` | Settings → **Analysis defaults** |
| `sibilant_method` | `energy` | Settings → **Analysis defaults** |

`errored_job_retention_days` is how many days a failed analysis and its audio are kept. The server deletes older failed analyses when it starts and once a day after that. `0` keeps them until you delete them. Saved recordings are never deleted automatically.

## Environment variables

| Variable | Effect |
|---|---|
| `VOCAL_ANALYZER_DATA_DIR`, `VOCAL_ANALYZER_CONFIG_DIR` | Use another data folder or config folder |
| `VOCAL_ANALYZER_MODEL_CACHE` | Use another folder for the speaker model |
| `VOCAL_ANALYZER_ANALYSIS_WORKERS` | How many analyses the server runs at once (default 2) |
| `VOCAL_WEB_SECRET` | Require an access key for changes ([Use it from another device](/docs/remote-access#require-an-access-key-for-changes)) |
| `VOCAL_PORT` | The port for `make up`, `make service-install` and `make tailnet-on` (default 8642) |
