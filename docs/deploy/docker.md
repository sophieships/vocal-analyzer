# Run with Docker Compose

This guide walks through running vocal-analyzer locally as a hardened
container. A raw `docker compose build` bundles only the `web` extra
(FastAPI + Uvicorn) by default — transcription (faster-whisper) and
neural speaker similarity (WeSpeaker) require a rebuild with extra
arguments. The `make up` wrapper bakes all three extras
(`web,transcribe,neural`) in instead, so the recommended path gives
you a fully-featured container without the opt-in dance.

## Quickstart

```bash
make up
open http://localhost:8642
```

`make up` is a one-shot `docker compose up -d --build` with
`VOCAL_EXTRAS=web,transcribe,neural` — run `make help` for every
wrapped command. Prefer it over the raw compose flow below if you
have `make` on your path.

### Without `make`

If you'd rather drive compose directly (and accept the web-only default
unless you set `VOCAL_EXTRAS` yourself):

```bash
docker compose build
docker compose up -d
open http://localhost:8642
```

The published port is bound to `127.0.0.1` only; the container is not
reachable from your LAN by default. The app has no built-in accounts,
authentication, authorization, or encryption-at-rest; keep the loopback
binding unless you are adding those controls elsewhere. To stop the
service while keeping saved sessions:

```bash
docker compose down
```

To wipe **all** state (sessions, enrollments, config, model cache):

```bash
docker compose down -v
```

## What lives where

State is stored in three named Docker volumes mapped to XDG paths
inside the container. Completed web sessions remain until deleted; no
automatic age-based retention policy runs in the app.

| Volume          | Container path | Holds                                                       |
| --------------- | -------------- | ----------------------------------------------------------- |
| `vocal-data`    | `/data`        | Web session metadata, uploaded audio sidecars, result JSON, speaker enrollments |
| `vocal-config`  | `/config`      | User config (`config.toml`)                                 |
| `vocal-cache`   | `/cache`       | Model cache (Whisper downloads, WeSpeaker ONNX placement)   |

These are managed by Docker, not bind-mounted onto the host. To inspect
contents directly:

```bash
docker run --rm -v vocal-data:/d alpine ls -la /d/vocal-analyzer
```

If you'd rather expose the state on the host filesystem, swap the named
volumes for bind mounts in a local `compose.override.yml`:

```yaml
services:
  vocal-analyzer:
    volumes:
      - ./.vocal-data:/data
      - ./.vocal-config:/config
      - ./.vocal-cache:/cache
```

The container runs as uid `10001` — make sure the host directories are
owned/writable by that uid (`chown -R 10001:10001 ./.vocal-*`).

## Optional extras

The default image is web-only (~250 MB). To enable additional features,
rebuild with the `VOCAL_EXTRAS` env var:

```bash
# Add faster-whisper transcription (also pulls ffmpeg)
VOCAL_EXTRAS=web,transcribe docker compose build

# Add ONNX-based speaker similarity
VOCAL_EXTRAS=web,neural docker compose build

# Both (this is what `make up` builds by default)
VOCAL_EXTRAS=web,transcribe,neural docker compose build
```

The `transcribe` extra installs `faster-whisper` (CTranslate2), the
sole transcription backend. It produces a ~1.0 GB image on macOS arm64
and does not drag in `torch` / `nvidia-*` / `triton`.

### Whisper model download

`faster-whisper` downloads the chosen model via HuggingFace Hub on
first use (~150 MB for the default `small`, less for `tiny`/`base`).
The download lands under `/cache/huggingface/` (the persistent
`vocal-cache` volume), so it only happens once per volume lifetime.
Pre-warm if you want predictable first-upload latency:

```bash
make warm-whisper

# Or choose a smaller/larger model for the warmup
make warm-whisper MODEL=tiny
```

`make warm-whisper` only needs the image to exist — run `make build`
(or `make up`) once first if you haven't. The image must include the
`transcribe` extra (baked in by `make up`; not by a plain
`docker compose build`, which defaults to web-only). A web-only image
does not have faster-whisper installed and the target will exit with
`ModuleNotFoundError`.

### WeSpeaker ONNX placement (BYO)

The `neural` extra installs `onnxruntime` but does **not** download the
WeSpeaker ResNet34 ONNX file — that's bring-your-own. After enabling
the extra, copy the file into the cache volume at the path the engine
expects:

```bash
docker compose cp wespeaker_voxceleb_resnet34_LM.onnx \
  vocal-analyzer:/cache/vocal-analyzer/models/wespeaker/<version>/
```

See [docs/neural/wespeaker.md](../neural/wespeaker.md) for the canonical
download source and version pin.

## Security posture

The compose file applies these defenses by default:

- Non-root user (`vocal:vocal`, uid `10001`) inside the image
- `cap_drop: ALL` plus `security_opt: no-new-privileges:true`
- Read-only root filesystem with a `512m` tmpfs mounted at `/tmp`
  (sized to match the 500 MB upload cap in `web/analysis_runtime.py`)
- Loopback-only port binding (`127.0.0.1:8642:8642`)
- `mem_limit: 2g` and `pids_limit: 256`

If you need LAN exposure, edit the `ports:` line in `compose.yml`
(e.g. `"0.0.0.0:8642:8642"`) and put the service behind your own
authentication proxy. Treat uploaded recordings, transcripts, result
JSON, and speaker-embedding enrollments as sensitive data. Add TLS,
access control, backups, disk quotas, and host/volume encryption if your
deployment needs them; vocal-analyzer does not provide those controls.

## CPU performance notes

The Docker image is CPU-only by default. At container startup, the
entrypoint fills in `OMP_NUM_THREADS`, `MKL_NUM_THREADS`,
`OPENBLAS_NUM_THREADS`, and `NUMBA_NUM_THREADS` from `nproc` only when
you have not set them yourself. Override them in `compose.override.yml`
if you want tighter CPU control.

The web server runs analysis jobs in a small thread pool (default 2
workers, shared by uploaded jobs). Raise it with
`VOCAL_ANALYZER_ANALYSIS_WORKERS=<n>` if you expect several concurrent
analyses on a multi-core host; unset, non-integer, or non-positive
values fall back to the default of 2.

On Docker Desktop, transcription wall-clock time is often limited by
the CPU allocation assigned to the Linux VM. If transcription feels
slow, check Docker Desktop -> Settings -> Resources -> CPUs before
debugging the application itself.

GPU support is intentionally deferred from the default image; the default
`make up` path stays CPU-only and portable. The decision and its reopen
criteria are in
[docs/design/deferred-metric-and-acceleration-decisions.md](../design/deferred-metric-and-acceleration-decisions.md).

## Building for a different platform

The Dockerfile supports both `linux/amd64` and `linux/arm64`. By
default `docker compose build` produces an image for the host
platform; cross-build with `buildx` when you need the other arch:

```bash
# Single-arch build for a specific platform (loaded into local
# `docker images`)
docker buildx build --platform linux/amd64 -t vocal-analyzer:local --load .
docker buildx build --platform linux/arm64 -t vocal-analyzer:local --load .

# Multi-arch manifest (must --push to a registry; --load only takes
# one platform at a time)
docker buildx build \
  --platform linux/amd64,linux/arm64 \
  -t your-registry/vocal-analyzer:latest \
  --push .
```

On arm64 the builder stage installs `build-essential`, `cmake`, and
`ninja-build` to compile praat-parselmouth from source — there's no
manylinux_2_28_aarch64 wheel published at the version we depend on.
amd64 skips that toolchain entirely and pulls the wheel, so amd64
builds are smaller (~270 MB vs ~295 MB) and noticeably faster.

The runtime stage is identical on both arches.

## Local data lifecycle

- **Analyze uploads.** The uploaded audio is copied into a per-job
  directory under `vocal-data`. When analysis completes, the same job
  directory also holds result JSON for the dashboard/history view.
- **Session deletion.** Deleting a session through the dashboard/API
  removes the job record and its per-job artifacts. If cleanup fails,
  the API reports a structured error so you know manual cleanup may be
  needed.
- **Speaker enrollments.** Enrollments are JSON files under
  `vocal-data` containing the embedding, model metadata, source path,
  source sha256, and timestamp. The temporary uploaded/reference audio
  used to create an enrollment is removed after enrollment.
- **Model cache.** Whisper and WeSpeaker model files live in
  `vocal-cache`; deleting sessions or enrollments does not remove model
  downloads.
- **Full reset.** `docker compose down -v` removes sessions,
  enrollments, config, and model cache volumes.

## Known limitations

- **No automatic retention window.** Completed sessions persist until
  you delete them or remove the Docker volume/data directory.
- **In-flight work loss on restart.** Job records live in the
  SQLite-backed `vocal-data` volume, but queued or running analyses
  cannot resume after a process/container restart. On startup the app
  reconciles abandoned non-terminal jobs to an error state. Completed
  sessions are written to disk and survive.
- **Single-process job model.** Two analyses can run in parallel
  (`ThreadPoolExecutor(max_workers=2)`). Heavier concurrency would
  require a real job queue — out of scope for v1 of this image.
- **Watchdog fires on stuck workers after ~30 min.** Each job carries a
  heartbeat that refreshes at every phase boundary (pitch/formants,
  transcription, timeline, etc.). If no phase advances for longer than
  `WATCHDOG_TIMEOUT_SECONDS` (30 minutes), the job is flipped to
  `error` and the dashboard surfaces it. The threshold is conservative
  to cover slow transcription of long recordings on limited CPU —
  adjust `WATCHDOG_TIMEOUT_SECONDS` in
  `src/vocal_analyzer/web/analysis_runtime.py` if your workloads are shorter and
  you want faster failure detection.
