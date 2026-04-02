# FastAPI Migration Analysis

> Generated 2026-04-02 — analysis of migration paths for vocal-analyzer

## Current State

vocal-analyzer is a **~3,770-line synchronous CLI tool** with 4 production
dependencies (parselmouth, typer, rich, platformdirs). The architecture is
already well-factored:

- `engine/analyzer.py` is a clean computation boundary — no I/O coupling
- `StorageBackend` is a protocol — trivially swappable
- All models have `.to_dict()` / `.from_dict()` — already serializable
- Zero async code, zero web dependencies, zero database

## Migration Difficulty: Low-Medium

Estimated effort: **20-30 hours** of focused work.

| Task | Effort | Notes |
|------|--------|-------|
| FastAPI app + routes | 4-6 hrs | Thin wrappers around existing engine |
| Pydantic request/response models | 3-4 hrs | Mirror existing dataclasses |
| File upload handling | 2-3 hrs | `UploadFile` → temp file → `analyze_file()` |
| Wrap sync Praat in `asyncio.to_thread()` | 1 hr | CPU-bound, must not block event loop |
| Storage backend (SQLite/Postgres) | 4-6 hrs | Replace JsonStorage for concurrent access |
| Auth (API keys or JWT) | 2-4 hrs | Optional, depends on deployment model |
| API tests | 3-4 hrs | httpx AsyncClient + TestClient |
| Docker/deployment config | 2-3 hrs | Uvicorn + gunicorn workers |

## When Does This Make Sense?

### Developer Productivity

A web API pays for itself when:

- You want a web or mobile frontend (CLI can't serve a browser)
- Multiple people use the tool (sharing a CLI binary is painful)
- You want integrations (webhooks, recording apps, etc.)
- You want session history across devices

If building any UI beyond the terminal, FastAPI pays off immediately — even
for 1 user.

### Performance / Concurrency

| Concurrent Users | Architecture Needed |
|------------------|---------------------|
| 1 | CLI is fine |
| 2-10 | FastAPI + 1 Uvicorn worker |
| 10-50 | FastAPI + 4 workers + SQLite |
| 50-200 | FastAPI + gunicorn + Postgres + task queue |
| 200+ | Horizontal scaling + object storage + CDN |

**Inflection point: ~10 concurrent users** — JSON storage breaks under
concurrent writes, single process can't keep up with CPU-bound Praat analysis.

## Alternative Stacks Evaluated

### 1. Flask + Celery + Redis + PostgreSQL

**Strengths:** Massive ecosystem, battle-tested. Celery handles CPU-bound Praat
work. Flask is simpler than Django for API-only.

**Weaknesses:** No native async. Celery adds operational complexity (Redis
broker, workers, monitoring). Flask lacks built-in validation and OpenAPI docs.
Two extra services.

**Verdict:** Overkill. Celery/Redis overhead not justified until distributed
task queues are needed.

### 2. Django + Django REST Framework

**Strengths:** Admin panel, ORM migrations, built-in auth/permissions/throttling.

**Weaknesses:** Heaviest option (~40 transitive deps). Async ORM still rough.
Too much framework for 3 endpoints.

**Verdict:** Wrong tool. Fighting Django conventions more than benefiting.

### 3. Litestar (formerly Starlite)

**Strengths:** Native dataclass support (no Pydantic conversion). More explicit
DI than FastAPI. Better raw performance. Built-in OpenAPI docs.

**Weaknesses:** ~5x smaller community. Fewer tutorials. More frequent breaking
changes between major versions.

**Verdict:** Interesting since we use dataclasses everywhere. Smaller community
is the real risk.

### 4. gRPC + Protocol Buffers

**Strengths:** Streaming (analysis progress). Strong typing via .proto. ~10x
faster serialization. Native mobile SDK support.

**Weaknesses:** Not browser-friendly without proxy. Build step for protos.
Can't curl it. Overkill for file-upload-and-wait.

**Verdict:** Architecturally elegant for audio (streaming!), but DX tax too
high for a small team. Reconsider for native mobile.

### 5. Serverless (Lambda / Cloud Functions)

**Strengths:** Zero ops, pay-per-request, auto-scaling.

**Weaknesses:** Praat is ~200MB native dep (Lambda 250MB limit). Cold starts
3-10s. Need S3 + DynamoDB. Vendor lock-in. Complex local dev.

**Verdict:** Praat dependency makes this painful. Revisit only if switching to
a lighter audio library.

### 6. WebSocket-Native (FastAPI WS / Socket.IO)

**Strengths:** Real-time analysis progress streaming. Persistent connection for
live recording analysis. Natural fit for voice coaching UI.

**Weaknesses:** Complex client state management. Harder to cache/proxy/LB.
Reconnection handling.

**Verdict:** Premature now, but the most exciting future direction. Design API
so WS endpoints can be added later.

## Comparative Matrix

| Stack | Setup | Ops | Async | Community | Current Scale | 100+ Users | Upload DX |
|-------|-------|-----|-------|-----------|---------------|------------|-----------|
| FastAPI | Low | Low | Yes | Large | Yes | Yes | Good |
| Flask+Celery | Med | High | No | Very Large | Overkill | Yes | Manual |
| Django+DRF | High | Med | Partial | Very Large | Overkill | Yes | Good |
| Litestar | Low | Low | Yes | Small | Yes | Yes | Good |
| gRPC | High | Med | Yes | Medium | Overkill | Yes | Complex |
| Serverless | Med | V.Low | N/A | Large | Painful | Auto | Complex |
| WebSocket | Med | Low | Yes | Medium | Premature | Yes | Manual |

## Recommended Approach: FastAPI + Layered Migration

FastAPI wins because:

1. Native async + `to_thread()` for CPU-bound Praat
2. Pydantic v2 wraps existing dataclasses with minimal changes
3. Built-in OpenAPI/Swagger docs
4. `UploadFile` handles audio upload cleanly
5. Largest modern Python API community
6. Same pytest workflow with `httpx.AsyncClient`
7. WebSocket support built-in for future real-time path

Design elements borrowed from alternatives:

- **From Litestar:** Keep dataclasses as source of truth, use Pydantic v2
  `from_attributes` mode
- **From gRPC:** Design endpoints to be streaming-ready even if v1 is
  request/response
- **From WebSocket:** Structure API so `/ws/analyze` can be added later
- **From Serverless:** Keep analysis stateless and side-effect-free (already is)

## Refactor Plan

### Phase 1: Foundation

**Step 1 — Dependencies:**
```bash
uv add fastapi uvicorn[standard] python-multipart
uv add --group dev httpx
```

**Step 2 — Pydantic response schemas** (`src/vocal_analyzer/api/schemas.py`):
Mirror AnalysisResult, PitchResult, FormantResult, HarmonicityResult, Session
as Pydantic models using `from_attributes = True`.

**Step 3 — FastAPI app** (`src/vocal_analyzer/api/app.py`):
Create app with CORS middleware and exception handlers mapping AudioLoadError,
AudioTooShortError, UnusableAudioError to HTTP 400/422.

**Step 4 — API routes** (`src/vocal_analyzer/api/routes.py`):
```
POST /analyze             — Upload audio → AnalysisResult + Insights
GET  /history             — List sessions (?limit=)
GET  /history/{id}        — Get single session
GET  /compare/{id1}/{id2} — Compare two sessions
GET  /health              — Liveness check
```

**Step 5 — Wire analysis endpoint:**
Accept UploadFile + optional config form fields. Save to temp file, call
`analyze_file()` via `asyncio.to_thread()`, run `interpret_result()`, save
session, return response, clean up temp file.

**Step 6 — Entry point:**
Add `vocal-analyzer-api` script in pyproject.toml pointing to uvicorn runner.

### Phase 2: Storage Upgrade

**Step 7 — SQLite backend** (`src/vocal_analyzer/storage/sqlite_storage.py`):
Implement StorageBackend protocol with sqlite3 stdlib. WAL mode for
thread-safety.

**Step 8 — Dependency injection:**
FastAPI `Depends()` for storage backend selection. Environment variable
`VOCAL_ANALYZER_STORAGE=sqlite|json`.

### Phase 3: Testing

**Step 9 — API tests** (`tests/test_api/`):
- `test_analyze.py`: Upload synthetic WAV → assert 200 + valid schema
- `test_history.py`: CRUD + compare operations
- `test_errors.py`: Too-short audio → 422, non-audio → 400
- `test_health.py`: GET /health → 200

**Step 10 — Integration test:**
Full round-trip: upload → analyze → save → retrieve → compare.

### Phase 4: Production Hardening

**Step 11 — Configuration** (`src/vocal_analyzer/api/config.py`):
Pydantic Settings from env vars: CORS_ORIGINS, MAX_UPLOAD_SIZE_MB,
STORAGE_BACKEND, MAX_CONCURRENT_ANALYSES.

**Step 12 — Concurrency guard:**
`asyncio.Semaphore` around Praat calls. Return 503 + Retry-After at capacity.

**Step 13 — File validation:**
Check extension, file size, content-type before processing.

**Step 14 — Dockerfile:**
```dockerfile
FROM python:3.11-slim
RUN apt-get update && apt-get install -y libsndfile1
COPY . /app
WORKDIR /app
RUN pip install uv && uv sync
CMD ["uv", "run", "uvicorn", "vocal_analyzer.api.app:app", \
     "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
```

## Resulting File Structure

```
src/vocal_analyzer/
├── api/                    # NEW — web layer
│   ├── __init__.py
│   ├── app.py              # FastAPI app + middleware + exception handlers
│   ├── routes.py           # Endpoint definitions
│   ├── schemas.py          # Pydantic request/response models
│   ├── config.py           # Settings from environment
│   └── deps.py             # Dependency injection (storage, config)
├── cli/                    # UNCHANGED
├── engine/                 # UNCHANGED — shared core
├── models/                 # UNCHANGED — shared data models
├── storage/
│   ├── base.py             # UNCHANGED
│   ├── json_storage.py     # UNCHANGED — CLI default
│   └── sqlite_storage.py   # NEW — API default
└── summaries/              # UNCHANGED
```

**Key principle:** The CLI never breaks. The API is a second frontend to the
same engine, not a replacement.
