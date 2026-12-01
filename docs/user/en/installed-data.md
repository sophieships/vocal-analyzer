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

The data folder holds every saved recording (the audio, its result with any transcript and the settings it was analyzed with), speaker references and practice records, the last kept in `practice.db`. Older versions kept them in `practice_records.json` and `practice_deleted_ids.json`; the app copies both into `practice.db` when it starts and leaves the two files as they were, so an older version still shows the records saved before the switch. A command-line analysis saves into the same folder unless you pass `--no-save`. The config folder holds `config.toml` and `preferences.json`. Downloaded models are kept in a cache folder, in Docker the `vocal-cache` volume; see [Transcription and alignment](/docs/transcription#first-use-downloads-the-model) and [Install and run](/docs/install#speaker-similarity-model). `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` move the folders ([Command line](/docs/cli#environment-variables)).

When speaker similarity is installed, each recording long enough for the speaker model also stores a speaker embedding: numbers that describe the voice, computed by the speaker model. A speaker reference stores only its embedding, not the recording it came from.

## Back up and move

With the server running, open `http://127.0.0.1:8642/api/v1/backup` in your browser (use your own port if you changed it). It downloads one file, `vocal-analyzer-backup-` followed by the date and `.vab`, the same kind of file the browser version's **Export backup** makes. It holds every saved recording with its result, every recording whose analysis failed, was canceled or hadn't finished whose audio is still in the data folder, your preferences (bands, layouts and display settings), your goal, the `show_classification` setting and analysis defaults, your speaker references and the recordings' readable speaker embeddings, and your practice records. It doesn't hold the Whisper model choice, the access key or downloaded models. The browser version restores the file with **Restore backup**, and another installed app restores it as described below. A backup can be up to 2 GiB, and each recording or result in it up to 128 MiB.

The file holds your recordings ([Backups](/docs/privacy#backups)). The server writes it into `backup-staging` in the data folder first, so the data folder's disk needs room for a second copy of your recordings; the copy is removed when the download ends or stops. One backup or restore runs at a time; a second request while one runs gets an error asking you to try again.

### Restore a backup

The installed app restores a backup from either version through its API; Settings has no button for it. Check what a restore would do first, then restore, from the folder that holds the file:

```sh
curl -F file=@vocal-analyzer-backup-2026-10-28.vab "http://127.0.0.1:8642/api/v1/backup/restore?dry_run=true"
curl -F file=@vocal-analyzer-backup-2026-10-28.vab http://127.0.0.1:8642/api/v1/backup/restore
```

Both answer with the number of recordings, unfinished analyses, practice records and speaker references the restore adds (`added`) and skips because they are already here (`skipped`), and the preferences and settings it replaces (`replaced`). The first changes nothing.

A restore never replaces a recording. It adds the recordings, failed or unfinished analyses, practice records and speaker references the app doesn't have, and skips the rest; it also skips a practice record you deleted here, and a recording you deleted here or replaced by re-analyzing it. A recording deleted before November 2026 is not remembered, so a backup can still bring it back. A failed or unfinished analysis comes back as a **Couldn't finish** row, ready to try again. It replaces your preferences, and your goal, the `show_classification` setting and analysis defaults where the backup has values this app accepts. Add `duplicates=refuse` to the address to stop instead when anything is already here. A backup made by a newer version is refused with a message saying so; nothing changes. If a restore fails part way, what it added is removed again.

To undo the last restore, which removes what it added and puts your preferences and settings back, send this within 60 seconds of the restore:

```sh
curl -X POST http://127.0.0.1:8642/api/v1/backup/restore/undo
```

Undo puts back each preference section and setting the restore replaced. One you changed after the restore keeps your change, and undo names it in `kept` as the restore named it in `replaced`, for example `preferences.display` or `settings.formant_mode`.

After 60 seconds the restore is kept: undo answers "This restore is kept and can no longer be undone." and changes nothing.

A server with an access key needs it on these requests, in an `X-Vocal-Auth` header ([Remote access](/docs/remote-access)).

To copy everything instead, including `config.toml`, copy the data and config folders while the server is stopped. Named volumes are managed by Docker; to keep them as ordinary folders, map `/data`, `/config` and `/cache` to host folders in a `compose.override.yml` and make them writable by user ID 10001.

## What deletes data

- **One recording:** the trash on its row in **Recordings**, then **Delete**, deletes its result and its audio. A recording saved by a version older than the library also has a row in `history.json` in the data folder, and the delete removes that row too. Once every row left there belongs to a recording in the library, the app renames the file to `history.json.retired`.
- **A speaker reference:** delete it under Settings → **Analysis defaults** → **Speaker references**; **Undo** puts it back for 8 seconds. Recordings already analyzed against it are kept.
- **Failed analyses** are deleted with their audio after 14 days. `errored_job_retention_days` changes this, and `0` turns it off ([Command line](/docs/cli#the-config-file)).
- **A practice record:** the trash on its Practice take's row in **Recordings**, then **Delete**, deletes the take's result, its audio and its practice record. Practice records are kept until you delete them.
- **A Practice take you haven't saved or discarded** is deleted after 30 minutes, and when the server restarts.
- **Everything:** delete the folders, or in Docker run `docker compose down -v`, which deletes all three volumes, including the downloaded models.

Saved recordings are never deleted automatically.

## Keep it private

The app has no accounts and doesn't encrypt what it stores. Recordings, transcripts and speaker embeddings describe your voice, so treat the folders and any copies as private. By default the server listens only on the computer it runs on. Don't expose it to a local network or the internet; to reach it from your phone, use [Use it from another device](/docs/remote-access), which keeps it inside your private Tailscale network.
