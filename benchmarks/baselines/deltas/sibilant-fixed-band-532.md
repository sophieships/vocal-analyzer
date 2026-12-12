# Sibilant fixed-band replay

Compared the `7ef0a179` detector with fixed 1–8 kHz moments and canonical
16 kHz Praat resampling on 2026-09-19. These are **sibilant-only numerical
replays**, not full benchmark-suite runs or baseline blessings. Inputs use
repository materializers (archive digest / file-level provenance verification)
and normalization to 44.1 kHz. Pitch/voicing is held constant between detectors
using `extract_pitch(..., adaptive=True)`, matching benchmark pitch policy.
No raw audio is committed.

## Per-suite review

**Run** — sibilant-detector replay (synthetic anchors, SpAA, Thorsten and PVQD) on 2026-09-19 against `7ef0a179` (candidate revision and command unknown). Numbers last changed on 2026-09-19 in `01bbd9d7`.

| Suite | Coverage | Result |
|---|---|---|
| gold-standard | All 15 synthetic formant/voice-quality anchors | No sibilants before or after; unchanged. Natural PTDB/SpAA subset not replayed in this suite. |
| sustained-vowel | All 10 SpAA entries | No sibilants before or after; unchanged. |
| public-seed | All 6 Thorsten entries | All changed; 1 newly available. Other archives/control variants not replayed. |
| public-open | Same 6 Thorsten entries | Identical to public-seed replay; other archives not replayed. |
| pvqd-pilot | First 3 manifest entries (bl01/bl02/bl03-enss) | All changed and remain available; remaining rated cohort not replayed. |
| private-local | No configured local manifest | Not run. |

## Changed results

Moments are `(CoG Hz, spread Hz, skewness, kurtosis)`. Thorsten rows apply
to both public suites.

**Run** — sibilant-detector replay (synthetic anchors, SpAA, Thorsten and PVQD) on 2026-09-19 against `7ef0a179` (candidate revision and command unknown). Numbers last changed on 2026-09-19 in `4447ed8e`.

| Entry | Old moments | New moments | Segments old → new |
|---|---|---|---|
| thorsten-4dd341 | unavailable | (6042.4, 1170.1, -0.742, 4.373) | 0 → 2 |
| thorsten-26e059 | (6142.4, 2021.0, 0.58, 2.378) | (5167.0, 1224.0, 0.194, 3.611) | 3 → 3 |
| thorsten-d3d6f7 | (5360.8, 1757.5, 1.1, 3.206) | (5215.4, 1179.5, 1.075, 3.562) | 1 → 1 |
| thorsten-805dcc | (5470.0, 1338.9, 1.091, 5.535) | (5133.0, 891.8, 0.513, 6.133) | 2 → 2 |
| thorsten-6583be | (5819.4, 1529.7, 0.578, 3.163) | (5418.8, 1135.8, -0.676, 3.552) | 4 → 4 |
| thorsten-ce775b | (6085.9, 1430.7, 0.67, 3.058) | (6267.2, 735.8, -0.918, 5.302) | 4 → 3 |
| pvqd-bl01-enss | (5093.9, 1545.8, 1.466, 4.551) | (4769.6, 1118.2, 0.675, 4.794) | 4 → 3 |
| pvqd-bl02-enss | (7051.3, 1450.2, -0.377, 4.726) | (6466.6, 1017.1, -1.792, 7.338) | 4 → 5 |
| pvqd-bl03-enss | (5176.5, 1321.2, 1.059, 5.674) | (4887.8, 1034.1, 0.149, 4.595) | 4 → 5 |

The reduced upper band generally lowers CoG and narrows spread. Skewness and
kurtosis can change substantially because the removed high-frequency tail
contributes strongly to higher moments. CoG need not decrease for an aggregate:
resampling also changes the detector's high-band/total-power ratio, frame grid,
and segment selection (for example, thorsten-ce775b loses one segment).
The newly detected thorsten-4dd341 and changed counts are expected consequences
of making the no-preprocess path use the existing web-path signal and detector.
This is a measurement-method change; legacy 1–11 kHz moments must not be
interpreted as longitudinal voice change. All four moments are versioned as 2.

The regression fixture uses broad frication across the anti-alias transition
and the former 8–11 kHz extension. It asserts exact result equality with and
without preprocessing at 16, 22.05, 44.1 and 48 kHz, including all moments and
segment metadata. The fixed-band test separately excludes power above 8 kHz.

## Metric-change checklist

- Engine: shared batch detector canonicalizes its signal; all gating methods
  reuse it. Streaming retains its frame API and now uses the fixed band.
- Results/serialization: existing nullable complement fields carry independent
  availability; regression checks round-trip a harmonic-free result.
- Range/profile policy: unchanged; sibilants remain descriptive.
- Registry/output: existing CPPS/LTAS/jitter/shimmer displays already depend on
  their own populated fields, not harmonic evidence. No new UI fields needed.
- Evidence: harmonic availability remains separate from the complement container.
- Docs: sibilant band, preprocessing behavior and complement availability updated;
  `make docs` regenerated the ignored site output.
- Benchmarks: per-suite replay above; no baselines rewritten.
