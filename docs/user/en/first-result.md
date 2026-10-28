---
title: Your first result
slug: first-result
category: getting-started
---

# Your first result

This page follows Studio's report from top to bottom and says what each part means. For a recording that gives comparable numbers, see [Record a good sample](/docs/recording) first.

## Upload or record

- **Upload:** press **Add recording** in the Studio library or **Upload recordings** on Home, or drop a file onto the page.
- **Record:** in [Practice](/docs/practice), press **Start**, speak, press **Stop**, then choose **Save and analyze**.

In the browser version, your first analysis asks to download the analysis runtime. It is a one-time download, its size is shown, and later analyses work without a network. Keep the tab open while the status line reads **Analyzing the recording…**. If the analysis is interrupted, the recording is kept and appears in the library as a **Couldn't finish** row with **Try again**.

A short recording takes a few seconds. When it finishes, Studio opens the report.

## Reading · this take

The first block summarises the take in one sentence, such as "Feminine-leaning pitch, androgynous resonance." Each word (**masculine-leaning**, **androgynous**, **feminine-leaning**) says which reference band your median pitch or resonance falls in. A phrase in amber is outside your target band and beyond its near zone. With gender coding off, the sentence reads **Tracking your voice — gender coding is off.**

The line under it compares your median pitch with your target band and says how far inside or outside it you are. A value very close to a band edge reads **at the edge of your band**: small differences in the recording can move it that far, so the app doesn't place it on either side. A value just outside the band reads **near your band**, with the distance: within one semitone of a pitch band, or half a semitone of a resonance band. The ✎ link opens Settings, where you change the band. The last sentence says which of pitch and resonance is inside its target band and which is not.

## Key numbers

- **Median pitch:** the middle of your pitch values over the voiced parts of the take, in Hz. See [Pitch](/docs/pitch#median-f0).
- **Resonance · formant disp.:** the average spacing between your formants, in Hz. Higher values mean a shorter apparent vocal tract and a brighter sound. If you set **Resonance unit** to **Vocal tract length (cm)** in Settings, the same number is shown as a length in cm, where shorter means brighter. See [Resonance](/docs/resonance#formant-dispersion).
- **Expressiveness:** how much your pitch moves around its median, in semitones. Higher means more varied intonation.

### Recording quality

When the recording itself limits what the numbers can tell you, a **Recording quality** note appears under the key numbers, one line per problem:

- **Recording appears noisy**: the signal-to-noise ratio is below 30 dB. Pitch is the most reliable number; read resonance with caution; the voice-quality numbers, including HNR, are the most likely to be off.
- **Sample rate is below 16 kHz**: resonance, **Voice quality H1\*** and the sibilant numbers were not measured.
- **Recording appears clipped**: part of the recording hit the maximum level. Read resonance and voice quality with caution.
- **High pitch makes formant tracking less accurate**: your median pitch is above 200 Hz, so read resonance as approximate.

[Record a good sample](/docs/recording) explains how to avoid the first three. A take analyzed by an older version keeps that version's wording and has no high-pitch line; **Re-analyze** in the player bar updates it.

## Perception spectrum

**Pitch (F0)** and **Resonance · formant dispersion** each show your take as a marker on a scale divided into masculine, androgynous and feminine reference bands. The bands summarise published group averages, mostly from English-speaking adults, and have not been tested with listeners, so a marker inside a band does not mean listeners will hear you that way ([Reference bands, not targets](/docs/limits#reference-bands-not-targets)).

The **Gender coding · on** switch turns the bands off for this page only; the default for every page is in Settings. With coding off, the spectrum rows are hidden and only your own target band is drawn. Under the **Tracking only** profile there are no reference bands, so the switch reads **Gender coding · off**. See [Set your goal](/docs/goal#gender-coding).

## Hear it

In the browser version, and in the installed app with the synthesizer, **Hear it** plays a short synthetic vowel made from numbers. The panel says: "A synthetic sketch of your measurements, not your voice."

- **This take** plays a sketch of this take's median pitch and whole-recording F1–F3.
- **Target** plays a sketch from the middle of your pitch and resonance target bands.

Each sketch is made the first time you press its button; switching between them afterwards is immediate. The table below lists what each sketch uses: pitch, formant dispersion (in cm when **Resonance unit** is **Vocal tract length (cm)**), and F1–F3. The target's F1–F3, and each sketch's **Spectral tilt** and **Open quotient**, appear once that sketch has been made. While a Practice take is starting, running or finishing, the buttons are disabled and the panel reads **Stop the take first**. The panel is absent in the browser version and in an installed app without the synthesizer.

## Timeline

The **Timeline** draws your pitch and your formant dispersion across the recording, with your target bands shaded. **Phrase** shows about 12 seconds around the playhead; **Full** shows the whole recording. Click the timeline to play from that point. When **Resonance unit** is **Vocal tract length (cm)**, the resonance line and its axis are in cm.

Below it, depending on the take and the version:

- **Phrase consistency** shows, for each phrase, the share of its voiced time inside your pitch target band. It appears when you have a pitch target.
- **Transcript** shows the words, in the installed app with transcription.
- **Vowel space · F1 × F2** and **Per-vowel resonance · F2** appear when the analysis found enough different vowels.

## All metrics

**All metrics** opens every measurement, grouped into **Pitch**, **Resonance**, **Weight & quality** and **Spectral & sibilants**. The number beside it counts the cells. Each cell has an **i** button that explains the measurement in a sentence, and a caption, such as how far the value is from your target. A measurement that couldn't be made for this take usually has no cell; the ones with a reason are listed under **Not measured**. The family pages ([Pitch](/docs/pitch), [Resonance](/docs/resonance), [Weight & quality](/docs/quality), [Spectral & sibilants](/docs/spectral)) explain each cell.

### Evidence dots

Each cell has a coloured dot that says how well the measurement itself has been checked. It says nothing about how listeners hear your voice.

- **Externally anchored:** compared with reference measurements from outside the project (pitch, F1–F3, jitter, shimmer).
- **Continuity-tested:** compared with the project's own saved benchmark results, so a software update can't change it without notice.
- **Descriptive only:** reported for context, with neither check.
- **Experimental:** an early-stage measurement with less evidence behind it.
- **Externally validated perception:** a predicted listener rating, checked against expert ratings of recorded voices.

The last two share a colour, so the legend lists them together as **Experimental / Externally validated perception**.

## Not measured

**Not measured** lists measurements the app can't produce for this take, each with its reason:

- **Speaker similarity — not part of the browser version yet**, in the browser version.
- **PVQD perception — model trained on other measurement methods**, on a take analyzed between the voice-quality method change and the retrained model. Press **Re-analyze** in the player bar to get a rating.

## Next

- Record again with the same setup and passage, then press **Compare** in the Studio library and pick both takes to hear and compare them. See [Track progress](/docs/progress) for what makes two takes comparable.
- Try [Practice](/docs/practice) for live feedback while you speak.
- If a number looks wrong, see [Troubleshooting](/docs/troubleshooting).
