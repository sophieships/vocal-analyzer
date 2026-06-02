# Perceived-Gender Listening Study Protocol

Prepared 2026-06-02 for the Reception validation track.

## Scope

This protocol defines the local blind listening-test platform added in Phase 2.
It supports consented collection of anonymized perceived-gender ratings for
locally configured audio stimuli. Phase 3 adds an opt-in "help validate" task
mode that keeps sessions short, balances sampled stimuli across manifest
buckets, and rate-limits each browser-local participant token. It does not ship
a perceived-gender model, raise any evidence tier, or claim that acoustic
measurements predict listener judgement.

The software boundary is intentionally modest:

- Stimuli are configured by a local `stimuli.v1.json` manifest under the
  user data directory.
- Sessions randomize the manifest into blinded trial IDs.
- Opt-in community validation sessions use the same blinded schedule with a
  capped, bucket-balanced subset of rating trials.
- Audio is served by session trial URL, not by stimulus ID or file name.
- Ratings are appended to a schema-versioned local JSONL file.
- Calibration and attention-check trials are represented in the same blinded
  schedule as ordinary trials.

## Consent

A rater must consent before the API creates a session. The current consent
version is `perceived-gender-listening-v1`.

The consent statement in the web UI is short because the app is local-first:
ratings are saved on the same device running Vocal Analyzer. Any formal study
that exports or shares the ratings must pair this software with an
institutional consent form naming the study owner, retention period, contact
path, withdrawal process, and downstream data use.

## Data Governance

The platform stores:

- A random session ID.
- A SHA-256 hash of the optional participant token, or a hash of a generated
  random token when none is provided.
- Collection mode: `research` or `community_validation`.
- Optional rater cohort: `cis`, `trans`, `nonbinary`, or
  `prefer_not_to_say`.
- Trial ID, internal stimulus ID, trial kind, perceived-gender response,
  confidence, reaction time, and timestamps.

The platform does not store:

- Raw participant names, email addresses, or free-text demographic fields.
- Audio paths in rating rows.
- Attention-check expected responses in browser payloads.
- Model targets or inferred gender labels.

Researchers must treat raw stimulus audio and rating exports as sensitive
study data. If exports leave the local machine, they should use a study-specific
data-use agreement, avoid small-cell demographic reporting, and keep any key
that links stimulus IDs to speakers outside the shared analysis table.

## Stimulus Manifest

The local manifest lives at:

`<user data dir>/vocal-analyzer/listening-tests/stimuli.v1.json`

Example:

```json
{
  "schema_version": "1",
  "stimuli": [
    {
      "id": "calibration-001",
      "audio_path": "stimuli/calibration-001.wav",
      "calibration": true
    },
    {
      "id": "speaker-042-read-001",
      "audio_path": "stimuli/speaker-042-read-001.wav",
      "metadata": {
        "sampling_bucket": "read-speech"
      }
    },
    {
      "id": "attention-001",
      "audio_path": "stimuli/attention-001.wav",
      "attention_check": {
        "expected_response": "masculine"
      }
    }
  ]
}
```

`audio_path` must be relative and must stay under the manifest root. Public API
payloads never expose the manifest `id` or `audio_path`; they expose only a
session trial ID and an audio URL for that trial.

Community validation sessions use `metadata.sampling_bucket` when present to
select a balanced subset before final trial randomization. Missing buckets are
allowed and are grouped as `unspecified`; study owners should choose buckets
that prevent over-sampling one speaker group, prompt type, or recording source.

## Randomization

Session creation uses a recorded randomization seed. Calibration stimuli are
shuffled and presented before the main block. Rating stimuli are shuffled, and
attention checks are interleaved into that main block. A supplied seed makes
dry-runs and tests reproducible; production sessions normally let the server
generate a seed.

The randomization seed is stored with the session so downstream audit can
reconstruct the schedule if needed. It is not a model feature.

Community validation uses the same randomization seed after selecting the
balanced subset. The default software cap is 12 ordinary rating trials per
session, plus calibration and attention checks, with one community session per
browser-local participant token per day.

## Attention Checks

Attention-check expected responses are configured in the manifest and are not
sent to the browser. A failed attention check marks the session excluded and
rejects the attempted rating. Accepted rating rows are not written for failed
attention checks.

Downstream modeling should either drop excluded sessions or report them as a
separate quality-control count. It should not silently mix excluded sessions
into training or validation.

## Rater Cohorts

Rater cohort collection is optional. When present, it supports the methodology
requirement that cis and trans/nonbinary rater groups can be modeled and
reported separately. Cohort categories are deliberately coarse and closed-set
to avoid storing identifying free text in local rating files.

Future modeling PRs must report per-cohort reliability and held-out error when
data volume allows. Pooled metrics may summarize the study, but they must not
erase cohort-specific uncertainty.

## Definition Of Done For Data Use

A perceived-gender model trained from this platform is not product-ready until
all of the following are true:

- The stimulus corpus has documented speaker consent and sourcing.
- Rater consent text and data-export handling are documented for the study.
- Inter-rater reliability meets the pre-registered floor.
- Held-out validation is grouped by speaker or recording owner.
- Per-cohort metrics are reported for cis and trans/nonbinary raters when
  sample size allows.
- The model artifact records schema versions, random seeds, target labels,
  exclusions, and uncertainty.
- `benchmarks.perception.gender_perception_gate` reports `blessed: true` for a
  real, non-synthetic validation report.
