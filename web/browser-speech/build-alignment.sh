#!/usr/bin/env bash
set -euo pipefail
: "${EMSDK:?Set EMSDK to the Emscripten 4.0.9 SDK directory}"
: "${ALIGNMENT_BUILD_DIR:?Set ALIGNMENT_BUILD_DIR to an empty scratch directory}"
export EM_CONFIG="$EMSDK/.emscripten"
export PATH="$EMSDK/upstream/emscripten:$PATH"
emcc --version | head -1 | grep -F '4.0.9'
here=$(cd "$(dirname "$0")" && pwd)
git clone https://github.com/cmusphinx/pocketsphinx.git "$ALIGNMENT_BUILD_DIR/source"
git -C "$ALIGNMENT_BUILD_DIR/source" checkout a9ec4b881de75771d8e6b8ded2823266589cbd5d
emcmake cmake -S "$ALIGNMENT_BUILD_DIR/source" -B "$ALIGNMENT_BUILD_DIR/build" \
  -DBUILD_TESTING=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build "$ALIGNMENT_BUILD_DIR/build" --target pocketsphinx --parallel 4
em++ "$here/alignment-binding.cpp" "$ALIGNMENT_BUILD_DIR/build/libpocketsphinx.a" \
  -I"$ALIGNMENT_BUILD_DIR/source/include" -I"$ALIGNMENT_BUILD_DIR/build/include" \
  -std=c++17 -O3 --bind -fexceptions -sDISABLE_EXCEPTION_CATCHING=0 \
  -sMODULARIZE=1 -sEXPORT_ES6=1 -sENVIRONMENT=web,worker,node \
  -sALLOW_MEMORY_GROWTH=1 -sINITIAL_MEMORY=67108864 -sMAXIMUM_MEMORY=268435456 \
  --preload-file "$ALIGNMENT_BUILD_DIR/source/model/en-us/en-us@/model" \
  --preload-file "$ALIGNMENT_BUILD_DIR/source/model/en-us/cmudict-en-us.dict@/dictionary.dict" \
  -o "$ALIGNMENT_BUILD_DIR/build/browser-alignment.mjs"
