# faster-whisper backend evaluation

Tracking issue: [#122](https://github.com/sophieships/vocal-analyzer/issues/122).

## Purpose

Decide whether to keep `openai-whisper` as the transcription backend,
switch the default to `faster-whisper` (CTranslate2), expose a
user-facing selector, or reject the change. The evaluation
produces empirical numbers for that call rather than relying on
intuitions about CTranslate2 vs PyTorch.

## Methodology

`spikes/whisper_eval.py` drives a single-process comparison:

- For each **fixture × model × backend** cell, run `transcribe_audio`
  `--runs` times and record each wall-time.
- Report median and p95 wall-time per cell.
- Compute **word-error rate** of the faster-whisper transcript against
  the openai-whisper transcript (faster is the hypothesis, openai is
  the reference). This is a backend-divergence signal, not an absolute
  transcription quality metric — both backends can be wrong in the
  same direction, which is still fine for our downstream use.
- Compute **word-timestamp drift** by greedily aligning words where
  the normalized text matches and reporting median absolute drift on
  `start` / `end` in milliseconds. This is the number that matters
  for per-word formant windows: if words shift by tens of
  milliseconds the formant medians move too.

Peak-RSS and cold-download timing are **not** measured by the
harness. Memory is dominated by model load (broadly similar across
backends at the same model size) and would require a subprocess per
run to measure cleanly; download time is one-off and easily
captured by hand during the first run.

## Usage

Install both extras::

    uv sync --extra transcribe --extra transcribe-faster

Run against the repo's perf fixture plus a short clip::

    uv run python -m spikes.whisper_eval \\
      --fixture benchmarks/perf/fixtures/sample-recording.wav \\
      --fixture benchmarks/.cache/corpus/public_seed/raw/cmu_arctic/cmu-slt-a0001.wav \\
      --models tiny base small \\
      --runs 3

Outputs land in `spikes/whisper_results.json` (full per-run data)
and `spikes/whisper_summary.md` (human-readable tables plus a
placeholder for the recommendation).

## Image-size comparison (captured separately)

The harness does not rebuild Docker images. To produce the size
numbers for the summary, run::

    VOCAL_EXTRAS=web,transcribe docker compose build
    docker images vocal-analyzer-vocal-analyzer --format "{{.Tag}} {{.Size}}"

    VOCAL_EXTRAS=web,transcribe-faster docker compose build
    docker images vocal-analyzer-vocal-analyzer --format "{{.Tag}} {{.Size}}"

Record both in `spikes/whisper_summary.md` before merging.

## Caveats

- `faster-whisper` runs at `compute_type="int8"` (CTranslate2's
  standard CPU precision). Bumping to `int8_float16` / `float32`
  would change both speed and timestamp quality — in scope for a
  follow-up eval, out of scope here.
- Model caches differ: openai-whisper writes under
  `~/.cache/whisper`; faster-whisper writes under
  `~/.cache/huggingface`. First-run cold download times come from
  different paths and should be captured manually if needed.
- The word-alignment used for timestamp drift is positional and
  greedy; if transcripts diverge heavily the alignment count drops
  and the drift numbers cover only the matched subset. The
  alignment count column makes this visible.
