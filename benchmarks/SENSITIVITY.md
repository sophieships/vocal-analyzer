# Registered sensitivity diagnostics

`make bench-sensitivity` reads an externally reviewed fixture plan and a published
executable registry. Run `make sync` for the pinned generator and independent
checker. Keep protocol, registry, input indexes and results outside the checkout.
Set `VOCAL_ANALYZER_DATA_DIR`, `VOCAL_ANALYZER_CONFIG_DIR` and
`VOCAL_ANALYZER_NORMALIZED_CACHE` to isolated directories before running.

After implementation review and committing the final executable, inventory it:

```sh
make bench-sensitivity SENSITIVITY_ARGS='--identity /absolute/path/identity.json'
```

The registry JSON contains `identity` (the complete inventory object),
`plan_sha256`, `anchor_inputs_sha256` and `published_review` (the reviewed issue
comment URL), plus `external_lanes`: a nonempty object keyed by every expected
external analysis lane. Each lane record contains `status: "available"` or
`status: "unavailable"`; an unavailable runtime also requires a nonempty `reason`.
For example, `{"deployed-native-on": {"status": "available"}}`. Lane names must
be distinct from `current-native-on` and `current-native-off`. Runtime availability
is frozen; an available runtime can still have failed individual input rows.
Publish the complete registry before measurement. Every changed
executable, dependency, configuration or input requires a new reviewed freeze.
The entrypoint compares the current inventory and input hashes before rendering.

The anchor-input JSON has a `rows` array with all 96 catalogue entries. Each row
contains `entry_id`, `raw_path`, `raw_sha256`, `raw_provenance_sha256`,
`normalized_path`, `normalized_sha256`, `normalized_provenance_sha256`, and
`historical_evidence` (an array of `{path, sha256}` records for saved application
and checker evidence). Historical inputs and sidecars are read and verified;
a failed verification is retained as a blocked row.

Start the several-minute command through the local completion-notification helper:

```sh
notify-when-done sensitivity -- make bench-sensitivity SENSITIVITY_ARGS='--plan /absolute/path/fixture-plan.json --anchor-inputs /absolute/path/anchor-inputs.json --registry /absolute/path/registry.json --output /absolute/path/new-run --workers 4'
```

The output directory must be new. The runner validates the complete plan against
pinned presets and resolved specs, renders primary and identity rows through the
anchor materializer, normalizes complete files with `normalize_entry`, and uses
`repeatability._diagnose` for current native search-on/off measurements. Source-free
filter diagnostics are shared by exact spec hash. Paired raw/normalized reference
crops, their array hashes, spectra, checker output and assignments are saved under
`rows/`; filter diagnostics are under `filters/`. `results.json` preserves every
row, stage failure, nominal error and support transition. Qualification uncertainty
and independently qualified target errors remain nullable fields.

`inputs.json` lists the 372 development row identities and normalized paths/hashes
for separately frozen deployed-source/native and browser adapters. Those adapters
write `{metadata, entries}`. `metadata.analysis_lanes` is a nonempty array of unique
lane names from the frozen `external_lanes` inventory, which is retained under
`results.json`'s `metadata.registry`. Each entry contains `entry_id`, `values` with
exactly those declared lane names mapped to `_diagnose`-compatible records (or
null), and `failures` with exactly the null-valued lane names mapped to nonempty
`{error_type, error}` records. Every development row must appear exactly once.
Unknown lanes, duplicate lanes across files, omitted lane values and unexplained
nulls are rejected. A frozen unavailable runtime must retain null values and
failures on every row; its frozen status and reason remain in the results registry.
Missing normalization leaves a null path/hash in the
input index and must produce an unavailable external-lane row. Available results
must carry `audio_sha256` matching the indexed file. The offline report recalculates
the four definitions from saved `medians_hz` and checks row/input identity. Initial
measurement output contains native lanes; every offline report must include all
registered external lanes, either already joined or supplied in external files:

```sh
make bench-sensitivity SENSITIVITY_ARGS='--report-from /absolute/path/new-run/results.json --external-lanes /absolute/path/deployed-native.json --external-lanes /absolute/path/deployed-browser.json --output /absolute/path/combined-report'
```

Family summaries use equal weighting of family means with empirical distributions.
Scale, F0, declared domain and support strata remain labeled. Failed comparisons
retain null observations for every definition and F1–F4 in an `unavailable` support
stratum. Per-family available and unavailable counts remain visible; available
family means alone enter the equal-family distribution. Identity repeats and
cross-lane duplicate specs are linked observations. Numerical pole residuals,
spectral resolution, checker confidence, assignment margins and preprocessing
differences have separate fields. Numeric acceptance gates and production selection
are subsequent externally reviewed decisions.
