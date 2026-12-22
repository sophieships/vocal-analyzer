---
title: Install and run
slug: install
category: how-to
versions: installed
---

# Install and run

The installed app runs a local server on your computer that you open in a browser.

## Docker

You need Docker with Compose and `make`. From a checkout of the repository:

```bash
make up
```

Open `http://localhost:8642`. `make up` builds an image with `web`, `transcribe`, `neural` and `ffmpeg`. Without `make`, set `VOCAL_EXTRAS=web,transcribe,neural` before running `docker compose up -d --build`. Run `make down` to stop while keeping data; `make nuke` (`docker compose down -v`) deletes all stored data and models.

## Native install

You need Python 3.11+, `uv`, Node.js 24, npm, a C compiler, `rustup` and `ffmpeg` (for `.m4a` files and Apple Silicon MLX transcription). From the repository folder:

```bash
(cd rust && rustup toolchain install)
make sync
make web-install
make dev-serve
```

Never run a partial `uv sync --extra web`, because `uv` removes any extra you omit. Without `make`, run `uv sync --extra web --extra transcribe --extra neural`. Run `uv run vocal-analyzer doctor` (or `docker compose exec vocal-analyzer vocal-analyzer doctor`) to check optional features.

## Transcription

Whisper runs locally with models `tiny` (~78 MB), `base` (~148 MB), `small` (default, ~486 MB) and `medium` (~1.53 GB). The `auto` backend uses `mlx-whisper` on Apple Silicon Macs when installed and `faster-whisper` elsewhere.

The first transcription with a size downloads it from Hugging Face into the Hugging Face cache (`/cache/huggingface/hub` in Docker); later runs work offline. To download ahead of time:

```bash
uv run vocal-analyzer warm-whisper --model small
```

In Docker, run `make warm-whisper MODEL=small`.

## Speaker similarity model

Download `voxceleb_resnet34_LM.onnx` (~27 MB) from `Wespeaker/wespeaker-voxceleb-resnet34-LM` on Hugging Face once. The app verifies its SHA-256 digest before loading it.

On macOS or Linux:

```bash
dest="$(uv run python -c "from vocal_analyzer.engine.neural.cache import resolve_model_path; print(resolve_model_path('wespeaker_voxceleb_resnet34', 'LM', 'voxceleb_resnet34_LM.onnx'))")"
mkdir -p "$(dirname "$dest")"
curl -fL -o "$dest" https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/main/voxceleb_resnet34_LM.onnx
```

In Docker, with the container running:

```bash
docker compose exec vocal-analyzer sh -c 'd=/cache/vocal-analyzer/models/wespeaker_voxceleb_resnet34/LM && mkdir -p "$d" && curl -fL -o "$d/voxceleb_resnet34_LM.onnx" https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/main/voxceleb_resnet34_LM.onnx'
```

New analyses then use the model, and **Progress** can plot **Similarity**. To compare a recording with a voice you choose, enroll that voice in Settings → **Analysis defaults** → **Speaker references** and run `vocal-analyzer analyze <file> --speaker-reference <name>`.

## Optional phone aligner

For **Your vowel baseline**, download the int8 wav2vec2 phone model, its vocabulary and the CMU pronunciation dictionary (~322 MB total). For Docker, replace `uv run python` with `docker compose exec -T vocal-analyzer python`:

```bash
uv run python - <<'PYTHON'
from urllib.request import urlretrieve
from vocal_analyzer.engine.ctc_alignment import MODEL_VARIANTS, VOCAB
from vocal_analyzer.engine.neural.cache import resolve_model_path
from vocal_analyzer.engine.neural.manifest import verify_sha256
from vocal_analyzer.engine.pronunciation import CMUDICT_MANIFEST, CMUDICT_URL

for url, model in (MODEL_VARIANTS["int8"], VOCAB, (CMUDICT_URL, CMUDICT_MANIFEST)):
    path = resolve_model_path(model.name, model.version, model.filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    urlretrieve(url, part)
    verify_sha256(part, model)
    part.replace(path)
    print("Verified", model.filename)
PYTHON
```

Wait for three Verified lines.
