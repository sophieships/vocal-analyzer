---
title: Practice
slug: practice
category: how-to
---

# Practice

Practice listens to your microphone and shows your pitch and resonance while you speak. Each take ends with a recap in which you listen back and rate the take by ear before you see its numbers. You can then save the take for a full analysis.

## Record a take

Choose **Free practice** or an exercise ([The exercises](/docs/practice-exercises)) from the card at the top of the page, press **Start**, speak, then press **Stop**. **Space** also starts a take and **Esc** stops it; while a take runs, **Space** never stops it. The take's time starts when you start speaking. The first time, the browser asks for the microphone: choose **Allow** in its prompt. If the microphone is blocked or missing, or a take stops on its own, see [Microphone messages](/docs/troubleshooting#microphone-messages).

**Settings** beside **Start** opens **Take settings**: **Feedback** (below), **Show** to choose the pitch gauge, the resonance gauge or both in free practice, and **Microphone** to choose which microphone this browser uses.

Free practice shows your band from [Set your goal](/docs/goal); with **Tracking only** it shows no band. A scored exercise measures against its own target line, with any profile. In the browser version, exercises, **Today's session** and **Save and analyze** work offline after the app loads. [Where your voice goes](/docs/privacy) says where each version keeps your voice.

## Read a passage

Choose **Phrase, read a line** and use **Previous** and **Next** to move one sentence at a time. For your own text, open **Settings**, then **Analysis defaults**, and set **Reading passage** to **Custom**. Enter up to 500 characters. A blank entry uses the [standard passage](/docs/recording#a-standard-passage). Switching to **Standard** keeps your custom text for next time. Each saved take keeps the passage it used.

Your passage may have fewer examples of some vowels or sibilants such as s and sh. The saved analysis may show measurements for fewer sounds when there are too few examples.

## Today's session

Practice opens in free practice; **Today's session** starts a session of three stages: a warmup (2 minutes), a drill (3 minutes) and **Carryover, say it like you'd say it** (2 minutes). The drill is always **Pitch glide**. The line under the plan says which way it works on your pitch, and never pushes away from your profile. **Resonance target** stays in the exercise list when you want it.

Saving a take moves you to the next stage; discarding it keeps you on the same stage so you can do it again. Press the bar above the exercise to go to another stage or to **Switch to free practice**. The session's progress lasts only while the page is open.

During a take, **Switch to free practice** stops the take and opens its recap. Save or discard it to return to free practice. If you save it, the stage counts toward your session.

## Guide, Glance and Blind

**Feedback** in **Take settings** sets how much you see while you speak, and Practice remembers your choice:

- **Guide** shows everything.
- **Glance** hides the number and dims the gauge, but keeps the band zone at full strength, so you can tell at a look whether you are inside your band. Press and hold the gauge or **Hold to peek**, or hold down **Space**, to see it clearly for a moment.
- **Blind** hides the gauges and says what to listen for.

Every mode asks for your ear rating before showing measurements. **Carryover, say it like you'd say it** always uses Blind.

## The gauges

**Live pitch** shows your pitch as a number above a vertical scale. The dot is your pitch now, at the end of a line through the last 8 seconds, and the hollow ring is your median over the last 4 seconds. Gaps in the line are moments when the pitch was uncertain; they don't count toward any score. Your band is a zone across the scale that fills green while you are inside it. Outside it, the edge you need to reach lights up: amber within a semitone of the band, blue further out. A pitch beyond the scale sits at its end, marked **above the scale** or **below the scale**. In an exercise, the target line and a ribbon around it run through the gauge and fill green while you are on them.

**Resonance (F1–F3)** shows half the distance from F1 to F3 over the last 3 seconds, with a ribbon for how much it varied. It has no band and no score, because the live estimate is rougher than the saved analysis (see the next section).

**Your mark** in **Take settings** draws a gray reference line on the resonance gauge. **Snapshot** freezes the current reading in **Guide**. On an upright phone, tap the gear beside **Stop** during the take. **Pin matching take** uses your newest saved take of the same vowel chain step. The live reading moves with pitch and with the sounds around the vowel as well as with resonance, so compare the same vowel at a similar pitch. The reference is experimental, lasts until you leave the page and isn't saved.

While recording with the **Resonance** gauge in **Guide**, choose **Calibrate vowel** in **Your mark**. Hold the vowel and glide gently in pitch for about a second, then choose **Lock vowel baseline**. Repeat the same vowel at a similar pitch. **Vowel shift** shows a percentage relative to your glide. A change in pitch alone can move the number, so listen to both sounds before judging whether one sounds brighter or darker. **Clear vowel** removes the baseline.

## Live numbers are not the saved analysis

The live numbers come from short stretches of sound, so they can update as you speak. The saved analysis looks at the whole recording at once, and can adapt its pitch range and formant settings to your voice. The two can differ, and the saved analysis is what the reading in **Recordings** shows.

Live resonance uses a quicker, experimental method that differs from the saved analysis and can read well above or below it, especially on narrow formants or higher pitch. That is why Practice marks it **Experimental** and draws no resonance band. Rely on the saved reading in **Recordings** when you want to track resonance changes.

In the browser version, the live numbers are computed in the browser tab. In the installed app, the browser sends the audio to the app's server, which computes them.

## The recap

In Blind, you can pick a saved Practice take as a personal reference and press
**Compare by ear**. Play **Clip A** and **Clip B**. The order is random, and
the player matches their levels when possible. If it says **Original levels**,
one may sound louder. Choose the clip that sounded closer to your goal or
**About the same**. Your choice is final for this recap. You’ll see which was
your new take, then you can rate it as usual. **Skip comparison** returns to
the rating without identifying the clips.

After **Stop**, the **Take recap** takes the gauges' place:

1. **Play** plays the take.
2. "How close did that sound to the voice you're building?": rate it from 1 (**Far from it**) to 5 (**Very close**) by ear, or press **Skip to the numbers**. In **Blind**, your choice is final once the numbers appear. Once you have rated earlier takes of the same exercise, the line under the question gives your last three ratings.
3. The numbers appear only once you rate or skip, so that you listen first. **Pitch** is the take's median against your band, with how it moved since your last take with the same exercise, band, starting target and feedback. **Time in your band** is the share of voiced time inside your band, and **Pitch through the take** draws your pitch across the take. A pitch exercise adds the lines in [What the recap says](/docs/exercises#what-the-recap-says). The [darker and brighter exercise](/docs/practice-exercises#same-pitch-darker-then-brighter) also shows each part’s live resonance. The full reading measures resonance when you save.

Then choose **Save and analyze** or **Discard**:

- **Save and analyze** runs the full analysis, adds the take to **Recordings** at once and keeps your rating with it.
- **When analysis finishes**, Practice's notice shows the take's **Resonance (F1–F3)** in your chosen unit, how much voiced speech it measured (or dashes if there was too little voice), a player for the saved recording (**No audio** if audio wasn't kept) and **Open in Recordings**. Playback stops when you leave Practice, dismiss the card or press **Start**. An analysis that finishes while you record the next take doesn't interrupt Practice.
- **Discard** asks first, because an unsaved take is kept nowhere else. If the take was mostly silence or the microphone clipped, the recap notes that under the player; you can still save it.

Until you save or discard a take, Practice keeps a copy of it in the browser, so it survives a closed tab: the next time the app opens, a notice offers it with **Save and analyze**, **Download** and **Discard**. **Discard** there shows **Undo** for 8 seconds; the take is deleted when that ends or when you leave the page. If the browser blocks site storage, the installed app warns that an unsaved take is lost if the page closes, and the browser version doesn't start a take.

### Pitch movement and sibilants

After rating or skipping, look for **Pitch range** and the span of the middle
half of your pitch. Both use pitch readings from the whole take. The range
leaves out the lowest and highest 5% of those readings.

Try a sentence with several “s” sounds and listen for their
brightness. The centroid tells you where the detected sound energy is centered
in Hz. The time beside it tells you how much of that sound was detected.
Practice uses the stretch of up to two seconds with the most sibilant sound.
A clear, sustained “s” can register even without a pitch reading.

## Practice safely

The app can't hear strain and can't tell whether a technique is safe for your voice. HNR, CPPS, jitter and shimmer are measurements of the sound, not health checks. Stop if your voice hurts, or if hoarseness doesn't go away, and see a speech-language pathologist or a doctor.

**Warmup, straw hum** is the app's gentle start, and each stage of **Today's session** lasts two or three minutes. If an exercise takes effort, make it smaller: the **Pitch glide** cue says "If it takes effort, make the glide smaller."
