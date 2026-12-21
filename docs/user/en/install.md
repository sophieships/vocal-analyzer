---
title: Install and run
slug: install
category: how-to
versions: installed
---

# Install and run

The installed app is a server that runs on your computer; you use it in a web browser. Compared with the browser version it adds transcription, word-gated sibilant analysis and a [command line](/docs/cli), and it keeps your data in a folder you control.

## With Docker

You need Docker with Compose, and `make`.

```bash
git clone https://github.com/sophieships/vocal-analyzer.git
cd vocal-analyzer
make up
```

Then open <http://localhost:8642>. `make up` builds an image with transcription and speaker similarity included and starts it in the background. `make logs` follows its output, `make down` stops it and keeps your data, and `make help` lists the other targets.

Without `make`, `docker compose up -d --build` builds an image without transcription or speaker similarity. Set `VOCAL_EXTRAS=web,transcribe,neural` in the environment to include them.

The container runs as an unprivileged user on a read-only file system, and its port is bound to `127.0.0.1`, so other devices can't reach it. To use the app from your phone, see [Use it from another device](/docs/remote-access). `VOCAL_PORT=9000 make up` changes the port, and `VOCAL_MEM_LIMIT` (default `2g`) sets the container's memory limit. Your data is kept in Docker volumes; see [Where your data lives](/docs/installed-data).

## Without Docker

You need Python 3.11 or later, [uv](https://docs.astral.sh/uv/), Node.js 24, npm, a C compiler and [rustup](https://rustup.rs/) for the Rust toolchain that builds live analysis. Below, the `curl` line installs rustup and the `rustup toolchain install` line installs the toolchain version the app pins. You also need [ffmpeg](https://ffmpeg.org) on your `PATH` to read `.m4a` files and to transcribe with MLX, the backend Apple Silicon Macs use; install it with your package manager (`brew install ffmpeg` on macOS). The image `make up` builds includes ffmpeg.

```bash
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain none
git clone https://github.com/sophieships/vocal-analyzer.git
cd vocal-analyzer
(cd rust && ~/.cargo/bin/rustup toolchain install)
make sync          # Python dependencies with every extra, and the live analyzer
make web-install   # front-end build tools
make dev-serve     # builds the interface and starts the server
```

`make dev-serve` opens <http://localhost:8642> in your browser.

Install the Python dependencies with `make sync`. Never run `uv sync --extra <one extra>`: uv installs exactly the extras you name and removes the others, so the app still starts but transcription or speaker similarity silently stops working. Without `make`, name every extra: `uv sync --extra web --extra transcribe --extra neural`.

After a `git pull`, run `make sync` and `make dev-serve` again; `make sync` rebuilds the live analyzer when its sources changed. The server refuses to start when the interface was built from older source files. To keep the server running whenever you are logged in, see [Use it from another device](/docs/remote-access#run-it-at-login).

## Check what is installed

`vocal-analyzer doctor` lists the optional features (transcription, speaker similarity) and how to install any that are missing. It also says whether ffmpeg is installed and whether the transcription model size chosen in Settings is downloaded, and what each one's absence changes. Run it as `uv run vocal-analyzer doctor`, or in Docker as `docker compose exec vocal-analyzer vocal-analyzer doctor`. The server also prints a line at startup when a feature is missing.

The first analysis with transcription downloads the speech-recognition model; see [Transcription and alignment](/docs/transcription).

## Optional phone aligner

For [your vowel baseline](/docs/resonance#your-vowel-baseline), the installed app needs Whisper to recognize English words and ONNX Runtime to time their sounds. The `transcribe` and `neural` extras provide these dependencies. Both `make sync` and the image built by `make up` include them.

Download the int8 phone model, its vocabulary and the CMU pronunciation dictionary once (about 322 MB in all). Run this command from the repository folder under the account that runs the app. For Docker, replace `uv run python` on the first line with `docker compose exec -T vocal-analyzer python`.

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
    download = path.with_suffix(".part")
    urlretrieve(url, download)
    verify_sha256(download, model)
    download.replace(path)
    print("Verified", model.filename)
PYTHON
```

Wait for three **Verified** lines. The command checks each file against the checksum for this release before placing it in the model cache. If you set `VOCAL_ANALYZER_MODEL_CACHE`, use the same setting when you run the command and the app. Whisper downloads its own model on first use.

## Speaker similarity model

The app never downloads the speaker model; you download it once. The file is `voxceleb_resnet34_LM.onnx` (about 27 MB) from the Hugging Face repository `Wespeaker/wespeaker-voxceleb-resnet34-LM`. Put it here:

| Where the app runs | Path |
|---|---|
| macOS | `~/Library/Caches/vocal-analyzer/models/wespeaker_voxceleb_resnet34/LM/voxceleb_resnet34_LM.onnx` |
| Linux | `~/.cache/vocal-analyzer/models/wespeaker_voxceleb_resnet34/LM/voxceleb_resnet34_LM.onnx` |
| Windows | `%LOCALAPPDATA%\vocal-analyzer\vocal-analyzer\Cache\models\wespeaker_voxceleb_resnet34\LM\voxceleb_resnet34_LM.onnx` |
| Docker | `/cache/vocal-analyzer/models/wespeaker_voxceleb_resnet34/LM/voxceleb_resnet34_LM.onnx`, in the `vocal-cache` volume |

If you set `VOCAL_ANALYZER_MODEL_CACHE`, the path is `$VOCAL_ANALYZER_MODEL_CACHE/wespeaker_voxceleb_resnet34/LM/voxceleb_resnet34_LM.onnx`.

On macOS or Linux, from the repository folder:

```bash
dest="$(uv run python -c "from vocal_analyzer.engine.neural.cache import resolve_model_path; print(resolve_model_path('wespeaker_voxceleb_resnet34', 'LM', 'voxceleb_resnet34_LM.onnx'))")"
mkdir -p "$(dirname "$dest")"
curl -fL -o "$dest" https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/main/voxceleb_resnet34_LM.onnx
```

In Docker, with the container running (the image must include speaker similarity, as `make up` builds it):

```bash
docker compose exec vocal-analyzer sh -c 'd=/cache/vocal-analyzer/models/wespeaker_voxceleb_resnet34/LM && mkdir -p "$d" && curl -fL -o "$d/voxceleb_resnet34_LM.onnx" https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/main/voxceleb_resnet34_LM.onnx'
```

`vocal-analyzer doctor` then reports the model as found. The app checks the file's SHA-256 checksum before using it and refuses a file that doesn't match.

From then on, every analysis the server runs of a recording long enough for the model saves a speaker embedding, and **Progress** can plot your [speaker similarity](/docs/speaker-similarity) over time. To compare one analysis with a recording you choose, enroll that recording in Settings → **Analysis defaults** → **Speaker references** or with `vocal-analyzer enroll-reference`, then run `vocal-analyzer analyze <file> --speaker-reference <name>`, which prints the value.
