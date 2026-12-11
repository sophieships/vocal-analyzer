# Vocal Analyzer — design system: voice and copy (§7)

Part of the design system specification; [Design system](DESIGN.md) is the index.

## 7. Voice and copy

**Names, always.** Pitch (detail: median pitch, Hz). Resonance (detail: formant dispersion, Hz, or cm when chosen). Expressiveness (pitch variation, ST). **your band** — never "target", "goal range" or "target band". The one exception is **starting target**, the pitch an adaptive exercise starts from ("Use 120 Hz as my starting target", approved 2026-10-21; Glossary defines it); it is not the band. profile (feminine / masculine / androgynous reference, or Tracking only). reference ranges (the population masculine, androgynous and feminine ranges). recording and take as in the table below.

**Headline patterns.** Past tense for a recording, present for live; second person; "under / over", never "below / above target". A headline names every metric that has a band and drops none. When the metrics' statuses differ, it says so: "Pitch and weight inside your band; resonance 46 Hz under." This rule governs the examples below and the rewrites further down.

- Your pitch sat inside your band.
- Your pitch sat 12 Hz under your band.
- Your resonance sat near your band, 15 Hz under.
- Your pitch and resonance both sat inside your bands.
- Live: inside your band · 46 Hz over your band · near your band, 9 Hz over
- Status phrases (one shared function, Design system §4): inside your band · near your band, 15 Hz under · 46 Hz under your band · about before the number at low confidence · at the edge of your band within the band-edge tolerance
- Delta: 11 Hz toward your band since last time · steady · 4 Hz further from your band
- No band: Your pitch was 181 Hz. (nothing more)

No verdict words: pass, score, feminine-leaning, good, bad, streak, missed. No praise, no exclamation marks, no "just".

**Where honesty copy lives — two places, once each.** (1) A provenance caption under every band: "from your reference profile" / "your custom band". (2) The explain sheet, which carries the evidence tier, what the metric is not, and any condition in this take that lowered confidence; a small "conditions" chip on the metric opens it. Nothing else is footnoted. Citations, environment variables and model names stay in the docs behind "Read more".

**Sample profile.** Every example, canvas and Figma frame uses one sample profile, the feminine reference: pitch 165–255 Hz, resonance 1175–1300 Hz, expressiveness 3.0–6.0 ST. No other demo band is used for the same profile.

**One name per thing** (16 Nov 2026). Every string uses these names and no other for the same thing.

| Name | What it is | Not |
|---|---|---|
| the analyzer | The download that runs analysis in the browser version, and the Settings section that holds it | analysis runtime, analysis engine, acoustic runtime, package |
| your band | The user's own range for a metric | target band, goal band, pitch target |
| Tracking only | The profile with no bands | Tracking only (no target) |
| Recordings | The page that lists recordings | Studio |
| persistent storage | Storage the browser will not clear to free space | protected from clean-up |
| session and stage | Practice's plan for today and its parts | ladder, plan |
| recording | Anything listed in Recordings, added or saved from Practice | take, when it can be an added file |
| take | Something recorded in Practice, before or after it is saved | |
| reading | What Recordings shows for one recording | report |
| profile | A reference profile or Tracking only | base profile |

**Small rules.** Sentences, not middle-dot strings ("Oct 15, 0:03", not "Oct 15 · 0:03"). Dates are month first: "Oct 15". American spelling in every string. No serial comma. A subtitle or helper line appears only when it adds a fact the label lacks. A reassurance or a limit is stated once per flow. Errors name a condition of the recording or device. Progress says what is happening and how long. Numbers always with a unit.

**Five rewrites.**

1. *Studio verdict.* Before: "Feminine-leaning pitch, feminine-leaning resonance. Median 200 Hz sits inside your 165–255 Hz target band ✎. Resonance is tracking well too — both leads are in their target bands." After — headline: **Your pitch and resonance both sat inside your bands.** Subline: "Median pitch 200 Hz, resonance 1227 Hz. Bands from your reference profile — change them."
2. *Analyzer download consent.* Title: **Download the analyzer to this browser?** No body line; four facts carry it: **Size** (`"<N> MB; updates download only the parts that change"`, filled from the release manifest's compressed transfer size), **Kept** (`"In this browser, for later visits and offline use, until this site's data is cleared"`), **Privacy** (`"Vocal Analyzer runs in this browser. It measures and saves your voice on this device and uploads nothing."`), **For** (`"Analyzing the takes you save and the files you add"`). Buttons: **Download and continue** · **Not now** (shared across every surface, [System states §4](SYSTEM-STATES.md#4-specific-flows)).
3. *Practice gauge tooltip* (~70 words, hover only). After — the explain sheet for "Live pitch": "Your pitch right now, with the last eight seconds behind it. Gaps are moments the analyzer wasn't sure. This is a preview; the saved take gets a full reading afterward." Evidence: live preview — not kept as a measurement.
4. *PVQD caption.* Before: "PVQD perception · severity 23 / 100 · CAPE-V VAS (predicted) · not a gender score · typical held-out error (MAE) on PVQD: 9.1". After — label "Voice quality, estimated", value **severity 23 / 100**, and no caption (Recordings reading revision 2). Its explain sheet says: "How a clinician might rate the overall quality of your voice from 0 to 100, estimated by a model; 0 is a voice with nothing unusual to hear. It is not about gender, and it is not a diagnosis. Typically off by about 9 points.", the last sentence from this take's typical error. Evidence: externally validated perception.
5. *Settings resonance help.* **Resonance** reads “How bright or dark your voice sounds, as one number for a whole recording. Higher is brighter. In Display, choose cm to show it as apparent tract length.”

### Where audio goes

One sentence per build and page host, shared by Practice's `"Waiting for your browser"` notice, first run's Privacy fact, analyzer download consent's Privacy fact, and the Recordings empty state note. Loopback includes `localhost`, IPv4 loopback, and IPv6 loopback (port-forwarded pages read as loopback).

| Case | Voice | Files |
| --- | --- | --- |
| Installed, loopback host | Vocal Analyzer runs on this computer. It measures and saves your voice here and sends it nowhere else. | Vocal Analyzer runs on this computer. It measures and saves the files you add here and sends them nowhere else. |
| Installed, other host | Vocal Analyzer runs on `<host>`. This browser sends your voice to that computer, which measures and saves it. Until you save or discard a take, this browser also keeps a copy. | Vocal Analyzer runs on `<host>`. This browser sends the files you add to that computer, which measures and saves them. |
| Browser version | Vocal Analyzer runs in this browser. It measures and saves your voice on this device and uploads nothing. | Vocal Analyzer runs in this browser. It measures and saves the files you add on this device and uploads none of them. |
