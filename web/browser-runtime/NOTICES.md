# Browser acoustic distribution notices

Parselmouth 0.4.7 and its bundled Praat 6.1.38 are distributed under
GPL-3.0-or-later. The wheel contains the upstream license; the accompanying
`corresponding-source.tar.gz` includes the unmodified source archive, the
binding replacement source, patches, pinned build recipe and application source.
The upstream archive carries the notices for Praat's bundled numerical and
audio codec libraries. Preserve these materials when redistributing the runtime.

The pybind11 2.13.6 binding library uses the BSD 3-Clause license, included in
its source archive. Its update supports Python 3.13 without changing the pinned
Praat acoustic source.

Pyodide uses MPL-2.0; CPython uses the Python Software Foundation license.
The Pyodide core archive includes its license materials. NumPy 2.2.5 carries
its BSD license and bundled-library notices inside its wheel. Platformdirs
uses the MIT license. The application declares MIT in `pyproject.toml`.
The combined acoustic distribution must meet its GPL corresponding-source
obligations. Optional neural-model weights are separate distributions.

Upstream projects and corresponding versioned sources:

- https://github.com/YannickJadoul/Parselmouth/tree/v0.4.7
- https://github.com/pybind/pybind11/tree/v2.13.6
- https://github.com/pyodide/pyodide/tree/0.29.5
- https://github.com/numpy/numpy/tree/v2.2.5
- https://github.com/python/cpython/tree/v3.13.2

`runtime.lock.json` records content hashes and source revisions.
`SHA256SUMS` covers every file in the distribution.
