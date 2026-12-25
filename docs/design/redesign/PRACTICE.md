# Practice — core rules

Core interaction, gauge, contour, guided-session, and recap rules for Practice (`#practice`). Screen-by-screen layouts live in [Practice screens](PRACTICE-SCREENS.md), component states in [Practice components](PRACTICE-COMPONENTS.md), resonance cues and the saved-take card in [Practice resonance](PRACTICE-RESONANCE.md), and rollout tracking in [Practice implementation](PRACTICE-IMPLEMENTATION.md).

## Rules

Code comments cite these as `PRACTICE.md decision N`, so keep the numbers when you edit the list.

1. **Vertical live gauge:** Pitch rises upward. Light mode places the gauge on a `surface.1` bed (16 px radius) with a 1.5 px `status.in.ink` in-zone edge.
2. **Unified trace and gauge:** Time runs left to right over the last 8 s (`Now` sits at 86% width in free practice, or 62% in contour exercises to preview the next 3 s). Outside the band, a 3 px connector links the marker to the nearest edge.
3. **Readout and anti-flicker rules:** Numeric readout sits above the plot (96 px phone, 128 px desktop, tabular figures) beside a 38 px status pill (`"inside your band"`, `"near your band, 8 Hz under"`, `"46 Hz under your band"`, 160 ms background cross-fade; 30 px compact in landscape Both).
   - Marker and trace update at the packet rate (~20 ms).
   - Displayed number updates at most every 200 ms and only on moves ≥ 2 Hz (canonical Hz, even when displaying cm).
   - Pill and zone fill change only after a state holds for 150 ms; pill text always matches the displayed number.
   - Unvoiced frames draw a hollow marker and dim the readout/pill to 40% without dropping to `0`.
4. **Band:** The active band renders as a full-width zone that fills sage while inside; outside the band, the nearest edge highlights as a 4 px line (stone when near, dusk when outside) so direction reads at arm's length.
5. **Glance mode:** Hides the number and pill and dims trace/marker/ticks to 30% while keeping zone fill and edge full-strength. Press and hold the gauge (touch) or hover / hold `Space` (desktop) to peek; during a take, `"Hold to peek"` names the affordance.
6. **Voice-started clock:** Pressing **Start** arms the take (`"Ready when you are"`); the first voiced frame starts the clock and exercise contour. Audio is recorded from Start onward.
7. **Start/Stop transport:** At Idle, Start sits below the gauge and stays in view, above the tab bar on a phone; from Start until the recap resolves, the transport docks in place of the phone tab bar (or at the bottom of the desktop viewport), showing the 72 px Stop circle while running. `Space` starts (when idle) and peeks (in Glance while running); `Esc` stops. While running, the exercise name is a non-interactive header label; feedback mode is the sole header control.
   - **Sidebar behavior (≥ 640 px):** The sidebar collapses to its icon rail while a take is running (from **Start** until **Stop**); the recap keeps the sidebar expanded ([App shell §6](DESIGN-SHELL.md)).
8. **Running duration:** Guide displays growing in-band duration (`"0:58 inside your band"`, never a running percentage); Glance and Blind show `"Recording"`. Percentages wait for the recap.
9. **Landscape phone:** Gauge fills left height, readout sits in a top strip, transport forms a right vertical rail with Stop centered, window widens to 12 s, and the header hides while running.
10. **Live resonance (`Resonance (F1–F3)`):** Displayed with no band, no status color, and excluded from time-in-band. Draws a 3 s voiced rolling median with a soft straw spread ribbon, captioned once: `"Live resonance is a rougher estimate, so it has no band."` In Both mode at ≥ 900 px, pitch takes two thirds of width and resonance one third.
11. **Recap order (listen → rate → numbers):**
    - Before rating, **Play** is the sole filled primary action and **Save and analyze** is Secondary; no numbers appear (`"Rate it by ear before you see the numbers."`, with quiet `"Skip to the numbers"`).
    - Rating highlights the selected option raised (`surface.2` + 2 px `text.1` ring), reveals the numbers and last three ear ratings (`"You heard your last three takes as 3, 3 and 4."`), and promotes **Save and analyze** to Primary. In Blind, revealing the numbers locks the rating for that take. Skip or Save without a rating leaves it unrated.
    - Discarding an unsaved, undownloaded take asks first via Confirm sheet (`"Keep it"` / `"Discard the take"`).
12. **Guided sessions:** Three stages (`warmup`, `drill`, `carryover`, per [Practice implementation](PRACTICE-IMPLEMENTATION.md)) rendered as a static header stepper (done in ink, current in `text.3`, upcoming in `surface.2`, neutral check markers; time shows as `"0:48 of 2:00"`). Tapping the stepper opens the session sheet (`"Switch to free practice"`). Carryover locks Blind (`"Blind for this stage"`). **Only Save advances** to the next stage; Discard keeps the current stage.
13. **Blind mode:** Opens with `"Just you and your ear."` above a `"Listen for"` card with the exercise's cue, or `"Where the sound sits, and whether it feels easy"` when it has none. Uses only the transport input level and `"Recording"`.

## Blind listening comparison

Before the ear rating, a Blind recap with audio offers **Compare by ear**.
The learner chooses a saved Practice take as a personal reference, newest first.
Speaker enrollments contain embeddings and cannot supply audio. During the trial,
hide the ordinary player and rating. Assign the reference to Clip A or Clip B
at random once per take. Match whole-clip RMS across channels by attenuation,
keeping both peaks at or below 0.98. If the matched RMS would fall below
−55 dBFS or decoding fails, play both at original levels with a volume warning.
Keep focus on the selected Play button during playback.

After both clips finish, accept Clip A, Clip B or About the same. Lock that
choice and identify the clips. The choice lasts only for this recap. Skipping
the trial leaves the identities hidden. Restore the regular ear rating before
revealing any measurements. Leaving or resolving the recap stops playback.
Leaving Practice before starting the comparison preserves the offer.

## Blind ear ratings

After a Blind rating is stored, the rating caption can show agreement with pitch
on earlier saved takes. Skip omits this caption. The same summary appears on
[Progress](PROGRESS.md#blind-ear-ratings) within the selected date range.

Use only saved Blind takes with a rating from 1 to 5 and a measured pitch outcome.
Exclude mixed feedback, unscored contours and resonance exercises. Use exercise
adherence when available and time in the band for band-only or free practice.
Compare consecutive eligible takes within each matching take context, exercise,
band and outcome type. Older records without a context compare only with other
such records by exercise and band.

Count a match when the higher rating goes with a greater share of time on pitch.
Omit equal ratings and pitch shares within one percentage point of each other
(“About the same”). Order comparisons across tasks by the newer take in each
pair. Show the latest three, then the preceding three when available. Fewer
than three comparisons show nothing.
The rating concerns the whole voice, so the count describes association only.

## Same pitch, darker then brighter

Each take starts at **A · Darker**. Say “ah”, press **Switch to B**, then repeat
the vowel on the same note with a brighter sound. Both parts use the same
feedback choice. The switch records a segment boundary on the capture clock.
Focus moves to the B instruction so holding Enter cannot stop the take.
Stop ends the take from either part.

A drill can pair one primary cue with one optional guardrail. This drill uses
only **Resonance (F1–F3)**, with no score, band or snapshot, at every width.
It leaves the saved free practice layout unchanged. In Guide and Glance,
part A shows **Pitch outside your band** after 150 ms of clear pitch outside
the band frozen at Start. Tracking only omits this warning.

Switching to B clears the warning. In B, **Match the note from A** appears
after 150 ms more than one semitone above or below A's median pitch, even
in Tracking only. To establish the note, A needs at least 300 ms and at
least half its clear pitch samples within one semitone of its median.
Include delayed A samples that arrive after the switch. They never trigger
a warning during B. If A lacks a clear note, B shows no warning.

The flag stays at full opacity in Glance. It clears on reentry, silence or
ambiguous pitch. On a landscape phone, the plot fills the space left by the
A/B instruction, flag, readout and peek control. There is no pitch gauge,
direction or running time in the band. Blind hides both the flag and gauge,
keeping the A/B instructions.

After rating or Skip, the recap shows median live resonance and pitch for each
part alongside the whole take's pitch standing and trace. Use the delayed
pitch frame to assign pitch and the capture hop to assign resonance. Pitch
frames crossing the switch count toward neither part. Resonance counts for A
through the last hop ending at or before the switch. Wait for 330 ms of B
before counting resonance because the 300 ms median can include a 30 ms LPC
frame at its oldest edge. Missing readings stay empty. The A/B medians last
only for this recap. Check B against the same window and coverage rules as
A, including whether B's median falls in A's window. If either part is too
short, ask the learner to hold each “ah” longer. If the notes differ or too
much of either part falls outside the window, ask for both sounds on the
same note. These cues appear only after the rating or Skip.

## Speech details after the rating

Use all scored pitch samples in the take for the 5th–95th percentile range
and the interquartile range in Hz. Exclude onset frames and ambiguous pitch.
For sibilant brightness, use the live window of up to two seconds with the
longest detected sibilant duration. Show its spectral centroid in Hz and the
detected duration. Omit missing estimates. Neither detail has a band or live cue.

Without pitch samples, a recap requires at least 100 ms of detected sibilants
in one window and at least 100 ms of unvoiced frames at or above −50 dBFS
while the detector reports sibilants. This recap has no pitch percentage or
low-voice warning. Takes with pitch samples retain the usual silence warning.

## Contour exercises

Exercise contours render as a neutral ribbon (`text.1` at ~9%, as wide as the exercise's tolerance) with a dashed center line, filling sage when the voice is on target while the user's band becomes a dashed reference outline. Status text reads `"on the contour"`, `"near the contour"`, `"N Hz under the contour"`, and running duration reads `"0:33 on the contour"`.

## One primary action per screen

| Screen | Primary action |
| --- | --- |
| Idle | Start circle |
| Microphone denied / unavailable | Try again circle |
| Armed or running | Stop circle |
| Recap (before rating) | Play |
| Recap (after rating or Skip) | Save and analyze |
| No voice detected | Try again |
| Microphone lost mid-take | Review the take |
| Server refused (installed) | Open Settings (in notice); Start disabled |
| Between guided stages | Start stage N circle |
| Session complete | Free practice circle (See it in Recordings is Secondary) |
