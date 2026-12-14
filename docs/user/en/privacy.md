---
title: Your data
slug: privacy
category: getting-started
---

# Your data

Vocal Analyzer processes your voice on your own hardware. Neither version has accounts, analytics or cloud storage.

## Where recordings live

- Browser version: recordings, results, settings, practice records and the optional speaker model stay in this browser's storage on this device for this web address. Nothing is uploaded.
- Installed app: saved recordings, results, transcripts, speaker references and practice records stay in folders on the server computer. When you open it from another device on your private network, that browser sends audio only to your server computer. A take you have not saved or discarded also stays in the browser you recorded it in.

## Who can open them

Anyone who can open the app in that browser profile, on that computer or over the network it is shared on can play the recordings. Neither version has accounts or a login for viewing recordings.

## How recordings can be lost

Clearing the site's data deletes every recording in the browser version, and a private window deletes them when it closes. Browsers can also clear storage when the device runs low on space. In Settings → **Storage and backup**, **Keep storage persistent** asks your browser not to do that; the text there says whether it agreed.

In the installed app, deleting the data folder or running `docker compose down -v` deletes every recording. The server also deletes an analysis that failed, with its audio, after 14 days.

## Back up and move

A backup file is the only other copy. It contains your audio, so store it privately.

In the browser version, open Settings → **Storage and backup** and press **Export backup** to save a `.vab` file. It holds recordings, results, practice records, settings and bands. Export fails above 2 GiB, so back up before the app uses that much; past it, you have to delete recordings until the rest fit. On a new phone or another browser, open the app at the same web address and use **Restore backup** with that file. Restoring adds missing recordings, never replaces one already there, skips any you deleted on that device and replaces your settings, bands and goal. **Undo** shows for 8 seconds while you stay in Settings.

In the installed app, copy the data and config folders while the server is stopped, or export a `.vab` file from the server. Either version restores a `.vab` file from the other.

## Delete recordings

Delete single recordings in **Recordings**. To delete everything in the browser version, clear the site data for Vocal Analyzer in your browser's settings. In the installed app, stop the server, delete its data and config folders and any `vocal-analyzer-backups` folder beside them, then clear the site data in each browser you used. Backup files you saved elsewhere stay until you delete them.
