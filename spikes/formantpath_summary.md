# FormantPath Evaluation Spike

Generated: 2026-04-11T03:48:51.879359+00:00


## Suite: public-seed

- Entries attempted: 50
- Successful: 50
- Failed: 0

### Drift Summary

| Metric | Mean | Median | Max | Exceeds Tolerance |
|--------|------|--------|-----|-------------------|
| f1_median | 23.2 | 8.8 | 138.3 | 3 |
| f2_median | 89.2 | 61.1 | 386.5 | 12 |
| f3_median | 119.0 | 80.7 | 598.4 | 12 |
| f4_median | 212.4 | 163.6 | 663.5 | 22 |
| formant_dispersion_hz | 62.3 | 47.3 | 191.7 | 31 |
| vtl_cm | 1.0 | 0.8 | 3.6 | 35 |

### Roughness Comparison

- FormantPath smoother: 1 entries
- Corridor smoother: 49 entries
- Tied: 0 entries
- Mean corridor roughness: 13606559.0
- Mean FormantPath roughness: 36864373.0

### Runtime

- Mean corridor: 275.8 ms
- Mean FormantPath: 164.0 ms

### Per-Entry Drift

| Entry | F1 | F2 | F3 | Disp | Roughness Δ |
|-------|-----|-----|-----|------|-------------|
| cmu-bdl-a0001 | 17.2 | 220.2 | 147.3 | 40.2 | 51476196.0 |
| cmu-bdl-a0010 | 9.2 | 304.3 | 146.9 | 49.6 | 57677882.0 |
| cmu-bdl-a0030 | 4.2 | 62.8 | 60.8 | 32.1 | 4005438.0 |
| cmu-bdl-a0050 | 19.5 | 179.7 | 225.0 | 45.7 | 20630010.0 |
| cmu-clb-a0001 | 80.7 | 8.5 | 104.4 | 83.1 | 34706783.0 |
| cmu-clb-a0010 | 1.9 | 84.1 | 2.7 | 4.5 | 11392373.0 |
| cmu-clb-a0030 | 31.4 | 15.9 | 12.0 | 22.9 | -927904.0 |
| cmu-clb-a0050 | 23.8 | 3.6 | 135.8 | 65.5 | 25655027.0 |
| cmu-rms-a0001 | 48.3 | 183.4 | 116.9 | 67.0 | 27416169.0 |
| cmu-rms-a0010 | 9.5 | 139.0 | 75.4 | 111.6 | 39117875.0 |
| cmu-rms-a0030 | 43.8 | 107.6 | 53.1 | 27.6 | 19227812.0 |
| cmu-rms-a0050 | 38.3 | 104.4 | 352.2 | 159.0 | 71399478.0 |
| cmu-slt-a0001 | 10.7 | 14.8 | 16.7 | 16.0 | 522017.0 |
| cmu-slt-a0010 | 8.2 | 11.5 | 0.8 | 2.5 | 16736316.0 |
| cmu-slt-a0030 | 0.5 | 0.4 | 1.2 | 0.4 | 430769.0 |
| cmu-slt-a0050 | 0.3 | 2.5 | 7.1 | 7.3 | 9501959.0 |
| ravdess-actor01-neutral | 34.6 | 26.8 | 71.5 | 48.9 | 18132485.0 |
| ravdess-actor01-calm-low | 5.1 | 54.6 | 49.4 | 67.7 | 5388324.0 |
| ravdess-actor01-calm-high | 0.6 | 111.6 | 66.8 | 79.0 | 21081363.0 |
| ravdess-actor01-happy-low | 19.1 | 50.5 | 92.5 | 45.1 | 21644080.0 |
| ravdess-actor01-happy-high | 3.4 | 4.8 | 31.8 | 31.6 | 25978325.0 |
| ravdess-actor01-sad | 49.5 | 93.8 | 148.0 | 39.5 | 29189557.0 |
| ravdess-actor01-angry-low | 4.7 | 244.0 | 109.0 | 27.0 | 14517130.0 |
| ravdess-actor01-angry-high | 138.3 | 325.7 | 339.4 | 104.2 | 42545867.0 |
| ravdess-actor01-fearful | 52.8 | 60.0 | 82.8 | 6.2 | 11010096.0 |
| ravdess-actor01-disgust | 3.4 | 13.0 | 11.8 | 42.4 | 31695623.0 |
| ravdess-actor01-surprise | 11.6 | 54.7 | 73.5 | 49.8 | 14702199.0 |
| ravdess-actor02-neutral | 0.6 | 11.8 | 0.9 | 8.4 | 5096281.0 |
| ravdess-actor02-calm-low | 5.6 | 12.6 | 18.6 | 23.8 | 3581669.0 |
| ravdess-actor02-happy-low | 8.5 | 85.1 | 72.3 | 73.6 | 878788.0 |
| ravdess-actor02-sad | 0.2 | 7.6 | 0.9 | 1.1 | 5336305.0 |
| ravdess-actor02-angry-high | 7.1 | 31.9 | 130.6 | 44.8 | 575699.0 |
| emov-bea-neutral-0001 | 1.1 | 1.9 | 20.5 | 39.8 | 1653614.0 |
| emov-bea-amused-0001 | 0.7 | 14.1 | 36.5 | 12.3 | 6740569.0 |
| emov-bea-anger-0011 | 101.2 | 386.5 | 598.4 | 128.7 | 29113687.0 |
| emov-jenie-neutral-0001 | 2.3 | 0.9 | 2.1 | 0.8 | 4425276.0 |
| emov-jenie-amused-0001 | 1.0 | 3.6 | 2.3 | 3.4 | 721486.0 |
| emov-jenie-anger-0011 | 4.9 | 62.3 | 93.1 | 40.5 | 3525681.0 |
| emov-sam-neutral-0001 | 2.7 | 81.0 | 244.2 | 126.8 | 12204667.0 |
| emov-sam-amused-0001 | 12.4 | 62.3 | 137.7 | 58.0 | 28725690.0 |
| emov-sam-anger-0011 | 51.9 | 58.3 | 330.2 | 87.8 | 26923464.0 |
| emov-josh-neutral-0001 | 57.8 | 90.3 | 182.4 | 127.6 | 32021011.0 |
| emov-josh-amused-0001 | 62.4 | 128.2 | 241.7 | 191.7 | 63856081.0 |
| emov-josh-neutral-0010 | 58.5 | 305.2 | 60.5 | 93.8 | 62549166.0 |
| thorsten-4dd341 | 3.4 | 66.2 | 161.3 | 110.1 | 77571697.0 |
| thorsten-26e059 | 2.0 | 56.2 | 132.5 | 174.5 | 13267349.0 |
| thorsten-d3d6f7 | 6.4 | 204.9 | 279.6 | 68.5 | 18446146.0 |
| thorsten-805dcc | 75.1 | 13.0 | 250.4 | 190.6 | 19659479.0 |
| thorsten-6583be | 19.8 | 104.1 | 78.6 | 121.7 | 69707707.0 |
| thorsten-ce775b | 5.2 | 187.1 | 341.7 | 111.6 | 51455941.0 |

## Suite: sustained-vowel

- Entries attempted: 10
- Successful: 10
- Failed: 0

### Drift Summary

| Metric | Mean | Median | Max | Exceeds Tolerance |
|--------|------|--------|-----|-------------------|
| f1_median | 7.9 | 1.9 | 55.2 | 0 |
| f2_median | 9.4 | 3.1 | 61.9 | 0 |
| f3_median | 11.8 | 12.5 | 28.2 | 0 |
| f4_median | 118.3 | 33.5 | 510.4 | 2 |
| formant_dispersion_hz | 34.7 | 6.6 | 155.0 | 2 |
| vtl_cm | 0.6 | 0.1 | 2.7 | 2 |

### Roughness Comparison

- FormantPath smoother: 0 entries
- Corridor smoother: 10 entries
- Tied: 0 entries
- Mean corridor roughness: 1641540.5
- Mean FormantPath roughness: 10572493.4

### Runtime

- Mean corridor: 472.9 ms
- Mean FormantPath: 278.6 ms

### Per-Entry Drift

| Entry | F1 | F2 | F3 | Disp | Roughness Δ |
|-------|-----|-----|-----|------|-------------|
| spaa-female-a | 0.8 | 4.7 | 16.8 | 155.0 | 51646251.0 |
| spaa-female-e | 1.6 | 3.2 | 28.2 | 135.6 | 35914.0 |
| spaa-female-i | 2.3 | 3.0 | 22.3 | 21.0 | 6919216.0 |
| spaa-female-o | 2.9 | 0.1 | 12.4 | 19.4 | 3348152.0 |
| spaa-female-u | 55.2 | 61.9 | 12.6 | 7.7 | 4543979.0 |
| spaa-male-a | 0.7 | 0.9 | 6.4 | 1.8 | 254115.0 |
| spaa-male-e | 0.0 | 0.1 | 0.3 | 0.0 | 1922871.0 |
| spaa-male-i | 0.3 | 4.7 | 4.4 | 0.1 | 205116.0 |
| spaa-male-o | 2.9 | 2.3 | 0.7 | 0.5 | 134607.0 |
| spaa-male-u | 11.9 | 13.6 | 13.8 | 5.5 | 20299307.0 |

## Recommendation

**No-go**: 60 tolerance exceedances across 60 entries — drift is too large.

