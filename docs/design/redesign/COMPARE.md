# Compare (two recordings at `#recordings/<older>/vs/<newer>`) — design decisions

Compare is part of the Recordings reading. These decisions date to 4 Nov 2026.

When the two recordings use different pitch-range methods, What moved shows
a Method changed note and offers to re-analyze the recording with the lower
method version. Only a comparison of version 1 with version 2 or later
explains the change from extrema to percentiles. Versions 2 and 3 both
use the 5th and 95th percentiles but estimate pitch differently.

- **Compare** on a reading opens it with the [current goal’s reference](LIBRARY.md#rows-and-select-mode). **Select** in Recordings still lets you choose any pair. Both routes put the earlier recording first. The heading marks the reference after its date or name, even when it comes second, as in “Compare Oct 9 and Oct 15 (reference)”.
- If the reference is absent, unreadable, the same recording or an incompatible passage, **Compare** opens Recordings with the current recording checked. Show all recordings while choosing the second one, then restore the previous search and filter.
- When both recordings are reading takes, Compare requires the same saved passage. Earlier reading takes count as Standard. A mismatch returns to the library with the notice "Reading passages differ" and asks for two takes of the same passage. The rule also applies to a direct link.
- Header: "Compare Oct 9 and Oct 15" (the recordings' names when both fall on one day), which takes the focus, and a Quiet Close from 640 px; on a phone the header's Back reads Library. Leaving Compare returns to the library with focus on Select (and, from 1024 px, the latest recording open in the rail).
- Shared transport: the Player, and a segmented "Hear Oct 9 / Hear Oct 15" that keeps the relative position and keeps playing only if the recording was playing. The newer recording is chosen on open. On a phone the Player docks as the strip.
- "Over the recording": overlay on recording progress 0–100 % (pitch lane "Pitch (Hz)" with the pitch band, resonance lane "Resonance (F1–F3) in Hz", or "Resonance (F1–F3) in cm" with its values and ticks in cm when Settings says cm, decision B of 5 Nov 2026, with no band; in cm a higher F1–F3 spacing draws lower, as on the timeline); newer at full strength, older in the same hue at opacity 0.45 (`--chart-older-take-alpha`); a line legend in the section header.
- "What moved": an inline band scale for pitch, resonance and expressiveness, with a dot for each recording and a two-dot legend. The pitch and resonance deltas say "steady" when the absolute difference in Hz is below the [interim MDC95 floor](../../validation.md#no-change-repeatability) for the shorter recording. Above that floor, the delta describes movement relative to the band ("30 Hz toward your band since Oct 9"), or the raw change in Tracking only. Expressiveness shows its measured value without a delta. When the method versions differ, or for resonance a formant setting recorded in both readings differs, show the "Method changed" chip, the reason ("The two recordings were measured with different analysis versions or settings.") and "Re-analyze Oct 9 the same way". Hide the delta. Hide the older dot only when the recording setups match. A notice follows re-analysis and Compare reopens with the new result.

For the resonance scale, use the [held-out duration thresholds](../../../benchmarks/RESONANCE_SCALE.md#result) for the shorter usable voiced time in the pair. Use the shortest measured duration if either is missing.

When either recording has low pitch confidence, keep both pitch readings and
omit the pitch delta, including “steady”. Label the older reading with its date
or name and add “(lower confidence)” if applicable. For a newer reading with
low confidence, use the scale’s hollow dot, “Lower confidence” chip and
approximate distance to the band. Keep setup and method warnings in place.
The other metrics keep their own comparison rules.

## Recording conditions

When any [capture check](../../../benchmarks/NO_CHANGE.md#device-replay-and-direction)
detects a mismatch, show “Recording setup changed” once under “What moved”.
Explain each known difference in plain language. If the checks find no difference
but either recording lacks a microphone identifier, show “Recording setup unknown”.
Explain that the app cannot tell whether the microphones match.

In both cases keep playback, the overlay, both dots on each band scale and both
available values in the selected unit. Label the older value with its date or
name. Keep method notes and missing-reading explanations.

Withhold all pairwise judgments including “steady”, movement relative to a band,
raw pitch direction in Tracking only and brighter or darker resonance scale.
Pitch is less sensitive to the microphone, but its direction can still be misleading.
With comparable conditions and matching methods, resonance scale shows both ratios
and uses the [voiced-duration floor](../../../benchmarks/RESONANCE_SCALE.md) to
distinguish steady readings from relative changes.
