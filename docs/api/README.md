# API v1

The HTTP API is mounted under `/api/v1`. Legacy `/api/*` paths are not
mounted; the dashboard ships with the server and uses `static/api-client.js`
as the single URL-construction point for API calls.

Errors use the structured envelope from `vocal_analyzer.web.errors.ApiError`:

```json
{
  "code": "validation_failed",
  "message": "Human-readable text",
  "error": "Human-readable text",
  "details": {}
}
```

The committed OpenAPI contract lives at `docs/api/openapi.json`. Regenerate it
with `make openapi`; CI fails if the artifact drifts from the application.

## Evidence Status

Completed analysis payloads include an `evidence_status` object alongside the
`metrics` array. Each metric dictionary also carries
`extras.evidence_status` when the metric maps to a documented evidence tier.
The tiers are acoustic evidence labels only: `externally anchored`,
`continuity-tested`, `descriptive only`, and `experimental`.
For v0.1, `externally anchored` is intentionally narrow: selected acoustic
pitch checks against PTDB-TUG REF F0 tracks, selected formant reproducibility
checks on licensed SpAA-LAB sustained vowels, and project-generated synthetic
acoustic formant checks. Project-generated seeded-noise voice-quality rows are
continuity-tested acoustic smoke checks, not external anchors. It is not a
perceptual, listener, gender-classification, clinical, speaker-identity, or
outcome-validation claim.

`GET /api/v1/evidence-status` returns the static tier catalog and the shared
validation-boundary text for API clients that want to render the labels before
an analysis has completed.
