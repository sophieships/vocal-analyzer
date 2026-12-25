# Pending reading

Panel shown in place of a reading when the user opens a Practice take whose full analysis is still running or failed (from its row in the Recordings library or from Practice's saved-take notice). Includes the phone reading's Back button.

## Analyzing state

- Progress Notice `"Analyzing <exercise>"` (for example, `"Analyzing Free practice"`) with the step caption (`"Transcribing, step 2 of 4"`) and progress bar.
- Practice summary values from the take's practice record, captioned `"From Practice. The full analysis replaces these when it finishes."`:
  - **Pitch** (take median, e.g., `"198 Hz"`) and **Time in your band** (`"44%"`; after an exercise, **Time in the target**), or **Length** (`"0:20"`) when the take has no share to show.
  - **Resonance** and **Expressiveness** shown as `"– – –"`.
  - If no practice record exists, the Practice numbers block is omitted.
- Reloading the page (including at the direct URL) reopens this panel while the take is active. When analysis completes, the full reading replaces the panel at the same URL.

## Failed state

- Error Notice `"Couldn't finish <exercise>"` with the failure reason and **Try again** (when retrying can help), followed by the Practice numbers captioned `"From Practice."`
- Pressing **Try again** returns the panel to the analyzing state.

## Closing

- Leaving the panel (Back, Recordings tab, or another route) closes it; subsequent failures or retries surface in the take's library row and Practice's notice.
