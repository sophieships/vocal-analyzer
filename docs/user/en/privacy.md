---
title: Where your voice goes
slug: privacy
category: getting-started
---

# Where your voice goes

## In brief

- Your recordings, transcripts and results are kept on your own device, or on your own computer in the installed app. There is no account and no copy on a server run by anyone else.
- The app downloads what it needs to measure your voice. None of these downloads sends your audio.
- Saved results and backups can include an opaque, salted code that links takes made with the same microphone without storing its name.
- Anyone who can open the app where you use it can open your recordings. A backup file holds your audio too.

This page describes the browser version and the installed app separately. [Start here](/docs/#browser-version-or-installed-app) explains the difference.

## Browser version

### What is kept, and where

Recordings, results, settings, your goal and practice records are kept in this browser's storage on this device, for the web address you opened the app from. Analysis and live practice run inside the page. [Keep your data](/docs/your-data#how-it-can-be-lost) explains when the browser can delete them.

### What it downloads

- **The analyzer**, into this browser. Your first analysis, or the first take you save in Practice, asks **Download the analyzer to this browser?** and shows its size. Until you press **Download and continue**, the app fetches only the analyzer's manifest, the short file that gives that size. The analyzer stays until you remove it in Settings or clear this site's data; after that, the next analysis asks again. After an update of the app, it downloads the parts of the analyzer that changed by itself when you open it, without asking again.
- **The speaker model**, about 39 MB, only if you install it under Settings → **Analyzer** → **Speaker similarity model**.

Both come from the same site as the page.

### What it uploads

Nothing. The site tells your browser that the page may connect only to the site it came from, and the browser blocks any other connection. That site serves the page and the downloads above, and the page sends it no recordings, transcripts or results. You can check this in your browser's developer tools, under the response headers' `Content-Security-Policy` (`connect-src 'self'`). The browser version doesn't transcribe.

## Installed app

### What is kept, and where

The installed app is one program on your computer. It serves the page you open in your browser and does every analysis, including transcription if it is installed. It keeps your recordings, results, transcripts, speaker references and practice records in its data folder on that computer:

- macOS: `~/Library/Application Support/vocal-analyzer`
- Linux: `~/.local/share/vocal-analyzer`
- Windows: `%LOCALAPPDATA%\vocal-analyzer\vocal-analyzer`

The installed app's guide lists every folder, Docker's included, on *Where your data lives*.

### What it downloads

The first time it transcribes with a model size, the program downloads that Whisper model from Hugging Face, a site that hosts speech-recognition models. Later transcriptions use the downloaded copy. The download sends none of your audio. The app never downloads the speaker model; for speaker similarity you download that file yourself.

### What it sends

The page talks only to the program on your computer, and the program sends your recordings nowhere. If you set up remote access, a phone or another device opens the same page from your computer, and that device sends your voice to your computer, which measures and saves it. The installed app's guide describes this on *Use it from another device*.

## A take you haven't saved

While you record a take in **Practice**, the browser on the device you practice on keeps a copy of it until you save or discard the take. If the tab closes first, the next visit offers the take again so you can save it. This holds in both versions, including on a phone that uses the installed app through remote access. In the installed app the program also keeps a stopped take until you save or discard it, for up to 30 minutes, and deletes it when it restarts.

## Shared devices

The app has no accounts and no password for your recordings.

- **Browser version:** anyone who uses the same browser profile on this device can open **Recordings** and play your recordings. To keep them separate, give each person their own browser profile, or their own account on the device. A private or incognito window keeps nothing after it closes.
- **Installed app:** anyone using the computer while the program runs can open its page and your recordings, from any account on that computer, and so can anyone on your private network if you set up remote access. Stop the program when someone else uses the computer.

## Backups

A backup file holds every recording with its audio, its results and any transcript. Anyone who has the file can restore it and play your recordings, so store it as carefully as the recordings themselves. [Keep your data](/docs/your-data#back-up) explains how to make one in the browser version.

## Delete everything

- **Browser version:** clear the site's data in your browser's settings. This deletes your recordings, results, settings and practice records, and the downloaded analyzer and speaker model. Export a backup first if you might want it back.
- **Installed app:** stop the program and delete its data folder and config folder. The downloaded Whisper models are in a separate cache folder; the installed app's guide names it on *Transcription and alignment*. A take you haven't saved may still be in the browser you practiced in: clear the site's data for the app's address there too.
