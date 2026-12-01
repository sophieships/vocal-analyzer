---
title: Speaker similarity
slug: speaker-similarity
category: explanation
---

# Speaker similarity

## In brief

- Speaker similarity says how alike two recordings sound to a speaker-recognition model. The model turns each recording into a list of numbers that describes the voice, and the app compares the two lists: 1 means identical, and higher means more alike.
- It moves with your voice, but also with the microphone, the room, the kind of speech and the length of the recording.
- It is not an identity check and not a gender score, and no reference band is drawn for it.

Speaker similarity needs the speaker model. In the browser version, install it once under Settings → **Analyzer** → **Speaker similarity model**; Settings shows the download size, about 39 MB. Until it is installed, each new analysis goes without it and the reading's **Not measured** list shows **Speaker similarity** with "speaker model not installed". **Remove** deletes the model and keeps your results and references; later analyses go without it until you install it again. If this browser can't run the model, the text under it in Settings says so. In the installed app the model is a file that you download once; the installed app's guide explains how, under Install and run.

## What you see

An ordinary reading has no speaker-similarity cell. A recording analyzed against an enrolled reference (below) shows its value under **All measurements**.

On **Progress**, once two or more recordings have been analyzed with the speaker model, the trend's **Metric** control offers **Similarity**. It plots voice similarity for each recording, compared with your earliest saved recording that used the same version of the model. The earliest recording's own point is 1.00, because it is compared with itself; a **Range** that starts after it leaves that point out. The caption under the chart ends **Higher means more alike; it is not a gender score.**

In the installed app you can also compare one analysis with a recording you choose. Enroll that recording under Settings → **Analysis defaults** → **Speaker references**: type a name, press **Choose audio file** and pick the recording, whose name then shows beside the button, and press **Enroll**. Enrolling needs the speaker model. Name the reference when you analyze from the command line. The browser version has no **Speaker references** in Settings, because it has no control yet that names a reference for an analysis or for **Progress**. References already enrolled in this browser stay stored and go into backups. A reference keeps only the model's description of the voice, not the recording.

Read the direction across several recordings. A single value means little on its own, and the model's scale is not calibrated, so there is no value that counts as a match.

## When it's unreliable

- **It is not an identity check.** It makes no decision about who is speaking. A high value doesn't show that two recordings are of the same person, and a low value doesn't show they aren't; a recording of a voice played back into the microphone also scores high.
- **The setup changes it.** A different microphone, room or distance lowers the value even when your voice hasn't changed. Make every recording with the same setup and passage; see [Record a good sample](/docs/recording) and [Track progress](/docs/progress).
- **Short recordings** give an unstable value. Use several seconds of continuous speech, for references too.
- **Below 16 kHz** the recording isn't compared at all.
- **A new model version** starts a new series. Recordings analyzed with an older version of the speaker model leave the chart until you analyze them again.

The model comes from the WeSpeaker toolkit ([Wang 2023](/docs/sources#wang-2023)).
