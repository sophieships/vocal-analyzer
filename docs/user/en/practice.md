---
title: Practise
slug: practice
category: how-to
---

# Practise

Practice listens to your microphone and shows your pitch and resonance while you speak. Each take ends with a recap in which you listen back and rate the take by ear before you see its numbers. You can then save the take for a full analysis.

## Record a take

Practice uses the goal you chose in the first-time setup, or **Tracking only (no target)** if you skipped it, in which case it shows no target band. To change your goal later, use Settings ([Set your goal](/docs/goal)).

Choose **Free practice** or an exercise from the card at the top of the page, press **Start**, speak, then press **Stop**. The **Space** key also starts a take and **Esc** stops it. While a take runs, **Space** never stops it. The first time, the browser asks for the microphone: choose **Allow** in its prompt. While the prompt is open, Practice says when it uses the microphone and where your voice goes: on the computer that runs Vocal Analyzer, the voice stays there; on a phone or another device, it goes to that computer, and the device's browser keeps a copy of each take until you save or discard it; in the browser version, it stays on your device. If the microphone is blocked or missing, or a take stops on its own, [Microphone messages](/docs/troubleshooting#microphone-messages) says what to do. **Settings** at the right of the bar with **Start** opens **Take settings**: **Feedback**, **Show** (free practice only) and **Microphone**. Once the site may use the microphone, **Microphone** names it, and so does the bar with **Start**; with two or more microphones you can choose one, and this browser remembers it. Both show the input level while no take is running. **Show** and **Microphone** wait while a take runs; **Feedback** changes at any time. In the browser version, the analyzer has to be downloaded once before the first take: **Start** asks first, showing its size, and **Download and continue** downloads it. When the download ends, Practice is ready again and the microphone waits for you to press **Start**. **Not now** leaves Practice as it was, and the next **Start** asks again. In free practice, the pitch gauge shows the pitch target band from [Set your goal](/docs/goal).

Above the gauge, the target line gives your pitch band, with **Your custom band** under it when you have changed the band in Settings. **Edit** opens Settings, and the **?** explains the measure. The line shows while a pitch gauge does; **Show** in **Take settings** chooses **Pitch**, **Resonance** or **Both**.

The take's time starts with your voice: after **Start** the gauge reads **Ready when you are** until you speak, and the audio from **Start** on is kept. On a phone, **Start** is the circle in the middle of the tab bar. While a take runs, a bar with the take's time, **Stop**, the input level and **Recording** takes the tab bar's place, and the header shows the exercise and the feedback mode, which you can change there. In Guide the bar also counts the time inside your band (**0:12 inside your band**).

## The exercises

| Exercise | What you do | Scored |
|---|---|---|
| **Warmup, straw hum** | Hum easily through a straw, or on "mmm". | Yes, against a wide band; no target line is drawn |
| **Constant Pitch** | Hold a steady pitch near your recent median. | Yes |
| **Pitch Glide** | Glide across your recent comfortable pitch span. | Yes |
| **Pitch Stair** | Step between low, middle and high targets. | Yes |
| **Chant** | Chant on one note, close to your recent pitch. | Yes |
| **Intonation Arc** | Follow a small rise and fall, like a question. | Yes |
| **Resonance Target** | Explore your live resonance. | No |
| **Phrase, read a line** | Read a short line aloud. | Yes, on the target band; no target line is scored |
| **Carryover, say it like you'd say it** | Speak freely, as in conversation, with the gauges hidden. | Yes, reviewed in the recap |

The pitch targets come from your own recent analyzed recordings: their median pitch and their pitch range. Until you have analyzed recordings, the exercises start from fixed values. After a **Constant Pitch** or **Chant** take, the target can step toward your goal band for the next take ([How the target steps](/docs/exercises#how-the-target-steps)). Each exercise's target line lasts 8–10 seconds and repeats while you keep going.

The **Focus** card under the exercise gives a cue for how to do it. For **Pitch Glide**, **Resonance Target** and **Phrase, read a line**, the cue follows your base profile in [Set your goal](/docs/goal): it asks for a higher pitch or a brighter sound for the feminine profile, a lower pitch or a warmer, darker sound for the masculine profile, and is neutral for tracking only. For the androgynous profile it points toward the band from whichever side your recent recordings are on, and is neutral when they are inside the band or you have none yet. With the masculine profile, or the androgynous profile when your recent pitch is above the band, **Pitch Glide** runs from high to low. **Phrase, read a line** doesn't supply a line; you can read the [standard passage](/docs/recording#a-standard-passage).

**Scored** means the app checks, moment by moment, whether your live pitch is close enough to the exercise's target line, and reports the share of time that was as **exercise adherence**. **Phrase, read a line** has no exercise adherence: it reports the share of time your pitch was in the target band, which runs from its lowest target minus its tolerance to its highest target plus its tolerance. Close enough is measured in cents, a musical distance that means the same at any pitch ([Cents tolerance](/docs/exercises#cents-tolerance)). Moments without voice, and moments where the pitch is uncertain, are not counted. When the low and high targets of **Pitch Stair**, **Pitch Glide** or **Intonation Arc** sit so close that one steady pitch would fit them all, the exercise still runs but reads "steps too close to score" instead of an adherence percentage. For the scored drills, a strip under the gauges draws your live pitch over the target line in Guide and Glance; for **Phrase, read a line** it draws your live pitch over the target band.

**Resonance Target** is not scored, because the live resonance estimate is not calibrated against the saved analysis (see [Live numbers are not the saved analysis](#live-numbers-are-not-the-saved-analysis)).

### Vowel chains

**Resonance Target** has **Vowel chains** in the panel beside the gauges. Choose a vowel (**ee** as in see, **eh** as in bed, **ay** as in day, **ah** as in father, **oh** as in go, **oo** as in too), one of its two chains, and a step with **Less complex** and **More complex**. Each chain has five steps: the first is one word with the vowel, and each later step adds words around it, up to a short sentence. The vowels follow General American English; the **ah** chains have no r after the vowel, because an r changes the live resonance reading. Chant each step on one note first, then say it naturally.

The step's text appears above the gauges. The sounds around the target word change the reading, so compare readings of the same step. From **Start** until the take is saved or discarded, the chain controls are locked and the take keeps the vowel, chain and step it started on. A saved take records them, and so does a take you recover after reloading the page.

## Today's session

Practice opens in free practice. **Today's session** starts a four-stage plan: a warmup (2 minutes), a drill (3 minutes), **Phrase, read a line** (2 minutes) and **Carryover, say it like you'd say it** (2 minutes). The drill is the one for whichever of pitch and resonance your recent recordings are furthest from your target band on, measured as a share of the band edge: **Resonance Target** for resonance, **Pitch Glide** for pitch. Until you have analyzed recordings, and with the tracking-only profile, the drill is **Pitch Glide**. The line under the plan says which way the plan works, and never pushes away from your profile.

Saving a take moves you to the next stage; discarding it keeps you on the same stage so you can do it again. The bar above the exercise shows the stages and how many are done; while a take runs it names the stage and shows the take's time against the stage's length, such as 0:48 of 2:00, and on a phone it takes the header's place. Press it to open the session: choose a stage to go to it, set **Feedback**, or press **Switch to free practice** to leave the plan. Those wait while a take runs or until you save or discard it. The plan's progress is not kept after you leave the page.

## Guide, Glance and Blind

**Feedback** in **Take settings** sets how much you see while you speak:

- **Guide** shows everything.
- **Glance** hides the number and the words above the gauge and dims the line and the dot, but keeps the band zone at full strength, so you can still tell at a look whether you are inside your band. To see the gauge clearly for a moment, press and hold it or **Hold to peek** under it, hold down **Space**, or move the mouse over it; it dims again when you let go.
- **Blind** hides the gauges and shows "Just you and your ear." with what to listen for. The take's time, input level and **Recording** stay visible.

Practice remembers the mode you chose.

The app keeps scoring in every mode, so the recap is the same whichever you choose. **Carryover, say it like you'd say it** always uses Blind.

## The gauges

- **Live pitch:** your pitch as a large number above a vertical scale, higher pitch higher. The number changes at most five times a second, and only when your pitch moves by 2 Hz or more, so it stays readable. The dot is your pitch now, at the right-hand end of the last 8 seconds' line; the hollow ring is your median over the last 4 seconds. Gaps in the line mark moments where the pitch was uncertain; those moments don't count towards any score. While you are silent the dot turns hollow and the number and words above the scale fade, keeping your last reading. In an exercise with a target line, the line and a shaded ribbon around it run through the gauge and fill green while you are on them, and your dot moves to 62% of the width so the next 3 seconds of the line show ahead of it and the last 5 seconds behind it. Your target band is a zone across the scale that fills green while you are inside it. Outside it, the edge you need to reach lights up: amber within a semitone of the band (about 9 Hz under a 165 Hz edge, 15 Hz over a 255 Hz edge), blue further out. The scale spans your band plus one band width on each side and holds still for the whole take; a pitch beyond it sits at the end of the scale, keeps its number and is marked **above the scale** or **below the scale**.
- **Live resonance · dispersion:** your formant dispersion over the last 3 seconds, with a shaded ribbon showing how much it varied. It reads **Stabilizing…** until it has heard enough voiced sound. It has no target band and no score, and says so: **Live resonance is a rougher estimate, so it has no band.** With **Both** on a wide screen, pitch takes two thirds of the width.
- **Phone held sideways:** while a take runs, the gauge fills the height of the screen with the number in a strip above it, the take's time, **Stop** and the input level sit in a column on the right, and the line shows the last 12 seconds.
- **Live snapshot reference:** while the resonance gauge shows, **Your mark** in **Take settings** holds it: **Snapshot** freezes the current reading as a grey line across the resonance scale, with a grey band over how much it varied. **Pin matching take** puts the reading of your newest saved take of the same vowel chain step there instead, and **Pin another take (exploration)** one of a different step, labelled as an exploration. The caption names the vowel, step and pitch the reference came from, and the line's label names its source and the method that read it. A pinned take whose audio is no longer saved is drawn dashed and labelled **audio unavailable**. The live reading changes with pitch and with the sounds around the vowel as well as with resonance, so compare the same vowel at a similar pitch. The reference is experimental, has no target and no score, lasts until you leave the page, and isn't saved.

## Live numbers are not the saved analysis

The live numbers come from short stretches of sound, so they can update as you speak. The saved analysis looks at the whole recording at once, and can adapt its pitch range and formant settings to your voice. The two can differ, and the saved analysis is what the report in **Recordings** shows.

Live resonance uses a quicker, different method from the saved analysis and reads higher: in the project's own comparison, by about 460 Hz at the median. That is why Practice draws no resonance target band. Use the live resonance gauge to see which way your resonance moves within a take, not to compare it with Studio.

In the browser version, the live numbers are computed in the browser tab. In the installed app, the browser sends the audio to the app's server, which computes them.

## The recap

After **Stop**, the gauges and the exercise list give way to the **Take recap**. On a screen 640 px or wider it spans the page and, once its numbers show, fills the window above the bar at the bottom, and from 1280 px the sidebar keeps its labels, as on every other page:

1. **Play** plays the take, over its waveform. On a phone a line above it names the exercise and the take's length, for example **Free practice take, 1:24**; on a wider screen the bar at the bottom of the window shows that line, with **Not saved yet.**
2. "How close did that sound to the voice you're building?": pick 1 (**Far from it**) to 5 (**Very close**) by ear. Picking a rating shows the numbers at once; with the keyboard, the arrow keys move the choice and **Enter**, **Space** or **Tab** out of the ratings picks it. **Skip to the numbers** shows them without a rating. The rating stays on screen with your choice, and picking another rates the take again. Once you have rated earlier takes of the same exercise, the line under the question gives your last three ratings, for example **You heard your last three takes as 3, 3 and 4.**
3. **The numbers**, put on the page only once you rate or skip:
   - **Pitch**, the take's median pitch, drawn as a dot on a scale with your band and named against it (**inside your band**, **near your band, 5 Hz under**), and a line naming the band: **The median of the take, measured against your band, 165–255 Hz.** in free practice, or **This exercise's target, about 170–190 Hz**.
   - How the median moved since your last take of the same exercise, goal band, anchor and feedback, measured against this take's band (a take in which you changed the feedback mode, for example from Guide to Blind, compares only with takes that changed it the same way), for example **Into your band since last time**, **25 Hz toward your band since last time** or **Inside your band, like last time**. The first such take reads **Your first take with this band.** A contour exercise also compares its time on the contour with your last take.
   - **Time in your band**, the share of voiced time, with the voiced time under it (**of 0:52 voiced time**); with no pitch band, **Voiced time** and the take's length. **On the contour** or **On the target** for a scored exercise other than **Phrase, read a line**. **Resonance** reads **– – – Hz**, **Measured when you save and analyze.**; a resonance exercise shows the live resonance on a scale with the exercise's band instead.
   - **Pitch through the take**: your pitch across the whole take over your band, as tall as the window leaves room for on a wider screen, with the time under it and a sentence such as **Inside your band for most of the take, over it now and then.**
   - For a pitch exercise, the median offset from the target, the spread, the share within tolerance and the scored time ([What the recap says](/docs/exercises#what-the-recap-says)), and for **Constant Pitch** and **Chant** where the next take's target will be, or on your first take the offer of a starting target ([Your first take](/docs/exercises#your-first-take)).

From the moment you press **Stop** until you rate or skip, the screen holds no pitch, resonance or percentage from the take: the live gauges and their spoken readouts are empty. Your band and the exercise's target stay on screen.

Then choose **Save and analyze** or **Discard**, in the bar at the bottom of the window; on a phone they take the place of the tabs. **Save and analyze** turns into the main button once the numbers show; pressing it before you rate saves the take without a rating. Saving runs the full analysis on the recording and keeps your rating with it. A notice at the top of Practice, **Analyzing your take**, shows the step it is on (**Transcribing, step 2 of 4**) with a bar, and **Open in Recordings**. When the analysis finishes it reads **The full reading is ready**, and **Open** shows the take's reading; if the analysis fails, the notice says so, and your practice summary stays saved. The notice stays until you press **Dismiss** or **Start**. **Recordings** lists the take at once, with the step and the bar; open it to see its pitch and time in your band from Practice, which the full reading replaces when the analysis finishes. If the analysis fails, it says why and offers **Try again**. After a reload the take shows in Recordings once its analysis has finished. **Discard** asks first, because the take is kept nowhere else: **Discard the take** deletes it and **Keep it** returns to the recap. When the take was mostly silence (less than 40% of it had voice) or the microphone clipped for more than 2% of it, the recap says so under the player, without the take's share; you can still save it. In the browser version, a take you start while an analysis is running waits until it finishes.

Both versions keep every practice record until you delete it.

Deleting a Practice take in **Recordings** deletes its practice record too. The app remembers the record's id, so a save of the same take that arrives later, from a retry or from recovery, is refused. The delete also removes this browser's unsaved copy of the take, and the unsaved-recordings list no longer offers a take whose record was deleted. The installed app keeps practice records and deleted ids in `practice.db` in the data folder. When it starts, it copies the records and deleted ids an older version left in `practice_records.json` and `practice_deleted_ids.json`. If one of those files cannot be read, the installed app refuses to list, save or delete practice records and names the file; once the file is restored, reloading the page copies it.

Practice keeps an unsaved copy of each take in the browser's site storage until you save or discard it, so a take survives a closed tab. When the browser blocks site storage, the installed app still records and saves takes, and Practice shows **This browser blocks site storage. An unsaved take is lost if the page closes.** The browser version needs site storage for every recording and does not start a take without it.

## Practise safely

The app can't hear strain and can't tell whether a technique is safe for your voice. HNR, CPPS, jitter and shimmer are measurements of the sound, not health checks. Stop if your voice hurts, or if hoarseness doesn't go away, and see a speech-language pathologist or a doctor.

**Warmup, straw hum** is the app's gentle start, and each stage of **Today's session** lasts two or three minutes. If an exercise feels effortful, make it smaller: the **Pitch Glide** cue says "If it feels effortful, shrink the glide."
