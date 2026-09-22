# Browser acoustic distribution notices

The acoustic runtime is one combined work. It is conveyed as a whole under the
GNU General Public License, version 3 or any later version (GPL-3.0-or-later).
This includes `application.zip`, whose Vocal Analyzer modules are also available
on their own under the MIT license declared in `pyproject.toml`. The accompanying
`corresponding-source.tar.gz` contains the unmodified upstream source archives,
the binding replacement source, patches, the pinned build recipe and the
application source. `/sources.html` on the deployed site links to it.

Each component keeps its own license. The license texts are in `LICENSES/`:

- Parselmouth 0.4.7: GPL-3.0-or-later, `LICENSES/parselmouth/LICENSE`.
- Praat 6.1.38, bundled in Parselmouth: GPL-2.0-or-later,
  `LICENSES/parselmouth/praat/main/GNU_General_Public_License.txt`. Praat's
  bundled Opus and Vorbis decoders use BSD-style licenses,
  `LICENSES/parselmouth/praat/external/opusfile/OPUS_LICENCE` and
  `LICENSES/parselmouth/praat/external/vorbis/COPYING`. The notices for Praat's
  other bundled numerical and codec libraries are in their source file headers
  and `READ_ME.TXT` files inside the corresponding source.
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
- https://github.com/emscripten-core/emscripten/tree/4.0.9
- https://github.com/libffi/libffi/tree/f08493d249d2067c8b3207ba46693dd858f95db3
- https://github.com/emscripten-ports/bzip2/tree/1.0.6
- https://github.com/madler/zlib/tree/v1.3.1

`runtime.lock.json` records content hashes and source revisions.
`SHA256SUMS` covers every file in the distribution.
