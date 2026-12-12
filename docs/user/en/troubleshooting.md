---
title: Troubleshooting
slug: troubleshooting
category: reference
---

# Troubleshooting

Find the message you see, or the symptom, and what to do about it.

## An upload is refused

| Message | What to do |
|---|---|
| **… cannot be analyzed** with "Use WAV, MP3, AIFF, M4A, FLAC or WebM." (browser version) or "Use WAV, MP3, AIFF, M4A or FLAC." (installed app) | Convert the file to one of those formats first. See [Accepted files](/docs/recording#accepted-files). |
| **This recording cannot be analyzed. This browser could not read the .m4a file.** | The browser could not decode the file. Open it in another browser, or convert it to WAV. |
| **Reading .m4a files needs ffmpeg. Install ffmpeg, or convert the file to WAV.** (installed app) | Install [ffmpeg](https://ffmpeg.org) with your package manager (`brew install ffmpeg` on macOS), or convert the file to WAV. |
| **This recording is … long. The browser analyzes up to 5 minutes of audio.** | The browser version offers to analyze the first 5 minutes and keep only that part. To keep a longer recording whole, split it before uploading. |
| **This recording is too short to analyze. Record at least one second.** | Record at least one second of speech. |
| **Upload exceeds 500 MB limit** (installed app) | Trim the recording or save it in a compressed format such as MP3. |

## An analysis fails or a reading won't open

A notice at the top of **Recordings** says what went wrong, with **Try again** when retrying can help. The recording is kept, and a failed analysis waits in the library as a **Couldn't finish** row with **Try again**.

| Message | What to do |
|---|---|
| **The analyzer could not be downloaded or started. Check the connection, then retry.** | The browser version downloads the analyzer into the browser before its first analysis, and again after the site's data is cleared. Connect to the internet and press **Try again**. |
| **The analysis was interrupted. …** or **Analysis canceled. …** | Press **Try again**. In the browser version, keep the tab open until the analysis finishes. |
| **This recording cannot be analyzed. It may be empty, silent, shorter than one second, or in a format the analyzer cannot read.** | Play the file to check it has speech in it, then upload it again or record again. |
| **This recording needs more memory than the browser allows. Trim it or split it into shorter recordings.** | Close other tabs, then upload a shorter recording. |
| **This browser cannot run the analyzer. Use a current version of Chrome, Firefox or Safari.** | Update the browser or switch to one of those. |
| **This page is out of date. Reload it, then retry the analysis.** | The page and the analyzer belong to different versions of the app, for example after an update in another tab. Reload the page. |
| **Lost connection to the analyzer. Reload the page to see the result.** (installed app) | Check that the server is still running, then reload. The analysis may have finished in the meantime. |
| **The saved recording could not be read, so it cannot be analyzed.** | The stored copy is damaged. Upload the original file again if you have it. |
| **This reading opens with the analyzer** | You chose **Not now** when asked to download the analyzer. **Play** and **Download** still work for the recording. To see the reading, press **Download and open**, then **Download and continue**. |
| **Couldn't get the analyzer's download size. Try again.** (browser version) | Repeat the action that asked for the analyzer. |
| **This browser has no room for the analyzer. Free some space, then try again.** (browser version) | Free space and press **Try again**. |
| **The download stopped at …** with **Check the connection, then try again.** (browser version) | Check the connection and press **Try again**. The download continues from where it stopped, or starts over if a new release came out meanwhile or the browser cleared the partial download. |
| **The analysis failed. The recording is saved, so you can retry the analysis.** | Press **Try again**. If it fails again, see [If you report a bug](#if-you-report-a-bug). |

In the installed app, an analysis that makes no progress for 30 minutes is stopped. The library row then reads **Analysis stalled after 30 minutes with no progress. Try a shorter recording or a smaller whisper model, then re-run.** Long recordings with transcription on a slow computer are the usual cause; choose a smaller Whisper model in Settings and retry.

## Recordings or results are missing

In the browser version, recordings are kept in this browser, for this web address only. If the library is empty, check that you opened the same address in the same browser, outside a private window. [How it can be lost](/docs/your-data#how-it-can-be-lost) lists what deletes the data and how a backup brings it back.

- **This browser window does not allow Vocal Analyzer to save files. …** Open the app in a normal window, not a private one.
- **Storage is full. Export recordings, then delete recordings or downloaded models to free space.** Use **Export backup** in Settings first, then delete what you no longer need.

## The reading shows a Recording quality note

Each line under **Recording quality** names a problem with the recording, and [Recording quality](/docs/first-result#recording-quality) says which numbers it affects. What to do:

- **Recording appears noisy**: record in a quieter room, closer to the microphone. See [Room and noise](/docs/recording#room-and-noise).
- **Sample rate is below 16 kHz**: record at 16 kHz or higher. Video-call and phone-call audio is often lower. Exporting a low-rate file again at a higher rate does not add back the high frequencies it lacks.
- **Recording appears clipped**: lower the input level or move back from the microphone. See [Level](/docs/recording#level).
- **High pitch makes formant tracking less accurate**: nothing to fix. Read resonance as approximate.

## A number is missing

- **Listed under Not measured.** The row gives the reason; see [Not measured](/docs/first-result#not-measured). "speaker model not installed" goes away once you install the model and "model trained on other measurement methods" once you re-analyze; a clearer recording can bring back a rating refused for **low signal quality** or **insufficient features**.
- **No resonance, Voice quality H1* or sibilant cells.** The sample rate is below 16 kHz, and the **Recording quality** note says so.
- **No sibilant cells at a normal sample rate.** No /s/ or /z/ sounds were found, or **Sibilant analysis** is **Off** in Settings → **Analysis defaults**.
- **No vowel charts.** **Formant mode** is **Whole recording**, or the analysis did not find enough different vowels. Read a longer passage with varied words.
- **No Transcript.** The installed app transcribes a recording when transcription is installed. The browser version doesn't transcribe; it shows the transcript of a recording restored from the installed app's backup.

## Pitch looks an octave off

If **Median F0** is about half or double what you expect, the pitch tracker locked onto the wrong octave. Creak, falsetto and noisy recordings make this more likely; see [Pitch](/docs/pitch#when-its-unreliable). Record again in your usual voice. If it still happens, set **Pitch range** in Settings → **Analysis defaults** to a range that covers your whole voice, then press **Re-analyze**. A custom range is used exactly, so pitch outside it is not found.

## Numbers jump between recordings

Some variation between recordings is normal. Large jumps usually come from a change in microphone, distance, room or kind of speech; see [Compare like with like](/docs/progress#compare-like-with-like). In **Compare**, **Recording setup changed** means the recording conditions could explain the difference. **Method changed** marks a difference in measurement versions or, for resonance, formant settings. See the [FAQ](/docs/faq#why-did-a-number-change-after-an-update).

## Microphone messages

| Message | What to do |
|---|---|
| **Your browser blocked the microphone** | The page lists the steps for your browser; **Steps for another browser** shows them for Chrome or Edge, Firefox and Safari. Allow the microphone, then press **Try again**. **Add a recording instead** opens **Recordings**. |
| **No microphone was found.** | Connect a microphone, then press **Try again**. |
| **No voice was heard in this take** | Nothing was kept. Check which microphone **Microphone** in **Take settings** names, then press **Try again**. |
| **Microphone capture requires a secure context.** | Open the app at an `https://` address. The installed app also works at `localhost`. |
| **This browser does not support AudioWorklet.** (or AudioContext, or **This browser does not expose microphone capture.**) | Use a current version of Chrome, Edge, Firefox or Safari. Uploading files still works. |
| **Recording stopped when the tab became inactive.** | Keep the tab in front while you record. |
| **The selected microphone disconnected.**, **Microphone access ended.** or **Audio capture was interrupted.** | Reconnect or choose the microphone again before the next take. |
| **Microphone capture fell behind.** or **Microphone recording lost samples.** | Close other busy apps and keep takes short. |

When a take stops early, the message ends with **Saving the recorded take…** or **The interrupted recording was not saved.** When the take so far is kept, **Review the take** opens its recap, or **Discard** it.

If the tab closes or crashes during a take, the app offers the take the next time you open it, with **Save and analyze**, **Download** and **Discard**.

## Practice won't start or stops

[Microphone messages](#microphone-messages) covers permission, a missing microphone and interruptions. Other messages:

- **Could not start the microphone.** Reload the page and press **Start** again. If it repeats, restart the browser.
- **Recording reached the limit of 5 minutes.** The browser version records up to 5 minutes per take and keeps what was recorded. The installed app's limit is 10 minutes.
- **Less than one second was recorded, so nothing was kept.** Speak for at least one second before **Stop**.
- **Live analysis stopped: …** (installed app) The live analysis failed during the take. The take so far is kept, as after a [microphone interruption](#microphone-messages), unless it was under one second.
- **Final analysis did not finish. Check Recordings before recording again.** Saving the take took longer than 2 minutes, so the recap opened without it. If the save finishes while the recap is open, the recap plays the take and reads **Not saved yet.**; otherwise open **Recordings**, where the take may be waiting.
- **Practice take canceled.** You left Practice, or the tab went to the background, before the take started. Press **Start** again.
- **The server refused this connection. Check the access key in Settings.** (installed app) Paste the server's key into **Access key** under **Remote access** in Settings.
- **The browser asks for the microphone again** (installed app). The browser treats `localhost` and `127.0.0.1` as different sites; always open the same one.

## If you report a bug

Tell the person who shared the app with you, and include:

- the exact message, or a screenshot of the page showing it;
- whether you use the browser version or the installed app, and which browser and device;
- how the recording was made: microphone, file format, length;
- the reason code for the message, if the table below lists it.

| On screen | Reason code |
|---|---|
| **Recording appears noisy** | `low_snr` |
| **Sample rate is below 16 kHz** | `sample_rate_below_16khz` |
| **Recording lacks high frequencies** | `low_effective_bandwidth` |
| **Recording appears clipped** | `clipping_detected` |
| **High pitch makes formant tracking less accurate** | `high_f0_burg_instability` |
| **Voice quality, estimated** with "model trained on other measurement methods" | `incompatible_model` |
| **Voice quality, estimated** with "low signal quality" | `low_signal_quality` |
| **Voice quality, estimated** with "insufficient features" | `insufficient_features` |
| **Speaker similarity** with "speaker model not installed" | `model_not_installed` |
| **Analysis stalled after 30 minutes …** | `job_not_complete` |
