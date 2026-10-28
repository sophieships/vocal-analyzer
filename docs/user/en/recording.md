---
title: Record a good sample
slug: recording
category: getting-started
---

# Record a good sample

Your microphone, your room and the file format all change the numbers. Pitch is the most robust: in recorded sentences it held up across devices, while a voice-quality measure (CPP) changed with the microphone and with background noise ([Awan 2025](/docs/sources#awan-2025)). Resonance and voice quality need more care. To see your voice change rather than your setup, record the same way every time.

## Microphone and distance

A headset microphone 2.5–5 cm from the mouth gave results close to a research-grade recording, while built-in tablet microphones 30–45 cm away varied more and agreed less well ([Awan 2024](/docs/sources#awan-2024)). Use a headset microphone if you have one. If you use a phone's or laptop's built-in microphone, hold it at the same distance each time, and use the same device for recordings you want to compare.

## Room and noise

Record in a quiet room with the fan, the television and any music switched off, and avoid rooms that echo, such as bathrooms. A voice-measurement study rated a signal-to-noise ratio above 42 dB as recommended, above 30 dB as acceptable and below 30 dB as unacceptable ([Deliyski 2005](/docs/sources#deliyski-2005)). Vocal Analyzer uses the same 30 dB line: below it, Studio shows **Recording appears noisy** in its **Recording quality** note.

When you record in the app, it turns off the browser's echo cancellation, noise suppression and automatic gain, so room noise reaches the analysis unchanged.

## No video-call audio

Don't analyze a recording of a video call. In sustained vowels recorded at the same time on several devices, a Zoom recording gave the same pitch as the others but shifted the formants, while lossless phone recordings did not ([Zhang 2021](/docs/sources#zhang-2021)). If your lesson is held over a video call, record yourself on your own device as well, and analyze that recording.

## Level

Keep your loudest moments below the top of the input meter. When samples are cut off at the maximum level, the recording is clipped and Studio shows **Recording appears clipped**. Practice shows your input level while you speak, with a readout that says **no clipping** until the signal clips; if it shows a clipping percentage, move the microphone further away or lower the input gain.

## A standard passage

Read the same text each time you record for comparison. This passage takes 20–30 seconds to read and includes many vowels and several s and sh sounds:

> On Saturday morning I walked to the market by the river. The air was cool and fresh, and boats were tied up near the shore. I bought some bread, a bag of green apples and a small pot of honey. Then I sat down on a bench in the sunshine and watched the shoppers pass. Should we go back next week? I think so; it was an easy, pleasant start to the day.

It was written for Vocal Analyzer and is published under the project's MIT licence, so you can copy and share it. Compare readings with readings and conversation with conversation; [Track progress](/docs/progress#compare-like-with-like) explains why.

## Checklist

1. Same microphone, same position, same distance as last time.
2. Quiet room: nothing running, no echo.
3. No clipping: the loudest moments stay below the top of the meter.
4. Your own recording, not a video call; WAV if your recorder offers it.
5. The standard passage, read at your usual speed.

## Accepted files

- **Formats:** WAV, MP3, AIFF, FLAC and M4A (`.wav`, `.mp3`, `.aif`, `.aiff`, `.flac`, `.m4a`); phone voice-memo apps usually save `.m4a`. The browser version converts `.m4a` and `.flac` files to WAV and keeps the WAV copy. The installed app reads `.m4a` only when [ffmpeg](https://ffmpeg.org) is installed. MP3 and M4A are lossy compression; use WAV, AIFF or FLAC when you can.
- **Length:** at least 1 second. The browser version analyzes up to 2 minutes and offers to keep the first 2 minutes of a longer file. The installed app accepts uploads up to 500 MB.
- **Sample rate:** 16 kHz or higher; 44.1 kHz and 48 kHz, the usual settings, are fine. Below 16 kHz, Studio shows **Sample rate is below 16 kHz**, and resonance, **Voice quality H1\*** and the sibilant numbers are not measured, because they need the higher frequencies. Pitch, HNR, CPPS, jitter, shimmer and the spectral numbers are still measured.

Upload a file with **Add recording** in the Studio library or **Upload recordings** on Home, or record in the app: in [Practice](/docs/practice), press **Start**, read, press **Stop**, then choose **Save and analyze**. Next: [Your first result](/docs/first-result).
