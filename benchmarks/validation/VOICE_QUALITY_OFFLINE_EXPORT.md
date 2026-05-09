# Voice-Quality Offline Export Workflow

This workflow lets the gold-standard benchmark lane read selected
voice-quality/timbre metrics from frozen offline CSV exports without adding
MATLAB, openSMILE, or other heavy tools as runtime dependencies. The schema is
compatible with future VoiceSauce/openSMILE-derived exports, but the current
checked-in fixture is an analyzer-captured parser fixture.

## Boundary

- Acoustic agreement check only.
- No pathology, diagnosis, perceptual outcome, listener, gender-classification,
  clinical, or treatment-validity claim.
- Frozen rows are benchmark fixtures. They document an export shape and catch
  mapping drift; they are not a natural-speech validation corpus.

## CSV schema

The checked-in fixture lives at
`benchmarks/validation/frozen_voice_quality_offline_fixture_v1.csv`.

Required columns:

| Column | Meaning |
| --- | --- |
| `entry_id` | Benchmark `CorpusEntry.entry_id`. |
| `comparator` | Must be `voice_quality_offline` for this harness. |
| `metric_path` | Vocal Analyzer metric path, for example `voice_quality.cpps_db`. |
| `value` | Numeric reference value in the same unit as `metric_path`. |

Recommended audit columns:

| Column | Meaning |
| --- | --- |
| `tool` | External tool or fixture source, such as `openSMILE`, `VoiceSauce`, or `offline_vq_export`. |
| `tool_version` | Tool version, config hash, or documented workflow label. |
| `workflow_version` | Export protocol version. |
| `unit` | Unit after conversion into Vocal Analyzer payload units. |
| `source_column` | Raw external column that produced the metric. |
| `notes` | Short acoustic-only caveat. |

## Export steps

1. Run the benchmark normalization step so audio paths are stable:

   ```bash
   uv run python -m benchmarks.normalize --suite gold-standard
   ```

2. Export the selected normalized WAV rows in an external tool. Suggested
   starting points:

   - openSMILE GeMAPS/eGeMAPS perturbation and HNR-style descriptors.
   - VoiceSauce for H1/H2/H1-A3-style source-spectrum measures where the audio
     license permits storing derived outputs.

3. Convert raw tool columns into Vocal Analyzer metric paths and units.
   Examples:

   - Jitter fractions become `voice_quality.jitter_local_percent` after
     multiplying by 100 when the external tool reports a fraction.
   - Shimmer fractions become `voice_quality.shimmer_local_percent` after
     multiplying by 100 when the external tool reports a fraction.
   - CPPS stays `voice_quality.cpps_db` when exported in dB with compatible
     settings.

4. Save the converted CSV using the schema above. Keep raw external exports
   out of commits unless their source-data license explicitly permits
   redistribution.

5. Run:

   ```bash
   make bench-gold
   ```

   `benchmarks.compare` emits `comparator_delta` warnings when a frozen
   comparator value diverges from the current analyzer value beyond the
   configured metric tolerance.

## Current fixture

`frozen_voice_quality_offline_fixture_v1.csv` covers the three project-generated
synthetic voice-quality rows (`clean`, `breathy`, `rough`) for CPPS, local
jitter, and local shimmer. The seed values were captured from the analyzer to
exercise the CSV schema, parser, manifest wiring, and comparator-delta path;
they are not external VoiceSauce/openSMILE agreement evidence until a real
offline export replaces or extends them. This keeps the comparator path
exercised in CI while PVQD/SVD natural-speech rows and full
VoiceSauce/openSMILE exports remain follow-up work.
