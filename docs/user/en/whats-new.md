---
title: What's new
slug: whats-new
category: reference
---

# What's new

Changes a learner would notice, newest first: something new you can do, a number that now reads differently, something removed or a limit that moved. Each entry is one or two sentences. Fixes, layout changes and wording changes have no entry, and changes to the command line and the JSON report are in the changelog.

## December 2026

- Choose **Set as reference** in **Recordings** to [compare new takes with the same recording](/docs/progress#compare). You can keep one reference for each goal.
- In [Same pitch, darker then brighter](/docs/practice-exercises#same-pitch-darker-then-brighter), Practice now checks whether your second “ah” matches the pitch of your first.
- On longer readings, **Compare** now treats smaller resonance scale differences as **steady**. With 33 seconds of voiced speech in both recordings, a 3% difference now counts as **steady**.
- When microphone information is missing, **Compare** keeps both readings and leaves out judgments about change. **Progress** leaves a gap between the points.

- The browser version includes the analyzer. You can save a take offline and [add recordings up to 30 minutes long](/docs/recording#accepted-files) within the file size limit.

- Compare passage vowels with [your vowel baseline](/docs/resonance#your-vowel-baseline) in **All measurements** after three aligned readings for your goal.

- In the browser version, you can open [saved readings](/docs/first-result), compare recordings and change your bands offline without downloading the analyzer.
- [Blind ear ratings](/docs/progress#listening-in-blind) in Practice and Progress show how often a higher rating went with more time on pitch.
- Try [Same pitch, darker then brighter](/docs/practice-exercises#same-pitch-darker-then-brighter) in Practice. Compare the pitch and live resonance of both sounds after you listen and rate.

- When the recording setup changes, **Compare** leaves out direction labels and **steady**. **Progress** marks each detected change and estimates how much readings can vary even with the same setup ([Track progress](/docs/progress#the-progress-trend)).

- Choose your own **Reading passage** under **Settings → Analysis defaults**. **Phrase, read a line** shows it one sentence at a time, and Compare pairs reading takes that used the same passage. [Read a passage](/docs/practice#read-a-passage).
- In the browser version, [Practice](/docs/practice) uses your saved recordings and pitch anchor for exercises and **Today's session** before you download the analyzer. **Save and analyze** asks before downloading it.
- **Phrase, read a line** in Practice now gives you the standard passage one sentence at a time. **Pitch stair** shows a syllable to say on each step ([The exercises](/docs/practice-exercises)).
- **Compare** calls pitch and resonance changes below the measurement noise threshold **steady**. Expressiveness shows its measured value without a direction label ([Track progress](/docs/progress#compare)).
- During a guided take, **Switch to free practice** stops the take and opens its recap. Save or discard the take to return to free practice ([Today's session](/docs/practice#todays-session)).

## November 2026

- After **Save and analyze**, when the take's analysis finishes, Practice's notice shows the take's **Resonance (F1–F3)** in the unit you chose in Settings, with how much of your voice it was measured over, and a player for the saved recording. Its **Open** button is now **Open in Recordings** ([The recap](/docs/practice#the-recap)).
- The resonance lane on the **Timeline** and in **Compare**, and Practice's live resonance gauge, are now named **Resonance (F1–F3)** (in **Compare** followed by its unit, Hz or cm). They measure half the distance from F1 to F3, which can differ from the reading's **Resonance** number (a line through F1 to F4 over the whole recording); the timeline's **?** says so ([Resonance](/docs/resonance)).
- Resonance and apparent tract length can change on recordings where the analyzer took a broad peak between the third and fourth formants for the fourth formant (F4). It now takes F4 from a four-formant fit there, and marks an estimated voice-quality rating of such a recording **Experimental** ([Voice quality, estimated](/docs/quality#voice-quality-estimated)).
- Recordings analyzed from this update on with the formant ceiling search on, the default, are marked **Method changed** against earlier ones for resonance: two recordings analyzed with the same settings now always share a method. **Re-analyze** an earlier recording to compare it ([Why did a number change after an update?](/docs/faq#why-did-a-number-change-after-an-update)).
- **Today's session** in Practice always drills **Pitch glide**. It no longer picks **Resonance target** from your saved resonance, which tests on synthetic voices found less reliable than it looked. For the androgynous profile, the cue of **Resonance target** stays neutral. **Resonance target** no longer has a target taken from your saved recordings; your **Snapshot** under **Your mark** in **Take settings** is its reference. The live resonance gauge and **Resonance target** are labeled **Experimental** ([Today's session](/docs/practice#todays-session)).
- In the browser version, an update of the app no longer asks you to download the whole analyzer again (about 23 MB); the app downloads only the parts that changed when you open it, usually well under 1 MB ([Where your voice goes](/docs/privacy)).
- In the installed app, a transcription model you have already downloaded loads without contacting Hugging Face, so transcription works offline, and the app turns off Hugging Face's telemetry.
- The installed app answers only requests addressed to its own host names (`localhost`, `127.0.0.1`, `[::1]`, the `serve --host` address and explicitly allowed hosts), preventing another site from reading your recordings via DNS rebinding. Tailnet installs allow their tailnet hostname once during setup.
- On a phone, a recording without a transcript, as every recording you make in the browser version is, shows the **Timeline** in the page under your three numbers. Before, a phone showed no timeline for it ([Timeline](/docs/first-result#timeline)).
- Practice and Progress compare an exercise take only with takes saved after this update. From now on, rewording an exercise no longer stops its takes from being compared ([The recap](/docs/practice#the-recap)).
- **All measurements** replaces the **Everything measured** card and opens as a page of its own; the button with the recording's name returns to the reading ([All measurements](/docs/first-result#all-measurements)).
- In the browser version, the Settings section **Analysis runtime** is now **Analyzer** ([Keep your data](/docs/your-data#delete)).
- The profile **Tracking only (no target)** is now **Tracking only** ([Set your goal](/docs/goal#choose-a-profile)).
- **Open sample recording**, on the empty **Recordings** page and in first run's last step, shows the full reading of three sentences from the free CMU ARCTIC speech corpus against the feminine reference, with no microphone, file or analyzer download. It stays in **Recordings** until you delete it, and Progress leaves it out.
- Dates read month first, as in **Oct 9**.
- The browser version's Settings no longer shows **Speaker references**, because nothing in the browser version could use one. References you already enrolled stay stored in this browser and in your backups ([Speaker similarity](/docs/speaker-similarity)).
- In the browser version you can install the speaker similarity model under Settings → **Analyzer**; **Progress** then plots how alike each recording sounds to your earliest one ([Speaker similarity](/docs/speaker-similarity)).
- Practice no longer offers **Phrase, read a line**, which gave you no line to read, so **Today's session** is three stages: warmup, drill and carryover ([The exercises](/docs/practice-exercises)).
- A new guide page, [Where your voice goes](/docs/privacy), says for each version what is kept and where, who else can open your recordings and how to delete everything. Settings links to it from **Privacy**.
- The browser version analyzes recordings up to 5 minutes long, and a Practice take stops at 5 minutes. Before, both limits were 2 minutes ([Accepted files](/docs/recording#accepted-files)).
- Deleting a speaker reference or stray files, resetting the layouts and discarding a recovered take now happen at once and offer **Undo** for 8 seconds, where some of them asked first ([Your data](/docs/your-data#delete)).
- The **Timeline**'s resonance lane no longer shades your resonance band. The lane draws the spacing of your first three formants, and the band is a whole-recording measure over four formants, so it does not describe that line ([Timeline](/docs/first-result#timeline)).
- A take saved in Practice shows in **Recordings** at once, and opening it shows its pitch and time in your band until the full reading is ready ([The recap](/docs/practice#the-recap)).
- **Voice quality, estimated** comes from a model retrained on the app's current measurements, and no longer rates a take of several minutes near 100 because of its length. Press **Re-analyze** on an older take to get the new rating ([Voice quality, estimated](/docs/quality#voice-quality-estimated)).
- The recap compares a take in which you changed the feedback mode only with takes that changed it the same way.
- In the installed app, Practice ends a take at 10 minutes and keeps it.
- A reading's transcript rows end at a pause or the end of a sentence and hold at most 25 words or 10 seconds; the timeline's **Phrase** and the share inside your band follow the new rows.
- During playback the transcript follows the playing line, a row's time starts playback there and **Loop phrase** repeats the current phrase.
- In the browser version, **Import backup** is now **Restore backup**: it shows what the backup adds and which preferences and settings it replaces before it writes anything, and **Undo** right after takes the restore back.
- You can correct a transcript's words on a reading, and **Re-analyze with your words** analyzes the recording again with them ([Correct the words](/docs/first-result#correct-the-words)).
- Practice's recap is a card that starts with **Play**. The rating stays on screen once you pick it, with your last three ratings under the question, and the numbers open under it: **Pitch** with how far its median moved toward or away from your band since your last comparable take, **Time in your band** with the voiced time under it, **Resonance**, which waits for the saved analysis, and **Pitch through the take**, your pitch across the whole take over your band. **Listen back first**, **Change**, the **Voiced time** cell and the comparison of time in your band with your recent takes are gone. **Discard** and **Save and analyze** sit in the bar at the bottom of the window, which names the take and says **Not saved yet.**; on a phone they take the place of the tabs ([Practice](/docs/practice#the-recap)).
- The app has four pages: **Practice**, **Recordings**, **Progress** and **Settings**. On a computer or tablet they are a sidebar at the left, which shows only its icons on narrower windows and while a take is in progress; on a phone they are the four tabs at the bottom, and the raised center button is gone. **Home** is gone: its trend is the **Progress** page, and your recordings and practice takes are listed in **Recordings**, which was called Studio. The app opens on **Practice**, and old links to Home and Studio open the new pages.

Earlier changes are in [What's new, July to October 2026](/docs/whats-new-july-october-2026).
