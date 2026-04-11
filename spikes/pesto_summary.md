# PESTO Pitch Evaluation Spike

Generated: 2026-04-11T03:40:01.756970+00:00
Selected threshold: 0.3
PESTO version: 2.0.1, torch version: 2.11.0


## Suite: public-seed

- Entries: 50

### Drift Summary

| Metric | Mean | Median | Max | Exceeds |
|--------|------|--------|-----|---------|
| mean | 17.646 | 13.665 | 99.400 | 34 |
| median | 11.573 | 3.760 | 97.500 | 18 |
| min | 20.671 | 10.320 | 116.250 | 28 |
| max | 262.449 | 206.130 | 1311.550 | 37 |
| std_dev | 26.296 | 17.145 | 135.620 | 38 |
| std_dev_semitones | 1.289 | 0.790 | 4.440 | 29 |
| range | 273.302 | 200.905 | 1308.700 | 45 |
| percentage_voiced | 0.124 | 0.058 | 0.404 | 28 |

### Runtime

- Mean PESTO/Praat ratio: 9.4671

### Per-Frame Agreement

- Mean agreement (within 1 semitone): 95.6%

## Suite: sustained-vowel

- Entries: 10

### Drift Summary

| Metric | Mean | Median | Max | Exceeds |
|--------|------|--------|-----|---------|
| mean | 0.488 | 0.435 | 0.960 | 0 |
| median | 1.209 | 1.265 | 2.500 | 0 |
| min | 5.919 | 4.420 | 14.300 | 4 |
| max | 4.719 | 3.010 | 13.890 | 2 |
| std_dev | 0.195 | 0.205 | 0.540 | 0 |
| std_dev_semitones | 0.021 | 0.020 | 0.050 | 0 |
| range | 10.336 | 10.760 | 23.970 | 7 |
| percentage_voiced | 0.016 | 0.015 | 0.025 | 0 |

### Runtime

- Mean PESTO/Praat ratio: 11.1249

### Per-Frame Agreement

- Mean agreement (within 1 semitone): 100.0%

## Dependency Analysis

- **pesto-pitch**: 2.0.1 (0.7 MB)
- **torch**: 2.11.0 (328.6 MB)
- **torchaudio**: 2.11.0 (2.4 MB)
- **onnxruntime**: not installed (N/A)

## Recommendation

**Reject for now**: 90 tolerance exceedances across 60 entries.

