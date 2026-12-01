# Stored-shape sidecar fixtures

Job blobs in every result shape the app has stored, for the reader tests in
`tests/test_storage/test_sidecar_fixtures.py` (ADR 0003 point 5). Each job is
`<group>/<id>/job.json`, plus `result.json.xz` when the job has a result. A group is
named by the number of top-level keys in the result; `json-only` holds jobs without one.

All audio is public: `spikes/fixtures/cmu-slt-a0001.wav` (CMU ARCTIC, speaker slt,
utterance a0001) and `web/browser-speech/fixtures/jfk.wav`. Every value is the real
output of the app version named below, run on that clip in a scratch worktree with
isolated data and config folders. Transcripts came from Whisper `tiny`; a job marked
"no Whisper" ran with the transcription extra uninstalled, which is how a result
without a transcript was stored.

| Group | Job | Clip | Written by |
|---|---|---|---|
| `json-only` | `aa03c45d-…` | JFK | `vocal-analyzer analyze` at `426147d8a` (history row), then `migrate --rebuild-index` at `fca164649` |
| `json-only` | `3e008e92-…` | CMU | `vocal-analyzer analyze` at `59c7c6836` (history row), then `migrate --rebuild-index` at `fca164649` |
| `keys-10` | `25179257-…` | CMU | web upload at `426147d8a` (`sessions/<id>/web_result.json`), then `migrate` and `migrate --rebuild-index` at `fca164649` |
| `keys-11` | `f90e5e8c-…` | CMU | web upload at `59c7c6836`, then `migrate` at `fca164649` as for `keys-10` |
| `keys-11` | `4283b194-…` | JFK, no Whisper | web upload at `59c7c6836`, then `migrate` at `fca164649` |
| `keys-13` | `01f6b963` | CMU | `POST /api/v1/jobs` at `ad16e8694` with the settings form filled |
| `keys-13` | `fbdbebb0` | JFK, no Whisper | `POST /api/v1/jobs` at `ad16e8694` |
| `keys-14` | `078439ca` | CMU | `POST /api/v1/jobs` at `7ef0a179a` with goal profile and pitch window |
| `keys-14` | `51c0105e` | JFK, no Whisper | `POST /api/v1/jobs` at `7ef0a179a` |
| `keys-18` | `8a772a1d…` | CMU | `POST /api/v1/jobs` at the base of the pull request that added these fixtures |
| `keys-18` | `c287df74…` | JFK | as above |

`migrate` adds `schema_version` to an old `web_result.json`, which is why the 9-key web
payload of `426147d8a` is stored as `keys-10`. Each group keeps the fewest jobs that
together hold every key path and value type its runs produced.

The `keys-10` to `keys-14` and `json-only` files were written with
`scripts/redact_sidecars.py` over one folder holding those nine jobs, so they share one
date shift and their free-text strings are masked like the `keys-18` pair.
