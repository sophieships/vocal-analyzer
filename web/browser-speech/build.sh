#!/usr/bin/env bash
set -euo pipefail
: "${EMSDK:?Set EMSDK to the Emscripten 4.0.9 SDK directory}"
: "${SPEECH_BUILD_DIR:?Set SPEECH_BUILD_DIR to an empty scratch directory}"
export EM_CONFIG="$EMSDK/.emscripten"
export PATH="$EMSDK/upstream/emscripten:$PATH"
emcc --version | head -1 | grep -F '4.0.9'
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$SPEECH_BUILD_DIR"
git clone https://github.com/ggml-org/whisper.cpp.git "$SPEECH_BUILD_DIR/source"
git -C "$SPEECH_BUILD_DIR/source" checkout a8d002cfd879315632a579e73f0148d06959de36
# One synchronous inference thread runs inside a dedicated Web Worker.
sed -i.bak 's/ -pthread//g' "$SPEECH_BUILD_DIR/source/CMakeLists.txt"
emcmake cmake -S "$here" -B "$SPEECH_BUILD_DIR/build" \
  -DWHISPER_SOURCE="$SPEECH_BUILD_DIR/source" -DCMAKE_BUILD_TYPE=Release
cmake --build "$SPEECH_BUILD_DIR/build" --parallel 4
