# Practice without the saved resonance

The maintainer's decisions A5 and A6 of 5 Nov 2026 (the resonance plan after the finding that the saved whole-recording resonance is unreliable on synthetic vowels). Practice's guided session and its cues stop reading the saved resonance, and the live resonance surfaces are labeled Experimental. Practice keeps the gauge's rules; Practice screens places the labels on the screens.

- Today's session always uses the same three stages and suggested times.
  The pitch glide follows the profile's direction ("Higher pitch" or "Lower pitch").
  For the androgynous profile with recording history, an anchor below the band selects "Higher pitch" and one above it selects "Lower pitch".
  This profile uses "Balanced" when the anchor is inside the band or there is no recording history.
  Tracking only always uses "Balanced".
  Outside the session, Intonation arc follows the same direction: for "Lower pitch" it rises half as far and then falls to the lowest target; otherwise it ends on the highest.
  The rationale describes the glide and identifies the source of the opening hum's pitch.
  A saved practice anchor takes precedence over recent recordings.
  Without either a saved anchor or a usable recorded pitch, the hum uses the default anchor.
- The resonance cues (Resonance target's, and Phrase's while Phrase is defined) follow only a goal with a direction: brighter for feminine, warmer for masculine. The androgynous goal and tracking only get the neutral cues ("Try a brighter vowel, then a darker one, and listen to the difference.") whatever the saved resonance reads.
- Resonance target prescribes no resonance value: its definition has no target points, so no value derived from the saved resonance reaches the exercise, its live frames or a take's record, and it draws no target line or band. Its reference is the person's own live snapshot (Your mark in Take settings). Records of older Resonance target takes load as they were saved.
- Pitch stays the default gauge. The live resonance gauge and Resonance target stay reachable by choice and carry a neutral "Experimental" Chip (Core components, Chips): the gauge's after its name in the name row, Resonance target's after its title in the exercise picker. The chip is its own element, never part of the name or title.

## Connected-speech live resonance scale

Practice requests `resonance_scale` alongside `resonance` in its live session config. While the resonance gauge is shown and no personal vowel envelope snapshot is active, the **Your mark** panel displays the live connected-speech scale readout as a neutral relative percentage (`0%` = population reference, `+` = brighter, `−` = darker) with its jackknife uncertainty, without a band or score. When the estimate is unavailable it explains why in plain words: warming up (`warming_up`), too little vowel variety (`too_little_sound_variety` — suggesting varied words or a personal vowel snapshot), competing minimum (`competing_scale_minimum`), or sample rate below 16 kHz (`sample_rate_below_16khz`).

During warmup the analyzer can return a number with low confidence. Show
“Keep speaking. The resonance estimate is still settling.” until confidence
reaches moderate or high. Omit the early number and direction.

## Personal vowel envelope snapshot (Your mark)

For sustained vowels and vowel chains (where connected-speech templates withhold on single vowels), **Your mark** in **Take settings** adds a page-load-only personal vowel calibration flow backed by the local WebAssembly `SnapshotSession`:

- **Calibrate vowel** collects voiced frames while the learner holds a vowel with a gentle pitch glide (~1 s). **Lock vowel baseline** starts showing the signed estimate relative to that baseline, for example “Vowel shift: +0.2% from baseline”. Pitch alone can move this estimate. Keep the color neutral and omit direction words, matching judgments, bands and scores. **Clear vowel** drops the baseline.
- The sign describes the measured shift from the locked glide. Keep the sign
  and one decimal place even near zero. The [personal vowel replay](../../../benchmarks/VOWEL_SNAPSHOT.md)
  found that a pitch change alone could reverse the displayed sign. Never
  apply the connected-speech scale’s direction labels to this reading.
- Switching vowels or chain steps flags the active vowel baseline as belonging to the previous task and prompts for a fresh calibration.
- Only moderate and high confidence matches contribute to the five-frame median. A low-confidence match clears the shift and asks for a wider calibration glide. An unvoiced match clears the window too. Start with the first supported match when voicing resumes. A new take or a gap in the audio starts a fresh measurement window while keeping the locked baseline.
- The vowel envelope is kept only for the current page load (never persisted in v1) and stays separate from scalar saved-take pins.
- The acoustic worker collects and matches the vowel in both versions of the app. While the worker finishes calibration, **Lock vowel baseline** is disabled and **Clear vowel** can still cancel it. Stop cancels unfinished calibration and clears the latest shift. A locked baseline remains available for the next take. A sample rate change or worker restart requires a new calibration.
- If the analyzer restarts, clear the baseline and announce “The analyzer restarted. Calibrate your vowel again.” Keep **Calibrate vowel** available during the running take. A failure to start the analyzer reports that vowel snapshot is unavailable.

## The saved take's card

The maintainer's decision A4 of 5 Nov 2026. Save clears the recap, so a saved take's measured resonance needs its own place: when the take's analysis finishes, the saved take's notice (System states §2) becomes this card, at the top of Practice's content column above the exercise picker.

- The card is the finished Notice "The full reading is ready" with two actions, Open in Recordings (the take's reading) and Dismiss. Its body holds the take's resonance and its player.
- The resonance: "Resonance (F1–F3)" in resonance ink, label type, then the take's value, 32 px tabular in text.1, in the unit Settings shows (Hz, or cm when Resonance unit is cm; a card on the page follows a change of unit), and the caption "The middle value over 2:21 of your voice." with the summary's support (under a minute, "over 42 s"). The value is the report's `resonance_f1_f3.summary` ([Resonance estimators](../../science/resonance-estimators.md)). The card shows no band, no target, no earlier take and no better or worse.
- Without a value the dashes "– – –" and the unit sit in text.3 at 55 %, with the caption "Too little voice to measure: under half a second." (`short_support`) or "Not measured for this take." (`no_tracks`, `malformed_tracks`).
- The player: Play, the elapsed time, the scrub and the total, as Compare's transport (the Play bar without Loop phrase or speed), playing the saved recording. It stays in the card at every width; on a phone it does not dock above the tab bar as the Play bar does. Without audio it reads "No audio" and is disabled.
- When the analysis finishes, the progress notice stays until the take's result is read, then the card replaces it whole, so a screen reader hears it once with its value. If the read fails in the installed app, the card keeps "The full reading is ready" and its actions; its body reads "Couldn't load the take's resonance." with a Retry button (Secondary, dense), which reads it again and fills the body in place. In the browser, the gauge area shows "Couldn't open the full reading" with Try again and Open in Recordings. Try again shows progress while the reading opens.
- The card belongs to one Save: its recording, its practice record and the Save's place in order. A newer Save replaces it, and a result that arrives for an older Save is dropped. A repeated finish of the same analysis reads the result once and shows the card once.
- The card stays until Dismiss or Start, never takes focus, and a replacement keeps focus on its action, as the notices do. The press of Start takes it off the page, before the analyzer check and the microphone prompt. From that press until the take's save ends, an analysis that finishes or a result read for it adds nothing to the page; Recordings has its result.
- Playback stops and its audio is released when the card is replaced or dismissed, at the press of Start, and when Practice is left; when Practice shows again, the card loads its audio again. A change of unit redraws the value and leaves the player playing where it was.
- The card belongs to a Save made on this page. After a reload, a take still analyzing has no notice or card in Practice; Recordings follows it (PENDING-READING.md), and its finish leaves a later Save's notice alone.
