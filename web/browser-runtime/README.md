# Pinned browser acoustic runtime

`runtime.lock.json` pins Parselmouth 0.4.7 / Praat 6.1.38, Pyodide 0.29.5,
Python 3.13.2, NumPy 2.2.5, Emscripten 4.0.9, source archives, patches and
the build dependency lock. The Python 3.13 Pyodide line is maintained alongside
the Python 3.14 line. Pybind11 2.13.6 supplies Python 3.13 binding support.

## Build

Use a fresh work directory outside the checkout and a Python 3.13 build environment:

```sh
uv venv --python 3.13.2 /tmp/vocal-wasm-tools
uv pip install --python /tmp/vocal-wasm-tools/bin/python --require-hashes -r web/browser-runtime/build-requirements.txt
export PATH="/tmp/vocal-wasm-tools/bin:$PATH"
export CMAKE_BUILD_PARALLEL_LEVEL=4
export VOCAL_ANALYZER_DATA_DIR=/tmp/vocal-wasm-data
export VOCAL_ANALYZER_CONFIG_DIR=/tmp/vocal-wasm-config
python web/browser-runtime/build.py /tmp/vocal-wasm-build
```

In agent sessions, run this command through
`notify-when-done` and continue other work until the completion notification.
Linux CI performs the same build in `.github/workflows/browser-runtime.yml`.

`--compiled-cache DIR` reuses the compiled runtime (the Parselmouth wheel,
`build-record.json` and the Emscripten license files) from `DIR` when the key recorded
there equals the key of the current inputs: this script, `runtime.lock.json`, the
build requirements, the patches, the host OS, architecture and Python, and the work
directory path. `--print-compiled-key` prints that key. Every cached file is checked
against its recorded SHA-256 before use. On a different key, or with `--clean`, the
script compiles from source and replaces the contents of `DIR`. Downloads and the
distribution, including `application.zip`, are always rebuilt. Pull-request CI runs
restore `DIR` from the GitHub Actions cache; manual runs, which the Pages release
requires, build with `--clean` and save the cache.
Manual runs retain the complete distribution (including corresponding sources and
licenses), native/browser fixture output and comparison for 14 days under
`browser-runtime-SHA`. Pages and runtime acceptance tests consume that artifact.
Pull requests retain `browser-runtime-evidence-SHA` for three days: manifests,
checksums, build records, native output and all browser diagnostics (including failed
comparisons, logs and screenshots). They build and test the same distribution but
do not upload its binaries or source archives; this evidence cannot be deployed.

`build-requirements.txt` pins every build tool with its distribution hashes. After
changing a pin, regenerate the hashes from the bare pins and update
`requirements_sha256` in `runtime.lock.json`. Compile from a pins-only input, not from
the file itself: `uv pip compile` reads an existing output file as a lock and keeps the
hashes it already lists for a package, even when that package's version changed.

```sh
grep -E '^[A-Za-z0-9_.-]+==' web/browser-runtime/build-requirements.txt | sed 's/ \\$//' > /tmp/build-pins.in
uv pip compile /tmp/build-pins.in --generate-hashes \
  --python-version 3.13 --python-platform x86_64-unknown-linux-gnu \
  --no-header --no-annotate -o web/browser-runtime/build-requirements.txt
shasum -a 256 web/browser-runtime/build-requirements.txt
```

The script verifies downloaded source hashes before extracting them, uses a pinned
Emsdk revision, applies Pyodide's SDK patches, and builds a single-threaded WASM
side module. Praat's existing headless definitions preserve command registration.
The small CMake patch excludes Unix pthread flags under Emscripten. A second patch
defines Praat's `longdouble` accumulator type as `double`: on wasm32 `long double` is
a 128-bit type computed in software, and on Apple silicon, where the benchmark
baselines are blessed, it is already 64-bit. Arithmetic is double precision, with
fast-math disabled and floating-point contraction disabled. The source archive
includes the exact patches and binding replacement.

## Distribution contract

`distribution/manifest.json` is shared with the browser proof and product loader:

- `versions` identifies the acoustic engine and runtime ABI dependencies.
- `pyodide.index_url` points to the local runtime; `files` lists hashes and sizes.
- `parselmouth`, `application`, `source`, and `build_record` provide relative
  artifact paths, SHA-256 hashes and compressed byte sizes.
- `application.source_revision` binds the Python bundle to its Git revision.
  The bundle hash identifies its exact contents.

`pyodide/` contains the Pyodide files a browser loads (`pyodide.mjs`, `pyodide.asm.js`,
`pyodide.asm.wasm`, `python_stdlib.zip`, `pyodide-lock.json`) and the pinned NumPy wheel.
The Node command-line launchers, TypeScript declarations and `pyodide.js` in the Pyodide
core release are not copied; the source archive keeps the complete Pyodide source.
`application.zip` contains the scientific-report modules, platformdirs and
annotated-types, with the repository's `DATA-NOTICES.md` for the dataset-derived JSON
files among those modules; the source archive carries it as `application/DATA-NOTICES.md`. Optional
inference dependencies and model weights require their separate installers.
`corresponding-source.tar.gz`, `LICENSES/` and `NOTICES.md` accompany redistribution.
`LICENSES/` holds the license files from every source archive, the Emscripten
system libraries linked into the WASM and the committed `licenses/` texts. Those
cover the libraries Pyodide links without a pinned source archive and, under
`licenses/praat/`, the notices of Praat's bundled permissively licensed libraries,
which live only in source file headers upstream. The `notices` section of
`runtime.lock.json` names the license files of each shipped component; packaging
fails if one is missing or `NOTICES.md` does not reference it.
`SHA256SUMS` covers every distributed file, including the generated manifest.
Generated wheels and runtime binaries stay outside Git.

The proof accepts `--runtime-dir /tmp/vocal-wasm-build/distribution`. It verifies
the wheel/application hashes before execution and loads runtime assets locally.
Successful execution still requires the native/browser comparison gate.

## Reproducibility

Build twice in separate directories with the same checkout and pinned host Python.
Compare wheel, application ZIP and runtime-file checksums. The recipe fixes archive
timestamps, sorts paths and normalizes source permissions; compiler file paths map
to `/build`. `build-record.json` records the host OS, architecture, C library and
Python, the compiler identity, the input lock hash, and the compile and link flags
read from the generated `build.ninja`, with the work directory written as `/build`.
Pyodide-build rewrites `CFLAGS`, `CXXFLAGS` and `LDFLAGS`, so the record does not
list the requested values. The build fails unless the inventory has compile lines
and every one carries `-fno-fast-math`, `-ffp-contract=off` and the path mapping.
Because the work directory is written as `/build`, the record is the same for builds
in different directories on the same kind of host; its hash is part of the manifest
and checksum inventory. Explain any wheel-content differences before release.

The application revision and bundled source deliberately change with the checkout.
NumPy and Pyodide are downloaded as exact upstream artifacts; Parselmouth is built
from its pinned source on each clean build. A wheel with another ABI is rejected.

## Validation boundary

The CI fixture gate runs `browser_entry.analyze_json` in a real browser worker
and compares its reports with a native oracle on the reference architecture
declared in `runtime.lock.json`. Pull-request runs use Chromium; manual runs, which
the Pages release requires, use Chromium and WebKit; Firefox is out until its analysis speed under Playwright is fixed.
The operation inventory, missingness/error checks, timings, memory observations
and acoustic comparison live in `spikes/praat_browser`. Physical-device support,
mobile memory limits and broader acoustic parity remain release gates for the supported-device release.

`operations.py FIXTURE.wav` runs focused direct-binding, command-dispatch,
array-lifetime, resampling, spectrum/CPPS/perturbation, WAV/AIFF/FLAC roundtrip,
and exception-recovery probes. It records every operation's result or error and
exits unsuccessfully if any operation fails. The complex acoustic commands reuse
the production voice-quality helpers. Its `run_operations` function also runs
inside the browser worker.

Build references: [Pyodide cross-build tooling](https://pyodide-build.readthedocs.io/en/latest/how-to/xbuildenv.html),
[Parselmouth source](https://github.com/YannickJadoul/Parselmouth/tree/v0.4.7).
