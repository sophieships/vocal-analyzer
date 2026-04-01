# Private Local Holdout Suite

Create `benchmarks/private_local/manifest.json` with the same top-level shape as
`SuiteManifest.to_dict()`:

```json
{
  "name": "private-local",
  "version": "v1",
  "archives": {
    "session_pack": {
      "key": "session_pack",
      "url": "file:///absolute/path/to/archive.zip",
      "format": "zip"
    }
  },
  "entries": [
    {
      "entry_id": "speaker-001-neutral",
      "dataset": "private_holdout",
      "archive_key": "session_pack",
      "source_name": "speaker-001-neutral.wav",
      "speaker_id": "speaker-001",
      "language": "en",
      "bucket": "holdout",
      "expected_stressor": "real user-like neutral speech"
    }
  ]
}
```

Local-only baseline bundles live under `benchmarks/private_local/baselines/`.
Private manifests, archives, and baselines should never be committed.
