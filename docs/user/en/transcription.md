---
title: Transcription and alignment
slug: transcription
category: how-to
versions: installed
---

# Transcription and alignment

The installed app can transcribe a recording with Whisper, a speech-recognition model that runs on the computer running the server. Transcription is installed by `make sync` and included in the image `make up` builds; `vocal-analyzer doctor` shows whether it is available.

## What it adds

When transcription is installed, the server transcribes each analysis before measuring it; a re-analysis with [your corrected words](/docs/first-result#correct-the-words) uses those words instead. The result then has:

- a **Transcript** in the reading, one row per phrase with its share inside your pitch band, and words on the **Timeline**;
- the **Word-gated** option for sibilant analysis (Settings → **Analysis defaults**), which measures only inside words whose spelling suggests an /s/ or /z/.

You can correct the words on the reading, and analyze the recording again with them ([Correct the words](/docs/first-result#correct-the-words)).

The words only say where to look in time. Every measurement still comes from the audio, and the transcript is not a pronunciation or accent score. Transcription errors move or remove words. The default install aligns words only; it does not place individual speech sounds.

On the command line, `vocal-analyzer analyze` transcribes only when the sibilant method is `word_gated`. `vocal-analyzer transcribe <file>` prints the transcript with formants for each word.

## Model size and backend

Settings → **Analysis defaults** → **Transcription** chooses the model size and the backend; `vocal-analyzer config set whisper-model` and `whisper-backend` do the same. The sizes are `tiny`, `base`, `small` (the default) and `medium`. Larger models make fewer mistakes but are slower, especially without a GPU. The backend `auto` uses MLX on Apple Silicon Macs when it is installed and faster-whisper everywhere else, including Docker.

## First use downloads the model

The first analysis with a given model size downloads it from Hugging Face. With faster-whisper the download is about 78 MB for `tiny`, 148 MB for `base`, 486 MB for `small` and 1.53 GB for `medium`; the MLX copies are 4 to 6 MB smaller. Later analyses load the downloaded copy without contacting the internet, so transcription works offline once the model is downloaded. `vocal-analyzer doctor` says whether the model size chosen in Settings is downloaded. The download sends none of your audio: transcription runs on the computer that runs Vocal Analyzer, the same one that measures your voice.

Models are kept in the Hugging Face cache: `$HF_HUB_CACHE`, else `$HF_HOME/hub`, else `$XDG_CACHE_HOME/huggingface/hub`, else `~/.cache/huggingface/hub`. In Docker this is `/cache/huggingface/hub` in the `vocal-cache` volume, so the download happens once per volume.

To download ahead of time, for example before going offline, run `uv run vocal-analyzer warm-whisper --model small`, or `make warm-whisper MODEL=small` for Docker.

The app turns off Hugging Face's usage telemetry (`HF_HUB_DISABLE_TELEMETRY=1`) unless you set that variable yourself.

## When it is slow or unavailable

If transcription is not installed, the analysis runs without it and the reading says transcription was unavailable. The MLX backend also needs [ffmpeg](https://ffmpeg.org) installed. An analysis that makes no progress for 30 minutes stops with **Analysis stalled after 30 minutes with no progress.** Use a shorter recording or a smaller model. On Docker Desktop, transcription speed depends on the CPUs given to Docker in its Resources settings.
