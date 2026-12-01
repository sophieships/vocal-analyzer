---
title: Your first result
slug: first-result
category: getting-started
---

# Your first result

This page follows the reading in **Recordings** from top to bottom and says what each part means. For a recording that gives comparable numbers, see [Record a good sample](/docs/recording) first.

## Upload or record

- **Upload:** press **Add recording** in **Recordings**, or drop a file onto the page.
- **Record:** in [Practice](/docs/practice), press **Start**, speak, press **Stop**, then choose **Save and analyze**.

In the browser version, your first analysis asks **Download the analyzer to this browser?**, with its size. Press **Download and continue**; the analysis starts when the download ends, and later analyses work without a network. Keep the tab open while the analysis runs.

A short recording takes a few seconds. When it finishes, the reading opens. If the download or the analysis fails, [Troubleshooting](/docs/troubleshooting#an-analysis-fails-or-a-reading-wont-open) explains the message.

## The reading

The reading opens with the recording's name and date, then one sentence about every measurement that has a band, such as "Your pitch sat inside your band; your resonance sat near your band, 15 Hz over."

- **inside your band**: the value is between the band's two edges.
- **at the edge of your band**: the value is very close to an edge. Small differences in the recording can move it that far, so the app doesn't place it on either side.
- **near your band**, with the distance: just outside the band, within one semitone of a pitch band, or half a semitone of a resonance or expressiveness band.
- A distance on its own, such as **46 Hz under your band**: further outside.

The line under it, **Bands from your reference profile.**, says where the bands come from, and **Edit bands** opens Settings, where you change them. A saved recording is always read against your current bands.

Below are three scales, one per measurement. Each shows your band with its edge numbers, a dot for this recording, and the value and status beside it. A value beyond the scale sits at its end, and the status says how far it is from your band. The **?** button beside each name explains the measurement.

- **Pitch:** your median pitch, in Hz ([Pitch](/docs/pitch#median-f0)).
- **Resonance:** your formant dispersion, the average spacing between your formants, in Hz; higher is brighter. With **Resonance unit** set to **cm** in Settings, it shows as a length in cm, where shorter is brighter ([Resonance](/docs/resonance#formant-dispersion)).
- **Expressiveness:** how much your pitch varies, in semitones; higher means more varied intonation ([Pitch](/docs/pitch#expressiveness)).

When the recording limits how far a number can be trusted, its dot is hollow, its distance reads **about** and a **Lower confidence** chip appears beside it. Its **?** button lists the reason under **In this recording**.

### Recording quality

When the recording itself limits what the numbers can tell you, a **Recording quality** note appears under the scales, one line per problem:

- **Recording appears noisy**: the signal-to-noise ratio is below 30 dB. Pitch is the most reliable number; read resonance with caution; the voice-quality numbers, including HNR, are the most likely to be off.
- **Sample rate is below 16 kHz**: resonance, **Voice quality H1\*** and the sibilant numbers were not measured.
- **Recording appears clipped**: part of the recording hit the maximum level. Read resonance and voice quality with caution.
- **High pitch makes formant tracking less accurate**: your median pitch is above 200 Hz, so read resonance as approximate.

[Record a good sample](/docs/recording) explains how to avoid the first three. A recording analyzed by an older version keeps that version's wording and has no high-pitch line; **Re-analyze** updates it. The new result replaces the old one and keeps the recording's name and date; if the analysis fails, the old result stays.

## Timeline

The **Timeline** draws your pitch and **Resonance (F1–F3)** ([what it is](/docs/resonance)) across the recording, with your pitch band shaded. The resonance lane has no band: it draws the spacing of your first three formants, which your resonance band, a whole-recording measure over four, does not describe. **Phrase** shows the transcript row being played, with half a second either side; **Full** shows the whole recording, and **−** and **+** zoom out and in. Click the timeline to play from that point. Where your voice went beyond a lane's range, the line runs dashed along that lane's edge: along the foot when it was under the range, along the top when it was over. With the play bar's position slider focused, **←** and **→** move 1 second, or 5 seconds with Shift. When **Resonance unit** is **cm**, the resonance line and its axis are in cm.

Below it, depending on the recording and the version:

- **Transcript** shows the words in the installed app with transcription, and in the browser version for a recording restored from the installed app's backup. Each row is a sentence or breath group of at most 25 words and 10 seconds, with the share of the phrase inside your pitch band. A word that sat mostly outside your band is bold; when more than two thirds of the recording's words did, no word is bold and the caption reads "Most words sat outside your band." A stretch where you made sound but said no words is a **No words** row. Click a row's time to play that phrase. The transcript follows playback; after you scroll it, **Follow playback** brings it back. **Loop phrase** repeats the current phrase until you press it again. You can [correct the words](#correct-the-words).
- **Vowel space** and **F2 per vowel** appear under **Vowels** in **All measurements** when the analysis found enough different vowels.

## Correct the words

Click a word in the **Transcript** and type: the playhead moves to the word and the caret goes where you clicked. **Enter** keeps the row and moves to the start of the next one, so you can read the transcript through row by row; **Escape** keeps the row and leaves it. On a phone or tablet, tap **Edit** at the top of the transcript first, then tap the words to correct them, and **Done** when you finish; without **Edit** a tap only moves the playhead. Words you leave as they were keep their place in the recording; changed words take the time of the words they replace, and words typed into a **No words** row take that row's time.

A word the transcription was unsure of has a wavy underline: those are the words most likely to need correcting. Recordings transcribed before November 2026 show none until you re-analyze them. A word you changed is underlined with dots instead. Point at it, or tap it, to see what the transcription heard there, with **Restore this phrase** to put those words back. **Show Whisper's words** shows the transcription's words in every row.

Each row is saved when you leave it; nothing is analyzed again until you ask. While your words differ from the ones the analysis used, **Re-analyze with your words** shows at the top of the transcript: it analyzes the recording again with them, so the per-vowel formants, the in-band share per phrase and the sibilant check use them. While it shows, it takes the place of **Re-analyze** at the top of the reading, which returns once an analysis has used your words.

In the browser version the analyzer, which the reading already needed, also times your words. If it was removed from the browser after the reading opened, the first click on the words asks **Download the analyzer to this browser?**, and **Not now** leaves the words as they were.

## All measurements

**All measurements**, a button at the top of the reading (at the end of the page on a phone), opens a page with every measurement of the recording in the reading's place. The button with the recording's name at the top, or your browser's back button, returns to the reading where you left it.

The page has a section per family, **Pitch**, **Resonance**, **Weight & quality**, **Spectral & sibilants**, **Vowels** and **Not measured**. Each family starts with its main number: pitch, expressiveness and resonance as scales like the reading's, the others as the first row. Each row has a **?** button that explains the measurement in a sentence, the value, and under the name how well the measurement has been checked ([Evidence](#evidence)). A measurement that couldn't be made for this recording usually has no row; the ones with a reason are listed under **Not measured**. The family pages ([Pitch](/docs/pitch), [Resonance](/docs/resonance), [Weight & quality](/docs/quality), [Spectral & sibilants](/docs/spectral)) explain each measurement.

### Evidence

The line under each measurement's name says how well the measurement itself has been checked. It says nothing about how listeners hear your voice.

- **Externally anchored:** {{ evidence_externally_anchored }} These are pitch, F1–F3, jitter and shimmer.
- **Continuity-tested:** {{ evidence_continuity_tested }}
- **Descriptive only:** {{ evidence_descriptive_only }}
- **Experimental:** {{ evidence_experimental }}
- **Externally validated perception:** {{ evidence_externally_validated_perception }}

## Not measured

**Not measured** lists measurements the app can't produce for this recording, each with its reason:

- **Speaker similarity** with "speaker model not installed", in the browser version until you install the model under Settings → **Analyzer** ([Speaker similarity](/docs/speaker-similarity)).
- **Voice quality, estimated** with "model trained on other measurement methods", on a recording analyzed between the voice-quality method change and the retrained model. Press **Re-analyze** at the top of the reading to get a rating.

## Next

- Record again with the same setup and passage, then in **Recordings** press **Select**, choose both recordings and press **Compare** to hear and compare them. See [Track progress](/docs/progress) for what makes two recordings comparable.
- Try [Practice](/docs/practice) for live feedback while you speak.
- If a number looks wrong, see [Troubleshooting](/docs/troubleshooting).
