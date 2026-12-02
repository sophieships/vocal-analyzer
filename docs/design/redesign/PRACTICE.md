# Vocal Analyzer — Practice (Session 3)

Built on Design system (Session 0). Canvas: "Vocal Analyzer — Practice" (Claude Design), 75 artboards: 27 phone screens and 9 desktop screens, each in dark and light, plus three parts (live gauge, phone transport, Practice tab bar). The running Guide screen is a live prototype: a simulated voice at 20 Hz, a feedback chip that cycles Guide, Glance and Blind, and press-and-hold to peek in Glance.

Practice screens (31 Oct 2026) describes the screens on the 29 Oct 2026 frames and supersedes the notes below on the aside, the target line, the Mic picker and the Metric chip, which moved into the picker, the pitch gauge, the transport and Take settings.

Revision 1 (same day) came from the critique pass. Its changes are folded into the decisions below and summarized at the end.

## Decisions

1. **Live gauge: vertical** (Session 0's recommendation). Pitch up = up. The band is a full-width zone that fills sage while the value is inside. At arm's length the zone's fill tells you "in" vs "not in". When you're outside, the band edge you need to reach lights up as a 4 px full-width line (stone when near, dusk when out), so direction ("go up" / "go down") reads from across a room. In the light theme the gauge sits on a white bed (surface.1, radius 16), and the in-zone carries a 1.5 px edge in status.in.ink.
2. **Trace and gauge are one object.** Time runs left to right on the pitch axis, and the marker is the right-hand end of the last 8 s. "Now" sits at 86 % of the width in free practice. In contour exercises it sits at 62 %, so the next 3 s of the target path show ahead of the marker. Outside the band, a 3 px connector runs from the marker to the nearest edge.
3. **The readout sits above the plot, never over it** (a refinement of Session 0). Sizes are 96 px on phone and 128 px on desktop, with tabular figures. The live state is a **pill**: 38 px tall, 21 px / 600, status fill behind status ink ("inside your band", "near your band, 8 Hz under", "46 Hz under your band", from the shared status-phrase function in Design system §4), with a 160 ms background cross-fade. The compact variant (Both, landscape) is 30 px tall. Flicker rules:
   - The marker and the trace move at the packet rate.
   - The number re-renders at most every 200 ms, and only on a move of 2 Hz or more (in the canonical unit, so resonance in cm follows its Hz value), so it changes no more than five times a second.
   - The pill and the zone fill change only after a state has held for 150 ms; the pill always describes the number on show.
   - While unvoiced, the marker turns hollow and the number and pill dim to 40 %. The number never drops to 0.
4. **Band.** The band owns the full width.
5. **Glance is not dimmed Guide.** Glance hides the number and the pill and dims the trace, the marker and the ticks to 30 %. The zone fill and its edge stay at full strength, so the in/out state reads at a look. To peek, press and hold the gauge on a phone, or hover / hold Space on desktop. Glance has no caption; during a take the "Hold to peek" button says how to see the gauge.
6. **No countdown; voice starts the clock.** Start arms the take ("Ready when you are"). The first voiced frame starts the clock and the exercise contour. Audio from Start onwards is kept.
7. **Start and Stop share a place**: the circle in Practice's transport. At Idle the transport sits in the page under the gauge and the circle reads Start; from Start until the recap resolves the transport is docked, in the tab bar's place on phones and at the foot of the window from 640 px, and the circle is the 72 px Stop while running. (Until 29 Oct 2026 the phone's Start was the tab bar's center circle; the circle is gone, App shell §6.) Space starts and Esc stops. While a take runs, Space never starts or stops it: held, it is the peek key in Glance, and it does nothing in Guide and Blind. While running, the exercise is a plain label in the header (it can't change mid-take). The feedback chip is the only control up there.
8. **Time in band while running is a growing duration** ("0:58 inside your band"), never a percentage. It shows in Guide only. In Glance and Blind the transport says "Recording" in that slot. The share in band waits for the recap.
9. **Landscape phone.** The gauge takes the full height on the left, the readout sits in a top strip, and the transport is a vertical rail on the right with Stop at mid-height. The window is 12 s, and the header is hidden while running.
10. **Live resonance.** It has no band, no status color, and never counts toward time in band. It draws as a rolling median with a soft straw spread ribbon, taken only from frames the voicing gate accepts and spanning the take's last 3 s of voiced time; while the voice is silent the trace has a gap, as the pitch trace does, and the number keeps the median where the voice left it, fading when the pitch number does. It says once: "Live resonance is a rougher estimate, so it has no band." In Both on a wide screen (900 px and up), pitch takes two thirds of the width and resonance one third.
11. **Recap order: listen, rate, numbers.**
    - Play is the only filled control until the person rates; Save is secondary until the numbers appear.
    - Before rating, nothing names or previews the numbers: "Rate it by ear before you see the numbers." The quiet "Skip to the numbers" link is 13 px, in text.2.
    - The rating has no caption until it is rated; then the caption lists the ear's last three ratings of the exercise, when there are any.
    - Once rated, the Rating stays with its choice raised and the ear's history as its caption: "You heard your last three takes as 3, 3 and 4."
    - The chosen rating is shown raised (surface.2, 2 px text.1 ring), not filled ink.
    - Discard of a take that was never saved or downloaded asks first, in the Confirm sheet: "Keep it" keeps the take and "Discard the take" deletes it.
12. **Guided sessions.** The header becomes a stepper with five static segments: done in ink, current in text.3, upcoming in surface.2. Nothing fills with time while you speak; the time is the text "0:48 of 2:00". Tapping the stepper opens the session sheet, which has "Switch to free practice" (feedback moved to Take settings, 31 Oct 2026). Carryover forces Blind and shows a locked "Blind for this stage" chip. Saving or discarding a take advances. Session complete lists each stage as saved or discarded, with no scores. Done markers are neutral (surface.2 circle with a text.1 check), never filled ink.
13. **Blind gives, it doesn't withhold.** It opens with "Just you and your ear." (one line since 16 Nov 2026) Below that is a "Listen for" card ("Where the sound sits, and whether it feels easy"), or the exercise's line or prompt. There is no second level bar; the transport's input level and "Recording" are enough. Carryover reads "This stage is ear-first. Talk the way you would to a friend, and listen to how it lands."

## Contour exercises

The exercise contour is a neutral ribbon (text.1 at about 9 %, ±12 Hz tolerance) with a dashed center line. It fills sage while the voice is on it. The band zone becomes a dashed outline for orientation. Status words become "on the contour", "near the contour" and "N Hz under the contour", and the transport says "0:33 on the contour". The rule: the target shape fills sage when you're inside it, whether it's your band or a contour.

## One primary action, by screen

| Screen | Primary action |
|---|---|
| Idle | Start circle |
| Denied | Try again circle |
| Armed or running | Stop circle |
| Recap before rating | Play |
| Recap after rating | Save and analyze |
| No voice | Try again |
| Microphone lost | Review the take |
| Server refused | Open Settings (in the notice); Start is disabled until fixed |
| Download consent | Download and continue (asked by Save; the take is saved once the download finishes, System states §4) |
| Between stages | Start stage N circle |
| Session complete | Free practice circle; See it in Recordings is secondary |

## Additions to the system

- **Icons** (Lucide): lock, check, chevron-down, x, eye, mic-off, plug.
- **Token**: `--scrim` behind sheets: rgba(8,8,12,.55) dark, rgba(27,26,33,.35) light.
- **Recap and interruption action bar**: two buttons, Discard (secondary) and the recovering action (primary), in place of the tab bar; from 640 px the recap's sits in the transport (Practice screens §Recap). While a take is in progress, from Start until the recap is saved or discarded, the sidebar on wider screens stays collapsed (App shell §6).
- **Live gauge.** The light theme uses the gauge bed. The edge to reach is 4 px in Near or Out ink. Status pill shows In, Near or Out.

## Screens on the canvas

- **Idle:**
  - Free practice
  - Picker sheet (today's session, free practice, nine exercises)
  - Pitch + resonance
- **Starting:**
  - Waiting for the browser's prompt
  - Armed / ready
  - Permission denied, with per-browser steps
- **Running:**
  - Guide, as the live prototype
  - Guide, under the band and too loud
  - Guide, pitch + resonance
  - Pitch glide with contour
  - Glance
  - Blind
  - Landscape
- **Guided:**
  - Stage running, Intonation arc
  - Session sheet
  - Carryover, forced Blind
  - Saved, next stage
  - Session complete
- **Recap:**
  - Listen and rate
  - Numbers shown
  - Discard, asking first
  - Save, asking for the analyzer download (browser build)
  - Saved, with the take's notice (Analyzing your take, then The full reading is ready)
  - No voiced audio
- **Interruptions:**
  - Tab went inactive
  - Microphone disconnected
  - Server refused (installed build)
  - Live analysis stopped (installed build)
- **Desktop:**
  - Idle
  - Denied
  - Guide, pitch + resonance
  - Glance
  - Blind
  - Guided, Pitch stair
  - Session complete
  - Recap
  - Download consent

## Revision 1: the critique, briefly

- **Arm's length.** In vs not-in read well from the zone fill. Near vs out did not: a 2 px connector in stone vs dusk is invisible at 60 cm, and the two status fills are nearly the same lightness. Near and out are now told apart by words and distance (pill text, connector length), not color, and the lit edge adds direction. The light theme's in-zone (1.27 : 1 on the page) was too faint; the white bed and edge fix it.
- **Motion that isn't data.** The stepper's current segment filled with time, and Blind showed a second level bar. Both are removed. What still moves: marker, trace, number, pill/zone state, the transport's level meter and elapsed time, all data.
- **One primary.** Filled-ink stage markers and a filled chosen rating read as buttons; both are now neutral. The exercise chip offered a change that can't happen mid-take; it's now a label. Server refused offered "Try again" as the circle while the real fix was in Settings; it's corrected.
- **Blind.** Three lines said what was withheld ("Gauges are off", "numbers in the recap", "reviewed in the recap"). They're replaced by something to attend to and a plain "Recording".
- **Recap.** The waiting card listed the five numbers to come, which pulled attention toward them before listening. It's removed. The reward for rating is now the ear's own trend shown beside the numbers.

## Open for implementation

What shipped with each slice, and what is still open, is in [Practice implementation](PRACTICE-IMPLEMENTATION.md).
