---
title: Where your data lives
slug: installed-data
category: reference
versions: installed
---

# Where your data lives

## Folders

| | Data folder | Config folder |
|---|---|---|
| macOS | `~/Library/Application Support/vocal-analyzer` | Same folder |
| Linux | `~/.local/share/vocal-analyzer` | `~/.config/vocal-analyzer` |
| Windows | `%LOCALAPPDATA%\vocal-analyzer\vocal-analyzer` | Same folder |
| Docker | `/data/vocal-analyzer` (`vocal-data` volume) | `/config/vocal-analyzer` (`vocal-config` volume) |

The data folder holds recordings, results, transcripts, speaker references and `practice.db`. The config folder holds `config.toml` and `preferences.json`. Downloaded models live in the OS cache folder and, for Whisper, `~/.cache/huggingface` (`vocal-cache` volume in Docker) and can be redownloaded.

## Back up

With the server running, open `http://127.0.0.1:8642/api/v1/backup` to download a `.vab` archive (or, in a native install, run `make service-backup`, which keeps the newest seven in `vocal-analyzer-backups/nightly` beside the data folder). The export fails if any recording is over 128 MiB or the total is over 2 GiB; then stop the server and copy the data and config folders instead.

## Restore

To restore folders, stop the server, move the current data and config folders aside and put the copies in their place. Or restore a `.vab` file from either version through the API (add `-H "X-Vocal-Auth: $VOCAL_WEB_SECRET"` if an access key is set):

```sh
curl -F file=@backup.vab "http://127.0.0.1:8642/api/v1/backup/restore?dry_run=true"
curl -F file=@backup.vab http://127.0.0.1:8642/api/v1/backup/restore
```

The first command only reports what would change. The second adds missing recordings, skips existing and deleted ones and replaces your preferences, goal and analysis defaults. Undo it within 60 seconds with `curl -X POST http://127.0.0.1:8642/api/v1/backup/restore/undo`.
