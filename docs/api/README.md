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
