---
title: Practise
slug: practice
category: how-to
---

# Practise

Practice listens to your microphone and shows your pitch and resonance while you speak. Each take ends with a recap in which you listen back and rate the take by ear before you see its numbers. You can then save the take for a full analysis.

## Record a take

Practice uses the goal you chose in the first-time setup, or **Tracking only (no target)** if you skipped it, in which case it shows no target band. To change your goal later, use Settings ([Set your goal](/docs/goal)).

Choose **Free practice** or an exercise from the card at the top of the page, press **Start**, speak, then press **Stop**. The **Space** key also starts a take and **Esc** stops it. While a take runs, **Space** never stops it. The first time, Practice says why it needs the microphone: choose **Allow microphone**, then **Allow** in the browser's own prompt. **Not now** leaves Practice as it was. Once the site may use the microphone, **Microphone** under the gauge names it; with two or more microphones it is a menu, and this browser remembers the one you choose. The bar under it shows the input level while no take is running. In the browser version, the analysis runtime has to be downloaded once before the first take; the app offers the download. In free practice, the pitch gauge shows the pitch target band from [Set your goal](/docs/goal).

Above the gauge, the target line gives your pitch band and where it comes from: your goal profile, named only while Practice's gender coding is on, or **Your custom band**. **Edit** opens Settings, and the **?** explains the measure. The line shows while a pitch gauge does; the **Live gauges** chip under the gauge chooses **Pitch**, **Resonance** or **Both**.

The take's time starts with your voice: after **Start** the gauge reads **Ready when you are** until you speak, and the audio from **Start** on is kept. On a phone, **Start** is the circle in the middle of the tab bar. While a take runs, a bar with the take's time, **Stop**, the input level and **Recording** takes the tab bar's place, and the header shows the exercise and the feedback mode, which you can change there. In Guide the bar also counts the time inside your band (**0:12 inside your band**).

## Hear the target

In the browser version, and in the installed app with the optional speech synthesizer, the panel beside the gauges has **Hear the target**. Choose **ah**, **ee** or **oo** and play a short synthetic vowel at the middle of your pitch target band, with the resonance at the middle of your resonance target band. It is a sketch of your target bands, not a voice to imitate exactly. It needs both bands, so it doesn't appear with **Tracking only (no target)**. It can't play during a take, so it never sounds into the microphone: from **Start** until the take has ended, it reads **Stop the take first**. In the browser version the sound is made by the analysis runtime, so on a device without it the first vowel you choose asks before downloading it.

## The exercises

| Exercise | What you do | Scored |
|---|---|---|
| **Warmup — straw hum** | Hum easily through a straw, or on "mmm". | Yes, against a wide band; no target line is drawn |
| **Constant Pitch** | Hold a steady pitch near your recent median. | Yes |
| **Pitch Glide** | Glide across your recent comfortable pitch span. | Yes |
| **Pitch Stair** | Step between low, middle and high targets. | Yes |
| **Chant** | Chant on one note, close to your recent pitch. | Yes |
| **Intonation Arc** | Follow a small rise and fall, like a question. | Yes |
| **Resonance Target** | Explore your live resonance. | No |
| **Phrase — read a line** | Read a short line aloud. | Yes, on the target band; no target line is scored |
| **Carryover — say it like you'd say it** | Speak freely, as in conversation, with the gauges hidden. | Yes, reviewed in the recap |

The pitch targets come from your own recent analyzed recordings: their median pitch and their pitch range. Until you have analyzed recordings, the exercises start from fixed values. After a **Constant Pitch** or **Chant** take, the target can step toward your goal band for the next take ([How the target steps](/docs/exercises#how-the-target-steps)). Each exercise's target line lasts 8–10 seconds and repeats while you keep going.

The **Focus** card under the exercise gives a cue for how to do it. For **Pitch Glide**, **Resonance Target** and **Phrase — read a line**, the cue follows your base profile in [Set your goal](/docs/goal): it asks for a higher pitch or a brighter sound for the feminine profile, a lower pitch or a warmer, darker sound for the masculine profile, and is neutral for tracking only. For the androgynous profile it points toward the band from whichever side your recent recordings are on, and is neutral when they are inside the band or you have none yet. With the masculine profile, or the androgynous profile when your recent pitch is above the band, **Pitch Glide** runs from high to low. **Phrase — read a line** doesn't supply a line; you can read the [standard passage](/docs/recording#a-standard-passage).

**Scored** means the app checks, moment by moment, whether your live pitch is close enough to the exercise's target line, and reports the share of time that was as **exercise adherence**. **Phrase — read a line** has no exercise adherence: it reports the share of time your pitch was in the target band, which runs from its lowest target minus its tolerance to its highest target plus its tolerance. Close enough is measured in cents, a musical distance that means the same at any pitch ([Cents tolerance](/docs/exercises#cents-tolerance)). Moments without voice, and moments where the pitch is uncertain, are not counted. When the low and high targets of **Pitch Stair**, **Pitch Glide** or **Intonation Arc** sit so close that one steady pitch would fit them all, the exercise still runs but reads "steps too close to score" instead of an adherence percentage. For the scored drills, a strip under the gauges draws your live pitch over the target line in Guide and Glance; for **Phrase — read a line** it draws your live pitch over the target band.

**Resonance Target** is not scored, because the live resonance estimate is not calibrated against the saved analysis (see [Live numbers are not the saved analysis](#live-numbers-are-not-the-saved-analysis)).

### Vowel chains

**Resonance Target** has **Vowel chains** in the panel beside the gauges. Choose a vowel (**ee** as in see, **eh** as in bed, **ay** as in day, **ah** as in father, **oh** as in go, **oo** as in too), one of its two chains, and a step with **Less complex** and **More complex**. Each chain has five steps: the first is one word with the vowel, and each later step adds words around it, up to a short sentence. The vowels follow General American English; the **ah** chains have no r after the vowel, because an r changes the live resonance reading. Chant each step on one note first, then say it naturally.

The step's text appears above the gauges. The sounds around the target word change the reading, so compare readings of the same step. From **Start** until the take is saved or discarded, the chain controls are locked and the take keeps the vowel, chain and step it started on. A saved take records them, and so does a take you recover after reloading the page.

## Today's session

Practice opens in free practice. **Today's session** starts a four-stage plan: a warmup (2 minutes), a drill (3 minutes), **Phrase — read a line** (2 minutes) and **Carryover — say it like you'd say it** (2 minutes). The drill is the one for whichever of pitch and resonance your recent recordings are furthest from your target band on, measured as a share of the band edge: **Resonance Target** for resonance, **Pitch Glide** for pitch. Until you have analyzed recordings, and with the tracking-only profile, the drill is **Pitch Glide**. The line under the plan says which way the plan works, and never pushes away from your profile.

Saving a take moves you to the next stage; discarding it keeps you on the same stage so you can do it again. The arrows go back to an earlier stage, and **exit to free practice** leaves the plan; choosing another exercise leaves it too. The plan's progress is not kept after you leave the page.

## Guide, Glance and Blind

The **Feedback** control sets how much you see while you speak:

- **Guide** shows everything.
- **Glance** hides the number and the words above the gauge and dims the line and the dot, but keeps the band zone at full strength, so you can still tell at a look whether you are inside your band. To see the gauge clearly for a moment, press and hold it or **Hold to peek** under it, hold down **Space**, or move the mouse over it; it dims again when you let go.
- **Blind** hides the gauges and shows "Just you and your ear." with what to listen for. The take's time, input level and **Recording** stay visible.

Practice remembers the mode you chose.

The app keeps scoring in every mode, so the recap is the same whichever you choose. **Carryover — say it like you'd say it** always uses Blind.

## The gauges

- **Live pitch:** your pitch as a large number above a vertical scale, higher pitch higher. The number changes at most five times a second, and only when your pitch moves by 2 Hz or more, so it stays readable. The dot is your pitch now, at the right-hand end of the last 8 seconds' line; the hollow ring is your median over the last 4 seconds. Gaps in the line mark moments where the pitch was uncertain; those moments don't count towards any score. While you are silent the dot turns hollow and the number and words above the scale fade, keeping your last reading. In an exercise with a target line, the line and a shaded ribbon around it run through the gauge and fill green while you are on them, and your dot moves to 62% of the width so the next 3 seconds of the line show ahead of it and the last 5 seconds behind it. Your target band is a zone across the scale that fills green while you are inside it. Outside it, the edge you need to reach lights up: amber within a semitone of the band (about 9 Hz under a 165 Hz edge, 15 Hz over a 255 Hz edge), blue further out. The scale spans your band plus one band width on each side and holds still for the whole take; a pitch beyond it sits at the end of the scale, keeps its number and is marked **above the scale** or **below the scale**. While Practice's gender coding is on, a thin strip at the left edge shades the reference ranges in three greys, with **masculine**, **androgynous** and **feminine** beside them before a take, and the line under the gauge says **Reference ranges — an overlay you turned on, not a verdict.** Live resonance has no reference ranges.
- **Live resonance · dispersion:** your formant dispersion over the last 3 seconds, with a shaded ribbon showing how much it varied. It reads **Stabilizing…** until it has heard enough voiced sound. It has no target band and no score, and says so: **Live resonance is a rougher estimate, so it has no band.** With **Both** on a wide screen, pitch takes two thirds of the width.
- **Phone held sideways:** while a take runs, the gauge fills the height of the screen with the number in a strip above it, the take's time, **Stop** and the input level sit in a column on the right, and the line shows the last 12 seconds.
- **Live snapshot reference:** under the resonance gauge, **Snapshot** freezes the current reading as a grey line across the resonance scale, with a grey band over how much it varied. **Pin matching take** puts the reading of your newest saved take of the same vowel chain step there instead, and **Pin another take (exploration)** one of a different step, labelled as an exploration. The caption names the vowel, step and pitch the reference came from, and the line's label names its source and the method that read it. A pinned take whose audio is no longer saved is drawn dashed and labelled **audio unavailable**. The live reading changes with pitch and with the sounds around the vowel as well as with resonance, so compare the same vowel at a similar pitch. The reference is experimental, has no target and no score, lasts until you leave the page, and isn't saved.

## Live numbers are not the saved analysis

The live numbers come from short stretches of sound, so they can update as you speak. The saved analysis looks at the whole recording at once, and can adapt its pitch range and formant settings to your voice. The two can differ, and the saved analysis is what Studio shows.

Live resonance uses a quicker, different method from the saved analysis and reads higher: in the project's own comparison, by about 460 Hz at the median. That is why Practice draws no resonance target band. Use the live resonance gauge to see which way your resonance moves within a take, not to compare it with Studio.

In the browser version, the live numbers are computed in the browser tab. In the installed app, the browser sends the audio to the app's server, which computes them.

## The recap

After **Stop**, the gauges are replaced by the **Take recap**:

1. A line naming the exercise and the take's length, for example **Free practice take, 1:24**.
2. **Listen back first**: **Play** plays the take, over its waveform.
3. "How close did that sound to the voice you're building?": pick 1 (**Far from it**) to 5 (**Very close**) by ear. Picking a rating shows the numbers at once; with the keyboard, the arrow keys move the choice and **Enter**, **Space** or **Tab** out of the ratings picks it. **Skip to the numbers** shows them without a rating.
4. **The numbers**, put on the page only once you rate or skip:
   - **Your ear: 4 of 5. You heard your last three takes as 3, 3 and 4.**, the ratings of your earlier takes of the same exercise. **Change** rates the take again; after a skip the line reads **You skipped the rating.** with **Rate it**.
   - The median pitch, drawn as a dot on a scale with your band and named against it (**inside your band**, **near your band, 5 Hz under**), and a line naming the band: **Goal band, 165–255 Hz** in free practice, or **This exercise's target, about 170–190 Hz**.
   - **Time in your band** (the share of voiced time), **On the contour** or **On the target** for a scored exercise other than **Phrase — read a line**, **Resonance** (the live estimate, which has no band outside a resonance exercise), and **Voiced time**.
   - How the take compares with your recent takes of the same exercise, goal band, anchor and feedback, for example **7 points more time in your band than your recent 61 %**.
   - For a pitch exercise, the median offset from the target, the spread, the share within tolerance and the scored time ([What the recap says](/docs/exercises#what-the-recap-says)), and for **Constant Pitch** and **Chant** where the next take's target will be, or on your first take the offer of a starting target ([Your first take](/docs/exercises#your-first-take)).

From the moment you press **Stop** until you rate or skip, the screen holds no pitch, resonance or percentage from the take: the live gauges and their spoken readouts are empty. Your band and the exercise's target stay on screen.

Then choose **Save and analyze** or **Discard**. **Save and analyze** turns into the main button once the numbers show; pressing it before you rate saves the take without a rating. Saving runs the full analysis on the recording and keeps your rating with it; the take then appears in Studio's library and on Home. **Discard** asks first, because the take is kept nowhere else: **Discard the take** deletes it and **Keep it** returns to the recap. When the take was mostly silence (less than 40% of it had voice) or the microphone clipped for more than 2% of it, the recap says so under the take's line, without the take's share; you can still save it. In the browser version, a take you start while an analysis is running waits until it finishes.

Both versions keep every practice record until you delete it.

When you delete a practice record on Home, the app remembers its id, so a save of the same take that arrives later, from a retry or from recovery, is refused. The delete also removes this browser's unsaved copy of the take, and the unsaved-recordings list no longer offers a take whose record was deleted. The installed app keeps practice records and deleted ids in `practice.db` in the data folder. When it starts, it copies the records and deleted ids an older version left in `practice_records.json` and `practice_deleted_ids.json`. If one of those files cannot be read, the installed app refuses to list, save or delete practice records and names the file; once the file is restored, reloading the page copies it.

Practice keeps an unsaved copy of each take in the browser's site storage until you save or discard it, so a take survives a closed tab. When the browser blocks site storage, the installed app still records and saves takes, and Practice shows **This browser blocks site storage. An unsaved take is lost if the page closes.** The browser version needs site storage for every recording and does not start a take without it.

## Microphone messages

| Message | What to do |
|---|---|
| **The microphone is blocked for this site** | The page lists the steps for your browser; **Steps for another browser** shows them for Chrome or Edge, Firefox and Safari. Allow the microphone, then press **Try again**. **Upload a recording instead** opens Studio. |
| **No microphone was found.** | Connect a microphone, then press **Try again**. |
| **No voice was heard in this take** | Nothing was kept. Check which microphone **Microphone** under the gauge names, then press **Try again**. |
| **Microphone capture requires a secure context.** | Open the app at an `https://` address. The installed app also works at `localhost`. |
| **This browser does not support AudioWorklet.** (or AudioContext, or **This browser does not expose microphone capture.**) | Use a current version of Chrome, Edge, Firefox or Safari. Uploading files still works. |
| **Recording stopped when the tab became inactive.** | Keep the tab in front while you record. The take so far is kept: **Review the take** opens its recap, or **Discard** it. |
| **The selected microphone disconnected.**, **Microphone access ended.** or **Audio capture was interrupted.** | The take so far is kept: **Review the take** opens its recap, or **Discard** it. Reconnect or reselect the microphone before the next take. |
| **Microphone capture fell behind.** or **Microphone recording lost samples.** | Close other busy apps and keep takes short. |

When a take stops early, the message ends with **Saving the recorded take...** or **The interrupted recording was not saved.**

A take is written to this browser's storage as you record it: every live take in the browser version, and each Practice take in the installed app. If the tab closes or crashes during a take, the app lists it the next time you open it, with **Save and analyze**, **Download** and **Discard**. In the installed app, the browser treats `localhost` and `127.0.0.1` as different sites, so microphone permission has to be given to the one you use. More fixes are on [Troubleshooting](/docs/troubleshooting).

## Practise safely

The app can't hear strain and can't tell whether a technique is safe for your voice. HNR, CPPS, jitter and shimmer are measurements of the sound, not health checks. Stop if your voice hurts, or if hoarseness doesn't go away, and see a speech-language pathologist or a doctor.

**Warmup — straw hum** is the app's gentle start, and each stage of **Today's session** lasts two or three minutes. If an exercise feels effortful, make it smaller: the **Pitch Glide** cue says "If it feels effortful, shrink the glide."
