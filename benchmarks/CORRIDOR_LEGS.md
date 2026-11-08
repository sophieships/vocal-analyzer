# Corridor legs

Every suite runs with `AnalysisConfig(optimize_formant_ceiling=False)` by default, so baselines
stay stable when the ceiling-search scoring changes. Preprocessing stays on as in production, so
every suite is analysed at 16 kHz (#1030). The production analyze path enables the search, so `--corridor on` runs a suite with it enabled to cover that code
(issue #452):

```bash
uv run python -m benchmarks.run --suite sustained-vowel --corridor on
uv run python -m benchmarks.compare stability --suite sustained-vowel --corridor on
make bench-compare SUITE=sustained-vowel CORRIDOR=on   # or: make bench-corridor
```

- `--corridor on` overrides **only** `optimize_formant_ceiling`, so a corridor-on/off delta comes
  from the ceiling search alone.
- Enabling the search is a request, not a guarantee. `prepare_formant_analysis` falls back to the
  heuristic ceiling per entry (fewer than two voiced frames, or every candidate failing), and
  formant analysis is skipped below `LOW_SAMPLE_RATE_SKIP_HZ`; only a log line records it. **A row
  identical across legs may mean the corridor never engaged**, so a green corridor-on leg does not
  by itself show the corridor ran.
- Each corridor mode blesses and compares against **its own** baseline. `bless` refuses to
  overwrite a baseline from the other leg even with `--force`, and `compare against-baseline`
  refuses a cross-leg comparison.
- Runs record `corridor` in `metadata.json` and tag history rows `<suite>:corridor-on` (or
  `<suite>:<subset>:corridor-on`). The registry key for the corridor-on leg is
  `<suite>:corridor-on`; corridor-off keeps the bare suite name.
- `make bench-audit` checks every registry key, rejecting a key that is not a suite name with an
  optional `:corridor-on` suffix, and a bundle whose `metadata.json` `corridor` does not match its
  key.
- The weekly `benchmark-baselines.yml` workflow runs a `sustained-vowel` corridor-on leg; a
  corridor-on leg whose key is not in the registry is skipped with a notice.
- Bundles without a `corridor` field are read as corridor-off. That holds from commit `7dbf156`,
  which pinned the ceiling. The older `public-seed-v1`–`v3` and `sustained-vowel-v1`–`v3` bundles
  were really corridor-on and must not be used as corridor-off comparison targets.

A corridor-on leg shows which formant values moved, not which ceiling was chosen.
`benchmarks/corridor_survey.py` records that per WAV over the 66-file corpus of PR #448
(gold-standard, the public-seed robustness subset and sustained-vowel): heuristic and corridor
ceilings, whole-recording F1–F3 at each, the search's cost fields, and the signed error against
the KlattGrid targets. Run it on two checkouts and compare them for a pull request; it is not a
gate.

```bash
uv run python -m benchmarks.corridor_survey run --output-dir /tmp/survey-main
uv run python -m benchmarks.corridor_survey run --output-dir /tmp/survey-branch   # on the branch
uv run python -m benchmarks.corridor_survey compare \
  /tmp/survey-main/survey.json /tmp/survey-branch/survey.json --output-dir /tmp/survey-diff
```
