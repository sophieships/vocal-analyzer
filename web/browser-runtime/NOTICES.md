# Browser acoustic distribution notices

The acoustic runtime is one combined work. It is conveyed as a whole under the
GNU General Public License, version 3 or any later version (GPL-3.0-or-later).
This includes `application.zip`, whose Vocal Analyzer modules are also available
on their own under the MIT license declared in `pyproject.toml`. The accompanying
`corresponding-source.tar.gz` contains the unmodified upstream source archives,
the binding replacement source, patches, the pinned build recipe and the
application source. `/sources.html` on the deployed site links to it.

This distribution modifies Praat 6.1.38 as bundled in Parselmouth 0.4.7. The
patches are in `corresponding-source.tar.gz`:

- `0001-single-threaded-emscripten.patch`, 2026-09-22: Praat builds without
  threads under Emscripten.
- `0002-longdouble-double.patch`, 2026-12-01: Praat's `longdouble` type is the
  64-bit `double`, because WebAssembly runs `long double` as a 128-bit software
  type.

Each component keeps its own license. The license texts are in `LICENSES/`:

- Parselmouth 0.4.7: GPL-3.0-or-later, `LICENSES/parselmouth/LICENSE`. It
  compiles in the {fmt} library (MIT), `LICENSES/parselmouth/extern/fmt/LICENSE.rst`.
- Praat 6.1.38, bundled in Parselmouth: GPL-2.0-or-later,
  `LICENSES/parselmouth/praat/main/GNU_General_Public_License.txt`. Praat's build
  compiles every library in its `external/` directory into the WebAssembly:
  - GSL (GPL-3.0-or-later), GLPK 4.44 (GPL-3.0-or-later), eSpeak NG
    (GPL-3.0-or-later) and libmad (GPL-2.0-or-later). The GPL texts above cover them.
  - AMD 2.2 and COLAMD/SYMAMD 2.7, bundled with GLPK: LGPL-2.1-or-later, used by
    permission, with their copyright, license and availability notes in
    `LICENSES/praat/amd-colamd.txt`.
  - CLAPACK 3.2.1 LAPACK routines: modified BSD license,
    `LICENSES/praat/clapack-COPYING`; the f2c support code carries the AT&T,
    Lucent and Bellcore notice in `LICENSES/praat/libf2c-Notice`. Praat's source
    does not include these two files; they are copied from
    https://www.netlib.org/clapack/clapack.tgz (`COPYING` and
    `F2CLIBS/libf2c/Notice`).
  - FLAC 1.2.1: BSD 3-Clause, `LICENSES/praat/flac.txt`.
  - PortAudio: MIT, `LICENSES/praat/portaudio.txt`.
  - Opus 1.3.1 and libopusfile 0.12: BSD licenses,
    `LICENSES/parselmouth/praat/external/opusfile/OPUS_LICENCE` and
    `LICENSES/praat/opus.txt`.
  - libvorbis and libogg: BSD 3-Clause,
    `LICENSES/parselmouth/praat/external/vorbis/COPYING`, and the Degener and
    Bormann notice for the linear prediction code in `LICENSES/praat/vorbis-lpc.txt`.

  The files under `LICENSES/praat/` list the copyright lines of each library's
  bundled sources and quote their license text verbatim, naming the source file
  and lines each quote comes from.
- pybind11 2.13.6: BSD 3-Clause, `LICENSES/pybind11/LICENSE`. It replaces the
  copy in the Parselmouth archive to support Python 3.13 without changing the
  pinned Praat acoustic source.
- Pyodide 0.29.5: MPL-2.0, `LICENSES/pyodide_source/LICENSE`. The Pyodide
  loader includes stackframe (MIT),
  `LICENSES/pyodide_source/src/js/vendor/stackframe/LICENSE`. The Pyodide core
  archive links libffi (MIT, `LICENSES/libffi/LICENSE`), bzip2 1.0.6
  (`LICENSES/bzip2/LICENSE`) and zlib 1.3.1 (`LICENSES/zlib/LICENSE`).
- CPython 3.13.2: Python Software Foundation License,
  `LICENSES/python_source/LICENSE`. The licenses of the libraries CPython
  bundles are listed in `LICENSES/python_source/Doc/license.rst`.
- NumPy 2.2.5: BSD 3-Clause, `LICENSES/numpy_source/LICENSE.txt`, with its
  bundled-library notices in `LICENSES/numpy_source/LICENSES_bundled.txt`.
- platformdirs 4.11.12: MIT, `LICENSES/platformdirs_source/LICENSE`.
- annotated-types 0.7.0: MIT, `LICENSES/annotated_types_source/LICENSE`.
- Emscripten 4.0.9 compiled the WebAssembly and supplies its runtime support
  code: MIT or University of Illinois/NCSA, `LICENSES/emscripten/LICENSE`.
  The WebAssembly links musl libc (MIT,
  `LICENSES/emscripten/system/lib/libc/musl/COPYRIGHT`) and LLVM libc++,
  libc++abi and compiler-rt (Apache-2.0 WITH LLVM-exception,
  `LICENSES/emscripten/system/lib/libcxx/LICENSE.TXT`,
  `LICENSES/emscripten/system/lib/libcxxabi/LICENSE.TXT` and
  `LICENSES/emscripten/system/lib/compiler-rt/LICENSE.TXT`).

Other files in `LICENSES/` come from the same source archives and are kept as
upstream ships them. Optional neural-model packages are separate distributions
with their own notices.

Upstream projects and corresponding versioned sources:

- https://github.com/YannickJadoul/Parselmouth/tree/v0.4.7
- https://github.com/pybind/pybind11/tree/v2.13.6
- https://github.com/pyodide/pyodide/tree/0.29.5
- https://github.com/numpy/numpy/tree/v2.2.5
- https://github.com/python/cpython/tree/v3.13.2
- https://github.com/tox-dev/platformdirs/tree/4.11.12
- https://github.com/annotated-types/annotated-types/tree/v0.7.0
- https://github.com/emscripten-core/emscripten/tree/4.0.9
- https://github.com/libffi/libffi/tree/f08493d249d2067c8b3207ba46693dd858f95db3
- https://github.com/emscripten-ports/bzip2/tree/1.0.6
- https://github.com/madler/zlib/tree/v1.3.1

`runtime.lock.json` records content hashes and source revisions.
`SHA256SUMS` covers every file in the distribution.
