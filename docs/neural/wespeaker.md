# WeSpeaker Speaker-Similarity Integration

This page covers the optional speaker-similarity feature: what it is,
what it is *not*, where to download the pinned model, and how to
enroll a reference.

## What this feature is — and is not

Speaker similarity produces a single scalar: the cosine similarity
between a 256-d speaker embedding computed from your current
recording and a 256-d embedding stored under a name you chose.

**It is a tracking cue.** It answers "does today's recording sit
closer to the one I enrolled on date X, or further?" That question
has a clear, monotonic meaning over time for a single user enrolled
against their own target recording.

**It is not any of the following**, and the analyzer intentionally
caps reported confidence at `moderate` so the UI cannot mis-frame it:

- It is **not speaker verification.** Cosine is not a pass/fail gate
  for "this is the same speaker."
- It is **not a judgement of the voice** against any population
  baseline. No default references ship with this project, precisely
  because shipping a reference would turn descriptive tracking into
  an externally-imposed target.
- It is **not a substitute for acoustic measures.** The analyzer's
  pitch, resonance, voice-quality, and sibilant measures remain the
  primary continuous-perception proxies; similarity is an additional
  descriptive cue only.

If you find yourself reading meaning into a *single* similarity
value, that's a sign to look at the acoustic metrics instead. The
value only begins to be informative across multiple sessions against
the same reference.

## Saved-session trajectory

When the neural extra and pinned model are available, each completed web
analysis also stores its model-versioned embedding as a private sidecar inside
that session's job directory. This is best-effort: a missing extra or model,
short audio, or an embedding write failure never turns the acoustic analysis
into a failed job. Older sessions simply remain absent from the trajectory.

Home can plot an optional **Similarity** series against the earliest usable
session in the newest usable model cohort. This keeps a historical embedding
from an older pinned model from hiding a compatible run of newer sessions. The
local API exposes the
same scores at
`GET /api/v1/sessions/similarity-trajectory?reference=earliest`; passing an
enrolled reference name instead compares compatible sessions with that named
self-reference. The response contains cosine scores, session labels/timestamps,
and reference metadata only. It never returns raw embeddings.

The selected cohort's earliest session scores exactly `1.0` against itself and
is an anchor, not evidence of improvement. Read later points as “more or less
alike under this model.” They are not a target band, a 0–100 score, a gender
score, or identity verification.

## Pinned model

The v1 implementation pins one manifest:

| Field        | Value                                                     |
|--------------|-----------------------------------------------------------|
| Name         | `wespeaker_voxceleb_resnet34`                             |
| Version      | `LM`                                                      |
| Filename     | `voxceleb_resnet34_LM.onnx`                               |
| SHA256       | `7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068` |
| Input spec   | `float32[1, T, 80]` (T = fbank frames)                    |
| Output spec  | `float32[1, 256]` (L2-normalised after inference)         |
| Source       | Hugging Face: `Wespeaker/wespeaker-voxceleb-resnet34-LM`  |

The SHA256 pinned in
`src/vocal_analyzer/engine/neural/speaker_embedding.py` must match
the exact byte-content of the downloaded `.onnx`. If it does not,
`load_inference_session` refuses to open the model with a clear
`ModelIntegrityError` rather than producing silently-wrong
inference.

If the upstream publisher ever re-releases the file, bump both
`version` and `sha256` in lockstep. A version bump alone without a
sha bump, or vice versa, is a bug.

## Downloading the model

No model ships with the package. Install the neural extra and
download the file manually:

```bash
# Install the neural runtime extra
uv sync --extra neural

# Find the target cache location
uv run python -c "from vocal_analyzer.engine.neural.cache import resolve_model_path; print(resolve_model_path('wespeaker_voxceleb_resnet34', 'LM', 'voxceleb_resnet34_LM.onnx'))"

# Download to that path (example; confirm the URL and sha256 match
# what's pinned in speaker_embedding.py)
mkdir -p "$(dirname <path-from-above>)"
curl -L -o <path-from-above> \
  https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/main/voxceleb_resnet34_LM.onnx

# Verify the sha256 matches the pinned constant
shasum -a 256 <path-from-above>
```

To override the cache root (e.g. to share models across machines or
to pin a repo-local copy), set the `VOCAL_ANALYZER_MODEL_CACHE`
environment variable.

## Enrollment workflow

Enrollment is deliberate and separate from the normal analyze upload
flow. You can create a reference from the dashboard's reference
controls, from the CLI, or through the local
`POST /api/v1/references` endpoint.

```bash
# Enroll a reference from a target recording
uv run vocal-analyzer enroll-reference path/to/target.wav --name my_target

# List enrolled references
uv run vocal-analyzer list-references

# Analyze a recording against an enrolled reference
uv run vocal-analyzer analyze path/to/today.wav --speaker-reference my_target
```

The enrollment JSON lives at
`platformdirs.user_data_dir("vocal-analyzer") / "enrollments" /
<sanitized-name>.json` and records:

- the L2-normalised 256-d embedding,
- the model name and version used to compute it,
- the source audio path and sha256 (for provenance only — the
  analyzer never re-reads the source),
- an ISO 8601 creation timestamp.

Names are sanitised to lowercase ASCII alphanumeric plus hyphen /
underscore, capped at 64 characters, and may not start with a dot
or contain path separators. Re-running `enroll-reference` with an
existing name overwrites in place — people re-record their own
references as their voice changes.

## Gate-chain behaviour

`--speaker-reference NAME` on `analyze` implies
`--speaker-similarity-method cosine` unless the user passed `off`
explicitly. At analysis time the analyzer walks the following gate
chain, returning `None` plus a reason code at the first failure.
The table lists gates in the order they are checked — the first
matching condition wins, so downstream gates never get a chance to
fire for the same input:

| Reason code                      | Failing condition                                     |
|----------------------------------|-------------------------------------------------------|
| `speaker_similarity_disabled`    | method is `"off"`                                     |
| `no_reference`                   | `--speaker-reference` was not supplied                |
| `sample_rate_below_16khz`        | audio below the Nyquist required for 7600 Hz fmax     |
| `onnxruntime_not_available`      | the `[neural]` extra is not installed                 |
| `model_not_downloaded`           | the pinned ONNX file is missing on disk               |
| `enrollment_not_found`           | the named enrollment file does not exist              |
| `enrollment_malformed`           | the enrollment file exists but failed to parse        |
| `embedding_model_mismatch`       | enrollment was computed under a different model       |
| `model_integrity_mismatch`       | sha256 of the file does not match the manifest        |
| `audio_too_short`                | input is shorter than one 25 ms frame                 |
| `embedding_unusable`             | model returned an embedding with non-positive L2 norm |
| `inference_failed`               | `onnxruntime` raised mid-session                      |

The same reason codes ride on the `speaker_similarity`
`MetricEvidence` entry so the CLI, Markdown, HTML, and web surfaces
can render a non-judgemental "unavailable because X" state.
