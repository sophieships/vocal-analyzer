---
title: Keep your data
slug: your-data
category: how-to
---

# Keep your data

This page is about the browser version. The installed app keeps its data in a folder on the computer that runs it instead, with practice records in `practice.db`, and its own guide describes that folder.

## Where it lives

Your recordings, results, settings, goal and practice records are stored in this browser, for the web address you opened the app from. There is no account and no copy on a server. Analysis runs in the browser, and the page is not allowed to connect to any address other than the one it came from, so nothing you record is sent anywhere.

Because the data belongs to one browser and one web address, it doesn't appear in another browser, another browser profile, on another device or at a different address for the app. Nothing is synced between your devices.

## How it can be lost

The browser can delete your data:

- when you clear the site's data, or the browsing history and cookies that include it;
- when a private or incognito window closes. Some browsers don't let the app store anything in a private window; it then says **This browser window does not allow Vocal Analyzer to save files.**;
- when the device runs low on space and the storage is not persistent.

The app asks the browser to keep its storage persistent each time you save a recording. Settings → **Storage and backup** shows how much space the app uses and whether storage is persistent, with **Keep storage persistent** to ask again. Even persistent storage is deleted when you clear the site's data.

A backup file is the only copy of your data outside this browser.

## Back up

Settings → **Storage and backup** → **Export backup** downloads one file, `vocal-analyzer-backup-` followed by the date and `.vab`. It holds every recording with its audio and results, your preferences and settings, and your practice records. A recording whose analysis failed, was cancelled or hadn't finished when you exported is in the backup too, and after a restore it is listed as a **Couldn't finish** row, ready to try again. It doesn't include the analysis runtime, which the app downloads again when it needs it, or the speaker model, which you install again in Settings.

Export a backup regularly, and keep it somewhere other than this browser. The file contains recordings of your voice, so treat it as private. The backup is the only way to save data out of the browser version; there is no download for a single recording.

## Move to a new phone or browser

1. On the old device, choose **Export backup**.
2. Copy the `.vab` file to the new device.
3. On the new device, open the app at the same web address, go to Settings → **Storage and backup** and choose **Restore backup**, then pick the file. The app checks the file and shows what the restore adds and what it replaces; choose **Restore**.

A restore adds the recordings, practice records and speaker references that aren't already on the device, and skips the ones you deleted there. It never replaces a recording saved on the device. Your preferences and settings on the device (target bands, display choices, Practice layout and feedback, goal, and analysis defaults) are replaced with the ones in the backup. Right after the restore, **Undo** removes what it added and puts your preferences and settings back; one you changed after the restore stays as you changed it. A backup can be up to 2 GiB. A backup from the installed app restores the same way.

## Delete

- **One recording or practice take:** the trash on its row in **Recordings**, then **Delete**. Deleting removes its analysis and audio, and a Practice take's practice record.
- **The analysis runtime:** **Remove package** under Settings → **Analysis runtime** to free space. It asks first, and the app downloads it again for your next analysis. A runtime or model from an earlier version goes at once, with **Undo**.
- **The speaker model:** **Remove package** under Settings → **Analysis runtime** → **Speaker similarity model**. Results and speaker references stay; new analyses go without speaker similarity until you install it again.
- **Everything:** clear the site's data in your browser's settings. Export a backup first if you might want it back.

A delete in **Recordings** asks first, naming the recording, or the number of recordings when you select several, and says it can't be undone; **Delete** then deletes at once. **Delete** on the notice for an analysis that failed, and **Delete recording** on a recording saved by an older version, don't ask: the recording goes from the list and a bar shows **Undo** for 8 seconds, and the delete happens when the bar ends. In the browser version a delete works offline. In the installed app a delete needs the app's server; while the browser is offline, the trash on each row is unavailable and says **Needs the server**.

If the browser loses its database but keeps the recording files, Settings shows **Files without a database entry**. **Download files** saves them so you can analyze them again in **Recordings**; **Delete files** removes them, with **Undo** for 8 seconds.

When storage is full, the app says **Storage is full. Export recordings, then delete recordings or downloaded models to free space.**
