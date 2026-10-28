---
title: Where your data lives
slug: installed-data
category: how-to
versions: installed
---

# Where your data lives

The installed app keeps everything on the computer that runs the server. There is no account and no copy anywhere else.

## Folders

| | Data folder | Config folder |
|---|---|---|
| macOS | `~/Library/Application Support/vocal-analyzer` | the same folder |
| Linux | `~/.local/share/vocal-analyzer` | `~/.config/vocal-analyzer` |
| Windows | `%LOCALAPPDATA%\vocal-analyzer\vocal-analyzer` | the same folder |
| Docker | `/data/vocal-analyzer` in the `vocal-data` volume | `/config/vocal-analyzer` in the `vocal-config` volume |

The data folder holds every saved session (the recording, its result with any transcript, and the settings it was analysed with), speaker references, and practice records, which are kept in `practice.db` in the data folder. Older versions kept them in `practice_records.json` and `practice_deleted_ids.json`; the app copies both into `practice.db` when it starts and leaves the two files as they were, so an older version still shows the records saved before the switch. A command-line analysis saves into the same folder unless you pass `--no-save`. The config folder holds `config.toml` and `preferences.json`. Downloaded models are kept in a cache folder, in Docker the `vocal-cache` volume; see [Transcription and alignment](/docs/transcription#first-use-downloads-the-model) and [Install and run](/docs/install#speaker-similarity-model). `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` move the folders ([Command line](/docs/cli#environment-variables)).

When speaker similarity is installed, each session also stores a speaker embedding: numbers that describe the voice, computed by the speaker model. A speaker reference stores only its embedding, not the recording it came from.

## Back up and move

With the server running, open `http://127.0.0.1:8642/api/v1/backup` in your browser (use your own port if you changed it). It downloads one file, `vocal-analyzer-backup-` followed by the date and `.vab`, the same kind of file the browser version's **Export backup** makes. It holds every saved session with its recording and result, every recording whose analysis failed, was cancelled or hadn't finished, your preferences (bands, layouts and display settings), your goal, gender coding and analysis defaults, your speaker references and the sessions' speaker embeddings, and your practice records. It doesn't hold the Whisper model choice, the access key or downloaded models. The browser version imports the file with **Import backup**. A backup can be up to 2 GiB, and each recording in it up to 128 MiB.

The file contains recordings of your voice, so treat it as private. The server writes it into `backup-staging` in the data folder first, so the data folder's disk needs room for a second copy of your recordings; the copy is removed when the download ends or stops. One backup runs at a time; a second request while one runs gets an error asking you to try again.

To copy everything instead, including `config.toml`, copy the data and config folders while the server is stopped. Named volumes are managed by Docker; to keep them as ordinary folders, map `/data`, `/config` and `/cache` to host folders in a `compose.override.yml` and make them writable by user ID 10001.

## What deletes data

- **One session:** the × beside it in Studio's library deletes its result and its audio.
- **A speaker reference:** delete it under Settings → **Analysis defaults** → **Speaker references**. Sessions already analysed against it are kept.
- **Failed analyses** are deleted with their audio after 14 days. `errored_job_retention_days` changes this, and `0` turns it off ([Command line](/docs/cli#the-config-file)).
- **A practice record:** the delete control on its row in Home's **Recordings**. Practice records are kept until you delete them.
- **A Practice take you haven't saved or discarded** is deleted after 30 minutes, and when the server restarts.
- **Everything:** delete the folders, or in Docker run `docker compose down -v`, which deletes all three volumes, including the downloaded models.

Saved sessions are never deleted automatically.

## Keep it private

The app has no accounts and doesn't encrypt what it stores. Recordings, transcripts and speaker embeddings describe your voice, so treat the folders and any copies as private. The server listens only on the computer it runs on. Don't expose it to a local network or the internet; to reach it from your phone, use [Use it from another device](/docs/remote-access), which keeps it inside your private Tailscale network.
