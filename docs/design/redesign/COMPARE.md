# Compare (two recordings at `#recordings/<older>/vs/<newer>`) — design decisions

Compare is part of the Recordings reading. These decisions date to 4 Nov 2026.

When the two recordings use different pitch-range methods, What moved shows
a Method changed note explaining the percentile span and offers to re-analyze
the recording measured with the older method.

- Person picks both recordings (`#recordings/<older>/vs/<newer>`). The Figma App file has no Compare frame; this section is the spec.
- When both recordings are reading takes, Compare requires the same saved passage. Earlier reading takes count as Standard. A mismatch returns to the library with the notice "Reading passages differ" and asks for two takes of the same passage. The rule also applies to a direct link.
- Header: "Compare Oct 9 and Oct 15" (the recordings' names when both fall on one day), which takes the focus, and a Quiet Close from 640 px; on a phone the header's Back reads Library. Leaving Compare returns to the library with focus on Select (and, from 1024 px, the latest recording open in the rail).
- Shared transport: the Player, and a segmented "Hear Oct 9 / Hear Oct 15" that keeps the relative position and keeps playing only if the recording was playing. The newer recording is chosen on open. On a phone the Player docks as the strip.
- "Over the recording": overlay on recording progress 0–100 % (pitch lane "Pitch (Hz)" with the pitch band, resonance lane "Resonance (F1–F3) in Hz", or "Resonance (F1–F3) in cm" with its values and ticks in cm when Settings says cm, decision B of 5 Nov 2026, with no band; in cm a higher F1–F3 spacing draws lower, as on the timeline); newer at full strength, older in the same hue at opacity 0.45 (`--chart-older-take-alpha`); a line legend in the section header.
- "What moved": an inline band scale for pitch, resonance and expressiveness, with a dot for each recording and a two-dot legend. The pitch and resonance deltas say "steady" when the absolute difference in Hz is below the [interim MDC95 floor](../../validation.md#no-change-repeatability) for the shorter recording. Above that floor, the delta describes movement relative to the band ("30 Hz toward your band since Oct 9"), or the raw change in Tracking only. Expressiveness shows its measured value without a delta. When the method versions differ, or for resonance a formant setting recorded in both readings differs, show the "Method changed" chip, the reason ("The two recordings were measured with different analysis versions or settings.") and "Re-analyze Oct 9 the same way". Hide the older dot and delta. A notice follows re-analysis and Compare reopens with the new result.
