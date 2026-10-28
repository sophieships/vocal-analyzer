---
title: What's new
slug: whats-new
category: reference
---

# What's new

Changes that affect what you see or what you can compare, newest first.

## October 2026

- On a phone held sideways, Practice's running take puts the gauge at full height beside a column with the time, **Stop** and the input level, and the line shows the last 12 seconds. In Glance, press and hold the gauge or **Hold to peek**, or hold down **Space**, to see it clearly for a moment; while a take runs, **Space** never stops it. The live number changes at most five times a second and only for a move of 2 Hz or more. With Practice's gender coding on, the pitch gauge shades the reference ranges in a strip at its left edge ([Practise](/docs/practice#the-gauges)).
- Practice explains the microphone before the browser asks for it, with **Allow microphone** and **Not now**. **Microphone** under the gauge names the microphone in use, lets you choose another when there are two or more, and shows the input level while no take runs. When the browser blocks the microphone, the gauge's place holds the steps to allow it in your browser and **Upload a recording instead**; with no microphone, Practice says so. In both cases the circle reads **Try again**. A take that stops because the microphone disconnected or the tab went inactive keeps what was recorded: **Review the take** opens its recap, or **Discard** it; on a phone the two buttons replace the tab bar. A take that heard no voice now ends with **No voice was heard in this take** instead of an empty recap ([Practise](/docs/practice#microphone-messages)).
- Practice is rebuilt around the live gauge. Exercises are chosen from the card at the top, the target line above the gauge gives your pitch band and where it comes from, and **Live gauges** (**Pitch**, **Resonance**, **Both**) and the remembered **Feedback** mode sit under the gauge. The number is larger (96 px on a phone, 128 px on a computer), its words change only once a state has held for 150 ms, and while you are silent the number and words fade and keep your last reading. The take's time starts with your voice. On a phone, **Start** is the tab bar's centre circle, and while a take runs a bar with the time, **Stop**, the input level and **Recording** replaces the tab bar; in Guide it counts the time inside your band. **Space** starts a take and **Esc** stops it. Glance hides the number and its words. A target line's ribbon now runs through the gauge itself. The **This session** figures and the **Live pitch trace** under the gauges are gone; the gauge draws the last 8 seconds. Live resonance says **Live resonance is a rougher estimate, so it has no band.** See [Practise](/docs/practice).
- A Studio report opens with one sentence about every measurement that has a band, the same sentence Home uses, then a scale each for pitch, resonance and expressiveness. **Reference ranges** replaces the **Gender coding · on** switch and the perception spectrum, and **Everything measured** replaces **All metrics**: a button per family opens it. On a wide screen the library stays beside the report ([Your first result](/docs/first-result#the-reading)).
- The first time you open the app, a four-step setup replaces Practice's goal question: choose a starting point, see how a band reads (with the **Gender coding** switch), read where your voice is kept, then **Practise live** or **Analyze a recording**. **Skip setup** starts you on tracking only and opens Home. Settings' **Run first-time setup again**, under **Your profile and bands**, opens it again ([Set your goal](/docs/goal)).
- Settings' **Display** section has a **Gender coding** switch with a preview of your last recording, and the same switch for Home, Studio and Practice under **On each page**. Changing the default no longer resets a page you set on its own; such a page offers **Follow the setting above**. **Resonance unit** reads **Hz** or **cm**, **Default timeline zoom** is now **Timeline opens at**, and **Appearance** chooses **System**, **Dark** or **Light**, kept in step with the header's theme button ([Gender coding](/docs/goal#gender-coding), [Timeline and appearance](/docs/goal#timeline-and-appearance)).
- On a computer, Settings shows **How it reads on Home** beside your band editors: Home's three standings for your last recording, redrawn as you edit a band.
- Settings groups everything after your profile and bands into sections: **Display**, **Analysis defaults** (with **Transcription** and **Speaker references** in the installed app), **Storage and backup** and **Analysis runtime** (browser version), **Remote access** (installed app), and **Layout and setup** (the practice reminder and the layout reset), then **Help** and **Benchmarks**. On a phone each section is a row that names its current values and opens in place; on a computer an index beside the sections jumps to each one.
- Studio shows an older report against your current profile and bands, as Home, Compare and Practice do. The line under the headline names your current profile, and **Re-present with current profile** is gone ([Your older recordings](/docs/goal#your-older-recordings)).
- From the moment you press **Stop** until you rate the take or skip the rating, Practice shows no pitch, resonance or percentage from the take: the live gauges, their spoken readouts and the figures beside the recap are empty instead of blurred, so a screen reader cannot read them either. The note about a mostly silent or clipped take no longer gives the take's share.
- On your first **Constant Pitch** or **Chant** take, the recap offers **Use 120 Hz as my starting target** (with the pitch you centred on) or **Keep the default 180 Hz**, once you rate or skip the rating. Accepting saves it at once, whether you then save or discard the take.
- The installed app exports a backup in the browser version's format and restores a backup from either version, with a preview of what it adds and replaces and an undo, through its API (its data guide has the commands). A restore adds what the app doesn't have and never replaces a recording.
- Recordings that use the reduced-order formant retry show their **PVQD perception** ratings (severity, roughness, breathiness and strain) marked **Experimental**, instead of under **Not measured**. No recording measured that way has a listener rating yet ([PVQD perception](/docs/quality#pvqd-perception)).
- Formant tracking recovers F2 and F3 on strongly tilted front vowels.
- Practice's live gauges are vertical scales: higher pitch draws higher, your target band is a zone across the scale that fills while you are inside it, and the edge to reach lights up when you are outside. The scale spans your band plus one band width on each side and holds still for the whole take; a value beyond it sits at the end of the scale, keeps its number and is marked **above the scale** or **below the scale**. The live snapshot reference is a grey line on the resonance scale, labelled with where it came from.
- Practice's take recap draws the median pitch and the median live resonance as a dot on a scale with your band, with the same words Studio and Home use. The scale spans your band plus one band width on each side; a value beyond it sits at the end of the scale and keeps its number, marked **above the scale** or **below the scale**. Live resonance shows **no band: live resonance is a rougher estimate** outside a resonance exercise.
- The installed app keeps every practice record until you delete it; it used to keep the newest 500. Practice records move to `practice.db` in the data folder, and the app copies the older practice files into it when it starts.
- Deleting a practice record on Home also removes the browser's unsaved copy of its take, and the unsaved-recordings list no longer offers a take whose record was deleted. In the browser version, an interrupted Practice take and an interrupted recording are each offered once.
- When the browser blocks site storage, the installed app's Practice still records and saves takes and says **This browser blocks site storage. An unsaved take is lost if the page closes.**
- Pitch exercises are scored in cents, so each tolerance is the same musical distance at any pitch ([How exercises are scored](/docs/exercises)). The recap for a pitch exercise shows the median offset, the spread, the share within tolerance and the scored time.
- After a **Constant Pitch** or **Chant** take, the recap can propose a target half a semitone closer to your goal band, saved when you save the take. Your first take can set a practice anchor from the pitch you centred on.
- Home counts takes made under a different goal band or anchor as separate practice sessions.
- Recordings analyzed before September 19 no longer show **Residual H1\* (experimental)**. The app stopped computing it then, and its numbers weren't comparable with current ones.
- In Practice's take recap, picking a self-rating only selects it. **Show results** shows the numbers and **Skip rating** shows them without a rating; either one locks the rating. The headline's band percentage, the **This session** figures, duration, voiced time and input level beside the recap, and the **Live pitch trace** now also wait for the numbers.
- **Phrase — read a line** is scored on the target band only. A steady voice no longer scores as following its rise and fall: the recap shows pitch in the target band and no exercise adherence, and the strip draws the band in place of the target line. A Phrase recap compares the take only with Phrase takes from after this change.
- Studio, Home and Practice describe a value against its band the same way: **inside your band**, **at the edge of your band**, **near your band, 9 Hz under** or **46 Hz under your band**. Near means within one semitone of a pitch band and half a semitone of a resonance or expressiveness band. Only a value beyond the near zone is highlighted. Practice's live pitch arc uses the same near zone instead of a fixed 12 Hz.
- Settings notes when a band you set is narrower than one semitone; you can still save it.
- The user guide is rewritten around the questions people ask, with every cited study checked and listed on [Sources](/docs/sources).
- Studio shows a **Recording quality** note under the key numbers when a recording is noisy, clipped or below 16 kHz, or when a high pitch makes resonance approximate.
- **PVQD perception** is listed under **Not measured** with its reason, instead of disappearing.
- The sibilant detector no longer counts background hiss as /s/, so noisy recordings report fewer sibilants. **Re-analyze** an older take to compare its sibilant numbers with a new one.

## September 2026

- **The browser version.** The app runs in a web page: analysis happens in your browser, after a one-time download of the analysis runtime, and recordings stay in that browser. Settings has **Export backup** and **Import backup**, and shows how much storage the app uses.
- The browser version analyzes up to 2 minutes of a recording and offers to keep the first 2 minutes of a longer one. Practice takes stop at 2 minutes.
- A live take interrupted by a closed or crashed tab is offered back the next time you open the app.
- Opening a saved report asks before it downloads the analysis runtime.
- **Resonance changed.** The formant ceiling search now rejects formant tracks that can't be right, such as one that skipped a formant. Some recordings get different resonance numbers. Takes analyzed before and after are marked: Home's chart reads **Resonance measurement corrected** and Compare shows **Method changed**. **Re-analyze** an older take to compare it.
- Sibilant numbers and per-vowel formants can differ slightly from earlier takes, after a fix that makes them identical on every computer and in the browser.
- Each saved result records which version of each measurement method produced it, and Compare and Home's chart mark only the numbers whose method changed.
- Studio says **at the edge of your target band** when your pitch or expressiveness is too close to a band edge to place on either side.
- **Pitch range**, **Formant mode** and **Sibilant analysis** moved to Settings → **Analysis defaults**.
- On phones, Studio's library and report are separate pages, and Practice shows the gauge first with one Start/Stop button.
- Practice no longer draws a target band on live resonance, because the live estimate reads higher than the saved analysis.
- Practice's **Save and analyze** shows whether the saved take's analysis is still running.
- **PVQD perception** is computed again for new recordings, by a model retrained on the current voice-quality measurements.

## July 2026

- **Compare · A / B** can draw both takes' contours on one timeline.
- Expressiveness has a target band that you can edit in Settings.
- A failed analysis stays in the library under **Needs attention**, where you can retry or delete it.
