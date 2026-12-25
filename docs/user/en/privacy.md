---
title: Your data
slug: privacy
category: getting-started
---

# Your data

Vocal Analyzer processes your voice on your own hardware. Neither version has accounts, analytics or cloud storage.

## Where recordings live

- Browser version: recordings, results, settings, practice records and the optional speaker model stay in this browser's storage on this device for this web address. Nothing is uploaded.
- Installed app: saved recordings, results, transcripts, speaker references and practice records stay in folders on the server computer. From another device, the browser sends audio only to that computer. A take you have not saved or discarded also stays in the browser you recorded it in. Whisper models come from Hugging Face on first use; no audio or file names are sent.

## Who can open them

Anyone who can open the app in that browser profile, on that computer or over the network it is shared on can play, change and delete the recordings. In the installed app, an access key stops changes, not playing or downloading.

## How recordings can be lost

Clearing the site's data deletes every recording in the browser version, and a private window deletes them when it closes. Browsers can also clear storage when the device runs low on space. In Settings → **Storage and backup**, **Keep storage persistent** asks your browser not to do that.

In the installed app, deleting the data folder or running `docker compose down -v` deletes every recording. The server also deletes an analysis that failed, with its audio, after 14 days.

## Back up and move

A `.vab` backup is not encrypted, so store it privately. It holds recordings, unsaved Practice takes, results, transcripts, labels, file names, voice vectors, practice records, settings, bands and any artist, place or device tags in uploaded files.

In the browser version, open Settings → **Storage and backup** and press **Export backup**. Export fails above 2 GiB; delete recordings until the rest fit. On another phone or browser, open the same web address and use **Restore backup**. Restoring adds missing recordings, skips any already there or deleted there and replaces your settings, bands and goal.

In the installed app, copy the data and config folders while the server is stopped, or export a `.vab` file from the server. Either version restores the other's `.vab` file.

## Delete recordings

Delete single recordings in **Recordings**. Backups keep them, and a speaker reference made from one stays until deleted in Settings.

To delete everything in the browser version, clear Vocal Analyzer's site data in your browser's settings. In the installed app, stop the server, delete its data and config folders and any `vocal-analyzer-backups` and `.failed-<time>` folders beside them, then clear the site data in each browser you used. Backups saved elsewhere and the service log (`~/Library/Logs/vocal-analyzer` on a Mac) stay until you delete them.
