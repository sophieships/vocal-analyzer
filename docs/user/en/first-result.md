---
title: Your first result
slug: first-result
category: getting-started
---

# Your first result

This page follows Studio's report from top to bottom and says what each part means. For a recording that gives comparable numbers, see [Record a good sample](/docs/recording) first.

## Upload or record

- **Upload:** press **Add recording** in the Studio library or **Add recordings** on Home, or drop a file onto the page.
- **Record:** in [Practice](/docs/practice), press **Start**, speak, press **Stop**, then choose **Save and analyze**.

In the browser version, your first analysis asks **Download the analyzer once?**, with its size. Press **Download and continue**: a notice shows the download's progress, then the analysis starts by itself. It is a one-time download, and later analyses work without a network. If the download stops, the notice says how far it got; press **Try again** to continue it. Keep the tab open while the notice at the top reads **Analyzing** and the recording's name; its **Cancel** stops the analysis. If the analysis fails, the notice reads **Couldn't finish** and the recording's name, with the reason, **Try again** and **Delete**; the recording is kept and appears in the library as a **Couldn't finish** row with **Try again**.

A short recording takes a few seconds. When it finishes, Studio opens the report.

## The reading

The report opens with the recording's name and date, then one sentence about every measurement that has a target band, such as "Your pitch sat inside your band; your resonance sat near your band, 15 Hz over." Home uses the same sentence for your latest recording.

- **Inside your band**: the value is between the band's two edges.
- **At the edge of your band**: the value is very close to an edge. Small differences in the recording can move it that far, so the app doesn't place it on either side.
- **Near your band**, with the distance: just outside the band, within one semitone of a pitch or resonance band, or half a semitone of an expressiveness band.
- A distance on its own, such as **46 Hz under your band**: further outside.

The line under it says where the bands come from, such as **Bands from your feminine reference profile.**, and **Edit bands** opens Settings, where you change them. A saved recording is always read against your current bands. With gender coding off, the line reads **Bands from your reference profile.**

Below are three scales, one per measurement. Each shows your band with its edge numbers, a dot for this take, and the value and status beside it. The **?** button beside each name explains the measurement.

- **Pitch:** your median pitch, the middle of your pitch values over the voiced parts of the take, in Hz. See [Pitch](/docs/pitch#median-f0).
- **Resonance:** your formant dispersion, the average spacing between your formants, in Hz. Higher values mean a shorter apparent vocal tract and a brighter sound. If you set **Resonance unit** to **cm** in Settings, the same number is shown as a length in cm, where shorter means brighter. See [Resonance](/docs/resonance#formant-dispersion).
- **Expressiveness:** how much your pitch moves around its median, in semitones. Higher means more varied intonation.

When the recording limits how far a number can be trusted, its dot is hollow, its distance reads **about**, and a **Lower confidence** chip appears beside it. Its **?** button lists the reason under **In this recording**.

On a phone, the header shows **‹ Library** to go back, the recording's name, **Add recording** and **⋯**, which holds **Delete recording**. On a wide screen the library stays on the left of the report, with the open recording marked.

### Recording quality

When the recording itself limits what the numbers can tell you, a **Recording quality** note appears under the **Reference ranges** switch, one line per problem:

- **Recording appears noisy**: the signal-to-noise ratio is below 30 dB. Pitch is the most reliable number; read resonance with caution; the voice-quality numbers, including HNR, are the most likely to be off.
- **Sample rate is below 16 kHz**: resonance, **Voice quality H1\*** and the sibilant numbers were not measured.
- **Recording appears clipped**: part of the recording hit the maximum level. Read resonance and voice quality with caution.
- **High pitch makes formant tracking less accurate**: your median pitch is above 200 Hz, so read resonance as approximate.

[Record a good sample](/docs/recording) explains how to avoid the first three. A take analyzed by an older version keeps that version's wording and has no high-pitch line; **Re-analyze** in the player bar updates it.

## Reference ranges

With **Reference ranges** on, the pitch and resonance scales are shaded with masculine, androgynous and feminine reference ranges, light to dark, and the caption says so. The ranges summarise published group averages, mostly from English-speaking adults, and have not been tested with listeners, so a dot inside a range does not mean listeners will hear you that way ([Reference bands, not targets](/docs/limits#reference-bands-not-targets)). Expressiveness has no reference ranges.

The switch changes Studio only; the default for every page is **Gender coding** in Settings. With it off, the shading and the caption go and your own bands stay. Under the **Tracking only** profile there are no reference ranges to show. See [Set your goal](/docs/goal#gender-coding).

## Hear it

In the browser version, and in the installed app with the synthesizer, **Hear it** plays a short synthetic vowel made from numbers. The panel says: "A synthetic sketch of your measurements, not your voice."

- **This take** plays a sketch of this take's median pitch and whole-recording F1–F3.
- **Target** plays a sketch from the middle of your pitch and resonance target bands.

Each sketch is made the first time you press its button; switching between them afterwards is immediate. The table below lists what each sketch uses: pitch, formant dispersion (in cm when **Resonance unit** is **cm**), and F1–F3. The target's F1–F3, and each sketch's **Spectral tilt** and **Open quotient**, appear once that sketch has been made. While a Practice take is starting, running or finishing, the buttons are disabled and the panel reads **Stop the take first**. The panel is absent in the browser version and in an installed app without the synthesizer.

## Timeline

The **Timeline** draws your pitch and your formant dispersion across the recording, with your target bands shaded. **Phrase** shows about 12 seconds around the playhead; **Full** shows the whole recording. Click the timeline to play from that point. When **Resonance unit** is **cm**, the resonance line and its axis are in cm.

Below it, depending on the take and the version:

- **Phrase consistency** shows, for each phrase, the share of its voiced time inside your pitch target band. It appears when you have a pitch target.
- **Transcript** shows the words, in the installed app with transcription.
- **Vowel space · F1 × F2** and **Per-vowel resonance · F2** appear under **Vowels** in **Everything measured** when the analysis found enough different vowels.

## Everything measured

**Everything measured** counts what the take gave, such as "18 measurements in four families, two vowel charts, and 3 things this recording couldn't give." It has a button per family, **Pitch**, **Resonance**, **Weight & quality**, **Spectral & sibilants**, **Vowels** and **Not measured**, each with its count. A button opens that family below the card; pressed again, it closes it. **Show everything** opens every family at once.

Each cell has an **i** button that explains the measurement in a sentence, and a caption, such as how far the value is from your target. A measurement that couldn't be made for this take usually has no cell; the ones with a reason are listed under **Not measured**. The family pages ([Pitch](/docs/pitch), [Resonance](/docs/resonance), [Weight & quality](/docs/quality), [Spectral & sibilants](/docs/spectral)) explain each cell.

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
