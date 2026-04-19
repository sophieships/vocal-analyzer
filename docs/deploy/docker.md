# Run with Docker Compose

This guide walks through running vocal-analyzer locally as a hardened
container. The default image bundles only the `web` extra (FastAPI +
Uvicorn) — transcription (Whisper) and neural speaker similarity
(WeSpeaker) require a rebuild with extra arguments.

## Quickstart

```bash
docker compose build
docker compose up -d
open http://localhost:8642
```

The published port is bound to `127.0.0.1` only; the container is not
reachable from your LAN by default. To stop the service while keeping
saved sessions:

```bash
docker compose down
```

To wipe **all** state (sessions, enrollments, config, model cache):

```bash
docker compose down -v
```

## What lives where

State is stored in three named Docker volumes mapped to XDG paths
inside the container:

| Volume          | Container path | Holds                                                       |
| --------------- | -------------- | ----------------------------------------------------------- |
| `vocal-data`    | `/data`        | Web sessions, speaker enrollments                           |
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
# Add Whisper-based transcription (also pulls ffmpeg into the image)
VOCAL_EXTRAS=web,transcribe docker compose build

# Add ONNX-based speaker similarity
VOCAL_EXTRAS=web,neural docker compose build

# Both
VOCAL_EXTRAS=web,transcribe,neural docker compose build
```

### Whisper model download

`openai-whisper` downloads the chosen model on first use (`~150 MB` for
the default `small`). The download lands in `/cache` (the persistent
`vocal-cache` volume), so it only happens once per volume lifetime.
Pre-warm if you want predictable startup:

```bash
docker compose exec vocal-analyzer python -c \
  "import whisper; whisper.load_model('small')"
```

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
  (sized to match the 500 MB upload cap in `web/api.py`)
- Loopback-only port binding (`127.0.0.1:8642:8642`)
- `mem_limit: 2g` and `pids_limit: 256`

If you need LAN exposure, edit the `ports:` line in `compose.yml`
(e.g. `"0.0.0.0:8642:8642"`) and put the service behind your own
authentication proxy — vocal-analyzer has no built-in authentication.

## Known limitations

- **In-flight job loss on restart.** Job state lives in an in-memory
  dict; restarting the container drops anything queued or running.
  Completed sessions are written to disk and survive.
- **Single-process job model.** Two analyses can run in parallel
  (`ThreadPoolExecutor(max_workers=2)`). Heavier concurrency would
  require a real job queue — out of scope for v1 of this image.
- **ARM64 not validated.** The Python wheels we depend on
  (praat-parselmouth, onnxruntime) ship arm64 builds, so it should
  work, but the validation checklist only exercises x86_64.
