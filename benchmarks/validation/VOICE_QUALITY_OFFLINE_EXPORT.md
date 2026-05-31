# Voice-Quality Offline Export Workflow

This workflow lets the gold-standard benchmark lane read selected
voice-quality/timbre metrics from frozen offline CSV exports without adding
MATLAB, openSMILE, or other heavy tools as runtime dependencies. The schema is
used by a real openSMILE eGeMAPSv02 export for local jitter/shimmer and remains
compatible with future VoiceSauce/COVAREP exports for CPPS-style measures.

## Boundary

- Acoustic agreement check only.
- No pathology, diagnosis, perceptual outcome, listener, gender-classification,
  clinical, or treatment-validity claim.
- Frozen rows are benchmark fixtures. They document an export shape and catch
  mapping drift; they are not a natural-speech validation corpus.

## CSV schema

The checked-in fixtures live at:

- `benchmarks/validation/frozen_voice_quality_offline_fixture_v2_opensmile.csv`
  for openSMILE local jitter/shimmer rows.
- `benchmarks/validation/frozen_voice_quality_offline_fixture_v1.csv` for the
  older analyzer-captured CPPS continuity row.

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

## openSMILE export

The reproducible openSMILE path is:

```bash
uv run python -m benchmarks.validation.export_opensmile \
  --output benchmarks/validation/frozen_voice_quality_offline_fixture_v2_opensmile.csv
```

By default the exporter selects the `gold-standard` suite's
`synthetic_voice_quality` rows, materializes and normalizes those WAVs, runs
the Python `opensmile` package with `FeatureSet.eGeMAPSv02` and
`FeatureLevel.Functionals`, and writes schema-valid comparator rows.

Unit mapping:

- `jitterLocal_sma3nz_amean` is an openSMILE fraction and becomes
  `voice_quality.jitter_local_percent` after multiplying by 100.
- `shimmerLocaldB_sma3nz_amean` is an openSMILE dB amplitude ratio functional.
  The exporter converts it to `voice_quality.shimmer_local_percent` with
  `(10 ** (dB / 20) - 1) * 100`. This makes the units comparable for a
  deterministic acoustic agreement check, but it does not claim the openSMILE
  dB functional is identical to Praat's local shimmer percentage.
- eGeMAPSv02 does not expose CPP/CPPS. CPPS remains on the existing continuity
  fixture until a VoiceSauce/COVAREP-style export is added.

After updating a fixture, run:

```bash
make bench-gold
```

`benchmarks.compare` emits `comparator_delta` warnings when a frozen comparator
value diverges from the current analyzer value beyond the configured metric
tolerance. Keep raw external exports out of commits unless their source-data
license explicitly permits redistribution.

## Current fixture

`frozen_voice_quality_offline_fixture_v2_opensmile.csv` covers the three
project-generated synthetic voice-quality rows (`clean`, `breathy`, `rough`)
for local jitter and local shimmer using openSMILE eGeMAPSv02. The comparator
loader layers those rows over `frozen_voice_quality_offline_fixture_v1.csv`,
which still supplies CPPS continuity values captured from the analyzer. This
keeps CPPS explicitly unanchored while making jitter/shimmer external
cross-tool acoustic agreement checks. PVQD/SVD natural-speech perturbation
anchors and CPPS exports remain follow-up work.
