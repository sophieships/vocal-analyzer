# Practice screens (the 29 Oct 2026 frames) — design decisions

The screens of Practice as the 29 Oct 2026 frames draw them, moved out of PRACTICE.md on 31 Oct 2026 when Idle, Waiting, Running, Blocked and Take settings were rebuilt on them (PR 4a of the Phase 1 overhaul) and the recap after them (PR 4b). PRACTICE.md keeps the gauge's rules (decisions 1–13), the contour exercises, the primary action per screen and the shipped notes. The code is `web/app/practice.ts` and `web/app/practice/*.ts`; the transport is `web/app/components/transport.ts`; the live gauge is `web/app/components/live-gauge.ts`. Where this file and PRACTICE.md disagree, this file is the later decision.

## Idle

- One column. The exercise picker is a card at the top left (560 px at most from 640 px): the exercise's name as the title, its one-line description under it ("Free practice" / "Speak naturally inside your band. No script, no set exercise."), a chevron at the right; the native select covers the card. The description that sat in a right-hand aside until 31 Oct 2026 lives here; the aside is gone.
- Under the picker, the gauges take the content width: pitch two thirds and resonance one third from 900 px, stacked under it. Each gauge opens with a name row, the metric's name in its hue with the "?" Explain control, and the idle placeholder "– – –" with the unit, text.3 at 55 %. No plot and no pill at idle.
- Under the pitch placeholder: "Your band 165–255 Hz" with Edit (a link to Settings) and "Your pitch shows here as you speak.". No band reads "Not targeted"; a band that failed to load reads "Couldn't load". Under the resonance placeholder: "Live estimate, so it has no band." On a phone resonance is one line, "Resonance – – – Hz live estimate, no band".
- The transport (DESIGN-SHELL.md §6) is at the foot of the window from 640 px and at the end of the first screen on a phone, above the tab bar, so Start needs no scroll on an 844 px phone. Its left slot is a title and a caption: "Ready" / "Press Start or Space." (on a phone the caption is the microphone's name once the browser shares it). The circle reads Start, with the word under it; it is 60 px at rest and 72 px during a take. The right slot holds the microphone's name and its input level, and a Settings button (gear, "Settings", accessible name "Take settings"); a phone shows only the Settings button.
- Feedback, Show and the microphone moved from under the gauge into Take settings (below). Nothing sits under the gauges at idle.

## Take settings

- The Settings button opens a sheet titled "Take settings": a popover from 640 px with its right edge on the button's and its foot above the transport, a bottom sheet on a phone. Space inside it keeps its own meaning.
- "Feedback": the Segmented Guide / Glance / Blind, and one line for the chosen mode: Guide, "Guide shows the number, your band and the trace while you speak. You can change this during a take."; Glance, "Glance keeps the band's fill and hides the number. Press and hold to peek."; Blind, "Blind hides the gauge. You listen; the numbers wait for the recap." A carryover stage shows the locked "Blind for this stage" chip in the control's place. Feedback can change during a take; the Running header's Feedback chip is the same control.
- "Show": the Segmented Pitch / Resonance / Both, free practice only, with "Exercises choose what they train; this applies to free practice." Disabled during a take.
- "Microphone": the Select of inputs with the input level under it (the level runs at idle, while Practice is on screen). One input shows as one disabled choice. Disabled during a take.
- "Your mark" (resonance exercises, and free practice with the resonance gauge on): the resonance mark's controls, which sat inside the gauge until 31 Oct 2026.
- The session sheet (guided sessions) no longer carries a Feedback control: "Feedback comes from Settings, the same for every stage. A carryover stage is always Blind."

## Waiting for your voice

- Start arms the take (PRACTICE.md decision 6). The page is the running layout with nothing measured: the placeholders dimmed, "Your band 165–255 Hz" without Edit and without the caption, the plots drawn empty with their edge numbers, no pill. Nothing moves when the voice arrives: the placeholder becomes the number, the pill appears, the trace starts.
- The transport reads "Ready when you are" / "The clock starts when you speak.", the circle is Stop, the right slot "Listening" with the level (a phone: "0:00" / "Ready when you are", Stop, "Listening").
- Before the server acknowledges Start the title is "Starting" and the caption the step in progress ("Requesting microphone…").

## Running

- From 640 px the exercise is a label block at the top left, title and description, no card and no chevron (it can't change mid-take). On a phone the Running header carries the name and the Feedback chip (DESIGN-SHELL.md §6).
- Guide: the pitch number (128 px from 640 px, 96 px on a phone, tabular, the metric hue) left-aligned with its unit, the status pill beside it on the same baseline from 640 px and under it on a phone; the plot under them with the band zone and the edge numbers at the right. The pitch name row is hidden while the number shows. Resonance keeps its name row, the number at 48 px, "Live resonance is a rougher estimate, so it has no band." and its plot.
- On a phone held upright with both gauges on, the whole running screen fits above the transport: the pitch plot is 24 % of the window's height (6 to 14 rem) and the resonance plot 10 % (3.5 to 6 rem). With one gauge the plot keeps its height, 40 % of the window (14 to 26 rem).
- Blind: "Just you and your ear." / "Listen to yourself without the numbers. Easy and unhurried is enough." and the "Listen for" card, centred in the stage (560 px at most). This replaces decision 13's second line.
- The transport's left slot is the elapsed time over "0:40 inside your band" (Guide; decision 8), the circle Stop, the right slot "Recording" with the level; from 640 px the Settings button stays. Finishing keeps the time and reads "Finishing…".
- An error Practice reports (a refused server, a failed save) replaces the transport's caption until the next state change.

## Microphone blocked

- The browser refused after Start. The picker stays; in the gauges' place: the Warning notice "Your browser blocked the microphone" / "Practice needs it to hear you. Nothing was recorded.", the heading "Allow the microphone in Chrome or Edge" (this browser's name), three numbered steps for it, "Steps for another browser" (quiet; it reveals the browser choice) and the Secondary button "Upload a recording instead".
- The transport reads "Microphone blocked" / "Allow it in your browser, then try again." with the Try again circle and Settings; a phone reads "Blocked" / "Allow the microphone.". No microphone reads "No microphone" / "Connect one, then try again.", the notice "No microphone was found." / "Connect a microphone, then press Try again." and the upload button. No take is in progress, so the sidebar is expanded and the phone shows the tab bar.

## Classes

Practice's rows of README.md's component table, moved here on 31 Oct 2026 when that file reached its size cap. README.md's rules (the `va-` BEM names, the three components that kept their inner prefixes) apply.

| Component | Root class | Variant modifiers | Parts |
|---|---|---|---|
| ActionBar (Practice) | `.va-action-bar`, a group of a Secondary Discard and the recovering action (Primary, or Secondary for Save before the rating); on phones it takes the tab bar's place | `--recap` (the recap's bar) | |
| Assessment (Practice) | `.va-assess`, *planned* (kept from the practice drafts) | | |
| BandLine (Practice) | `.va-band-line` | | `__label`, `__value`, `__edit` |
| Blind card (Practice) | `.va-blind` | | `__title`, `__lead`, `__card`, `__label`, `__focus` |
| ChoiceChip (Practice) | `.va-choice-chip`, a Chip that opens a Sheet with one Segmented choice (the Running header's Feedback chip) | | |
| ContourStrip (Practice) | `.va-contour-strip` (`data-metric`: `pitch`, `resonance`), under the live gauges in a contour exercise | | `__head`, `__label`, `__value` (the on-contour share, or why no frame scores), `__plot` (SVG: `__target` in a neutral, `__trace` and `__dot` in the metric's hue) |
| ExercisePicker (Practice) | `.va-exercise-picker` (`data-guided` in a session) | | `__main`, `__text`, `__title`, `__caption`, `__select` (the native select over them) |
| Microphone (Practice) | `.va-mic`, the input level: in the transport's right slot at Idle and under Take settings' Microphone Select | | `__level`, `__fill`; the recovery page `.va-mic-recovery` (`__heading`, `__steps`) shows while `data-mic-problem` is on Practice's main; the explainer sheet `.va-mic-sheet`, its buttons in the Sheet's `__actions` |
| Peek (Practice) | `.va-practice__peek`, the "Hold to peek" button under the gauge while a take runs in Glance | | |
| Rating (Practice recap) | `.va-rating` (`role="radiogroup"`, labelled by its question and described by its caption) | | `__question`, `__caption`, `__options`, `__option` (the label a finger presses), `__input` (the native radio), `__ends` |
| Recap (Practice) | `.va-recap` (`aria-label="Take recap"`) | | `__take` (the take's line), `__intro`, `__rate`, `__error`, `__numbers` (in the page only after the rating or Skip), `__ear`, `__ear-text`, `__standing`, `__stats`, `__deltas` |
| SessionHeader (Practice) | `.va-session-header` in the guided session's block `.va-practice__session`, and in the phone's Running header while a take runs: a Stepper over one button that opens the SessionSheet | | `__steps`, `__open` (`aria-haspopup="dialog"`), `__text`, `__title`, `__caption` |
| SessionSheet (Practice) | `.va-session-sheet`, a Sheet: the stages, one line on feedback ("Feedback comes from Take settings, the same for every stage. A carryover stage is always Blind.") and "Switch to free practice" (a Secondary Button) | | `__stages` (an `ol`; the current stage's item has `aria-current="step"`), `__stage` (a button), `__marker` (`data-done`), `__name`, `__state` |
| Snapshot (Practice) | `.va-snapshot`, Take settings' Your mark section: Snapshot, Pin matching take, Pin another take (exploration) and Clear, each a Secondary Dense Button | | `__actions`, `__caption`, `__reason` (why Pin is off), `__note` |
| Status pill (Practice) | `.va-status-pill` (`data-status`: `in`, `near`, `out`) | | |
| StepResults (Practice recap) | `.va-step-results`, in the recap's numbers | | `__step` (one per scored step), `__name` (only when the take has more than one step), `__line` (median offset, spread of the middle half, share within tolerance, scored voicing; or "No voiced frames were scored") |
| TakePlayer (Practice recap) | `.va-take-player-slot` around `.va-take-player` | | `__play` (the filled circle), `__body`, `__wave` (a Waveform), `__times`, `__time` |
| TakeSettings (Practice) | `.va-take-settings`, a Sheet (a popover anchored to the transport's Settings button from 640 px, a bottom sheet under): Feedback, Show (free practice), Microphone and Your mark | | `__head` (the title and the Close icon Button), `__section`, `__label`; the controls are the Segmented, the Select, `.va-mic` and `.va-snapshot` |
| TargetDecision (Practice recap) | `.va-target-decision`, above the recap's ActionBar and in the page from Stop | | `__line` (the next take's target; it takes focus when a press or a change removes the control that had it), `__actions` (Secondary Dense Buttons: Keep today's target, or the starting target's two choices) |
| TargetProvenance (Practice extras) | `.va-target-provenance`: a `dl` of the goal band and this exercise's target with its anchor; Use my recordings and Retry are Quiet Buttons | | `__list`, `__label` (each `dt`), `__value`, `__anchor`, `__status` |
| Transport (Practice) | `.va-transport`: in the page at Idle; `data-docked` from Start until the recap resolves, when it takes the tab bar's place on phones and sits at the foot of the window from 640 px | | `__left` (`__title`, `__caption` with `role="status"`; `__time`, `__band` once the voice starts), `__circle` (reads Start, Stop, or Try again after a refused microphone or a take with no voice) with `__disc` and `__label` (the word under the disc), `__right` (`__device`, `__word` (Listening / Recording), `__level`, `__fill`, `__settings` with `__gear`) |
| VowelChains (Practice extras) | `.va-vowel-chains`, a section under the gauges: Vowel (a Select), Chain (a Segmented, with two chains or more), Less complex and More complex (Secondary Dense Buttons) | | `__title`, `__chains`, `__steps`; the step above the gauges is `.va-chain-prompt` (`__head`, `__counter`, `__live` (phones only, hidden from assistive technology), `__text` (the one live region)) |
