# Baseline delta: `pvqd-pilot-v0.1` → `pvqd-rated-v0.1`

- Entries in common: 3
- Entries only in `pvqd-pilot-v0.1`: 0
- Entries only in `pvqd-rated-v0.1`: 293

## Transition note

This bless promotes PVQD from the original 3-file pilot to the full 296-file
human-rated connected-speech cohort. The metric-shift table below is a
regression comparison for the 3 overlapping pilot rows only; the remaining
293 rows are net-new baseline coverage and therefore have no prior PVQD
baseline row to compare against. Their role in this PR is clean-provenance
cohort expansion plus the separately gated `pvqd-perception-v1` held-out model
validation report.

## Metric shifts

**Runs** — `benchmarks.baseline_delta` from `benchmarks.run` (`pvqd-pilot`), 2026-05-31 at `ae3ac28a8` → 2026-06-02 at `283c04f4f`.

| Metric | Count | Mean Δ | Median Δ | Max \|Δ\| |
|---|---|---|---|---|
| `formants.f1_median` | 3 | +0.00 | +0.00 | 0.00 |
| `formants.f2_median` | 3 | +0.00 | +0.00 | 0.00 |
| `formants.f3_median` | 3 | +0.00 | +0.00 | 0.00 |
| `formants.f4_median` | 3 | +0.00 | +0.00 | 0.00 |
| `formants.formant_ceiling_hz` | 3 | +0.00 | +0.00 | 0.00 |
| `formants.formant_dispersion_hz` | 3 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f1_median` | 3 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f2_median` | 3 | +0.00 | +0.00 | 0.00 |
| `formants.per_vowel.aggregate.f3_median` | 3 | +0.00 | +0.00 | 0.00 |
| `formants.vtl_cm` | 3 | +0.00 | +0.00 | 0.00 |
| `harmonicity.mean_hnr_db` | 3 | +0.00 | +0.00 | 0.00 |
| `intensity.mean_db` | 3 | +0.00 | +0.00 | 0.00 |
| `pitch.max` | 3 | +0.00 | +0.00 | 0.00 |
| `pitch.mean` | 3 | +0.00 | +0.00 | 0.00 |
| `pitch.median` | 3 | +0.00 | +0.00 | 0.00 |
| `pitch.min` | 3 | +0.00 | +0.00 | 0.00 |
| `pitch.percentage_voiced` | 3 | +0.00 | +0.00 | 0.00 |
| `pitch.range` | 3 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev` | 3 | +0.00 | +0.00 | 0.00 |
| `pitch.std_dev_semitones` | 3 | +0.00 | +0.00 | 0.00 |
| `sibilants.center_of_gravity_hz` | 3 | +0.00 | +0.00 | 0.00 |
| `sibilants.kurtosis` | 3 | +0.00 | +0.00 | 0.00 |
| `sibilants.skewness` | 3 | +0.00 | +0.00 | 0.00 |
| `sibilants.spread_hz` | 3 | +0.00 | +0.00 | 0.00 |
| `voice_quality.corrected_h1_h2_db` | 3 | +0.00 | +0.00 | 0.00 |
| `voice_quality.cpps_db` | 3 | +0.00 | +0.00 | 0.00 |
| `voice_quality.h1_a3_db` | 3 | +0.00 | +0.00 | 0.00 |
| `voice_quality.jitter_local_percent` | 3 | +0.00 | +0.00 | 0.00 |
| `voice_quality.raw_h1_h2_db` | 3 | +0.00 | +0.00 | 0.00 |
| `voice_quality.residual_h1_db` | 3 | +0.00 | +0.00 | 0.00 |
| `voice_quality.shimmer_local_percent` | 3 | +0.00 | +0.00 | 0.00 |

## Classification flips

_None._

## Entry changes

Added in `pvqd-rated-v0.1`:
- `pvqd-bl04-enss`
- `pvqd-bl05-enss`
- `pvqd-bl06-enss`
- `pvqd-bl07-enss`
- `pvqd-bl08-enss`
- `pvqd-bl09-enss`
- `pvqd-bl10-enss`
- `pvqd-bl11-enss`
- `pvqd-bl12-enss`
- `pvqd-bl13-enss`
- `pvqd-bl14-enss`
- `pvqd-bl16-enss`
- `pvqd-bl17-enss`
- `pvqd-bl18-enss`
- `pvqd-bl19-enss`
- `pvqd-bl20-enss`
- `pvqd-bl21-enss`
- `pvqd-la10001-enss`
- `pvqd-la1001-enss`
- `pvqd-la1002-enss`
- `pvqd-la1003-enss`
- `pvqd-la1005-enss`
- `pvqd-la1009-enss`
- `pvqd-la2001-enss`
- `pvqd-la2004-enss`
- `pvqd-la2007-enss`
- `pvqd-la5003-enss`
- `pvqd-la7003-enss`
- `pvqd-la7004-enss`
- `pvqd-la7005-enss`
- `pvqd-la7006-enss`
- `pvqd-la7007-enss`
- `pvqd-la7008-enss`
- `pvqd-la7009-enss`
- `pvqd-la7011-enss`
- `pvqd-la7012-enss`
- `pvqd-la8001-enss`
- `pvqd-la8002-enss`
- `pvqd-la9002-enss`
- `pvqd-la90026-enss`
- `pvqd-la9003-enss`
- `pvqd-la9004-enss`
- `pvqd-la9006-enss`
- `pvqd-la9007-enss`
- `pvqd-la9008-enss`
- `pvqd-la9009-enss`
- `pvqd-la9010-enss`
- `pvqd-la9011-enss`
- `pvqd-la9012-enss`
- `pvqd-la9013-enss`
- `pvqd-la9014-enss`
- `pvqd-la9015-enss`
- `pvqd-la9016-enss`
- `pvqd-la9017-enss`
- `pvqd-la9018-enss`
- `pvqd-la9019-enss`
- `pvqd-la9020-enss`
- `pvqd-la9021-enss`
- `pvqd-la9022-enss`
- `pvqd-la9023-enss`
- `pvqd-la9024-enss`
- `pvqd-la9025-enss`
- `pvqd-la9026-enss`
- `pvqd-la9027-enss`
- `pvqd-nyu1001-enss`
- `pvqd-nyu1002-enss`
- `pvqd-nyu1003-enss`
- `pvqd-nyu1004-enss`
- `pvqd-nyu1005-enss`
- `pvqd-nyu1006-enss`
- `pvqd-nyu1007-enss`
- `pvqd-nyu1008-enss`
- `pvqd-nyu1009-enss`
- `pvqd-nyu1010-enss`
- `pvqd-nyu1011-enss`
- `pvqd-nyu1012-enss`
- `pvqd-nyu1013-enss`
- `pvqd-nyu1014-enss`
- `pvqd-nyu1015-enss`
- `pvqd-nyu1016-enss`
- `pvqd-nyu1017-enss`
- `pvqd-nyu1018-enss`
- `pvqd-nyu1019-enss`
- `pvqd-nyu1020-enss`
- `pvqd-nyu1022-enss`
- `pvqd-nyu1023-enss`
- `pvqd-nyu1024-enss`
- `pvqd-nyu1025-enss`
- `pvqd-nyu1026-enss`
- `pvqd-nyu1027-enss`
- `pvqd-nyu1028-enss`
- `pvqd-nyu1029-enss`
- `pvqd-nyu1030-enss`
- `pvqd-pt001-enss`
- `pvqd-pt002-enss`
- `pvqd-pt003-enss`
- `pvqd-pt004-enss`
- `pvqd-pt005-enss`
- `pvqd-pt006-enss`
- `pvqd-pt007-enss`
- `pvqd-pt008-enss`
- `pvqd-pt009-enss`
- `pvqd-pt010-enss`
- `pvqd-pt011-enss`
- `pvqd-pt012-enss`
- `pvqd-pt013-enss`
- `pvqd-pt014-enss`
- `pvqd-pt015-enss`
- `pvqd-pt016-enss`
- `pvqd-pt017-enss`
- `pvqd-pt018-enss`
- `pvqd-pt019-enss`
- `pvqd-pt020-enss`
- `pvqd-pt022-enss`
- `pvqd-pt023-enss`
- `pvqd-pt024-enss`
- `pvqd-pt025-enss`
- `pvqd-pt026-enss`
- `pvqd-pt027-enss`
- `pvqd-pt028-enss`
- `pvqd-pt029-enss`
- `pvqd-pt030-enss`
- `pvqd-pt031-enss`
- `pvqd-pt032-enss`
- `pvqd-pt033-enss`
- `pvqd-pt034-enss`
- `pvqd-pt036-enss`
- `pvqd-pt037-enss`
- `pvqd-pt038-enss`
- `pvqd-pt039-enss`
- `pvqd-pt040-enss`
- `pvqd-pt041-enss`
- `pvqd-pt042-enss`
- `pvqd-pt043-enss`
- `pvqd-pt044-enss`
- `pvqd-pt045-enss`
- `pvqd-pt046-enss`
- `pvqd-pt047-enss`
- `pvqd-pt048-enss`
- `pvqd-pt049-enss`
- `pvqd-pt050-enss`
- `pvqd-pt051-enss`
- `pvqd-pt052-enss`
- `pvqd-pt053-enss`
- `pvqd-pt054-enss`
- `pvqd-pt055-enss`
- `pvqd-pt056-enss`
- `pvqd-pt057-enss`
- `pvqd-pt058-enss`
- `pvqd-pt060-enss`
- `pvqd-pt061-enss`
- `pvqd-pt062-enss`
- `pvqd-pt063-enss`
- `pvqd-pt064-enss`
- `pvqd-pt065-enss`
- `pvqd-pt066-enss`
- `pvqd-pt067-enss`
- `pvqd-pt068-enss`
- `pvqd-pt069-enss`
- `pvqd-pt070-enss`
- `pvqd-pt071-enss`
- `pvqd-pt072-enss`
- `pvqd-pt073-enss`
- `pvqd-pt074-enss`
- `pvqd-pt075-enss`
- `pvqd-pt076-enss`
- `pvqd-pt077-enss`
- `pvqd-pt078-enss`
- `pvqd-pt079-enss`
- `pvqd-pt080-enss`
- `pvqd-pt081-enss`
- `pvqd-pt082-enss`
- `pvqd-pt083-enss`
- `pvqd-pt084-enss`
- `pvqd-pt085-enss`
- `pvqd-pt086-enss`
- `pvqd-pt087-enss`
- `pvqd-pt088-enss`
- `pvqd-pt089-enss`
- `pvqd-pt090-enss`
- `pvqd-pt091-enss`
- `pvqd-pt092-enss`
- `pvqd-pt093-enss`
- `pvqd-pt094-enss`
- `pvqd-pt095-enss`
- `pvqd-pt096-enss`
- `pvqd-pt097-enss`
- `pvqd-pt098-enss`
- `pvqd-pt099-enss`
- `pvqd-pt100-enss`
- `pvqd-pt101-enss`
- `pvqd-pt102-enss`
- `pvqd-pt103-enss`
- `pvqd-pt104-enss`
- `pvqd-pt106-enss`
- `pvqd-pt107-enss`
- `pvqd-pt108-enss`
- `pvqd-pt109-enss`
- `pvqd-pt110-enss`
- `pvqd-pt111-enss`
- `pvqd-pt112-enss`
- `pvqd-pt113-enss`
- `pvqd-pt114-enss`
- `pvqd-pt115-enss`
- `pvqd-pt116-enss`
- `pvqd-pt117-enss`
- `pvqd-pt118-enss`
- `pvqd-pt119-enss`
- `pvqd-pt120-enss`
- `pvqd-pt121-enss`
- `pvqd-pt122-enss`
- `pvqd-pt123-enss`
- `pvqd-pt124-enss`
- `pvqd-pt125-enss`
- `pvqd-pt126-enss`
- `pvqd-pt127-enss`
- `pvqd-pt128-enss`
- `pvqd-pt129-enss`
- `pvqd-pt130-enss`
- `pvqd-pt131-enss`
- `pvqd-pt132-enss`
- `pvqd-pt133-enss`
- `pvqd-pt134-enss`
- `pvqd-pt135-enss`
- `pvqd-pt136-enss`
- `pvqd-pt137-enss`
- `pvqd-sj1002-enss`
- `pvqd-sj1003-enss`
- `pvqd-sj1004-enss`
- `pvqd-sj2001-enss`
- `pvqd-sj2002-enss`
- `pvqd-sj2003-enss`
- `pvqd-sj2005-enss`
- `pvqd-sj2006-enss`
- `pvqd-sj2007-enss`
- `pvqd-sj2008-enss`
- `pvqd-sj2009-enss`
- `pvqd-sj2010-enss`
- `pvqd-sj2011-enss`
- `pvqd-sj2012-enss`
- `pvqd-sj2013-enss`
- `pvqd-sj2014-enss`
- `pvqd-sj2015-enss`
- `pvqd-sj2016-enss`
- `pvqd-sj2017-enss`
- `pvqd-sj30001-enss`
- `pvqd-sj30002-enss`
- `pvqd-sj30003-enss`
- `pvqd-sj30004-enss`
- `pvqd-sj30005-enss`
- `pvqd-sj30006-enss`
- `pvqd-sj30007-enss`
- `pvqd-sj30008-enss`
- `pvqd-sj4001-enss`
- `pvqd-sj4002-enss`
- `pvqd-sj4003-enss`
- `pvqd-sj4004-enss`
- `pvqd-sj4005-enss`
- `pvqd-sj4006-enss`
- `pvqd-sj4007-enss`
- `pvqd-sj4008-enss`
- `pvqd-sj4009-enss`
- `pvqd-sj5001-enss`
- `pvqd-sj5002-enss`
- `pvqd-sj5003-enss`
- `pvqd-sj5004-enss`
- `pvqd-sj5005-enss`
- `pvqd-sj5006-enss`
- `pvqd-sj5007-enss`
- `pvqd-sj5008-enss`
- `pvqd-sj5009-enss`
- `pvqd-sj5010-enss`
- `pvqd-sj5011-enss`
- `pvqd-sj5012-enss`
- `pvqd-sj5014-enss`
- `pvqd-sj5015-enss`
- `pvqd-sj5016-enss`
- `pvqd-sj5017-enss`
- `pvqd-sj5018-enss`
- `pvqd-sj5019-enss`
- `pvqd-sj5020-enss`
- `pvqd-sj5021-enss`
- `pvqd-sj6001-enss`
- `pvqd-sj6002-enss`
- `pvqd-sj6003-enss`
- `pvqd-sj6004-enss`
- `pvqd-sj6005-enss`
- `pvqd-sj6006-enss`
- `pvqd-sj6007-enss`
- `pvqd-sj6008-enss`
- `pvqd-sj7001-enss`
- `pvqd-st1001-enss`
- `pvqd-st2004-enss`
