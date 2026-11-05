---
title: What's new
slug: whats-new
category: reference
---

# What's new

Changes that affect what you see or what you can compare, newest first.

## November 2026

- **Start** in Practice now opens the browser's microphone prompt directly; the **Allow microphone** sheet before it is gone. While the prompt is open, Practice says when it uses the microphone and where your voice goes, and first run's privacy step and an empty **Recordings** say the same. A page opened on a phone or another device names the computer that measures your voice and says the phone keeps a copy of each take until you save or discard it. The empty **Recordings** button now reads **Add recording**, and the blocked-microphone page offers **Add a recording instead** ([Practise](/docs/practice)).
- A re-analyzed recording keeps the date it was recorded, in **Recordings**, on its reading, in **Progress** and in a backup; before, it moved to the day of the re-analysis. In the installed app, a Practice take re-analyzed before this change gets its date back from its practice record when the app starts. A re-analyzed upload from before this change keeps the re-analysis date, and so does any re-analysis made before this change in the browser version.
- On a reading whose words sat mostly outside your pitch band, the **Timeline**'s words lane no longer colours nearly every word, as the transcript already marks none bold ([Timeline](/docs/first-result#timeline)).
- On a screen 640 px or wider, a reading's play bar stays at the bottom of the window until you scroll down to its place under the timeline, so **Play** is on the first screen ([Timeline](/docs/first-result#timeline)).
- On a reading's transcript, a stretch with no words is a short row, so a take that opens with one shows its first words sooner. A take spoken mostly outside your pitch band no longer marks nearly every word bold; the caption says most words sat outside your band. While **Re-analyze with your words** shows above the transcript, the reading's own **Re-analyze** is hidden, so each action has one button. In a transcript made from now on, initials the transcription splits in two, such as "P.D.", read as one word.
- On the **Timeline**, a lane's name and band numbers stay readable where a line crosses them, and where your voice went beyond a lane's range the line runs dashed along that lane's edge.
- A scale on a reading and in Practice's take recap shows one status: a value beyond the scale sits at its end, and the status says how far it is from your band. The separate "above the scale" or "below the scale" note now shows only when there is no band.
- Deleting a Practice take in **Recordings** also deletes its practice record, and the delete prompt says so. After a re-analysis the address bar names the new recording, so a reload or a bookmark opens it.
- Practice records a change of feedback mode during any take, including free practice and exercises without steps. The recap's "since last time" compares a take in which you changed the mode only with takes that changed it the same way. In the installed app, Practice ends a take at 10 minutes and keeps it, with the message the browser version shows at its 2-minute limit.
- The browser version can install the speaker similarity model under Settings → **Analysis runtime** and enroll speaker references under **Analysis defaults** → **Speaker references**; it has no control yet that names a reference for an analysis. In both versions, enrolling a reference uses a **Choose audio file** button, and the chosen file's name shows beside it ([Speaker similarity](/docs/speaker-similarity)).
- In the installed app, when the speaker model's description of a recording's voice could not be saved after its analysis, opening **Progress** now computes it again; before, it stayed missing.
- The JSON report from `vocal-analyzer analyze` records the `--max-formant` ceiling and whether `--no-preprocess` was used.
- The default formant search recovers F1–F3 on more strongly tilted synthetic vowels.
- In the installed app, a backup restore no longer brings back a recording you deleted, or one a re-analysis replaced, as the browser version already did. Recordings deleted before this change are not remembered. Undoing a restore removes what it added without remembering it, so the same backup can add it again.
- A reading's transcript rows are sentences or breath groups: a row ends at a pause or at the end of a sentence, and a long one splits at a sentence end or a comma, so no row is longer than 25 words or 10 seconds. Before, a row ran until a full second of silence, and continuous reading could make a row of several minutes. The timeline's **Phrase** and the share inside your band follow the new rows.
- During playback a reading's transcript keeps the playing line a third of the way down its window, and on a phone the page follows while the timeline sits above the play bar. Scrolling it yourself stops that until you press **Follow playback** or seek. The word being spoken stays marked until the next word starts. A row's time now starts playback there, ↑ and ↓ move between phrases, and **Loop phrase** beside the speed repeats the current phrase.
- On a reading, the **Timeline**'s **Phrase** shows the transcript row being played and holds still while it plays, where it used to show 12 seconds sliding under the playhead. A recording that starts with silence opens on its first words.
- In the browser version, **Import backup** is now **Restore backup**, as in the installed app: it shows what the backup adds and which of your preferences and settings it replaces before it writes anything, replaces them with the backup's, and **Undo** right after takes the restore back. Before, a backup's preferences and settings filled in only what the device didn't have. Recordings already on the device are never replaced.
- You can correct the transcript's words on a reading: click a word and type (on a phone or tablet, tap **Edit** first). Changed words are underlined with dots and words the transcription was unsure of with a wavy line; **Re-analyze with your words** analyzes the recording again with your words when you choose. In the browser version this works for recordings restored from the installed app's backup, once the analyzer is downloaded ([Correct the words](/docs/first-result#correct-the-words)).

Earlier changes are in [What's new, July to October 2026](/docs/whats-new-july-october-2026).
