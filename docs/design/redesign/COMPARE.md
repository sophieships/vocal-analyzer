# Compare (two takes at `#recordings/<older>/vs/<newer>`) — design decisions

The Compare section of STUDIO.md, moved to its own file on 4 Nov 2026 when STUDIO.md reached the size cap. The code is `web/app/studio/compare.ts` and `compare-flow.ts`.

- Person picks both takes (`#recordings/<older>/vs/<newer>`). The Figma App file has no Compare frame; this section is the spec.
- Header: "Compare 9 Oct and 15 Oct" (the takes' names when both fall on one day), which takes the focus, and a Quiet Close from 640 px; on a phone the header's Back reads Library. Leaving Compare returns to the library with focus on Select (and, from 1024 px, the latest recording open in the rail).
- Shared transport: the Player, and a segmented "Hear 9 Oct / Hear 15 Oct" that keeps the relative position and keeps playing only if the take was playing. The newer take is chosen on open. On a phone the Player docks as the strip.
- "Over the recording": overlay on recording progress 0–100 % (pitch lane with the pitch band, resonance lane); newer at full strength, older in the same hue at opacity 0.45 (`--chart-older-take-alpha`); a line legend in the section header.
- "What moved": per headline metric (pitch, resonance, expressiveness) an inline band-scale with the newer take's dot and the older take's dot at the same alpha, then the Delta since the older take ("20 Hz toward your band since 9 Oct"); a two-dot legend in the section header replaces the footnote. The "read against your bands" explain control is not built yet. Method changed → chip, one-line reason ("The two takes were measured with different versions of the analysis."), and "Re-analyze 9 Oct the same way" instead of a delta and the older dot; the re-analysis is followed in a progress notice and Compare reopens with the new result.
