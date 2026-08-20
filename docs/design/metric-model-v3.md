# Metric Model V3

> **Historical (2026-07):** this design shipped. It is kept as the record of
> the V3 decisions and their spike evidence; it no longer describes pending
> work. Current metric-surface guidance lives in `design-system.md` and the
> registry defaults documented in `CLAUDE.md` / `canonical-default-metrics.md`.

## Summary

Metric Model V3 incorporates empirical findings from the FormantPath evaluation
spike (PR #95) and PESTO pitch evaluation spike (PR #96), formalizes the role of
CPPS (PR #93), and makes all outstanding extractor and schema decisions.

V3 is a conservative evolution of V2: no extractor swaps, no new classified
metrics, no breaking schema changes. The spike data shows that both candidate
replacements (FormantPath for formants, PESTO for pitch) produce unacceptable
drift against current baselines. CPPS is promoted to a first-class descriptive
metric but remains unclassified.

## Decision Record

### Decision 1: FormantPath — No-Go

**Verdict**: Do not adopt FormantPath. Continue using the Escudero-style
corridor search.

**Quantitative justification** (from `spikes/formantpath_summary.md`):

- **public-seed** (50 entries): Corridor was smoother on 49/50 entries;
  FormantPath smoother on only 1/50.
  Mean formant dispersion drift = 62.3 Hz (tolerance = 40 Hz abs / 3% rel),
  exceeding the dispersion tolerance on 31/50 entries.
  Mean F2 drift = 89.2 Hz (tolerance = 120 Hz). Mean F3 drift = 119.0 Hz
  (tolerance = 150 Hz). VTL drift exceeded tolerance on 35/50 entries.
- **sustained-vowel** (10 entries): Lower drift (F1 mean 7.9 Hz, F2 9.4 Hz),
  but corridor still smoother on 10/10 entries. F4 drift = 118.3 Hz with 2
  tolerance exceedances; dispersion drift exceeded tolerance on 2/10 entries.
- **Roughness**: Mean corridor roughness 13.6M vs FormantPath 36.9M
  (public-seed). FormantPath's per-frame dynamic-programming ceiling selection
  produces noisier tracks than a single globally-optimal ceiling.
- **Runtime**: FormantPath is ~40% faster (164 ms vs 276 ms), but speed is not
  a bottleneck for this tool's use case (single-recording analysis).

**Rationale**: FormantPath's per-frame ceiling selection was designed for
running-speech formant tracking where the optimal ceiling varies across vowels.
For whole-recording median computation (our primary use case), a single global
ceiling with roughness minimization produces more stable results. The dispersion
drift alone (62.3 Hz mean, tolerance 40 Hz) would require re-blessing all
baselines and shifting classification boundaries — an unacceptable regression
for users tracking progress over time.

**Revisit conditions**: Re-evaluate if (a) we move to per-segment formant
tracking as the primary surface, or (b) Praat ships a FormantPath variant with
configurable smoothing constraints.

### Decision 2: PESTO — Reject for Now

**Verdict**: Do not adopt PESTO v2. Continue using Praat AC with De Looze-Hirst
adaptive bounds.

**Quantitative justification** (from `spikes/pesto_summary.md`):

- **Overall**: 90 tolerance exceedances across 60 entries at the best
  threshold (0.3).
- **public-seed** (50 entries): Mean pitch median drift = 11.6 Hz (tolerance =
  5.0 Hz). Max drift = 97.5 Hz. Range drift mean = 273.3 Hz (tolerance =
  8.0 Hz). Std dev drift mean = 26.3 Hz (tolerance = 5.0 Hz).
- **sustained-vowel** (10 entries): Excellent results — mean drift 0.49 Hz,
  median drift 1.21 Hz, 100% per-frame agreement. This confirms PESTO is
  accurate on clean sustained vowels but struggles with running speech.
- **Per-frame agreement**: 95.6% within 1 semitone on public-seed — the raw
  F0 estimates are close, but voicing decisions and summary statistics diverge.
- **Runtime**: PESTO is ~10x slower than Praat (ratio 9.47 on public-seed,
  11.12 on sustained-vowel). This is the opposite of the expected advantage.
- **Dependency cost**: torch = 328.6 MB, torchaudio = 2.4 MB, pesto-pitch =
  0.7 MB. Total ~331 MB of transitive dependencies for a pitch tracker.

**Rationale**: The high per-frame agreement (95.6%) shows PESTO's F0 estimates
are fundamentally sound. The problem is voicing decisions: at threshold 0.3,
PESTO voices more frames than Praat (mean percentage_voiced drift = 0.124),
which inflates range and variability statistics. At higher thresholds, median
drift worsens. No threshold produces acceptable summary-statistic parity.

The dependency cost is prohibitive for a CLI tool: adding 331 MB of torch for
a pitch tracker that is 10x slower and less accurate on summary statistics is
not justified.

**Revisit conditions**: Re-evaluate when (a) an ONNX runtime path is available
for pesto-pitch (~30 MB instead of ~330 MB), (b) a voicing-decision calibration
layer is added to pesto-pitch, or (c) we expose per-frame F0 and need a tracker
with better temporal resolution. If revisited, consider as opt-in
(`--pitch-tracker=neural`) rather than a default swap.

### Decision 3: CPPS Role — Descriptive Parallel Metric

**Verdict**: CPPS stays as a descriptive metric parallel to HNR. It does not
enter the `preferred_metric` voice-quality ladder and is not classified.

**Rationale**:

- CPPS (`VoiceQualityResult.cpps_db`) measures vocal periodicity via cepstral
  analysis. It is conceptually distinct from spectral-tilt measures (H1-H2,
  H1*-A3*, residual H1*) — it measures *how periodic* the voice is, not *how
  the source spectrum is shaped*.
- The `preferred_metric` ladder ranks spectral-tilt variants by measurement
  quality. CPPS would not be a substitute for any of them; it provides
  complementary information.
- No published normative thresholds for gender perception exist for CPPS.
  Clinical CPPS thresholds (e.g., Heman-Ackah et al. 2014: CPPS < 5.16 dB
  for dysphonia) are voice-disorder boundaries, not gender-perception
  boundaries. We should not manufacture classification ranges without
  perceptual validation data.
- CPPS is already registered in `metric_registry.py` as `SECONDARY` category
  with an appropriate tooltip. This is the correct placement.

**Benchmark tolerance**: `cpps_db` tolerance is abs=2.0, rel=0.1 — already
blessed on both suites. No changes needed.

**Future direction**: If perceptual studies produce gender-associated CPPS
ranges, they can be added to `ranges.py` and `ALL_RANGES` in a future version
without schema changes.

### Decision 4: Classified Metric Set — No Changes

**Verdict**: `pitch.median` and `formants.whole_recording.formant_dispersion_hz`
remain the only classified metrics. Discrete M/A/F labels remain. Continuous
`MetricRanges.position()` scoring continues to coexist.

**Rationale**:

- Both spike extractors failed to produce acceptable drift, so no extractor
  changes are being made. Classification boundaries are stable.
- The V2 position was explicitly that new metrics should not be classified
  without perceptual validation. No new perceptual validation data has emerged.
- Adding classification to descriptive metrics (HNR, CPPS, voice quality)
  remains a non-goal per V2's decision record.
- Continuous scoring via `position()` already provides the progress-tracking
  surface users need. Replacing discrete labels would require UX redesign
  with no demonstrated benefit.

**Classification boundaries** (unchanged from V2):

| Metric | Masculine | Androgynous | Feminine |
|--------|-----------|-------------|----------|
| Pitch median (Hz) | 90-155 | 155-165 | 165-255 |
| Formant dispersion (Hz) | 990-1100 | 1100-1175 | 1175-1300 |

### Decision 5: V3 Schema Shape

**Verdict**: Additive-only changes. No fields removed or renamed.

**New field**:

```python
@dataclass
class AnalysisResult:
    # ... existing fields unchanged ...
    schema_version: int = 2  # default 2 for backward compat; new payloads set 3
```

`schema_version` is an explicit version tag on serialized payloads. V2 payloads
(which lack this field) deserialize with the default value of 2. New payloads
produced by V3-era code set `schema_version=3`.

**No fields removed**:

- `spectral_tilt` remains as a legacy alias. The V2 compatibility window has
  not elapsed. Removal is deferred to V4.
- All other fields remain at their current types and semantics.

**CPPS** (`VoiceQualityResult.cpps_db`): Already added in PR #93. No further
schema changes needed.

**Serialization**:

```python
# In AnalysisResult.to_dict():
result["schema_version"] = self.schema_version

# In AnalysisResult.from_dict():
schema_version=data.get("schema_version", 2)
```

### Decision 6: Saved-Session Compatibility

**Verdict**: Full backward compatibility with V2 payloads. No migration
required.

**How old payloads load under V3**:

1. `AnalysisResult.from_dict()` already uses `.get()` with defaults for all
   optional fields. V2 payloads lacking `schema_version` get `schema_version=2`.
2. V2 payloads lacking `cpps_db` get `cpps_db=None` (already handled).
3. The `spectral_tilt` ↔ `voice_quality.raw_h1_h2_db` backfill logic in
   `AnalysisResult.__post_init__()` continues to work unchanged.
4. No field has been removed, renamed, or had its type changed.

**Forward compatibility**: V3 payloads loaded by V2-era code will have an
unrecognized `schema_version` key in the dict. Since `from_dict()` uses
explicit key access (not `**kwargs` unpacking), unknown keys are silently
ignored. This is safe.

**Mixed-version history**: After V3 lands, `history.json` files will contain
a mix of V2 payloads (no `schema_version`) and V3 payloads
(`schema_version=3`). The history and comparison systems must tolerate this.
Since both systems operate on deserialized `AnalysisResult` objects (not raw
dicts), and the object shape is additive-only, mixed-version history works
without special handling.

**Display compatibility**: The metric registry reads from the `AnalysisResult`
object, not raw dicts. Since the object shape is additive-only, all existing
display logic continues to work. New CPPS display is gated on
`cpps_db is not None`.

**Invariants**:

- V3 readers must not rewrite or eagerly migrate historical payloads in place.
- V3 readers must not synthesize CPPS values for old payloads that lack them.
- If a future `schema_version` value is unrecognized, readers should degrade
  gracefully (load what they can) rather than crash.

### Decision 7: Benchmark Strategy

**Verdict**: No re-blessing needed for V3. Current baselines remain valid.

**Current state**:

- `public-seed-v13` and `sustained-vowel-v12`: Both blessed with CPPS
  tolerances (PR #93). All CI checks pass.
- Formant and pitch extractors are unchanged, so existing baselines are valid.

**Re-bless cadence**:

- Re-bless only when an extractor change produces values outside current
  tolerances. Since V3 makes no extractor changes, no re-bless is needed.
- If a future version changes an extractor (e.g., adopts ONNX-PESTO),
  re-bless with a version bump (e.g., `public-seed-v14`).

**Tolerance adjustments**:

- No tolerance changes for V3. Current tolerances are calibrated to the
  Praat AC + corridor search extractors.
- If an extractor swap is made in a future version, tolerances should be
  re-evaluated based on the new extractor's characteristics.

### Decision 8: API Surface

**Verdict**: Minimal changes. One new field on `AnalysisResult`.

| Type | Change | Description |
|------|--------|-------------|
| `AnalysisResult` | Add `schema_version: int = 2` | Explicit payload version |
| `AnalysisResult.to_dict()` | Serialize `schema_version` | Always include in output |
| `AnalysisResult.from_dict()` | Read `schema_version` | Default to 2 if absent |
| `AnalysisConfig` | No changes | No new extractor options |
| `FormantResult` | No changes | Corridor search unchanged |
| `VoiceQualityResult` | No changes | CPPS already added in PR #93 |
| `PitchResult` | No changes | Praat AC unchanged |

**Not added**:

- No `--pitch-tracker` or `--formant-method` flags on `AnalysisConfig`. The
  spike data does not justify alternative extractors at this time.
- No `cpps_ranges` or CPPS classification. Descriptive-only per Decision 3.

## Spike Data Appendix

### FormantPath Spike (PR #95)

Full results: `spikes/formantpath_results.json`, `spikes/formantpath_summary.md`

Key finding: The Escudero corridor search with roughness minimization
outperforms Praat FormantPath on both benchmark suites for whole-recording
median formant computation. FormantPath is faster but noisier.

### PESTO Spike (PR #96)

Full results: `spikes/pesto_results.json`, `spikes/pesto_summary.md`

Key finding: PESTO v2 has excellent per-frame agreement (95.6%) but divergent
summary statistics due to voicing-decision differences. The torch dependency
(328.6 MB) and 10x runtime penalty make it unsuitable as a default.

### CPPS (PR #93)

CPPS extraction via Praat `Get CPPS` with `"Robust"` trend fitting is stable
and benchmarked. Tolerance: abs=2.0 dB, rel=10%.

## Migration from V2

V3 is a strict superset of V2. Migration is automatic:

1. V2 payloads load unchanged via `from_dict()`.
2. V3 payloads include `schema_version=3` for forward identification.
3. No consumer code changes are required unless consuming `schema_version`.
4. `spectral_tilt` remains available; consumers should prefer
   `voice_quality.preferred_metric` when available.

## Next-Round Candidates (V4)

Items deferred from V3 that should be re-evaluated for V4:

- **PESTO via ONNX runtime**: If pesto-pitch ships an ONNX backend (~30 MB),
  re-run the spike with the lighter dependency path.
- **FormantPath with per-segment tracking**: If the product moves toward
  per-vowel formant tracking as the primary display surface, FormantPath's
  per-frame ceiling selection may be advantageous.
- **CPPS classification**: If perceptual studies establish gender-associated
  CPPS ranges, add to `ranges.py`.
- **Residual H1* validation**: Residual H1* is already integrated into the
  `preferred_metric` ladder (as `residual_h1`). V2 listed "residual H1*
  voice-quality work" as a next-round candidate. V3 considers this addressed
  by the existing implementation — no further action is needed unless
  perceptual validation studies challenge the current ladder ordering.
- **`spectral_tilt` removal**: Remove the legacy alias after confirming no
  active consumers depend on it. Requires one full version window beyond V3.
- **Per-frame F0 exposure**: If users request pitch contour visualization,
  PESTO's per-frame output would be relevant.
- **SNR estimation**: Full signal-to-noise ratio metric, replacing the
  current qualitative low-sample-rate warning.

## Out of Scope

Unchanged from V2:

- No global femininity / masculinity score
- No hidden weighting of descriptive metrics
- No WLP-AME, LTAS, intonation scoring, TWVQ, or calibrated SPL
- No new benchmark corpora in this version
